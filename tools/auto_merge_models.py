#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动合并小模型 → 通用大模型（model/big_model.json）。
用法：
  python3 tools/auto_merge_models.py            # 扫描 model/ 一次：把所有小模型自动并入 big_model.json
  python3 tools/auto_merge_models.py --watch     # 持续监控 model/，新增/修改小模型文件自动合并并刷新清单
把小模型（snow-glyph-prototype-model 格式，如 small_model_xxx.json、imported_xxx.json、trained_weights_model.json）直接丢进 model/，
运行本工具或开启 --watch 后会自动合并成 big_model.json；网页刷新即默认加载大模型。
"""
import os, sys, json, time, argparse, subprocess, hashlib, base64
import numpy as np

def quantize_b64_list(arr):
    # 4-bit 量化：每次 2 个像素打包成 1 字节（高 4 位在前），400 字节原型 → 200 字节，模型体积约减半
    out = []
    for b64 in arr:
        raw = np.frombuffer(base64.b64decode(b64), dtype=np.uint8).astype(np.float32)
        q = np.clip(np.round(raw / 17.0), 0, 15).astype(np.uint8)
        if len(q) % 2: q = np.append(q, 0)
        packed = (q[0::2] << 4) | q[1::2]
        out.append(base64.b64encode(packed.tobytes()).decode('ascii'))
    return out
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
MODEL_DIR = os.path.join(ROOT, 'model')
sys.path.insert(0, HERE)

def snapshot():
    out = {}
    for fn in sorted(os.listdir(MODEL_DIR)):
        if not fn.endswith('.json') or fn in ('models_manifest.json', 'metrics.json', 'big_model.json'): continue
        try:
            obj = json.load(open(os.path.join(MODEL_DIR, fn), encoding='utf-8'))
            if obj.get('format') == 'snow-glyph-prototype-model' or fn.startswith('noise'):
                st = os.stat(os.path.join(MODEL_DIR, fn)); out[fn] = (st.st_mtime_ns, st.st_size)
        except Exception:
            pass
    return out

def run_once(verbose=True):
    from combine_models import DEFAULT_SOURCES
    import combine_models
    font_models = [fn for fn in os.listdir(MODEL_DIR) if fn.startswith('glyph_model_') and fn.endswith('.json')]
    sources = list(DEFAULT_SOURCES) + [fn for fn in font_models]
    # 追加其它小模型（small_model_*.json 等）
    for fn in sorted(os.listdir(MODEL_DIR)):
        if not fn.endswith('.json') or fn in sources or fn in ('big_model.json', 'models_manifest.json', 'metrics.json', 'noise_model.json', 'noise_trajectory_model.json'): continue
        try:
            obj = json.load(open(os.path.join(MODEL_DIR, fn), encoding='utf-8'))
            if obj.get('format') == 'snow-glyph-prototype-model': sources.append(fn)
        except Exception: pass
    seen = set(); charset = []; centroid = []; stats = []
    group_maps = {}; extras = []
    # 保留已有手工专家（按 name 唯一），避免重建大模型时丢失
    old_extras = []
    try:
        oldp = os.path.join(MODEL_DIR, 'big_model.json')
        if os.path.isfile(oldp):
            old = json.load(open(oldp, encoding='utf-8'))
            old_extras = list((old.get('prototypes') or {}).get('extra') or [])
    except Exception: old_extras = []
    for fn in sources:
        p = os.path.join(MODEL_DIR, fn)
        if not os.path.isfile(p): continue
        try: obj = json.load(open(p, encoding='utf-8'))
        except Exception: continue
        if obj.get('format') != 'snow-glyph-prototype-model': continue
        chars = list(obj.get('charset', '')); prots = obj.get('prototypes') or {}
        cents = prots.get('centroid') or []
        added = 0
        for i, ch in enumerate(chars):
            if ch in seen or i >= len(cents): continue
            seen.add(ch); charset.append(ch); centroid.append(cents[i]); added += 1
        if fn != 'glyph_model.json' and cents:
            # 训练好并合并进大模型的小模型自动降级为专家模型：保留原始字符集原型，只在自己的字符范围内竞争
            extras.append({'name': fn, 'charset': ''.join(chars), 'centroid': cents[:len(chars)],
                           'expert_type': 'demoted_merged', 'priority': 40, 'auto_demoted': True, 'source_file': fn})
        for gname, arr in (prots.get('by_group') or {}).items():
            gm = group_maps.setdefault(gname, {})
            for i, ch in enumerate(chars):
                if i < len(arr) and ch not in gm: gm[ch] = arr[i]
        stats.append({'file': fn, 'name': obj.get('name', fn), 'chars': len(chars), 'added': added})
    if not charset: raise SystemExit('model/ 下没有可用的小模型')
    # 合并/保留手工专家（不覆盖同名自动降级专家）
    have = {e.get('name') for e in extras}
    for oe in old_extras:
        if oe.get('name') not in have: extras.append(oe); have.add(oe.get('name'))
    # weights.sources 中已合并的训练模型自动标注为专家角色（基线 glyph_model.json 保留 base）
    for st in stats:
        fn = st.get('file', '')
        st['role'] = 'base' if fn == 'glyph_model.json' else 'expert'
        st['demoted_to_expert'] = (fn != 'glyph_model.json')
    # 保留分风格原型组（by_group），每个字符缺失的组用质心原型补齐，识别准确率更高
    by_group = {}
    for gname, gm in group_maps.items():
        by_group[gname] = [gm.get(ch, centroid[i]) for i, ch in enumerate(charset)]
    # 不做有损量化：保留原始 8-bit 原型，压缩交给 gzip 无损压缩（内嵌到网页时）
    big = {
        'format': 'snow-glyph-prototype-model', 'version': '1.0',
        'name': '大模型 · 全部小模型合并字形库',
        'feature': {'width': 20, 'height': 20},
        'charset': ''.join(charset),
        'prototypes': {'centroid': centroid, **({'by_group': by_group} if by_group else {}), **({'extra': extras} if extras else {})},
        'weights': {'type': 'merged-small-models', 'demotion_policy': 'trained-merged-models-auto-expert', 'sources': stats, 'labels': len(charset), 'auto_merged_at': time.strftime('%Y-%m-%d %H:%M:%S')},
        'metrics': {'val_top1_group': None},
        'created_at': time.strftime('%Y-%m-%d'),
    }
    out = os.path.join(MODEL_DIR, 'big_model.json')
    tmp = out + '.tmp'
    json.dump(big, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, out)
    subprocess.run([sys.executable, os.path.join(HERE, 'build_models_manifest.py')], check=False, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, 'embed_big_model.py')], check=False, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, 'build_standalone.py')], check=False, stdout=subprocess.DEVNULL)
    if verbose:
        print(f'[auto-merge] 已自动合并 {len(stats)} 个小模型 → big_model.json（{len(charset)} 字，{round(os.path.getsize(out)/1048576,2)} MB）')
        for st in stats: print('  -', st['file'], '字符', st['chars'], '新增', st['added'])
    return True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--watch', action='store_true', help='持续监控 model/ 目录，变化后自动合并')
    ap.add_argument('--interval', type=int, default=2)
    args = ap.parse_args()
    run_once()
    if not args.watch: return
    print(f'[auto-merge] 正在监控 {MODEL_DIR}（每 {args.interval}s），丢入小模型后自动合并；Ctrl+C 退出')
    last = snapshot(); last_big = os.path.getmtime(os.path.join(MODEL_DIR, 'big_model.json')) if os.path.exists(os.path.join(MODEL_DIR, 'big_model.json')) else 0
    while True:
        time.sleep(args.interval)
        cur = snapshot()
        if cur != last:
            last = cur
            try: run_once()
            except Exception as e: print('[auto-merge] 合并失败：', e)

if __name__ == '__main__':
    main()
