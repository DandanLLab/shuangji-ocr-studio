#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用内置/导入数据集样本图训练逐样本字形原型，追加进 big_model.json prototypes.extra（与前端 rawSquare 特征同源）。"""
import os, sys, json, time, base64
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)

def dataset_feature(path, n=20):
    im = Image.open(path).convert('RGB'); W, H = im.size
    a = np.asarray(im, dtype=np.float32)
    stepx = max(1, W // 24); stepy = max(1, H // 24)
    pts = []
    for x in range(0, W, stepx): pts += [a[0, x], a[H-1, x]]
    for y in range(0, H, stepy): pts += [a[y, 0], a[y, W-1]]
    bg = np.median(np.array(pts), axis=0)
    v = np.max(np.abs(a - bg[None, None, :]), axis=2)
    v[v <= 20] = 0
    ys, xs = np.where(v > 0)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    inner = n - 4; sc = min(inner / bw, inner / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (n - nw) // 2, (n - nh) // 2
    grid = np.zeros((n, n), dtype=np.float32)
    for ty in range(nh):
        fy = minY + ((ty + 0.5) * bh / nh) - 0.5; y0 = int(np.floor(fy)); y1 = min(maxY, y0 + 1); wy = fy - y0
        for tx in range(nw):
            fx = minX + ((tx + 0.5) * bw / nw) - 0.5; x0 = int(np.floor(fx)); x1 = min(maxX, x0 + 1); wx = fx - x0
            def ink(x, y):
                if x < 0 or y < 0 or x >= W or y >= H: return 0.0
                return float(v[y, x])
            top = ink(x0, y0) * (1 - wx) + ink(x1, y0) * wx
            bot = ink(x0, y1) * (1 - wx) + ink(x1, y1) * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.indices((n, n)); cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((n - 1) / 2 - cy)), int(round((n - 1) / 2 - cx))
        if dx or dy: grid = np.roll(np.roll(grid, dy, axis=0), dx, axis=1)
    nm = float(np.linalg.norm(grid))
    return (grid / nm).astype(np.float32) if nm > 0 else None

def main():
    bp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(bp, encoding='utf-8'))
    charset = set(big.get('charset', ''))
    extras = [e for e in (big.get('prototypes', {}).get('extra') or []) if not str(e.get('name','')).startswith('数据集逐样本原型 · ')]
    jobs = [('imported_ddddocr_teacher','ddddocr_teacher（逐样本原型）'),('imported_llm_synth','llm_synth（逐样本原型）'),('builtin_seed','builtin_seed（逐样本原型）')]
    for ds, label in jobs:
        jp = os.path.join(ROOT, 'dataset', ds, 'dataset.jsonl')
        if not os.path.isfile(jp): continue
        recs = [json.loads(l) for l in open(jp, encoding='utf-8') if l.strip()]
        chars = []; cents = []; n_ok = 0
        for r in recs:
            ch = (r.get('label') or r.get('text') or '').strip()
            if len(ch) != 1 or ch not in charset: continue
            img = r.get('crop') or r.get('image'); p = os.path.join(ROOT, 'dataset', ds, img)
            if not os.path.isfile(p): continue
            v = dataset_feature(p)
            if v is None: continue
            mx = float(v.max()) + 1e-9
            u = np.clip(np.round(v / mx * 255), 0, 255).astype(np.uint8)
            chars.append(ch); cents.append(base64.b64encode(u.tobytes()).decode('ascii')); n_ok += 1
        if n_ok:
            extras.append({'name': '数据集逐样本原型 · ' + label, 'charset': ''.join(chars), 'centroid': cents, 'source': ds})
            print(ds, '样本原型', n_ok)
    big['prototypes']['extra'] = extras
    big['created_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    json.dump(big, open(bp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('done extra groups', len(extras))
if __name__ == '__main__': main()
