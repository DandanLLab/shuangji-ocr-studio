#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把内置数据集（ddddocr_teacher 571 条 / llm_synth 237 条）的样本图用与前端 rawSquare 完全一致的
20×20 特征训练成额外原型组，注入 model/big_model.json → prototypes.extra，提升带噪/合成单字识别。"""
import os, json, base64, time
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)

def frontend_crop_feature(path, n=20):
    im = Image.open(path).convert('RGB'); a = np.asarray(im, dtype=np.float32); H, W = a.shape[:2]
    # 四边中位数背景色（与前端一致）
    xs = list(range(0, W, max(1, W // 24))); ys = list(range(0, H, max(1, H // 24)))
    border = []
    for x in xs: border += [a[0, x], a[H - 1, x]]
    for y in ys: border += [a[y, 0], a[y, W - 1]]
    border = np.array(border, dtype=np.float32)
    bgR, bgG, bgB = np.median(border[:, 0]), np.median(border[:, 1]), np.median(border[:, 2])
    v = np.max(np.abs(a - np.array([bgR, bgG, bgB], dtype=np.float32)), axis=2)
    ink = np.where(v > 20, v, 0.0)
    ys_, xs_ = np.where(ink > 0)
    if len(xs_) == 0: return np.zeros(n * n, dtype=np.float32)
    minX, maxX, minY, maxY = int(xs_.min()), int(xs_.max()), int(ys_.min()), int(ys_.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    inner = n - 4; sc = min(inner / bw, inner / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (n - nw) // 2, (n - nh) // 2
    def at(x, y):
        if x < 0 or y < 0 or x >= W or y >= H: return 0.0
        return float(ink[y, x])
    grid = np.zeros((n, n), dtype=np.float32)
    for ty in range(nh):
        fy = minY + ((ty + 0.5) * bh / nh) - 0.5; y0 = int(np.floor(fy)); y1 = min(maxY, y0 + 1); wy = fy - y0
        for tx in range(nw):
            fx = minX + ((tx + 0.5) * bw / nw) - 0.5; x0 = int(np.floor(fx)); x1 = min(maxX, x0 + 1); wx = fx - x0
            v00, v01, v10, v11 = at(x0, y0), at(x1, y0), at(x0, y1), at(x1, y1)
            top = v00 * (1 - wx) + v01 * wx; bot = v10 * (1 - wx) + v11 * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.indices((n, n)); cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((n - 1) / 2 - cy)), int(round((n - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            for y in range(n):
                for x in range(n):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < n and 0 <= ny < n: g2[ny, nx] = grid[y, x]
            grid = g2
    norm = float(np.linalg.norm(grid)) or 1.0
    return (grid / norm).reshape(-1)

def pack_row(v):
    mx = float(v.max()) + 1e-9
    return base64.b64encode(np.clip(np.round(v / mx * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii')

def main():
    mp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(mp, encoding='utf-8'))
    charset = set(big.get('charset') or '')
    extras = big.setdefault('prototypes', {}).setdefault('extra', [])
    names = []
    for ds, label in [('imported_ddddocr_teacher', '内置数据集样本原型 · ddddocr_teacher（571 条单字）'), ('imported_llm_synth', '内置数据集样本原型 · llm_synth（237 条合成字形）')]:
        names.append(label)
        jl = os.path.join(ROOT, 'dataset', ds, 'dataset.jsonl')
        recs = [json.loads(l) for l in open(jl, encoding='utf-8') if l.strip()]
        chars = []; cents = []; used = 0
        for r in recs:
            lab = str(r.get('label') or r.get('text') or '').strip()
            if len(lab) != 1 or lab not in charset: continue
            ip = os.path.join(ROOT, 'dataset', ds, r.get('crop') or r.get('image') or '')
            if not os.path.isfile(ip): continue
            try: v = frontend_crop_feature(ip)
            except Exception: continue
            if float(np.linalg.norm(v)) == 0: continue
            chars.append(lab); cents.append(pack_row(v)); used += 1
        extras[:] = [e for e in extras if e.get('name') != label]
        extras.append({'name': label, 'charset': ''.join(chars), 'centroid': cents, 'dataset': ds, 'count': used})
        print(label, '原型', used, flush=True)
    json.dump(big, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('已写入', mp, 'extras', len(extras), flush=True)

if __name__ == '__main__': main()
