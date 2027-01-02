#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 · 可选后端训练/转换服务（纯标准库，无第三方依赖）。
启动：python3 backend/server.py --host 127.0.0.1 --port 8787
接口（全部带 CORS，前端 file:// 或 http:// 都可调用）：
  GET  /api/health                         健康检查 + 模型/数据集数量
  GET  /api/models                         返回 model/models_manifest.json
  GET  /api/datasets                       返回 dataset/datasets_index.json
  POST /api/merge                          扫描 model/ 全部小模型 → 自动合并 big_model.json / 内嵌 / 单文件
  POST /api/train_weights                  训练模型权重（JSON: {"dataset":"dataset/xxx","epochs":3,"out":"model/xxx.json"}）→ 自动并入大模型
  POST /api/convert                        权重/小模型转换并入大模型（JSON: {"small_model":"xxx.json"} 仅触发合并，或带 dataset 训练转换）
  POST /api/distill_ddddocr                用 ddddocr 教师模型蒸馏数据集（JSON: {"out":"dataset/imported_ddddocr_teacher"}）
  POST /api/run_tool                       白名单工具：{"tool":"auto_merge_models|combine_models|embed_big_model|build_standalone|train_model_weights|ddddocr_bridge","args":[...]}
  GET  /api/stroke_codex_info              细化笔画轨迹码表（SJS3.1）版本/精度/语言统计
  POST /api/trajectory_predict             后端独立吃轨迹/识别轨迹（image_base64|strokes|medians|points|pixels|feature）
  POST /api/trajectory_convert             把各种数据集轨迹转换成霜迹笔画轨迹格式（shuangji-stroke-trajectory）
  POST /api/noise_trajectory_predict      大模型直接吃噪声轨迹（fp/blocks/pixels/mask/feature）→ 噪声原型分类 + 去噪决策
  GET  /api/dataset_trajectories           内置全部数据集标签 → 可直接食用的笔画轨迹（?id= 指定数据集）
  GET  /api/trajectory_coverage            全轨迹覆盖审计（字表/数据集/专家/字体家族）
