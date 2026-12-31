#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练开源公开字体数据包（Noto Sans CJK SC / Noto Serif CJK SC / AR PL UKai）并注入通用大模型 prototypes.extra。"""
import os, sys, json, time, base64
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import train_common_glyph as T
FONTS = [
 ('noto-sans-sc-regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2, 'sans'),
 ('noto-sans-sc-bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2, 'sans'),
 ('noto-serif-sc-regular', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2, 'serif'),
 ('ukai-cn', '/usr/share/fonts/truetype/arphic/ukai.ttc', 0, 'kai'),
]

_FONT_CACHE = {}
def frontend_feature(ch, font_path, index):
    """与前端 glyphFeatureFromSlice 完全一致的特征：160×160 渲染、手动双线性 20×20、阈值20、质心对齐、L2 归一化。"""
    from PIL import Image, ImageDraw, ImageFont
    key = (font_path, index)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ImageFont.truetype(font_path, 110, index=index)
        _FONT_CACHE[key] = font
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = np.asarray(im, dtype=np.float32); a = 255.0 - a
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return np.zeros(400, dtype=np.float32)
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    n = 20; inner = n - 4; sc = min(inner / bw, inner / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (n - nw) // 2, (n - nh) // 2
    def ink(x, y):
        if x < 0 or x >= 160 or y < 0 or y >= 160: return 0.0
        v = float(a[y, x]); return v if v > 20 else 0.0
    grid = np.zeros((n, n), dtype=np.float32)
    for ty in range(nh):
        fy = minY + ((ty + 0.5) * bh / nh) - 0.5; y0 = int(np.floor(fy)); y1 = min(maxY, y0 + 1); wy = fy - y0
        for tx in range(nw):
            fx = minX + ((tx + 0.5) * bw / nw) - 0.5; x0 = int(np.floor(fx)); x1 = min(maxX, x0 + 1); wx = fx - x0
            v00 = ink(x0, y0); v01 = ink(x1, y0); v10 = ink(x0, y1); v11 = ink(x1, y1)
            top = v00 * (1 - wx) + v01 * wx; bot = v10 * (1 - wx) + v11 * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.indices((n, n)); cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((n - 1) / 2 - cy)), int(round((n - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0, ys1 = max(0, dy), min(n, n + dy); xs0, xs1 = max(0, dx), min(n, n + dx)
            g2[ys0:ys1, xs0:xs1] = grid[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; grid = g2
    nm = float(np.linalg.norm(grid))
    return (grid / nm).ravel().astype(np.float32) if nm > 0 else np.zeros(400, dtype=np.float32)

def main():
    bigp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(bigp, encoding='utf-8'))
    chars = list(dict.fromkeys(big.get('charset', ''))); C = len(chars); D = T.FEAT_SIZE * T.FEAT_SIZE
    fonts = [f for f in FONTS if os.path.isfile(f[1])]
    if not fonts: raise SystemExit('no public fonts found')
    import font_tools
    cmaps = {}
    for fid, path, index, grp in fonts:
        cmaps[fid] = T.best_cmap_codes({'id': fid, 'path': path, 'index': index})
    t0 = time.time()
    # 按字体分别保留原型（同字同字体的渲染特征最接近，避免多字体平均把「已/己/巳」这类相似字抹平）
    per_font = {fid: np.zeros((C, D), dtype=np.float32) for fid, pat, ix, grp in fonts}
    for ci, ch in enumerate(chars):
        for fid, path, index, grp in fonts:
            if ord(ch) not in cmaps[fid]: continue
            v = frontend_feature(ch, path, index)
            nm = float(np.linalg.norm(v))
            if nm > 0: per_font[fid][ci] = v / nm
    # 平均质心（供独立字体模型文件/兼容）
    cent = np.zeros((C, D), dtype=np.float32)
    for ci in range(C):
        vs = [per_font[fid][ci] for fid, _, _, _ in fonts if np.linalg.norm(per_font[fid][ci]) > 0]
        if vs:
            v = np.mean(vs, axis=0); nm = float(np.linalg.norm(v)); cent[ci] = v / nm if nm > 0 else v
    mx = np.max(cent, axis=1, keepdims=True) + 1e-9
    packed = [base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(cent / mx * 255), 0, 255).astype(np.uint8)]
    covered = int(np.sum(np.linalg.norm(cent, axis=1) > 0))
    # 分字体原型合并为一个 extra 包：charset 重复 F 份，对应同一批全局字符索引
    per_chars = ''.join(chars) * len(fonts)
    per_centroids = []
    covered_f = {}
    for fid, path, index, grp in fonts:
        mat = per_font[fid]; mxf = np.max(mat, axis=1, keepdims=True) + 1e-9
        cov = int(np.sum(np.linalg.norm(mat, axis=1) > 0)); covered_f[fid] = cov
        per_centroids.extend(base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(mat / mxf * 255), 0, 255).astype(np.uint8))
    extra = {'name': '开源公开字体数据包（分字体原型 Noto Sans/Serif SC + UKai）', 'charset': per_chars, 'centroid': per_centroids,
             'fonts': [{'id': fid, 'name': fid, 'covered': covered_f[fid]} for fid, _, _, _ in fonts]}
    ex = [e for e in (big.get('prototypes', {}).get('extra') or []) if e.get('name') != extra['name']]
    ex.append(extra); big['prototypes']['extra'] = ex
    json.dump(big, open(bigp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    model = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': '开源公开字体模型（Noto Sans/Serif SC + UKai）', 'charset': ''.join(chars), 'charset_size': C,
             'feature': {'type': 'gray', 'width': T.FEAT_SIZE, 'height': T.FEAT_SIZE, 'normalize': 'l2', 'aspect': 'preserve', 'order': 'row-major'},
             'fonts': [{'id': f[0], 'name': f[0], 'file': os.path.basename(f[1]), 'group': f[3]} for f in fonts],
             'prototypes': {'centroid': packed, 'by_group': {}}, 'metrics': {'covered': covered, 'font_count': len(fonts), 'elapsed_sec': round(time.time() - t0, 1)}, 'created_at': '2026-12-31'}
    json.dump(model, open(os.path.join(ROOT, 'model', 'opensource_font_model.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('公开字体数据包完成：', C, '字 / 覆盖', covered, '/ 字体', len(fonts), '/', round(time.time() - t0, 1), 's')
if __name__ == '__main__': main()
