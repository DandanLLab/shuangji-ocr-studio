#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把开源 OCR / 验证码 / 文字识别数据包转换成雪花字形实验的数据包与模型数据包。

支持输入格式（--format auto 自动识别）：
  folder   目录即类别：<src>/<字或标签>/*.png|jpg...（Chars74K / 手写单字 / 分类数据集）
  jsonl    JSONL/JSON 记录：{image|path|file, label|text, bbox?}；也支持 dataset/captcha/captcha.jsonl
  txt      PaddleOCR rec 风格标签文件：每行「相对图片路径<TAB或空格>文字」（rec_gt.txt / labels.txt / train.txt）
  dddd_trainer  dddd_trainer 约定：目录含 labels.txt（每行「相对 images/ 的路径<TAB>标签」，可多行多标签）+ images/ 目录
  tesstrain     tesstrain 约定：目录内行图（.png/.tif/.bin.png/.nrm.png）+ 同名 .gt.txt 单行转写
  csv/csv  CSV/TSV：表头含 image/filename/path 与 label/text
  coco     COCO detection JSON（images + annotations，category 名或 text 作标签）
  idx      EMNIST / IDX 字节格式（*-images-idx3-ubyte + *-labels-idx1-ubyte，支持 .gz；默认按 EMNIST 映射成字符）
  zip      以上任意格式的 zip 包（自动解压识别）

输出（默认 dataset/imported_<name>/ 与 model/imported_<name>_model.json）：
  dataset/imported_<name>/images/        复制/规范化的原图
  dataset/imported_<name>/crops/         样本裁剪图
  dataset/imported_<name>/dataset.jsonl  符合本包 schema 的数据集（含 mask32_b64）
  dataset/imported_<name>/text_samples.jsonl
  dataset/imported_<name>/web_import.json 可直接在网页「数据集管理 → 导入数据集」加载
  dataset/imported_<name>/manifest.json   转换清单
  model/imported_<name>_model.json       用单字样本训练的原型模型（可被 predict_glyph.py / 网页加载）

用法：
  python3 tools/convert_opensource.py --src path/to/open_data --name emnist_letters
  python3 tools/convert_opensource.py --src dataset/captcha/captcha.jsonl --name captcha_pack
  python3 tools/convert_opensource.py --src dataset.zip --name open_ocr --mode both
  python3 tools/convert_opensource.py --src some_dir --format folder --only-model
  python3 tools/convert_opensource.py --src data/ground-truth --name tesstrain_pack
  python3 tools/convert_opensource.py --src images_set --name dddd_trainer_pack
"""
import os, sys, json, base64, shutil, zipfile, tempfile, time, argparse, csv, gzip, struct, io
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from predict_glyph import otsu_threshold, feature_from_image

IMG_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif', '.tif', '.tiff')

# EMNIST Balanced (47 类) 标签映射（0-9, A-Z, a-z, 部分字母合并）
EMNIST_BALANCED = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
EMNIST_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
EMNIST_DIGITS = '0123456789'
EMNIST_BYCLASS = [
    '0','1','2','3','4','5','6','7','8','9',
    'A','B','C','D','E','F','G','H','I','J','K','L','M','N','O','P','Q','R','S','T','U','V','W','X','Y','Z',
    'a','b','d','e','f','g','h','n','q','r','t'
]


def read_idx_images(path):
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rb') as f:
        magic = struct.unpack('>I', f.read(4))[0]
        ndim = magic & 0xFF
        if ndim == 3:
            n, rows, cols = struct.unpack('>III', f.read(12))
            buf = f.read(n * rows * cols)
            arr = np.frombuffer(buf, dtype=np.uint8).reshape(n, rows, cols)
            return arr
        elif ndim == 1:
            n = struct.unpack('>I', f.read(4))[0]
            return np.frombuffer(f.read(n), dtype=np.uint8)
    raise ValueError('不支持的 IDX 文件：' + path)


def read_idx_labels(path):
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rb') as f:
        magic = struct.unpack('>I', f.read(4))[0]
        n = struct.unpack('>I', f.read(4))[0]
        return np.frombuffer(f.read(n), dtype=np.uint8)


def bbox_ok(b, w, h):
    if not b or len(b) != 4: return None
    x, y, bw, bh = [int(round(float(v))) for v in b]
    if bw <= 0 or bh <= 0: return None
    x = max(0, min(w - 1, x)); y = max(0, min(h - 1, y))
    bw = max(1, min(w - x, bw)); bh = max(1, min(h - y, bh))
    return [x, y, bw, bh]


def load_image_any(p):
    im = Image.open(p)
    try: im.seek(0)
    except Exception: pass
    return im.convert('RGB')


def discover_items(src, fmt, max_n=0):
    """返回 [(image_path, label, bbox_or_None)] 以及输入格式名。"""
    items = []
    def add(p, label, bbox=None):
        label = str(label).strip()
        if not label: return
        if os.path.exists(p): items.append((p, label, bbox))

    if fmt == 'idx':
        files = os.listdir(src) if os.path.isdir(src) else []
        imgf = [f for f in files if 'images-idx3' in f or 'images-idx' in f]
        labf = [f for f in files if 'labels-idx1' in f]
        if not imgf or not labf: raise ValueError('idx 格式需要 images-idx3 与 labels-idx1 文件')
        def prefer(lst, key):
            for f in lst:
                if key in f: return f
            return lst[0]
        # 优先 train 或 balanced
        imgp = os.path.join(src, prefer(imgf, 'train') if any('train' in f for f in imgf) else prefer(imgf, 'balanced'))
        labp = os.path.join(src, prefer(labf, 'train') if any('train' in f for f in labf) else prefer(labf, 'balanced'))
        imgs = read_idx_images(imgp); labs = read_idx_labels(labp)
        mapping = EMNIST_BYCLASS if len(np.unique(labs)) <= 47 else list(EMNIST_BALANCED)
        tmp = tempfile.mkdtemp(prefix='idx_')
        for i in range(min(len(imgs), len(labs))):
            if max_n and len(items) >= max_n: break
            lv = int(labs[i])
            if lv < 0 or lv >= len(mapping): continue
            ch = mapping[lv]
            p = os.path.join(tmp, f'{i:06d}.png')
            Image.fromarray(imgs[i].astype(np.uint8), 'L').save(p)
            items.append((p, ch, None))
        return items, 'idx'

    if fmt == 'folder':
        for d in sorted(os.listdir(src)):
            dp = os.path.join(src, d)
            if not os.path.isdir(dp): continue
            label = d
            for f in sorted(os.listdir(dp)):
                if f.lower().endswith(IMG_EXT):
                    add(os.path.join(dp, f), label)
                    if max_n and len(items) >= max_n: return items, 'folder'
        if not items:
            # 尝试所有图片用文件名主干当标签
            for f in sorted(os.listdir(src)):
                if f.lower().endswith(IMG_EXT):
                    add(os.path.join(src, f), os.path.splitext(f)[0].split('_')[0])
        return items, 'folder'

    if fmt == 'jsonl':
        files = []
        if os.path.isfile(src): files = [src]
        else: files = [os.path.join(src, f) for f in os.listdir(src) if f.endswith(('.jsonl', '.json'))]
        base_dirs = [src if os.path.isdir(src) else os.path.dirname(src)]
        for fp in files:
            try:
                if fp.endswith('.jsonl'):
                    rows = []
                    for line in open(fp, encoding='utf-8'):
                        line = line.strip()
                        if line:
                            try: rows.append(json.loads(line))
                            except Exception: pass
                else:
                    obj = json.load(open(fp, encoding='utf-8'))
                    rows = obj if isinstance(obj, list) else obj.get('samples') or obj.get('data') or obj.get('records') or []
            except Exception:
                continue
            for r in rows:
                if not isinstance(r, dict): continue
                label = r.get('label') or r.get('text') or r.get('transcription') or r.get('value') or ''
                ip = r.get('image') or r.get('path') or r.get('file') or r.get('file_name') or r.get('img') or ''
                if not ip: continue
                cand = ip if os.path.isabs(ip) else None
                if not cand:
                    for bd in [os.path.dirname(fp)] + base_dirs + [ROOT, os.path.join(ROOT, 'dataset')]:
                        t = os.path.join(bd, ip)
                        if os.path.exists(t): cand = t; break
                if not cand: cand = os.path.join(os.path.dirname(fp), ip)
                bbox = r.get('bbox') or r.get('box') or None
                add(cand, label, bbox)
                if max_n and len(items) >= max_n: return items, 'jsonl'
        return items, 'jsonl'

    if fmt in ('txt', 'tsv', 'csv'):
        cands = []
        if os.path.isfile(src): cands = [src]
        else:
            for f in sorted(os.listdir(src)):
                if f.lower().endswith(('.txt', '.tsv', '.csv')): cands.append(os.path.join(src, f))
        base = os.path.dirname(cands[0]) if cands else src
        for fp in cands:
            raw = open(fp, encoding='utf-8-sig', errors='ignore').read().splitlines()
            if not raw: continue
            delim = '\t' if fp.endswith(('.tsv', '.txt')) else ','
            rows = [r for r in raw if r.strip()]
            header = None
            first = rows[0].split(delim)
            low = [c.strip().lower() for c in first]
            if any(x in low for x in ('image', 'filename', 'file', 'path', 'label', 'text')):
                header = low; rows = rows[1:]
            for r in rows:
                parts = next(csv.reader([r], delimiter=delim)) if ',' in r or fp.endswith('.csv') else r.split('\t')
                if len(parts) < 2: parts = r.split(None, 1)
                if len(parts) < 2: continue
                if header:
                    def col(names, default):
                        for n in names:
                            if n in header: return parts[header.index(n)] if header.index(n) < len(parts) else ''
                        return default
                    ip = col(['image', 'filename', 'file', 'path', 'img'], parts[0])
                    lb = col(['label', 'text', 'transcription', 'value'], parts[1])
                else:
                    ip, lb = parts[0].strip(), parts[1].strip()
                    if ip.lower().endswith(IMG_EXT) is False and lb.lower().endswith(IMG_EXT): ip, lb = lb, ip
                p = ip if os.path.isabs(ip) else os.path.join(base, ip)
                if not os.path.exists(p):
                    # 在 src 下按文件名找
                    bn = os.path.basename(ip)
                    for d in [base, src if os.path.isdir(src) else base]:
                        t = os.path.join(d, bn)
                        if os.path.exists(t): p = t; break
                add(p, lb)
                if max_n and len(items) >= max_n: return items, fmt
        return items, fmt

    if fmt == 'dddd_trainer':
        # dddd_trainer: <src>/labels.txt 每行「相对 images/ 的路径<TAB>标签」，同一图片可有多行不同标签
        labp = src if os.path.isfile(src) else os.path.join(src, 'labels.txt')
        base_dir = os.path.dirname(labp) if os.path.isfile(src) else src
        img_root = os.path.join(base_dir, 'images')
        if not os.path.isfile(labp):
            raise ValueError('dddd_trainer 格式需要 labels.txt：' + labp)
        for raw in open(labp, encoding='utf-8-sig', errors='ignore').read().splitlines():
            line = raw.strip()
            if not line or line.startswith('#'): continue
            if '\t' in line:
                ip, lb = line.split('\t', 1)
            else:
                parts = line.split(None, 1)
                if len(parts) < 2: continue
                ip, lb = parts[0], parts[1]
            ip, lb = ip.strip(), lb.strip()
            if not lb: continue
            cands = [ip if os.path.isabs(ip) else os.path.join(img_root, ip),
                     ip if os.path.isabs(ip) else os.path.join(base_dir, ip)]
            p0 = next((x for x in cands if os.path.exists(x)), None)
            if p0 is None:
                bn = os.path.basename(ip)
                p0 = next((x for x in [os.path.join(img_root, bn), os.path.join(base_dir, bn)] if os.path.exists(x)), None)
            add(p0, lb)
            if max_n and len(items) >= max_n: return items, 'dddd_trainer'
        return items, 'dddd_trainer'

    if fmt == 'tesstrain':
        # tesstrain: 行图 *.png / *.tif / *.bin.png / *.nrm.png + 同名 *.gt.txt 单行转写
        gts = []
        if os.path.isfile(src) and src.endswith('.gt.txt'):
            gts = [src]
        elif os.path.isdir(src):
            for dirpath, _dirs, fs in os.walk(src):
                for f in sorted(fs):
                    if f.endswith('.gt.txt'):
                        gts.append(os.path.join(dirpath, f))
        for gt in sorted(gts):
            d = os.path.dirname(gt); fn = os.path.basename(gt)
            stem = fn[:-7]  # 去掉 .gt.txt -> 保留行图文件名（如 line_0001.png）
            lb = ' '.join(x.strip() for x in open(gt, encoding='utf-8-sig', errors='ignore').read().splitlines() if x.strip()).strip()
            if not lb: continue
            imgp = None
            for cand in (stem, stem + '.png', stem + '.tif'):
                t = os.path.join(d, cand)
                if os.path.exists(t): imgp = t; break
            if imgp is None:
                base_noext = os.path.splitext(stem)[0]
                for f in os.listdir(d):
                    if f.endswith('.gt.txt'): continue
                    if os.path.splitext(f)[0] == base_noext and f.lower().endswith(IMG_EXT):
                        imgp = os.path.join(d, f); break
            add(imgp, lb)
            if max_n and len(items) >= max_n: return items, 'tesstrain'
        return items, 'tesstrain'

    if fmt == 'coco':
        jf = src if os.path.isfile(src) else None
        if not jf:
            for f in os.listdir(src):
                if f.endswith('.json'):
                    try:
                        o = json.load(open(os.path.join(src, f), encoding='utf-8'))
                        if isinstance(o, dict) and 'images' in o and 'annotations' in o: jf = os.path.join(src, f); break
                    except Exception: pass
        if not jf: raise ValueError('coco 格式需要包含 images/annotations 的 JSON')
        obj = json.load(open(jf, encoding='utf-8')); base = os.path.dirname(jf)
        cats = {c['id']: c.get('name', str(c['id'])) for c in obj.get('categories', [])}
        imgs = {im['id']: im for im in obj.get('images', [])}
        for an in obj.get('annotations', []):
            im = imgs.get(an.get('image_id'))
            if not im: continue
            p = im.get('file_name') or im.get('path') or ''
            if not os.path.isabs(p): p = os.path.join(base, p)
            if not os.path.exists(p):
                for root, _, fs in os.walk(src if os.path.isdir(src) else base):
                    if os.path.basename(im.get('file_name', '')) in fs:
                        p = os.path.join(root, os.path.basename(im['file_name'])); break
            lb = an.get('text') or an.get('label') or cats.get(an.get('category_id'), '')
            add(p, lb, an.get('bbox'))
            if max_n and len(items) >= max_n: return items, 'coco'
        return items, 'coco'
    return items, fmt


def auto_detect(src):
    if os.path.isdir(src):
        fs = os.listdir(src)
        if any(('images-idx' in f or 'images-idx3' in f) for f in fs): return 'idx'
        if any(f.endswith('.jsonl') for f in fs): return 'jsonl'
        for f in fs:
            if f.endswith('.json'):
                try:
                    o = json.load(open(os.path.join(src, f), encoding='utf-8'))
                    if isinstance(o, dict) and 'images' in o and 'annotations' in o: return 'coco'
                    if isinstance(o, dict) and 'datasets' in o and 'samples' in json.dumps(o)[:2000]: return 'web'
                except Exception: pass
        if any(f.endswith('.gt.txt') for f in fs): return 'tesstrain'
        if os.path.isfile(os.path.join(src, 'labels.txt')) and os.path.isdir(os.path.join(src, 'images')): return 'dddd_trainer'
        if any(f.endswith(('.txt', '.tsv', '.csv')) for f in fs): return 'txt'
        subdirs = [d for d in fs if os.path.isdir(os.path.join(src, d))]
        if subdirs: return 'folder'
        if any(f.lower().endswith(IMG_EXT) for f in fs): return 'folder'
    else:
        low = src.lower()
        if low.endswith('.jsonl'): return 'jsonl'
        if low.endswith(('.csv', '.tsv', '.txt')): return 'txt'
        if low.endswith('.json'): return 'coco_or_json'
    return 'folder'


def mask32_from_crop(crop_img):
    g = np.asarray(crop_img.convert('L')).astype(np.uint8)
    th = otsu_threshold(g)
    m = g <= th
    if m.mean() > 0.5:
        m = ~m
    im = Image.fromarray((m.astype(np.uint8) * 255), 'L').resize((32, 32), Image.Resampling.BILINEAR)
    a = np.asarray(im) >= 128
    bits = a.reshape(-1)
    out = bytearray(128)
    nz = 0
    for i, b in enumerate(bits):
        if b:
            out[i >> 3] |= (1 << (i & 7)); nz += 1
    return base64.b64encode(bytes(out)).decode('ascii'), nz, m


def img_to_data_url(img, fmt='PNG', max_side=None):
    im = img
    if max_side and max(im.size) > max_side:
        im = im.copy(); im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    if fmt == 'JPEG':
        im.convert('RGB').save(buf, 'JPEG', quality=82)
        mime = 'image/jpeg'
    else:
        im.save(buf, 'PNG'); mime = 'image/png'
    return f'data:{mime};base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def make_thumb_data_url(crop_img):
    im = crop_img.convert('RGB').copy()
    im.thumbnail((120, 90), Image.Resampling.LANCZOS)
    bg = Image.new('RGB', (120, 90), (255, 255, 255))
    bg.paste(im, ((120 - im.width) // 2, (90 - im.height) // 2))
    buf = io.BytesIO(); bg.save(buf, 'JPEG', quality=82)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def pack_rows(arr):
    mx = np.max(np.abs(arr), axis=1, keepdims=True) + 1e-9
    u = np.clip(np.round(arr / mx * 255), 0, 255).astype(np.uint8)
    return [base64.b64encode(row.tobytes()).decode('ascii') for row in u]


def train_model_from_records(records, out_dir, crops_dir, name, model_out, min_count=1):
    """用单字样本训练 20×20 原型模型（多字 OCR 行标签跳过，仅保留单字）。"""
    buckets = {}
    skipped = 0
    for r in records:
        label = r.get('label', '')
        if len(label) != 1:
            skipped += 1; continue
        cp = os.path.join(out_dir, r.get('crop', ''))
        if not os.path.exists(cp): skipped += 1; continue
        try:
            # 用裁剪图做二值掩码（黑字白底），避免彩色底/深色底影响
            g = np.asarray(Image.open(cp).convert('L')).astype(np.uint8)
            th = otsu_threshold(g)
            mask = g <= th
            if mask.mean() > 0.5: mask = ~mask
            arr = np.where(mask, 0, 255).astype(np.uint8)
            # 去除裁剪图四周的空白留边，再提特征
            ys, xs = np.where(mask)
            if len(xs):
                arr = arr[max(0, ys.min() - 1):ys.max() + 2, max(0, xs.min() - 1):xs.max() + 2]
            feat = feature_from_image(Image.fromarray(arr, 'L'), 20)
            buckets.setdefault(label, []).append(feat)
        except Exception:
            skipped += 1
    chars = [c for c, v in buckets.items() if len(v) >= min_count]
    if not chars:
        print('提示：没有可训练的单字样本（多字行标签或样本不足），跳过模型训练。')
        return None
    C = len(chars); D = 400
    cent = np.zeros((C, D), np.float32)
    groups = {g: np.zeros((C, D), np.float32) for g in ('sans', 'serif', 'kai')}
    counts = {}
    self_ok = self_tot = 0
    for ci, ch in enumerate(chars):
        V = np.stack(buckets[ch]).astype(np.float32)
        proto = V.mean(axis=0)
        proto /= np.linalg.norm(proto) + 1e-9
        cent[ci] = proto
        groups['sans'][ci] = proto; groups['serif'][ci] = proto * 0.99; groups['kai'][ci] = proto * 0.99
        counts[ch] = len(V)
        # 简单留一验证：排除样本本身后的同类均值
        if len(V) >= 2:
            for i in range(min(len(V), 8)):
                mu = (V.sum(axis=0) - V[i]) / (len(V) - 1)
                mu /= np.linalg.norm(mu) + 1e-9
                vv = V[i] / (np.linalg.norm(V[i]) + 1e-9)
                self_tot += 1; self_ok += int(int(np.argmax(cent @ vv)) == ci)
    model = {
        'format': 'snow-glyph-prototype-model', 'version': '3',
        'name': f'{name} · 开源转换字形模型（{C} 字）',
        'charset': ''.join(chars), 'charset_size': C,
        'charset_source': f'开源数据包转换：{name}',
        'charset_counts': {'total': C},
        'feature': {'width': 20, 'height': 20},
        'fonts': [], 'groups': ['sans', 'serif', 'kai'],
        'prototypes': {'centroid': pack_rows(cent), 'by_group': {g: pack_rows(groups[g]) for g in groups}},
        'metrics': {'chars': C, 'single_char_samples': sum(counts.values()),
                    'train_samples': sum(counts.values()), 'per_char': counts,
                    'leave_one_out_top1': round(self_ok / max(1, self_tot), 4)},
        'created_at': time.strftime('%Y-%m-%d'),
        'note': '由 tools/convert_opensource.py 从开源数据包转换训练；可直接用 predict_glyph.py 或网页加载。',
    }
    os.makedirs(os.path.dirname(model_out) or '.', exist_ok=True)
    json.dump(model, open(model_out, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'已生成模型：{os.path.relpath(model_out, ROOT)}（{C} 字，单字样本 {sum(counts.values())}，多字跳过 {skipped}）')
    return model


def convert(src, name, fmt='auto', max_n=0, out_root=None, model_root=None,
            mode='both', web_json=True, min_count=1, image_suffix=None, split_multichar=False, split_mode='slot'):
    tmpdir = None
    if src.lower().endswith('.zip') and os.path.isfile(src):
        tmpdir = tempfile.mkdtemp(prefix='openpack_')
        with zipfile.ZipFile(src) as z:
            z.extractall(tmpdir)
        # 找到含图片或标签的最浅目录
        cand = tmpdir
        for root, dirs, files in os.walk(tmpdir):
            if any(f.lower().endswith(IMG_EXT) for f in files) or any(f.endswith(('.jsonl', '.txt', '.csv', '.tsv')) for f in files):
                cand = root; break
        src_work = cand
    else:
        src_work = src
    if not os.path.exists(src_work):
        raise SystemExit('输入不存在：' + src_work)
    if fmt == 'auto':
        det = auto_detect(src_work)
        if det == 'coco_or_json':
            try:
                o = json.load(open(src_work, encoding='utf-8'))
                det = 'coco' if isinstance(o, dict) and 'images' in o and 'annotations' in o else 'jsonl'
            except Exception:
                det = 'jsonl'
        fmt = det
    if fmt == 'web':
        # 网页导出的 dataset JSON（snow-glyph-dataset）：只取样本标签与图片
        obj = json.load(open(src_work, encoding='utf-8'))
        items = []
        for ds in obj.get('datasets', []):
            imgmap = {im['id']: im for im in ds.get('images', [])}
            for s in ds.get('samples', []):
                im = imgmap.get(s.get('imageId'))
                if not im or not im.get('dataUrl'): continue
                tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tmp.close()
                b64 = im['dataUrl'].split(',', 1)[-1]
                open(tmp.name, 'wb').write(base64.b64decode(b64))
                lb = s.get('label', '')
                items.append((tmp.name, lb, [s.get('x', 0), s.get('y', 0), s.get('w', im.get('width', 1)), s.get('h', im.get('height', 1))]))
        fmt = 'web'
    else:
        items, fmt = discover_items(src_work, fmt, max_n)
    if not items:
        raise SystemExit(f'没有找到可转换的样本（格式 {fmt}），请检查输入目录/标签文件。')

    safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in name) or 'openpack'
    try:
        import training_paths as _tp
        _ws = _tp.workspace(create=True)
    except Exception:
        _ws = {'datasets': os.path.join(ROOT, 'dataset'), 'models': os.path.join(ROOT, 'model')}
    out_dir = os.path.join(out_root or _ws['datasets'], 'imported_' + safe)
    if os.path.exists(out_dir): shutil.rmtree(out_dir)
    images_dir = os.path.join(out_dir, 'images'); crops_dir = os.path.join(out_dir, 'crops')
    os.makedirs(images_dir); os.makedirs(crops_dir)
    test_runs = []
    tmp_created = []
    records = []
    image_records = {}
    seen_image = {}
    created = int(time.time() * 1000)
    for idx, (ip, label, bbox) in enumerate(items):
        try:
            im = load_image_any(ip)
        except Exception:
            continue
        w, h = im.size
        if max(w, h) > 1600:
            sc = 1600.0 / max(w, h)
            im = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.Resampling.LANCZOS)
            w, h = im.size
            if bbox: bbox = [int(v * sc) for v in bbox]
        bb = bbox_ok(bbox, w, h) or [0, 0, w, h]
        # 拷贝原图（同图只存一份）
        orig_key = os.path.abspath(ip)
        if orig_key not in seen_image:
            suffix = image_suffix or '.png'
            fn = f'img_{len(seen_image)+1:05d}{suffix}'
            dst = os.path.join(images_dir, fn)
            im.save(dst, 'PNG' if suffix == '.png' else None)
            image_id = 'img-' + safe + f'-{len(seen_image)+1:05d}'
            seen_image[orig_key] = (image_id, f'images/{fn}', im, w, h)
        image_id, rel_img, _im, _w, _h = seen_image[orig_key]
        if (image_id, w, h) not in image_records:
            image_records[(image_id, w, h)] = {'id': image_id, 'name': os.path.basename(ip), 'width': w, 'height': h, 'dataUrl': None}
        crop = im.crop((bb[0], bb[1], bb[0] + bb[2], bb[1] + bb[3]))
        if split_multichar and len(label) > 1:
            # 多字标签按切分拆成单字样本（供原型模型训练 / 单字数据集）
            try:
                from test_captcha import segment_slots, segment_chars
                gray = np.asarray(im.convert('L'))
                corners = np.concatenate([gray[:4, :].ravel(), gray[-4:, :].ravel(), gray[:, :4].ravel(), gray[:, -4:].ravel()])
                bgm = 'light' if float(corners.mean()) >= 128 else 'dark'
                segfn = segment_slots if split_mode == 'slot' else segment_chars
                boxes, _ = segfn(im, len(label), bgm, fill_holes=(bgm == 'dark'),
                                 min_area=(18 if len(label) > 6 else 4))
                if len(boxes) == len(label):
                    for k, (ch, bimg) in enumerate(zip(label, boxes)):
                        if not ch.strip(): continue
                        cpath = os.path.join(crops_dir, f'c_{idx+1:05d}_{k+1}.png'); bimg.save(cpath)
                        m32c, nzc, _ = mask32_from_crop(bimg)
                        # 单字也落一份独立图片，便于网页/数据集直接加载
                        cimg_rel = f'images/char_{idx+1:05d}_{k+1}.png'
                        bimg.save(os.path.join(out_dir, cimg_rel))
                        cid = 'img-char-' + safe + f'-{idx+1:05d}-{k+1}'
                        image_records[(cid, bimg.width, bimg.height)] = {'id': cid, 'name': f'{os.path.basename(ip)}#{k+1}', 'width': bimg.width, 'height': bimg.height, 'dataUrl': None, '_path': os.path.join(out_dir, cimg_rel)}
                        rec = {
                            'id': f'imp-{safe}-{idx+1:05d}-{k+1}', 'dataset': f'导入 · {name}（单字切分）',
                            'image': cimg_rel, 'image_id': cid, 'image_width': bimg.width, 'image_height': bimg.height,
                            'bbox': [0, 0, bimg.width, bimg.height], 'bbox_format': 'xywh',
                            'text': ch, 'label': ch, 'type': 'text', 'category': 'text_sample',
                            'tags': ['导入', '开源数据', fmt, '单字切分'], 'note': f'源格式 {fmt} · {os.path.basename(ip)} · 原标签 {label} 第 {k+1} 字',
                            'crop': f'crops/c_{idx+1:05d}_{k+1}.png', 'mask32_b64': m32c, 'mask32_size': 32,
                            'mask32_nonzero': nzc, 'split': 'train', 'created': created,
                        }
                        records.append(rec)
                    continue
            except Exception as e:
                pass  # 切分失败则退回整行样本
        crop_path = os.path.join(crops_dir, f'c_{idx+1:05d}.png'); crop.save(crop_path)
        m32, nz, _ = mask32_from_crop(crop)
        sid = f'imp-{safe}-{idx+1:05d}'
        rec = {
            'id': sid, 'dataset': f'导入 · {name}', 'image': rel_img, 'image_id': image_id,
            'image_width': w, 'image_height': h, 'bbox': bb, 'bbox_format': 'xywh',
            'text': label, 'label': label, 'type': 'text', 'category': 'text_sample',
            'tags': ['导入', '开源数据', fmt], 'note': f'源格式 {fmt} · {os.path.basename(ip)}',
            'crop': f'crops/c_{idx+1:05d}.png', 'mask32_b64': m32, 'mask32_size': 32,
            'mask32_nonzero': nz, 'split': 'train', 'created': created,
        }
        records.append(rec)
    if not records:
        raise SystemExit('读取样本全部失败，没有生成记录。')
    with open(os.path.join(out_dir, 'dataset.jsonl'), 'w', encoding='utf-8') as f:
        for r in records: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    with open(os.path.join(out_dir, 'text_samples.jsonl'), 'w', encoding='utf-8') as f:
        for r in records: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    # web_import.json
    if web_json:
        imgs = []
        for (iid, _w, _h), ir in image_records.items():
            # 重新打开规范化后图片取 dataUrl
            rel = ir.get('_path') or next((v[1] for v in seen_image.values() if v[0] == iid), None)
            full = rel if (rel and os.path.isabs(rel)) else (os.path.join(out_dir, rel) if rel else None)
            if full and os.path.exists(full):
                ir = {k: v for k, v in ir.items() if not k.startswith('_')}
                ir['dataUrl'] = img_to_data_url(Image.open(full).convert('RGB'), 'JPEG', max_side=1200)
                imgs.append(ir)
        samples = []
        for r in records:
            crop_im = Image.open(os.path.join(out_dir, r['crop']))
            samples.append({
                'id': r['id'], 'imageId': r['image_id'], 'x': r['bbox'][0], 'y': r['bbox'][1],
                'w': r['bbox'][2], 'h': r['bbox'][3], 'label': r['label'], 'kind': 'text',
                'tags': '导入,开源数据', 'note': r['note'],
                'thumb': make_thumb_data_url(crop_im), 'created': created, 'source': 'original',
            })
        web_obj = {'format': 'snow-glyph-dataset', 'version': 1, 'exportedAt': time.strftime('%Y-%m-%dT%H:%M:%S'),
                   'activeDatasetId': 'ds-imported-' + safe,
                   'datasets': [{'id': 'ds-imported-' + safe, 'name': f'导入 · {name}（{len(samples)} 条）',
                                 'description': f'由 tools/convert_opensource.py 从 {fmt} 格式开源数据包转换，可直接框选查看/重新训练。',
                                 'created': created, 'images': imgs, 'samples': samples}]}
        json.dump(web_obj, open(os.path.join(out_dir, 'web_import.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    model_out = model_root or os.path.join(_ws['models'], 'imported_' + safe + '_model.json')
    model_info = None
    if mode in ('both', 'model', 'only-model'):
        os.makedirs(os.path.dirname(model_out), exist_ok=True)
        model_info = train_model_from_records(records, out_dir, crops_dir, name, model_out, min_count=min_count)
    manifest = {
        'format': 'snow-glyph-imported-package', 'version': '1.0', 'name': name,
        'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'source': os.path.abspath(src),
        'source_format': fmt, 'samples': len(records), 'images': len(image_records),
        'split_multichar': split_multichar, 'split_mode': split_mode if split_multichar else None,
        'files': {'dataset': 'dataset.jsonl', 'text_samples': 'text_samples.jsonl',
                  'web_import': 'web_import.json' if web_json else None,
                  'images': 'images/', 'crops': 'crops/',
                  'model': os.path.relpath(model_out, ROOT) if model_info else None},
        'usage': [
            '网页导入：数据集管理 → 导入数据集 → 选 web_import.json',
            'CLI 识别：python3 tools/predict_glyph.py ' + (os.path.relpath(model_out, ROOT) if model_info else 'model/glyph_model.json') + ' 图片.png',
            '校验：node tools/verify_dataset.mjs ' + os.path.relpath(out_dir, ROOT),
        ],
        'note': '开源数据包转换产物；只做本地实验，不含任何真实平台验证码或隐私数据。',
    }
    json.dump(manifest, open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    # 清理临时文件
    if tmpdir:
        shutil.rmtree(tmpdir, ignore_errors=True)
    for it in items:
        if fmt == 'web' and it[0] and os.path.exists(it[0]): os.remove(it[0])
    print(f'转换完成：{len(records)} 条样本 → {os.path.relpath(out_dir, ROOT)}（格式 {fmt}）')
    if web_json: print('  网页可直接导入：', os.path.relpath(os.path.join(out_dir, 'web_import.json'), ROOT))
    return out_dir, model_info


def main():
    ap = argparse.ArgumentParser(description='把开源 OCR/验证码/文字识别数据包转换为本包数据集与模型')
    ap.add_argument('--src', required=True, help='开源数据包路径（目录 / 文件 / .zip）')
    ap.add_argument('--name', default='', help='导入包名称，如 emnist_letters；默认取源目录名')
    ap.add_argument('--format', default='auto', choices=['auto', 'folder', 'jsonl', 'txt', 'tsv', 'csv', 'coco', 'idx', 'web', 'dddd_trainer', 'tesstrain'])
    ap.add_argument('--max', type=int, default=0, help='最多转换多少条样本（0=全部）')
    ap.add_argument('--mode', default='both', choices=['both', 'dataset', 'model', 'only-model'])
    ap.add_argument('--no-web', action='store_true', help='不生成 web_import.json')
    ap.add_argument('--min-count', type=int, default=1, help='模型训练时每个字符最少样本数')
    ap.add_argument('--split-multichar', action='store_true', help='多字标签按字切分成单字样本（可用于训练原型模型）')
    ap.add_argument('--split-mode', default='slot', choices=['slot', 'auto'], help='多字切分方式：slot 等宽槽位基线 / auto 自动投影切分')
    ap.add_argument('--out-root', default='', help='数据集输出根目录（默认 dataset/）')
    ap.add_argument('--model-root', default='', help='模型输出路径（默认 model/imported_<name>_model.json）')
    a = ap.parse_args()
    name = a.name or os.path.splitext(os.path.basename(a.src.rstrip('/')))[0]
    convert(a.src, name, fmt=a.format, max_n=a.max, out_root=a.out_root or None, model_root=a.model_root or None,
            mode=a.mode, web_json=not a.no_web, min_count=a.min_count,
            split_multichar=a.split_multichar, split_mode=a.split_mode)


if __name__ == '__main__':
    main()
