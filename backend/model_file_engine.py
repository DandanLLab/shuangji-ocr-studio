#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""脱离前端的通用大模型文件推理引擎。
直接加载 model/big_model.json 或 web/big_model_data.bin.gz（同样包含全部原型/专家/字符表），
不依赖 Node、浏览器或前端 JS；可作为后端通用大模型方式单独运行。
"""
import os, sys, json, gzip, base64, argparse, time
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL = os.path.join(ROOT, 'model', 'big_model.json')

def load_model_file(path=None):
    p = path or os.environ.get('SHUANGJI_MODEL_FILE') or DEFAULT_MODEL
    if not os.path.isabs(p): p = os.path.join(ROOT, p)
    if p.endswith('.gz'):
        with gzip.open(p, 'rt', encoding='utf-8') as f: m = json.load(f)
    else:
        with open(p, 'r', encoding='utf-8') as f: m = json.load(f)
    return m, p

def _decode_rows(rows, D):
    arr = np.zeros((len(rows), D), np.float32)
    for i, s in enumerate(rows):
        if not s: continue
        b = np.frombuffer(base64.b64decode(s), dtype=np.uint8)
        if len(b) != D: continue
        arr[i] = b.astype(np.float32)
    return arr

def build_index(m):
    D = int((m.get('feature') or {}).get('D') or (m.get('feature') or {}).get('dim') or 400)
    fw = int((m.get('feature') or {}).get('N') or (m.get('feature') or {}).get('fw') or 20)
    proto = m.get('prototypes') or {}
    groups = []
    main_rows = proto.get('centroid') or []
    charset = m.get('charset') or ''
    if main_rows:
        mat = _decode_rows(main_rows[:len(charset)], D)
        groups.append(('通用大模型主库 · ' + str(m.get('name') or ''), charset, mat, np.linalg.norm(mat, axis=1) + 1e-6))
    for ex in (proto.get('extra') or []):
        rows = ex.get('centroid') or []; cs = ex.get('charset') or ''
        if not rows or not cs: continue
        mat = _decode_rows(rows[:len(cs)], D)
        groups.append((str(ex.get('name') or '专家'), cs, mat, np.linalg.norm(mat, axis=1) + 1e-6))
    return {'model': m, 'D': D, 'fw': fw, 'groups': groups, 'path': None}

def extract_feature(img_path, n=20, binary=False):
    im = Image.open(img_path).convert('RGB'); a = np.asarray(im, dtype=np.float32)
    g = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    h, w = g.shape; total = max(1, w * h)
    if (g < 96).sum() / total > 0.45 and (g > 180).sum() / total > 0.006: g = 255.0 - g
    step = max(1, min(w, h) // 24)
    samp = g[::step, ::step].reshape(-1)
    bg = float(np.median(samp)) if samp.size else 255.0
    mask = np.abs(g - bg) > 20
    ys, xs = np.where(mask)
    if len(xs) == 0: return None
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    crop = g[y0:y1 + 1, x0:x1 + 1]
    m = mask[y0:y1 + 1, x0:x1 + 1]
    v = np.abs(crop - bg)
    v = np.where(m, v, 0).astype(np.float32)
    if binary: v = np.where(v > 70, 255.0, 0.0).astype(np.float32)
    bh, bw = v.shape; inner = n - 4
    sc = min(inner / max(1, bw), inner / max(1, bh))
    nw = max(1, int(round(bw * sc))); nh = max(1, int(round(bh * sc)))
    # 双线性缩放
    yi = np.linspace(0, bh - 1, nh); xi = np.linspace(0, bw - 1, nw)
    y0i = np.floor(yi).astype(int); x0i = np.floor(xi).astype(int)
    y1i = np.minimum(bh - 1, y0i + 1); x1i = np.minimum(bw - 1, x0i + 1)
    wy = (yi - y0i)[:, None]; wx = (xi - x0i)[None, :]
    top = v[np.ix_(y0i, x0i)] * (1 - wx) + v[np.ix_(y0i, x1i)] * wx
    bot = v[np.ix_(y1i, x0i)] * (1 - wx) + v[np.ix_(y1i, x1i)] * wx
    small = top * (1 - wy) + bot * wy
    grid = np.zeros((n, n), np.float32)
    ox = (n - nw) // 2; oy = (n - nh) // 2
    grid[oy:oy + nh, ox:ox + nw] = small
    tot = grid.sum()
    if tot > 0:
        yy, xx = np.mgrid[0:n, 0:n]
        cx = float((grid * xx).sum() / tot); cy = float((grid * yy).sum() / tot)
        dx = int(round((n - 1) / 2 - cx)); dy = int(round((n - 1) / 2 - cy))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0 = slice(max(0, -dy), min(n, n - dy)); xs0 = slice(max(0, -dx), min(n, n - dx))
            ys1 = slice(max(0, dy), min(n, n + dy)); xs1 = slice(max(0, dx), min(n, n + dx))
            g2[ys1, xs1] = grid[ys0, xs0]; grid = g2
    norm = float(np.linalg.norm(grid)) or 1.0
    return (grid / norm).reshape(-1)

def predict_image(img_path, index=None, model_path=None, topk=5):
    if index is None: index = build_index(load_model_file(model_path)[0])
    n = index['fw']
    qs = []
    for b in (False, True):
        q = extract_feature(img_path, n=n, binary=b)
        if q is not None: qs.append(q)
    if not qs: return {'ok': True, 'text': '', 'candidates': [], 'reason': '未检测到内部码点（空白）'}
    D = index['D']; q = qs[0]
    best = {}
    wide = max(int(topk), 40)  # 先宽召回，再用后端细化笔画轨迹精排
    for name, cs, mat, norms in index['groups']:
        if mat.shape[1] != D: continue
        scores = (mat @ q) / norms
        k = min(wide, len(scores))
        if k <= 0: continue
        idxs = np.argpartition(-scores, k - 1)[:k]
        for ci in idxs:
            ch = cs[int(ci)] if int(ci) < len(cs) else ''
            if not ch: continue
            sc = float(scores[int(ci)])
            if ch not in best or sc > best[ch]['score']:
                best[ch] = {'char': ch, 'score': round(sc, 4), 'group': name}
    cands = sorted(best.values(), key=lambda x: -x['score'])
    codex_version = ''
    try:
        import stroke_trajectory as st
        codex = st.get_codex(); codex_version = codex.version
        qgrid = np.asarray(q, np.float32).reshape(n, n)
        ipts = st.input_points(qgrid, n)
        refined = []
        for c in cands[:40]:
            if codex.has(c['char']):
                sim = st.similarity_char(codex, c['char'], qgrid, n, ipts=ipts)
            else:
                sim = 0.0
            base = float(c['score'])
            rc = dict(c); rc['model_score'] = round(base, 4); rc['stroke_sim'] = round(float(sim), 4)
            rc['score'] = round(0.70 * base + 0.30 * float(sim), 4)
            refined.append(rc)
        if refined:
            cands = refined
    except Exception:
        pass
    cands = sorted(cands, key=lambda x: -x['score'])[:topk]
    out = {'ok': True, 'text': (cands[0]['char'] if cands else ''), 'candidates': cands, 'feature_dim': D, 'model_groups': len(index['groups'])}
    if codex_version: out['stroke_codex_version'] = codex_version
    return out

def main():
    ap = argparse.ArgumentParser(description='霜迹通用大模型文件独立推理（脱离前端）')
    ap.add_argument('image', nargs='?', help='图片路径'); ap.add_argument('--model', default=None, help='模型文件：model/big_model.json 或 web/big_model_data.bin.gz')
    ap.add_argument('--topk', type=int, default=5); ap.add_argument('--json', action='store_true'); ap.add_argument('--self-test', action='store_true', help='用随包数据集抽样自测')
    ap.add_argument('--trajectory', default='', help='直接吃轨迹 JSON 文件并由后端独立识别（strokes/medians/points/pixels）')
    a = ap.parse_args()
    t0 = time.time();
    if a.trajectory:
        import stroke_trajectory as st
        payload = json.load(open(a.trajectory, encoding='utf-8'))
        r = st.recognize_trajectory(payload, topk=a.topk, model_path=a.model)
        r['seconds'] = round(time.time() - t0, 3)
        print(json.dumps(r, ensure_ascii=False, indent=1)); return
    m, mp = load_model_file(a.model); idx = build_index(m); idx['path'] = mp
    if a.self_test:
        import glob
        mpth = os.path.join(ROOT, 'reports/bench_manifest/manifest.json')
        items = [x for x in json.load(open(mpth, encoding='utf-8')) if x.get('dataset') in ('imported_llm_synth', 'imported_ddddocr_teacher')]
        sel = items[::max(1, len(items)//60)]; ok = 0
        for it in sel:
            r = predict_image(it['image'], idx, topk=1); ok += (r.get('text') == it.get('label'))
        print(json.dumps({'model': mp, 'groups': len(idx['groups']), 'samples': len(sel), 'strict_top1': ok, 'acc': round(ok / max(1, len(sel)) * 100, 1), 'seconds': round(time.time() - t0, 2)}, ensure_ascii=False)); return
    if not a.image: ap.error('需要图片路径或 --self-test')
    r = predict_image(a.image, idx, topk=a.topk); r['model'] = mp; r['seconds'] = round(time.time() - t0, 3)
    print(json.dumps(r, ensure_ascii=False) if a.json else (r.get('text') or ''))

if __name__ == '__main__': main()