"""
import os, sys, json, subprocess, argparse, time, urllib.parse, base64, glob, tempfile, importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); TOOLS = os.path.join(ROOT, 'tools')
try:
    import native_runtime as NATIVE_BRIDGE
except Exception as _native_import_err:
    NATIVE_BRIDGE = None
    _NATIVE_IMPORT_ERR = str(_native_import_err)
else:
    _NATIVE_IMPORT_ERR = ''
ALLOWED_TOOLS = {
    'auto_merge_models.py', 'combine_models.py', 'embed_big_model.py', 'build_standalone.py',
    'train_model_weights.py', 'ddddocr_bridge.py', 'build_models_manifest.py', 'build_dataset_index.py',
    'onnx_teacher_bridge.py', 'convert_weights_matrix.py', 'convert_opensource.py', 'llm_train_helper.py', 'train_algorithm.py',
}

def resolve_dataset(ds):
    """支持绝对路径、相对根目录路径、数据集目录名、manifest 名称或 id。"""
    if os.path.isabs(ds): return ds if os.path.isdir(ds) else None
    cand = os.path.join(ROOT, ds)
    if os.path.isdir(cand): return cand
    base = os.path.join(ROOT, 'dataset')
    c2 = os.path.join(base, ds)
    if os.path.isdir(c2): return c2
    c3 = os.path.join(base, 'imported_' + ds)
    if os.path.isdir(c3): return c3
    if os.path.isdir(base):
        for name in os.listdir(base):
            d = os.path.join(base, name)
            if not os.path.isdir(d): continue
            if name == ds: return d
            for mf in ('manifest.json', 'web_import.json'):
                mp = os.path.join(d, mf)
                if not os.path.isfile(mp): continue
                try:
                    m = json.load(open(mp, encoding='utf-8'))
                    if m.get('name') == ds or m.get('id') == ds: return d
                    if isinstance(m.get('datasets'), list):
                        for x in m['datasets']:
                            if x.get('id') == ds or x.get('name') == ds: return d
                except Exception: pass
    return None

ACTIVE_MODELS = ['big_model.json'] if os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'model', 'big_model.json')) else []  # 默认加载通用大模型；可追加多个模型
WEIGHT_DIR = os.path.join(ROOT, 'model', 'weights')
BACKEND_WEIGHTS = []  # 后端保存的外部权重/模型（.onnx/.pt/.pth/.h5/.npy/.npz 等，前端无法直接运行）

TEACHERS_FILE = os.path.join(HERE, 'teachers.json')
def discover_teachers_from_dirs():
    """自动检测目录里的原生教师模型：model/opensource/**/*.onnx（及 model/teachers/）。
    检测到的教师只用于教师打分/打标/难例挖掘与训练辅助（蒸馏、生成训练样本），不直接输出运行时识别结果。"""
    found = []
    base = os.path.join(ROOT, 'model')
    search_dirs = [os.path.join(base, 'opensource'), os.path.join(base, 'teachers')]
    for sd in search_dirs:
        if not os.path.isdir(sd): continue
        for root, dirs, files in os.walk(sd):
            for f in sorted(files):
                if not f.lower().endswith('.onnx'): continue
                fp = os.path.join(root, f)
                rel = os.path.relpath(fp, ROOT).replace(os.sep, '/')
                # 猜测字符集：同目录 charset*.json，common.onnx 优先 charset_beta，old 优先 charset_old
                cs = ''
                cands = sorted(x for x in files if x.lower().startswith('charset') and x.lower().endswith('.json'))
                if cands:
                    pick = None
                    if 'old' in f.lower():
                        pick = next((x for x in cands if 'old' in x.lower()), None)
                    if not pick and ('common' in f.lower() or 'beta' in ' '.join(cands).lower()):
                        pick = next((x for x in cands if 'beta' in x.lower() or 'new' in x.lower()), None)
                    if not pick: pick = cands[0]
                    cs = os.path.relpath(os.path.join(root, pick), ROOT).replace(os.sep, '/')
                name = 'auto:' + os.path.splitext(f)[0]
                e = {'name': name, 'type': 'onnx', 'path': rel, 'enabled': True, 'auto_discovered': True}
                if cs: e['charset'] = cs
                found.append(e)
    return found

def load_teachers_config():
    lst = []
    prefer = True; distill_fallback = True
    try:
        d = json.load(open(TEACHERS_FILE, encoding='utf-8'))
        if isinstance(d.get('teachers'), list): lst = d['teachers']
        prefer = bool(d.get('prefer_teacher_by_default', False))
        distill_fallback = bool(d.get('distill_only_when_no_teacher', False))
    except Exception: pass
    names = set(str(x.get('name')) for x in lst if isinstance(x, dict))
    paths = set(str(x.get('path')) for x in lst if isinstance(x, dict))
    for e in discover_teachers_from_dirs():
        if e['name'] not in names and e['path'] not in paths:
            # 同名常见模型：config 已登记路径则跳过；其余自动补齐为教师（仅用于教师打分/训练辅助）
            lst.append(e); names.add(e['name']); paths.add(e['path'])
    return lst
def save_teachers_config(lst):
    doc = {
        '_说明': "后端原生教师服务清单。教师只用于教师打分/打标/难例挖掘与训练辅助，不直接输出运行时识别结果；蒸馏只在显式调用或训练管线触发。http 类型示例：{name,type:'http',url:'http://127.0.0.1:8000/predict',mode:'multipart'|'json_base64',text_field:'result'}；onnx 类型：{name,type:'onnx',path:'model/opensource/xxx.onnx',charset:'model/.../charset.json'}。",
        'teachers': lst,
        'prefer_teacher_by_default': False,
        'distill_only_when_no_teacher': False,
        'teacher_usage': TEACHER_USAGE,
        'teacher_direct_inference': False,
        '_策略': '检测到教师模型时，教师只用于教师打分、教师打标、难例挖掘与训练辅助（生成训练样本/蒸馏数据），不直接输出运行时识别结果；主识别始终由自研统一大模型 + 专家 + 规则决定；蒸馏/教师打标训练通过显式接口或训练管线触发。',
    }
    json.dump(doc, open(TEACHERS_FILE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def teacher_http_predict(t, image_path, image_b64):
    import urllib.request, uuid
    url = t.get('url') or t.get('predict_url')
    if not url: return {'ok': False, 'error': '缺少 url'}
    mode = (t.get('mode') or 'multipart').lower()
    try:
        if mode == 'json_base64':
            req = urllib.request.Request(url, data=json.dumps({'image_base64': image_b64, 'image': image_b64}).encode('utf-8'), headers={'Content-Type': 'application/json'})
        else:
            boundary = '----shuangji' + uuid.uuid4().hex
            raw = open(image_path, 'rb').read()
            fld = t.get('file_field') or 'file'
            body = ('--' + boundary + '\r\nContent-Disposition: form-data; name="' + fld + '"; filename="image.png"\r\nContent-Type: image/png\r\n\r\n').encode('utf-8') + raw + ('\r\n--' + boundary + '--\r\n').encode('utf-8')
            req = urllib.request.Request(url, data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + boundary})
        r = urllib.request.urlopen(req, timeout=float(t.get('timeout', 30)))
        data = json.loads(r.read().decode('utf-8', 'ignore') or '{}')
        tf = t.get('text_field') or ''
        if tf and tf in data: txt = data.get(tf)
        else: txt = data.get('text') if data.get('text') is not None else (data.get('result') if data.get('result') is not None else (data.get('data') if data.get('data') is not None else data))
        if isinstance(txt, list): txt = ''.join(str(x.get('text', x) if isinstance(x, dict) else x) for x in txt)
        if isinstance(txt, dict): txt = txt.get('text') or json.dumps(txt, ensure_ascii=False)
        if txt is True or txt is None: return {'ok': False, 'error': '教师服务未返回文字：' + json.dumps(data, ensure_ascii=False)[:160]}
        return {'ok': True, 'text': str(txt).strip()}
    except Exception as e:
        return {'ok': False, 'error': str(e)}

def teacher_onnx_predict(t, image_path):
    p = t.get('path') or t.get('onnx') or ''
    if not os.path.isabs(p): p = os.path.join(ROOT, p)
    if not os.path.isfile(p): return {'ok': False, 'error': 'ONNX 模型不存在：' + str(p)}
    args = ['--onnx', p, '--image', image_path]
    cs = t.get('charset') or ''
    if cs and not os.path.isabs(cs): cs = os.path.join(ROOT, cs)
    if cs: args += ['--charset', cs]
    if t.get('charset_string'): args += ['--charset-string', str(t['charset_string'])]
    if t.get('height'): args += ['--height', str(t['height'])]
    code, out, err = run_py('onnx_predict.py', args, timeout=120)
    if code != 0: return {'ok': False, 'error': (err or out or 'onnx 识别失败')[-240:]}
    lines = [x for x in (out or '').splitlines() if x.strip()]
    return {'ok': True, 'text': lines[-1].strip() if lines else ''}

def predict_teachers(image_path, image_b64, only=None):
    results = []
    for t in load_teachers_config():
        if not isinstance(t, dict): continue
        name = str(t.get('name') or t.get('type') or 'teacher')
        if only and name not in only: continue
        if not t.get('enabled', True): continue
        typ = (t.get('type') or 'http').lower()
        res = teacher_onnx_predict(t, image_path) if typ == 'onnx' else teacher_http_predict(t, image_path, image_b64)
        res.update({'teacher': name, 'type': typ, 'native': True})
        results.append(res)
    return results

TEACHER_USAGE = 'scoring_for_training'


def teacher_score_candidates(image_path, image_b64, candidates=None, reference_text='', only=None):
    """教师打分（训练辅助）：调用教师模型为当前样本/候选打分，供打标、难例挖掘与训练反哺使用。

    重要：教师结果只写入 teacher_scores 元数据，绝不参与运行时识别主结果、不改写 primary/text。
    """
    cand_chars = []
    if isinstance(candidates, list):
        for c in candidates:
            if isinstance(c, str):
                if c: cand_chars.append(c[:1])
            elif isinstance(c, dict):
                ch = str(c.get('char') or c.get('text') or '')
                if ch: cand_chars.append(ch[:1])
    ref = str(reference_text or '').strip()
    preds = predict_teachers(image_path, image_b64, only)
    scores = []
    votes = {}
    for r in preds:
        ok = bool(r.get('ok'))
        ttext = str(r.get('text') or '').strip()
        first = ttext[:1] if ttext else ''
        if ok and first:
            votes[first] = votes.get(first, 0) + 1
        scores.append({
            'teacher': r.get('teacher'),
            'type': r.get('type'),
            'ok': ok,
            'error': r.get('error', ''),
            'text': ttext,
            'first_char': first,
            'in_candidates': bool(first and first in cand_chars),
            'agrees_with_top1': bool(first and cand_chars and first == cand_chars[0]),
            'agrees_with_reference': bool(ref and ttext == ref),
            'role': TEACHER_USAGE,
            'applied_to_recognition': False,
        })
    return {
        'ok': True,
        'role': TEACHER_USAGE,
        'applied_to_recognition': False,
        'direct_inference': False,
        'scores': scores,
        'vote_counts': votes,
        'teacher_count': len(scores),
        'note': '教师只用于打分/打标/难例挖掘与训练辅助，不直接输出识别结果、不改写运行时识别。',
    }


ADAPTER_DIR = os.path.join(HERE, 'adapters')
def load_adapters():
    """加载 backend/adapters/*.py 适配器钩子：支持任意开源权重格式，由维护者自行扩展。"""
    out = []
    if not os.path.isdir(ADAPTER_DIR): return out
    for fp in sorted(glob.glob(os.path.join(ADAPTER_DIR, '*.py'))):
        fn = os.path.basename(fp)
        if fn.startswith('_'): continue
        try:
            spec = importlib.util.spec_from_file_location('shuangji_adapter_' + os.path.splitext(fn)[0], fp)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            out.append({'file': fn, 'name': getattr(mod, 'NAME', os.path.splitext(fn)[0]),
                        'extensions': getattr(mod, 'extensions', None) or getattr(mod, 'EXTENSIONS', []),
                        'module': mod})
        except Exception as e:
            out.append({'file': fn, 'name': fn, 'extensions': [], 'error': str(e)})
    return out

def list_backend_weights():
    out = []
    if os.path.isdir(WEIGHT_DIR):
        for f in sorted(os.listdir(WEIGHT_DIR)):
            fp = os.path.join(WEIGHT_DIR, f)
            if os.path.isfile(fp): out.append({'file': f, 'bytes': os.path.getsize(fp), 'loaded': True})
    return out

def model_files():
    """递归扫描 model/ 及分类子目录（glyph/imported/noise/opensource/weights）下所有 json 模型。"""
    md = os.path.join(ROOT, 'model')
    out = []
    if os.path.isdir(md):
        for root, dirs, files in os.walk(md):
            for f in files:
                if f.endswith('.json'):
                    rel = os.path.relpath(os.path.join(root, f), md).replace(os.sep, '/')
                    out.append(rel)
    return sorted(out)

def resolve_model_path(n):
    md = os.path.join(ROOT, 'model')
    cand = os.path.join(md, str(n))
    if os.path.isfile(cand): return cand
    # 兼容只给文件名：在所有分类子目录里找
    base = os.path.basename(str(n))
    for root, dirs, files in os.walk(md):
        if base in files: return os.path.join(root, base)
    return cand

def load_model_entries(names=None):
    """后端自动扫描并加载多个模型：校验存在且为霜迹原型模型，支持分类子目录，写入 ACTIVE_MODELS。"""
    global ACTIVE_MODELS
    md = os.path.join(ROOT, 'model')
    if not names:
        names = []
        for rel in model_files():
            if rel in ('models_manifest.json', 'metrics.json', 'categories.json') or os.path.basename(rel).startswith('noise'): continue
            try:
                o = json.load(open(os.path.join(md, rel), encoding='utf-8'))
                if o.get('format') == 'snow-glyph-prototype-model': names.append(rel)
            except Exception: pass
    loaded, errors = [], []
    for n in names:
        n = str(n).replace(os.sep, '/')
        fp = resolve_model_path(n)
        if not os.path.isfile(fp): errors.append({'file': n, 'error': '文件不存在'}); continue
        try:
            # 大模型 JSON 达 380MB+，与原生运行时同时常驻内存时整份 json.load 会触发 OOM：
            # big_model.json 用运行时包头轻量元数据代替整份反序列化（只读几十 KB）。
            if os.path.basename(fp) == 'big_model.json' and os.path.getsize(fp) > 20 * 1024 * 1024:
                meta = load_big_model_meta_light()
                loaded.append({'file': n, 'name': meta.get('name') or n, 'chars': meta.get('charset_size') or 0, 'bytes': os.path.getsize(fp), 'lightweight': True})
                continue
            o = json.load(open(fp, encoding='utf-8'))
            if o.get('format') != 'snow-glyph-prototype-model': errors.append({'file': n, 'error': '不是霜迹原型模型格式'}); continue
            loaded.append({'file': n, 'name': o.get('name') or n, 'chars': len(o.get('charset') or ''), 'bytes': os.path.getsize(fp)})
        except Exception as e: errors.append({'file': n, 'error': str(e)})
    ACTIVE_MODELS = [x['file'] for x in loaded]
    return loaded, errors

def _load_datasets():
    """扫描 dataset/ 下所有数据集目录：自动加载 web_import.json / dataset.json / dataset.jsonl，无需手动合并。"""
    out = []; seen_names = set(); seen_files = set()
    datadir = os.path.join(ROOT, 'dataset')
    def add_ds(ds):
        if not isinstance(ds, dict) or not isinstance(ds.get('samples'), list) or not ds['samples']: return
        name = ds.get('name') or '未命名数据集'
        ds.setdefault('category', ('captcha_whole' if ('验证码' in name or 'captcha' in name.lower()) else 'noise_trajectory' if ('噪点' in name or '轨迹' in name) else 'long_slice' if ('长图' in name or '切片' in name or 'seed' in name.lower()) else 'universal' if ('通用' in name or 'universal' in name.lower()) else 'glyph_text'))
        if name in seen_names: return
        seen_names.add(name); out.append(ds)
    # 1) web_export_full.json（内置种子）
    try:
        o = json.load(open(os.path.join(datadir, 'web_export_full.json'), encoding='utf-8'))
        for ds in o.get('datasets', []):
            if ds.get('samples'): add_ds({'id': ds.get('id'), 'name': ds.get('name'), 'description': ds.get('description'), 'images': ds.get('images', []), 'samples': ds.get('samples', [])})
    except Exception: pass
    # 2) 递归扫描所有目录
    if os.path.isdir(datadir):
        for root, dirs, files in os.walk(datadir):
            rel = os.path.relpath(root, datadir).replace(os.sep, '/')
            if rel in ('crops', 'images', 'llm_templates', 'llm_generated', 'glyph_sets'): continue
            if 'web_import.json' in files:
                fp = os.path.join(root, 'web_import.json')
                if fp in seen_files: continue
                seen_files.add(fp)
                try:
                    o = json.load(open(fp, encoding='utf-8'))
                    if isinstance(o.get('datasets'), list):
                        for ds in o['datasets']: add_ds(ds)
                    elif isinstance(o.get('samples'), list): add_ds(o)
                except Exception: pass
                continue
            for cand in ('dataset.json', 'dataset.jsonl'):
                fp = os.path.join(root, cand)
                if cand not in files or fp in seen_files: continue
                seen_files.add(fp)
                try:
                    if cand == 'dataset.jsonl':
                        samples = []; idx = 0
                        for ln in open(fp, encoding='utf-8'):
                            try:
                                o = json.loads(ln); lab = str(o.get('label') or o.get('text') or '').strip()
                                if not lab: continue
                                b = o.get('bbox', [0, 0, o.get('image_width', 0), o.get('image_height', 0)])
                                samples.append({'id': 'be_' + str(idx), 'imageId': o.get('image_id') or ('img_' + str(o.get('image', idx))), 'x': int(b[0]), 'y': int(b[1]), 'w': int(b[2]), 'h': int(b[3]), 'label': lab, 'kind': 'text', 'tags': ['后端自动加载'], 'note': ''}); idx += 1
                            except Exception: pass
                        if samples: add_ds({'id': 'be_' + rel.replace('/', '_'), 'name': (os.path.basename(root) or rel) + '（数据集目录自动加载）', 'description': '后端自动扫描 dataset/' + rel + ' 加载', 'images': [], 'samples': samples})
                    else:
                        o = json.load(open(fp, encoding='utf-8'))
                        if isinstance(o.get('datasets'), list):
                            for ds in o['datasets']: add_ds(ds)
                        elif isinstance(o.get('samples'), list): add_ds({'id': o.get('id') or ('be_' + rel.replace('/', '_')), 'name': o.get('name') or (os.path.basename(root) + '（数据集目录自动加载）'), 'description': o.get('description') or '后端自动扫描加载', 'images': o.get('images', []), 'samples': o.get('samples', [])})
                except Exception: pass
    return out

def run_py(script, args, timeout=600):
    p = os.path.join(TOOLS, script)
    if not os.path.isfile(p): return 1, '', '缺少工具：' + script
    try:
        r = subprocess.run([sys.executable, p] + [str(a) for a in args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '')[-4000:], (r.stderr or '')[-4000:]
    except subprocess.TimeoutExpired:
        return 124, '', '执行超时'


FONT_EXTS = ('.ttf', '.otf', '.woff', '.woff2')
def scan_font_files(kind='all'):
    out = []
    if kind in ('all', 'project'):
        for base_name in ['dataset/fonts', 'dataset/fonts_harmonyos']:
            base = os.path.join(ROOT, base_name)
            for dp, _, fs in os.walk(base):
                for f in sorted(fs):
                    if f.lower().endswith(FONT_EXTS):
                        rel = os.path.relpath(os.path.join(dp, f), ROOT).replace(os.sep, '/')
                        out.append({'name': os.path.splitext(f)[0], 'file': f, 'path': rel, 'source': 'project', 'kind': 'project', 'ext': os.path.splitext(f)[1].lower()})
    if kind in ('all', 'system'):
        seen = set()
        dirs = []
        if os.name == 'nt':
            dirs = [os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts'), os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'Windows', 'Fonts')]
        elif sys.platform == 'darwin':
            dirs = ['/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts', os.path.expanduser('~/Library/Fonts')]
        else:
            dirs = ['/usr/share/fonts', '/usr/local/share/fonts', os.path.expanduser('~/.fonts'), os.path.expanduser('~/.local/share/fonts'), '/system/fonts']
        for base in dirs:
            if not base or not os.path.isdir(base): continue
            for dp, _, fs in os.walk(base):
                for f in sorted(fs):
                    if f.lower().endswith(('.ttf', '.otf', '.ttc')):
                        full = os.path.realpath(os.path.join(dp, f))
                        if full in seen: continue
                        seen.add(full)
                        out.append({'name': os.path.splitext(f)[0], 'file': f, 'path': full, 'source': 'system', 'kind': 'system', 'ext': os.path.splitext(f)[1].lower()})
    return out[:3000]
def resolve_allowed_font_path(rel):
    if not rel: return None
    if os.path.isabs(rel):
        fp = os.path.realpath(rel)
        for f in scan_font_files('system'):
            if os.path.realpath(f['path']) == fp: return fp
        return None
    fp = os.path.realpath(os.path.join(ROOT, rel))
    if fp.startswith(os.path.realpath(ROOT) + os.sep) and fp.lower().endswith(FONT_EXTS) and ('font' in fp.lower()):
        return fp if os.path.isfile(fp) else None
    return None


def effective_auth():
    """读取后端鉴权配置；若启用且未配置 apiKey，则自动生成随机 Key 保存到后端运行文件（不暴露给前端）。"""
    try:
        cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('backend', {})
    except Exception:
        return {}
    auth = dict(cfg.get('auth') or {})
    env_disabled = str(os.environ.get('SHUANGJI_AUTH_DISABLED') or '').strip().lower()
    if env_disabled in ('1', 'true', 'yes', 'on', 'disable', 'disabled'):
        auth['enabled'] = False
    if not auth.get('enabled'):
        return auth
    env_key = str(os.environ.get('SHUANGJI_API_KEY') or '').strip()
    if env_key:
        auth['apiKey'] = env_key
        return auth
    key = str(auth.get('apiKey') or '').strip()
    if key: return auth
    if not auth.get('autoGenerate', True): return auth
    import secrets
    rf = os.path.join(ROOT, auth.get('runtimeFile') or 'backend/runtime_auth.json')
    try:
        if os.path.isfile(rf):
            rt = json.load(open(rf, encoding='utf-8'))
            if rt.get('apiKey'): auth['apiKey'] = str(rt['apiKey']); return auth
        key = secrets.token_urlsafe(24)
        os.makedirs(os.path.dirname(rf), exist_ok=True)
        json.dump({'apiKey': key, 'created': time.strftime('%Y-%m-%d %H:%M:%S')}, open(rf, 'w', encoding='utf-8'), ensure_ascii=False)
        auth['apiKey'] = key
    except Exception:
        auth['apiKey'] = secrets.token_urlsafe(24)
    return auth

def load_big_model_meta_light():
    """轻量读取大模型名称/字符数/专家名：优先读运行时包头（几十 KB），避免整份 big_model.json 占内存。"""
    import gzip, struct
    rp = os.path.join(ROOT, 'web', 'big_model_runtime.bin.gz')
    try:
        with gzip.open(rp, 'rb') as fh:
            pre = fh.read(12)
            if len(pre) == 12 and pre[:4] == b'SJRP':
                _magic, _ver, hlen = struct.unpack('<4sII', pre)
                hdr = json.loads(fh.read(hlen).decode('utf-8'))
                model = hdr.get('model') or {}
                return {
                    'name': model.get('name') or '通用大模型',
                    'charset_size': int(model.get('C') or 0),
                    'extras': [x.get('name') for x in (model.get('extraLists') or []) if isinstance(x, dict)],
                }
    except Exception:
        pass
    bp = os.path.join(ROOT, 'model', 'big_model.json')
    try:
        bm = json.load(open(bp, encoding='utf-8'))
        return {
            'name': bm.get('name') or '通用大模型',
            'charset_size': len(bm.get('charset') or ''),
            'extras': [e.get('name') for e in (bm.get('prototypes', {}).get('extra') or [])],
        }
    except Exception:
        return {'name': '', 'charset_size': 0, 'extras': []}


def native_runtime_status():
    if NATIVE_BRIDGE is None:
        return {'enabled': False, 'available': False, 'error': _NATIVE_IMPORT_ERR or 'native_runtime import failed'}
    return NATIVE_BRIDGE.native_runtime_info()


def native_dispatch(path, method='GET', body=None):
    """把支持的原生路由直接转发到 Rust 原生库（进程内 ctypes 调用，自动探测/失败回退旧 Python 逻辑）。"""
    if NATIVE_BRIDGE is None or not NATIVE_BRIDGE.native_backend_enabled():
        return None
    rt = NATIVE_BRIDGE.get_native_runtime()
    if rt is None:
        return None
    try:
        resp = rt.call(path, method, body)
        if isinstance(resp, dict):
            resp.setdefault('native', True)
            resp.setdefault('runtime', 'rust')
            resp.setdefault('engine', 'native-rust-sjrp-v1')
        return resp
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def _cors_origin(self):
        try:
            c = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
            return ((c.get('backend') or {}).get('corsAllowOrigin') or '*')
        except Exception: return '*'
    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        origin = self._cors_origin()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Access-Control-Allow-Origin', origin)
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-API-Key, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.end_headers(); self.wfile.write(data)
    def _auth_ok(self, method):
        """API Key / Token 保护：密钥只存在后端 config.json[backend.auth]，不通过 /api/config 暴露。"""
        auth = effective_auth()
        if not auth.get('enabled'): return True
        key = str(auth.get('apiKey') or '')
        if not key: return True
        path = urllib.parse.urlparse(self.path).path.rstrip('/') or '/'
        publics = auth.get('publicPaths') or []
        if path in publics: return True
        prefix = auth.get('protectPrefix') or '/api/'
        if not path.startswith(prefix.rstrip('/') + '/') and path != prefix.rstrip('/'): return True
        header_name = str(auth.get('headerName') or 'X-API-Key')
        supplied = self.headers.get(header_name) or ''
        ah = self.headers.get(str(auth.get('tokenHeader') or 'Authorization')) or ''
        if not supplied and ah.lower().startswith('bearer '): supplied = ah[7:].strip()
        if not supplied and auth.get('allowQueryKey'):
            supplied = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get('key') or [''])[0]
        import hmac
        if supplied and hmac.compare_digest(str(supplied), key): return True
        self._send(401, {'ok': False, 'error': 'unauthorized: 需要有效的 API Key（请求头 ' + header_name + ' 或 Authorization: Bearer）', 'auth_required': True})
        return False
    def do_OPTIONS(self):
        origin = self._cors_origin()
        self.send_response(204); self.send_header('Access-Control-Allow-Origin', origin)
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-API-Key, Authorization'); self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'); self.end_headers()
    def _body(self):
        try:
            n = int(self.headers.get('Content-Length', 0) or 0)
            return json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
        except Exception:
            return {}
    def do_GET(self):
        if not self._auth_ok('GET'): return
        path = urllib.parse.urlparse(self.path).path.rstrip('/')
        if path in ('/api/native_accel/status', '/api/native_accel/providers', '/api/providers'):
            nd = native_dispatch(path, 'GET')
            if nd is not None: return self._send(200, nd)
            return self._send(503, {'ok': False, 'error': '原生后端库未连接：' + str(native_runtime_status().get('error') or '未构建或已禁用'), 'native_backend': native_runtime_status()})
        if path.startswith('/api/native/'):
            nd_path = '/api/' + path[len('/api/native/'):]
            nd = native_dispatch(nd_path, 'GET')
            if nd is not None: return self._send(200, nd)
            return self._send(503, {'ok': False, 'error': '原生路由不可用：' + nd_path, 'native_backend': native_runtime_status()})
        if path.startswith('/api/context/'):
            nd = native_dispatch(path, 'GET')
            if nd is not None: return self._send(200, nd)
            return self._send(503, {'ok': False, 'error': '原生上下文路由不可用：' + path, 'native_backend': native_runtime_status()})
        if path == '/api/health':
            md = os.path.join(ROOT, 'model'); dd = os.path.join(ROOT, 'dataset')
            models = len(model_files()) if os.path.isdir(md) else 0
            tcount = len(load_teachers_config())
            scx = ''
            try:
                import stroke_trajectory as st
                scx = st.get_codex().version
            except Exception: pass
            return self._send(200, {'ok': True, 'service': 'shuangji-backend', 'root': ROOT, 'models_files': models, 'datasets': len(os.listdir(dd)) if os.path.isdir(dd) else 0, 'teachers': tcount, 'prefer_teacher_by_default': False, 'teacher_usage': TEACHER_USAGE, 'teacher_direct_inference': False, 'trajectory_engine': True, 'stroke_codex_version': scx, 'native_backend': native_runtime_status(), 'time': time.strftime('%Y-%m-%d %H:%M:%S')})
        if path == '/api/stroke_codex_info':
            try:
                import stroke_trajectory as st
                info = st.get_codex().info()
                return self._send(200, {'ok': True, 'trajectory_engine': True, 'codex': info,
                                        'capabilities': ['image_base64', 'strokes', 'medians', 'trajectory', 'points', 'pixels', 'feature', 'convert']})
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '笔画轨迹码表加载失败：' + str(e)})
        if path == '/api/dataset_trajectories':
            try:
                fp = os.path.join(ROOT, 'model', 'builtin_dataset_trajectories.json')
                d = json.load(open(fp, encoding='utf-8'))
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                did = (q.get('id') or [''])[0]
                if did:
                    ds = next((x for x in d.get('datasets') or [] if x.get('id') == did), None)
                    if not ds: return self._send(404, {'ok': False, 'error': '未找到内置数据集：' + did})
                    chars = {c: d.get('chars', {}).get(c) for c in ds.get('chars', '') if c in d.get('chars', {})}
                    return self._send(200, {'ok': True, 'dataset': ds, 'codex_version': d.get('codex_version'), 'chars': chars})
                return self._send(200, {'ok': True, 'format': d.get('format'), 'codex_version': d.get('codex_version'), 'datasets': d.get('datasets'), 'unique_chars': d.get('unique_chars'), 'coverage': d.get('coverage'), 'direct_use': d.get('direct_use')})
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '内置数据集轨迹索引读取失败：' + str(e)})
        if path == '/api/trajectory_coverage':
            try:
                fp = os.path.join(ROOT, 'reports', 'trajectory_coverage_audit.json')
                return self._send(200, json.load(open(fp, encoding='utf-8')))
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '轨迹覆盖审计报告读取失败：' + str(e)})
        if path == '/api/algorithms':
            avail = {}
            for mod, key in [('numpy', 'numpy'), ('torch', 'torch_mlp'), ('tensorflow', 'tensorflow_mlp'), ('sklearn', 'sklearn_logistic')]:
                try: __import__(mod); avail[key] = True
                except Exception: avail[key] = False
            return self._send(200, {'ok': True, 'algorithms': ['centroid', 'softmax', 'mlp', 'ensemble', 'torch_mlp', 'tensorflow_mlp', 'sklearn_logistic'], 'available': avail})
        if path == '/api/teachers':
            ts = [{'name': t.get('name'), 'type': t.get('type', 'http'), 'url': t.get('url'), 'path': t.get('path'), 'enabled': t.get('enabled', True)} for t in load_teachers_config() if isinstance(t, dict)]
            cfg = {}
            try: cfg = json.load(open(TEACHERS_FILE, encoding='utf-8'))
            except Exception: pass
            return self._send(200, {'ok': True, 'teachers': ts, 'count': len(ts), 'config': 'backend/teachers.json', 'prefer_teacher_by_default': False, 'teacher_usage': cfg.get('teacher_usage', TEACHER_USAGE), 'teacher_direct_inference': False, 'distill_only_when_no_teacher': cfg.get('distill_only_when_no_teacher', False), 'note': '教师用于教师打分/打标/难例挖掘与训练辅助，不直接输出识别结果'})
        if path == '/api/adapters':
            ads = load_adapters()
            return self._send(200, {'ok': True, 'adapters': [{'file': a['file'], 'name': a['name'], 'extensions': a.get('extensions'), 'error': a.get('error')} for a in ads], 'hook_dir': 'backend/adapters'})
        if path == '/api/weights':
            return self._send(200, {'ok': True, 'weights': list_backend_weights()})
        if path == '/api/loaded_models':
            loaded, errors = load_model_entries(ACTIVE_MODELS) if ACTIVE_MODELS else ([], [])
            return self._send(200, {'ok': True, 'loaded': loaded, 'count': len(loaded), 'errors': errors})
        if path == '/api/config':
            cfg = {}
            try: cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
            except Exception: pass
            try:
                auth = (cfg.get('backend') or {}).get('auth') or {}
                if isinstance(auth, dict):
                    has_key = bool(auth.get('apiKey'))
                    auth.pop('apiKey', None)
                    auth['apiKeyConfigured'] = has_key
            except Exception: pass
            return self._send(200, {'ok': True, 'config': cfg, 'root': ROOT})
        if path == '/api/state':
            _bm_meta = load_big_model_meta_light()
            big_name = _bm_meta.get('name') or ''; big_chars = _bm_meta.get('charset_size') or 0; extras = _bm_meta.get('extras') or []
            loaded, errors = load_model_entries(ACTIVE_MODELS) if ACTIVE_MODELS else ([], [])
            dd = os.path.join(ROOT, 'dataset')
            ds_dirs = [x for x in sorted(os.listdir(dd)) if os.path.isdir(os.path.join(dd, x))] if os.path.isdir(dd) else []
            return self._send(200, {'ok': True, 'service': 'shuangji-backend', 'root': ROOT, 'big_model': {'name': big_name, 'charset_size': big_chars, 'extras': extras},
                                    'loaded_models': [m.get('file') for m in loaded], 'loaded_count': len(loaded), 'errors': errors,
                                    'recognition': (json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('recognition') or {}) if os.path.isfile(os.path.join(ROOT, 'config.json')) else {},
                                    'datasets': len(ds_dirs), 'dataset_names': ds_dirs, 'teachers': len(load_teachers_config()), 'time': time.strftime('%Y-%m-%d %H:%M:%S')})
        if path == '/api/frontend_bundle':
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            names = q.get('models', [None])[0]
            names = [x for x in names.split(',') if x] if names else (ACTIVE_MODELS or None)
            loaded, errors = load_model_entries(names)
            big = {}
            bp = os.path.join(ROOT, 'model', 'big_model.json')
            if os.path.isfile(bp): big = json.load(open(bp, encoding='utf-8'))
            smalls = []
            for x in loaded:
                if os.path.basename(x['file']) == 'big_model.json': continue
                try: smalls.append({'file': x['file'], 'model': json.load(open(resolve_model_path(x['file']), encoding='utf-8'))})
                except Exception: pass
            return self._send(200, {'ok': True, 'big_model': big, 'models': loaded, 'small_models': smalls, 'datasets': _load_datasets(), 'errors': errors})
        if path == '/api/models':
            p = os.path.join(ROOT, 'model', 'models_manifest.json')
            return self._send(200, json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else {'models': []})
        if path == '/api/datasets':
            # 自动扫描 dataset/ 下所有独立数据集目录（有 dataset.jsonl / manifest.json / dataset.json 即自动登记，无需手动合并）
            p = os.path.join(ROOT, 'dataset', 'datasets_index.json')
            base = {}
            if os.path.isfile(p):
                try: base = json.load(open(p, encoding='utf-8'))
                except Exception: base = {}
            scanned = []
            dd = os.path.join(ROOT, 'dataset')
            for name in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
                sub = os.path.join(dd, name)
                if not os.path.isdir(sub): continue
                entry = None
                for fn in ('manifest.json', 'dataset.jsonl', 'dataset.json'):
                    fp = os.path.join(sub, fn)
                    if os.path.isfile(fp):
                        entry = {'name': name, 'dir': 'dataset/' + name, 'file': fn, 'path': 'dataset/' + name + '/' + fn, 'format': 'auto-scanned'}
                        try:
                            if fn.endswith('.jsonl'):
                                lines = [l for l in open(fp, encoding='utf-8').read().splitlines() if l.strip()]
                                entry['count'] = len(lines)
                                if lines:
                                    first = json.loads(lines[0]); entry['category'] = first.get('category') or first.get('type') or ''; entry['sample'] = first.get('text') or first.get('label') or ''
                            else:
                                d = json.load(open(fp, encoding='utf-8'))
                                entry['count'] = d.get('count') or len(d.get('entries') or d.get('samples') or d.get('datasets') or [])
                                if isinstance(d.get('description'), str): entry['description'] = d['description']
                                if isinstance(d.get('name'), str): entry['title'] = d['name']
                        except Exception as e:
                            entry['error'] = str(e)
                        break
                if entry: scanned.append(entry)
            out = dict(base) if isinstance(base, dict) else {}
            out['ok'] = True; out['scanned'] = scanned; out['count'] = len(scanned)
            return self._send(200, out)
        if path == '/api/fonts':
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            kind = (q.get('kind') or ['all'])[0]
            return self._send(200, {'ok': True, 'fonts': scan_font_files(kind), 'project': scan_font_files('project'), 'system': scan_font_files('system')})
        if path == '/api/font_file':
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            rel = (q.get('path') or [''])[0]
            fp = resolve_allowed_font_path(rel)
            if not fp:
                return self._send(404, {'ok': False, 'error': 'font not found or not allowed'})
            data = open(fp, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'font/ttf' if fp.lower().endswith('.ttf') else 'application/octet-stream')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers(); self.wfile.write(data); return
        # 静态托管前端：/ 打开最新 霜迹.html（没有则 web/index.html），/web/* 提供网页资源
        try:
            rel = urllib.parse.unquote(path)
            # 傻瓜服务器部署默认隐藏本地模型：hideLocalModel=true 时禁止直接下载前端模型资源（仅允许带 Key 的后端接口下发）
            try:
                _hide = (((json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('frontend') or {}).get('modelLoad') or {}).get('hideLocalModel')) is True
            except Exception: _hide = False
            if _hide and (rel.startswith('/web/big_model_data') or rel.startswith('/model/') or rel.startswith('/web/' + 'big_model_data')):
                return self._send(403, {'ok': False, 'error': '本地模型已隐藏在后端（hideLocalModel=true），请通过后端 API Key 加载服务器模型'})
            if rel in ('', '/', '/index.html'):
                cand = [os.path.join(ROOT, '霜迹.html'), os.path.join(ROOT, 'web', 'index.html')]
                fp = next((x for x in cand if os.path.isfile(x)), None)
            elif rel.startswith('/web/'):
                fp = os.path.normpath(os.path.join(ROOT, rel.lstrip('/')))
            else:
                fp = os.path.normpath(os.path.join(ROOT, 'web', rel.lstrip('/')))
                if not os.path.isfile(fp):
                    fp = os.path.normpath(os.path.join(ROOT, rel.lstrip('/')))
            if fp and os.path.isfile(fp) and (fp == ROOT or fp.startswith(ROOT + os.sep)):
                ctype = 'text/html; charset=utf-8'
                if fp.endswith('.js'): ctype = 'application/javascript; charset=utf-8'
                elif fp.endswith('.css'): ctype = 'text/css; charset=utf-8'
                elif fp.endswith('.json'): ctype = 'application/json; charset=utf-8'
                elif fp.endswith('.png'): ctype = 'image/png'
                elif fp.endswith(('.jpg', '.jpeg')): ctype = 'image/jpeg'
                elif fp.endswith('.svg'): ctype = 'image/svg+xml'
                data = open(fp, 'rb').read()
                self.send_response(200); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data); return
        except Exception:
            pass
        return self._send(404, {'ok': False, 'error': 'not found'})
    def do_POST(self):
        if not self._auth_ok('POST'): return
        path = urllib.parse.urlparse(self.path).path.rstrip('/'); body = self._body()
        if path.startswith('/api/native/'):
            nd_path = '/api/' + path[len('/api/native/'):]
            nd = native_dispatch(nd_path, 'POST', body)
            if nd is not None: return self._send(200, nd)
            return self._send(503, {'ok': False, 'error': '原生路由不可用：' + nd_path, 'native_backend': native_runtime_status()})
        if path == '/api/feature_predict_batch' or path.startswith('/api/context/'):
            nd = native_dispatch(path, 'POST', body)
            if nd is not None: return self._send(200, nd)
            return self._send(503, {'ok': False, 'error': '原生路由不可用：' + path, 'native_backend': native_runtime_status()})
        if path in ('/api/model_file_predict', '/api/native_accel/score', '/api/predict_batch'):
            nd = native_dispatch(path, 'POST', body)
            if nd is not None: return self._send(200, nd)
        if path == '/api/predict_multi':
            # 教师不再直接参与识别输出；大模型请求优先直接走原生库（失败自动回退旧 Python 逻辑）。
            _req_models = body.get('models') if isinstance(body.get('models'), list) else []
            _only_big = (not _req_models) or all(str(x) in ('big_model.json', 'big_model', '通用大模型') for x in _req_models)
            if _only_big:
                nd = native_dispatch(path, 'POST', body)
                if nd is not None:
                    nd['prefer_teacher_by_default'] = False
                    nd['teacher_usage'] = TEACHER_USAGE
                    if body.get('include_teacher_scores'):
                        try:
                            raw_t = base64.b64decode(str(body.get('image_base64') or '').split(',', 1)[-1])
                            tf_t = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf_t.write(raw_t); tf_t.close()
                            try:
                                nd['teacher_scores'] = teacher_score_candidates(tf_t.name, str(body.get('image_base64') or ''), (nd.get('results') or [{}])[0].get('candidates') or [], body.get('reference_text') or '')
                            finally:
                                try: os.unlink(tf_t.name)
                                except Exception: pass
                        except Exception as e:
                            nd['teacher_scores'] = {'ok': False, 'error': str(e), 'role': TEACHER_USAGE, 'applied_to_recognition': False}
                    return self._send(200, nd)
            b64 = str(body.get('image_base64') or '')
            if ',' in b64 and b64.strip().startswith('data:'): b64 = b64.split(',', 1)[1]
            if not b64: return self._send(400, {'ok': False, 'error': '缺少 image_base64'})
            names = body.get('models') if isinstance(body.get('models'), list) and body.get('models') else (ACTIVE_MODELS or ['big_model.json'])
            names = [str(n) for n in names]
            try:
                raw = base64.b64decode(b64)
                tf = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf.write(raw); tf.close()
            except Exception as e: return self._send(400, {'ok': False, 'error': '图片解码失败：' + str(e)})
            results = []
            import re
            for n in names:
                if str(n) in ('big_model.json', 'big_model', '通用大模型'):
                    _nd = native_dispatch('/api/model_file_predict', 'POST', {'image_base64': b64, 'topk': int(body.get('topk') or 5)})
                    if _nd is not None:
                        results.append({'model': n, 'ok': True, 'text': _nd.get('text', ''), 'score': str(_nd.get('top_score', '')),
                                        'score_value': _nd.get('top_score', 0), 'native': True, 'engine': _nd.get('engine'),
                                        'provider': _nd.get('provider'), 'candidates': _nd.get('candidates', [])})
                        continue
                mp = resolve_model_path(n)
                if not os.path.isfile(mp): results.append({'model': n, 'ok': False, 'error': '模型不存在'}); continue
                args = [mp, tf.name]
                if body.get('box'): args += ['--box', str(body['box'])]
                code, out, err = run_py('predict_glyph.py', args, timeout=120)
                if code != 0: results.append({'model': n, 'ok': False, 'error': (err or out)[-300:]}); continue
                line = [x for x in (out or '').splitlines() if x.strip()]
                text = line[-1].split('：', 1)[1] if line and '：' in line[-1] else (line[-1] if line else '')
                pair = text.split()[:2]
                results.append({'model': n, 'ok': True, 'text': pair[0] if pair else '', 'score': pair[1] if len(pair) > 1 else '', 'raw': text[:300]})
            # 教师不再直接输出识别结果：这里不做 predict_teachers 直接识别；
            # 只有显式请求 include_teacher_scores 时才调用教师打分，且只写入 teacher_scores 训练元数据。
            teacher_scores = None
            if body.get('include_teacher_scores'):
                flat_cands = []
                for r0 in results:
                    for c0 in (r0.get('candidates') or [])[:10]:
                        if isinstance(c0, dict) and c0.get('char'): flat_cands.append(c0['char'])
                teacher_scores = teacher_score_candidates(tf.name, b64, flat_cands, body.get('reference_text') or '')
            try: os.unlink(tf.name)
            except Exception: pass
            primary = ''
            for r in results:
                if r.get('ok') and r.get('text'): primary = r['text']; break
            resp = {'ok': True, 'models': names, 'results': results, 'primary': primary,
                    'prefer_teacher_by_default': False, 'teacher_usage': TEACHER_USAGE}
            if teacher_scores is not None: resp['teacher_scores'] = teacher_scores
            return self._send(200, resp)
        if path == '/api/import_weight':
            fn = os.path.basename(str(body.get('filename') or '').strip())
            b64 = str(body.get('base64') or '')
            if not fn or not b64: return self._send(400, {'ok': False, 'error': '缺少 filename 或 base64'})
            if ',' in b64 and b64.startswith('data:'): b64 = b64.split(',', 1)[1]
            try:
                raw = base64.b64decode(b64)
            except Exception as e:
                return self._send(400, {'ok': False, 'error': '文件解码失败：' + str(e)})
            if len(raw) > 512 * 1024 * 1024: return self._send(400, {'ok': False, 'error': '文件过大（超过 512MB）'})
            os.makedirs(WEIGHT_DIR, exist_ok=True)
            fp = os.path.join(WEIGHT_DIR, fn)
            open(fp, 'wb').write(raw)
            if fn not in BACKEND_WEIGHTS: BACKEND_WEIGHTS.append(fn)
            ext = os.path.splitext(fn)[1].lower()
            note = '已保存到后端 model/weights/，前端不直接运行该格式，交给后端处理'
            merged = False
            # .npy/.npz/.json 权重矩阵：尝试用转换器转成霜迹原型模型并自动并入大模型
            if ext in ('.npy', '.npz', '.json'):
                out_model = os.path.join(ROOT, 'model', 'converted_' + os.path.splitext(fn)[0].replace('-', '_') + '_model.json')
                args = ['--input', fp, '--out', out_model, '--name', '后端权重转换 · ' + fn]
                code, o1, e1 = run_py('convert_weights_matrix.py', args, timeout=300)
                if code == 0 and os.path.isfile(out_model):
                    run_py('auto_merge_models.py', [])
                    note = '权重矩阵已由后端转换并自动并入大模型（model/' + os.path.basename(out_model) + '）'
                    merged = True
                else:
                    note = '已保存到后端 model/weights/；自动矩阵转换未成功（可能不是标准权重布局），后端已登记，可后续用后端转换工具处理：' + ((e1 or o1)[-180:])
            elif ext == '.onnx':
                # 原生教师：登记为教师模型，只用于教师打分/打标/难例与训练辅助，不直接输出识别结果
                lst = [x for x in load_teachers_config() if isinstance(x, dict) and x.get('name') != fn]
                entry = {'name': fn, 'type': 'onnx', 'path': os.path.join('model', 'weights', fn), 'enabled': True}
                if body.get('charset'): entry['charset'] = body['charset']
                if body.get('charset_string'): entry['charset_string'] = body['charset_string']
                lst.append(entry); save_teachers_config(lst)
                try:
                    import onnxruntime  # noqa
                    note = 'ONNX 模型已登记为后端教师模型（onnxruntime 可用）：只用于教师打分/打标/难例挖掘与训练辅助，不直接输出识别结果；如需字符集可在 backend/teachers.json 补充 charset'
                except Exception:
                    note = 'ONNX 模型已登记为后端教师模型；当前环境未安装 onnxruntime，安装后可用于教师打分/打标与训练辅助（不直接输出识别结果）'
            elif ext in ('.pt', '.pth', '.h5', '.keras', '.pb', '.tflite', '.bin', '.ckpt', '.safetensors'):
                note = '外部框架模型（' + ext + '）已加载到后端 model/weights/，由后端保存/按框架处理；前端不直接运行'
            # 若上传的其实是霜迹原型模型 JSON，也自动并入大模型
            if fn.endswith('.json'):
                try:
                    o = json.load(open(fp, encoding='utf-8'))
                    if o.get('format') == 'snow-glyph-prototype-model':
                        os.replace(fp, os.path.join(ROOT, 'model', 'backend_' + fn))
                        run_py('auto_merge_models.py', [])
                        note = '霜迹原型模型已由后端接收并自动并入大模型'
                        merged = True
                except Exception: pass
            # 通用钩子：交给 backend/adapters/ 下的维护者适配器处理任意开源权重
            if not merged:
                info = {'filename': fn, 'ext': ext, 'root': ROOT, 'model_dir': os.path.join(ROOT, 'model'), 'path': fp}
                for ad in load_adapters():
                    mod = ad.get('module')
                    if not mod: continue
                    try:
                        exts = ad.get('extensions') or []
                        matched = (ext in [str(x).lower() for x in exts]) if exts else False
                        if not matched and hasattr(mod, 'matches'):
                            matched = bool(mod.matches(fp, info))
                        if not matched: continue
                        res = mod.handle(fp, info) if hasattr(mod, 'handle') else {}
                        if isinstance(res, dict):
                            if res.get('note'): note = '[' + ad['name'] + '] ' + str(res['note'])
                            else: note = '[' + ad['name'] + '] 已处理 ' + fn
                            mp = res.get('model_path')
                            if mp and os.path.isfile(mp):
                                run_py('auto_merge_models.py', []); merged = True
                            if res.get('merged'): merged = True
                        break
                    except Exception as e:
                        note = '[' + ad['name'] + '] 处理失败：' + str(e)
                        break
                else:
                    note += '；未匹配内置转换器或适配器，已保存并登记；维护者可在 backend/adapters/ 添加适配器钩子扩展任意权重格式'
            return self._send(200, {'ok': True, 'file': fn, 'bytes': len(raw), 'merged': merged, 'note': note, 'weights': list_backend_weights()})
        if path == '/api/teachers/register':
            t = body.get('teacher') if isinstance(body.get('teacher'), dict) else body
            if not isinstance(t, dict) or not t.get('name'): return self._send(400, {'ok': False, 'error': '缺少 teacher.name'})
            lst = load_teachers_config()
            lst = [x for x in lst if isinstance(x, dict) and x.get('name') != t['name']]
            lst.append(t); save_teachers_config(lst)
            return self._send(200, {'ok': True, 'teachers': lst})
        if path == '/api/teacher_score':
            # 教师打分（训练辅助）：仅返回教师对候选/样本的评分记录，不改写运行时识别结果
            b64 = str(body.get('image_base64') or '')
            if ',' in b64 and b64.strip().startswith('data:'): b64 = b64.split(',', 1)[1]
            if not b64: return self._send(400, {'ok': False, 'error': '缺少 image_base64'})
            try:
                raw = base64.b64decode(b64)
                tf = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf.write(raw); tf.close()
            except Exception as e: return self._send(400, {'ok': False, 'error': '图片解码失败：' + str(e)})
            only = body.get('teachers') if isinstance(body.get('teachers'), list) else None
            res = teacher_score_candidates(tf.name, b64, body.get('candidates') if isinstance(body.get('candidates'), list) else [], body.get('reference_text') or '', only)
            try: os.unlink(tf.name)
            except Exception: pass
            return self._send(200, res)
        if path == '/api/teacher_predict':
            # 兼容接口：仅供显式调用/调试；教师结果不进入运行时识别主链路
            b64 = str(body.get('image_base64') or '')
            if ',' in b64 and b64.strip().startswith('data:'): b64 = b64.split(',', 1)[1]
            if not b64: return self._send(400, {'ok': False, 'error': '缺少 image_base64'})
            try:
                raw = base64.b64decode(b64)
                tf = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf.write(raw); tf.close()
            except Exception as e: return self._send(400, {'ok': False, 'error': '图片解码失败：' + str(e)})
            only = body.get('teachers') if isinstance(body.get('teachers'), list) else None
            res = predict_teachers(tf.name, b64, only)
            try: os.unlink(tf.name)
            except Exception: pass
            okres = [r for r in res if r.get('ok')]
            for r in res:
                r['role'] = TEACHER_USAGE; r['applied_to_recognition'] = False
            return self._send(200, {'ok': True, 'results': res, 'primary': (okres[0]['text'] if okres else ''), 'count': len(res),
                                    'role': TEACHER_USAGE, 'applied_to_recognition': False, 'direct_inference': False,
                                    'note': '兼容调试接口：教师不直接参与运行时识别，请使用 /api/teacher_score 做训练辅助打分'})
        if path == '/api/model_file_predict':
            # 脱离前端的通用大模型文件推理：直接加载 big_model.json / big_model_data.bin.gz
            b64 = str(body.get('image_base64') or '')
            if ',' in b64 and b64.strip().startswith('data:'): b64 = b64.split(',', 1)[1]
            if not b64: return self._send(400, {'ok': False, 'error': '缺少 image_base64'})
            try:
                raw = base64.b64decode(b64)
                tf = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf.write(raw); tf.close()
            except Exception as e: return self._send(400, {'ok': False, 'error': '图片解码失败：' + str(e)})
            try:
                import model_file_engine as mfe
                idx = mfe.build_index(mfe.load_model_file(body.get('model_path') or None)[0])
                r = mfe.predict_image(tf.name, idx, topk=int(body.get('topk') or 5))
                r['primary'] = r.get('text', '')
                return self._send(200, r)
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '模型文件推理失败：' + str(e)})
            finally:
                try: os.unlink(tf.name)
                except Exception: pass
        if path == '/api/trajectory_predict':
            # 后端独立识别轨迹/图片：不经过前端，直接解析细化笔画码表并调用大模型原型
            try:
                import stroke_trajectory as st
                payload = dict(body or {})
                cand = payload.pop('candidates', None)
                topk = int(payload.pop('topk', 10) or 10)
                lang = payload.pop('lang', None)
                model_path = payload.pop('model_path', None)
                topn = int(payload.pop('topn', 80) or 80)
                r = st.recognize_trajectory(payload, candidates=cand if isinstance(cand, list) else None,
                                            topk=topk, model_path=model_path, lang=lang, topn=topn)
                return self._send(200 if r.get('ok') else 400, r)
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '轨迹识别失败：' + str(e)})
        if path == '/api/trajectory_convert':
            try:
                import stroke_trajectory as st
                if isinstance(body.get('records'), list):
                    return self._send(200, {'ok': True, 'records': [st.normalize_trajectory(x) for x in body['records']]})
                return self._send(200, {'ok': True, 'trajectory': st.normalize_trajectory(body)})
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '轨迹转换失败：' + str(e)})
        if path == '/api/noise_trajectory_predict':
            # 大模型直接吃噪声/去噪轨迹：噪声原型 + 去噪轨迹模式 + 模型侧 noise_policy 给出擦除/保留决策
            try:
                import stroke_trajectory as st
                payload = dict(body or {})
                if str(payload.get('kind') or '').lower() == 'noise' and 'noise_trajectory' in payload:
                    nt = payload.get('noise_trajectory')
                    payload = nt if isinstance(nt, dict) else payload
                r = st.noise_trajectory_predict(payload)
                return self._send(200 if r.get('ok') else 400, r)
            except Exception as e:
                return self._send(500, {'ok': False, 'error': '噪声轨迹识别失败：' + str(e)})
        if path == '/api/load_models':
            names = body.get('models')
            loaded, errors = load_model_entries(names if isinstance(names, list) and names else None)
            return self._send(200 if loaded else 400, {'ok': bool(loaded), 'loaded': loaded, 'count': len(loaded), 'errors': errors, 'error': None if loaded else '没有可加载的模型'})
        if path == '/api/merge':
            code, out, err = run_py('auto_merge_models.py', [])
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/train_weights':
            ds = str(body.get('dataset', '')).strip()
            if not ds: return self._send(400, {'ok': False, 'error': '缺少 dataset 参数，例如 dataset/imported_llm_synth'})
            ds = resolve_dataset(ds)
            if not ds: return self._send(400, {'ok': False, 'error': '数据集不存在：' + str(body.get('dataset'))})
            algo = str(body.get('algorithm') or 'centroid')
            epochs = int(body.get('epochs', 3 if algo == 'centroid' else 0))
            out = body.get('out') or os.path.join(ROOT, 'model', 'trained_' + algo + '_model.json')
            if algo in ('centroid', 'softmax', 'mlp', 'ensemble', 'torch_mlp', 'tensorflow_mlp', 'sklearn_logistic'):
                args = ['--dataset', ds, '--out', out, '--algorithm', algo]
                if epochs: args += ['--epochs', str(epochs)]
                code, o1, e1 = run_py('train_algorithm.py', args)
            else:
                return self._send(400, {'ok': False, 'error': '不支持的算法：' + algo})
            if code != 0: return self._send(500, {'ok': False, 'error': e1 or o1})
            code2, o2, e2 = run_py('auto_merge_models.py', [])
            return self._send(200, {'ok': True, 'output': o1 + '\n' + o2, 'error': e2})
        if path == '/api/convert':
            # 直接把权重/小模型文件丢到 model/ 后调用本接口即可自动并入大模型；也可带 dataset 先训练权重再并入
            if body.get('dataset'):
                return self.do_POST_body_train(body)
            code, out, err = run_py('auto_merge_models.py', [])
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/distill_ddddocr':
            args = []
            if body.get('out'): args += ['--out', body['out']]
            code, out, err = run_py('ddddocr_bridge.py', args)
            if code == 0: run_py('auto_merge_models.py', [])
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/onnx_distill':
            onnx = str(body.get('onnx', '')).strip()
            if not onnx: return self._send(400, {'ok': False, 'error': '缺少 onnx 模型路径'})
            args = ['--onnx', onnx, '--name', str(body.get('name', 'onnx_teacher'))]
            for k, flag in [('charset', '--charset'), ('charset_string', '--charset-string'), ('images', '--images'), ('jsonl', '--jsonl')]:
                if body.get(k): args += [flag, str(body[k])]
            if body.get('resize'): args += ['--resize', str(body['resize'])]
            if body.get('layout'): args += ['--layout', str(body['layout'])]
            if body.get('rgb'): args += ['--rgb']
            if body.get('split_multichar'): args += ['--split-multichar']
            code, out, err = run_py('onnx_teacher_bridge.py', args)
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/convert_weights':
            inp = str(body.get('input', '')).strip()
            if not inp: return self._send(400, {'ok': False, 'error': '缺少 input 权重文件路径（.npy/.npz/.json）'})
            args = ['--input', inp]
            for k, flag in [('out', '--out'), ('charset', '--charset'), ('charset_string', '--charset-string'), ('name', '--name')]:
                if body.get(k): args += [flag, str(body[k])]
            code, out, err = run_py('convert_weights_matrix.py', args)
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/run_tool':
            tool = str(body.get('tool', ''))
            if tool not in ALLOWED_TOOLS: return self._send(400, {'ok': False, 'error': '工具不在白名单：' + tool})
            args = body.get('args') or []
            if not isinstance(args, list): return self._send(400, {'ok': False, 'error': 'args 必须是数组'})
            code, out, err = run_py(tool, args)
            return self._send(200 if code == 0 else 500, {'ok': code == 0, 'output': out, 'error': err})
        if path == '/api/recognition':
            # 后端统一管理识别/去噪/轨迹参数：前端加载后端模型后自动采用这里的参数
            if 'params' in body and isinstance(body.get('params'), dict):
                newp = body['params']
            else:
                newp = {k: v for k, v in body.items() if k not in ('apiKey', 'key', 'token')}
            cp = os.path.join(ROOT, 'config.json')
            try:
                cfg = json.load(open(cp, encoding='utf-8'))
            except Exception:
                cfg = {}
            cur = cfg.get('recognition') or {}
            def deep_merge(a, b):
                out = dict(a)
                for k, v in b.items():
                    if isinstance(v, dict) and isinstance(out.get(k), dict): out[k] = deep_merge(out[k], v)
                    else: out[k] = v
                return out
            cur = deep_merge(cur, newp)
            cur['source'] = 'backend-config'
            cur['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
            cfg['recognition'] = cur
            json.dump(cfg, open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
            return self._send(200, {'ok': True, 'recognition': cur})
        if path == '/api/save_dataset':
            # 前后端分离：把前端（手机/电脑）本地数据集保存到服务器 dataset/remote_<name>/dataset.jsonl
            raw_name = str(body.get('name') or 'user_dataset').strip()
            safe = re.sub(r'[^0-9A-Za-z_\-\u4e00-\u9fff]+', '_', raw_name)[:48] or 'user_dataset'
            samples = body.get('samples') or []
            if not isinstance(samples, list): return self._send(400, {'ok': False, 'error': 'samples 必须是数组'})
            mode = str(body.get('mode') or 'merge')
            d = os.path.join(ROOT, 'dataset', 'remote_' + safe)
            os.makedirs(d, exist_ok=True)
            fp = os.path.join(d, 'dataset.jsonl')
            old_lines = []
            if mode == 'merge' and os.path.isfile(fp):
                old_lines = [l for l in open(fp, encoding='utf-8').read().splitlines() if l.strip()]
            seen = set(old_lines); added = 0
            clean = []
            for smp in samples[:5000]:
                if not isinstance(smp, dict): continue
                rec = {'text': str(smp.get('text') or smp.get('label') or ''), 'label': str(smp.get('label') or smp.get('text') or ''),
                       'category': smp.get('category') or 'user_remote', 'source': smp.get('source') or 'front-end-sync'}
                for k in ('feature_b64', 'thumb', 'image', 'crop_b64'):
                    if smp.get(k): rec[k] = smp[k]
                line = json.dumps(rec, ensure_ascii=False, separators=(',', ':'))
                if line in seen: continue
                seen.add(line); clean.append(line); added += 1
            with open(fp, 'a' if mode == 'merge' else 'w', encoding='utf-8') as f:
                for line in clean: f.write(line + '\n')
            manifest = {'id': 'remote_' + safe, 'name': raw_name, 'category': 'user_remote', 'description': '前端同步保存到服务器的用户数据集', 'count': len(seen), 'updated': time.strftime('%Y-%m-%d %H:%M:%S')}
            json.dump(manifest, open(os.path.join(d, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            return self._send(200, {'ok': True, 'dataset': 'remote_' + safe, 'dir': 'dataset/remote_' + safe, 'added': added, 'total': len(seen)})
        return self._send(404, {'ok': False, 'error': 'not found'})
    def do_POST_body_train(self, body):
        ds = resolve_dataset(str(body['dataset']))
        if not ds: return self._send(400, {'ok': False, 'error': '数据集不存在：' + str(body['dataset'])})
        algo = str(body.get('algorithm') or 'centroid')
        out = body.get('out') or os.path.join(ROOT, 'model', 'trained_' + algo + '_model.json')
        args = ['--dataset', ds, '--out', out, '--algorithm', algo]
        if body.get('epochs'): args += ['--epochs', str(body['epochs'])]
        code, o1, e1 = run_py('train_algorithm.py', args)
        if code != 0: return self._send(500, {'ok': False, 'error': e1 or o1})
        code2, o2, e2 = run_py('auto_merge_models.py', [])
        return self._send(200, {'ok': True, 'output': o1 + '\n' + o2, 'error': e2})

def _load_config():
    try: return json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    except Exception: return {}

def main():
    cfg = _load_config().get('backend', {}) if isinstance(_load_config().get('backend'), dict) else {}
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=cfg.get('host') or '127.0.0.1')
    ap.add_argument('--port', type=int, default=int(cfg.get('port') or 8787))
    ap.add_argument('--api-key', default='', help='override backend API key for this process only')
    ap.add_argument('--no-auth', action='store_true', help='disable API key protection for this process only')
    a = ap.parse_args()
    if a.no_auth:
        os.environ['SHUANGJI_AUTH_DISABLED'] = '1'
    if a.api_key:
        os.environ['SHUANGJI_API_KEY'] = str(a.api_key)
    srv = None; chosen = a.port
    explicit_port = '--port' in sys.argv
    if cfg.get('dynamicPort', True) and not explicit_port:
        lo, hi = (cfg.get('portRange') or [a.port, a.port + 99])[:2]
        start = a.port if lo <= a.port <= hi else lo
        for p in list(range(start, hi + 1)) + list(range(lo, start)):
            try:
                srv = ThreadingHTTPServer((a.host, p), Handler); chosen = p; break
            except OSError: continue
    if srv is None:
        srv = ThreadingHTTPServer((a.host, a.port), Handler); chosen = a.port
    try:
        chosen = int(srv.server_address[1])
    except Exception:
        pass
    print(f'Shuangji backend service started: http://{a.host}:{chosen}  root: {ROOT}')
    _auth = effective_auth()
    if NATIVE_BRIDGE is not None:
        _nrt = NATIVE_BRIDGE.get_native_runtime() if NATIVE_BRIDGE.native_backend_enabled() else None
        if _nrt is not None:
            print('Native backend library connected: ' + _nrt.lib_path + ' (routes: /api/model_file_predict, /api/predict_multi, /api/native_accel/*, /api/predict_batch, /api/feature_predict_batch, /api/context/*, /api/native/*)')
        else:
            print('Native backend library not connected: ' + str(NATIVE_BRIDGE.native_runtime_error() or 'disabled'))
    if _auth.get('enabled'):
        print('Authentication enabled (set config.json backend.auth.enabled=false to disable).')
        print('API Key: ' + str(_auth.get('apiKey') or '') + '   (frontend can fill it with ?key=...)')
        print(f'Open URL with key: http://127.0.0.1:{chosen}/?backend=http://127.0.0.1:{chosen}&key={_auth.get("apiKey") or ""}')
    print('Endpoints: /api/health /api/config /api/state /api/models /api/datasets /api/save_dataset /api/load_models /api/loaded_models /api/frontend_bundle /api/merge /api/train_weights /api/convert /api/distill_ddddocr /api/run_tool')
    try: srv.serve_forever()
    except KeyboardInterrupt: print('\nStopped')
if __name__ == '__main__':
    main()
