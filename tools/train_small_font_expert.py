#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""专门重训长句分片专家原型：用包内 4 套中文字体按 24px 小字号渲染全部字符，
按前端小字长句切片特征（裁墨迹框→手动双线性 20×20、内缩4、阈值20、质心对齐、L2）生成原型，
写入 big_model.json prototypes.extra → 长文本小字专家，修复小字号印刷长句形近字误判。"""
import os, sys, json, time, base64
import numpy as np
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = [
 ('harmony_regular','dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),
 ('misans_regular','dataset/fonts/public_extra/MiSans-Regular.ttf'),
 ('lxgw_wenkai','dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
 ('zcool_xiaowei','dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf'),
]
SIZE = 24; DIM = 20; INNER = 16

def feat_from_glyph(ch, fp, size=SIZE):
    im = Image.new('L', (size*3, size*3), 255)
    f = ImageFont.truetype(fp, size)
    ImageDraw.Draw(im).text((size//2, size//2), ch, font=f, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    sc = min(INNER / bw, INNER / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (DIM - nw) // 2, (DIM - nh) // 2
    def ink(x, y):
        if x < 0 or x >= a.shape[1] or y < 0 or y >= a.shape[0]: return 0.0
        v = float(a[y, x]); return v if v > 20 else 0.0
    grid = np.zeros((DIM, DIM), np.float32)
    for ty in range(nh):
        fy = y0 + ((ty + 0.5) * bh / nh) - 0.5; yy0 = int(np.floor(fy)); yy1 = min(y1, yy0 + 1); wy = fy - yy0
        for tx in range(nw):
            fx = x0 + ((tx + 0.5) * bw / nw) - 0.5; xx0 = int(np.floor(fx)); xx1 = min(x1, xx0 + 1); wx = fx - xx0
            v00 = ink(xx0, yy0); v01 = ink(xx1, yy0); v10 = ink(xx0, yy1); v11 = ink(xx1, yy1)
            top = v00 * (1 - wx) + v01 * wx; bot = v10 * (1 - wx) + v11 * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.mgrid[0:DIM, 0:DIM]
        cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((DIM - 1) / 2 - cy)), int(round((DIM - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0, ys1 = max(0, dy), min(DIM, DIM + dy); xs0, xs1 = max(0, dx), min(DIM, DIM + dx)
            g2[ys0:ys1, xs0:xs1] = grid[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; grid = g2
    nm = float(np.linalg.norm(grid))
    return (grid / nm).ravel() if nm > 0 else None

def main():
    bigp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(bigp, encoding='utf-8'))
    chars = list(dict.fromkeys(big.get('charset', '')))
    # font cmap 过滤真实支持的字
    import font_tools
    cmaps = {}
    for fid, rel in FONTS:
        fp = os.path.join(ROOT, rel)
        cmaps[fid] = set(font_tools.read_cmap(fp) if hasattr(font_tools, 'read_cmap') else range(0x10FFFF))
    extra_chars = []; extra_cent = []; counts = {}
    t0 = time.time()
    for fid, rel in FONTS:
        fp = os.path.join(ROOT, rel)
        # 用 PIL getmask 快速判断字是否存在
        f = ImageFont.truetype(fp, SIZE)
        covered = 0
        for ci, ch in enumerate(chars):
            if ord(ch) < 32: continue
            try:
                m = f.getmask(ch)
                if m.size[0] == 0 or m.size[1] == 0: continue
            except Exception: continue
            v = feat_from_glyph(ch, fp, SIZE)
            if v is None: continue
            nm = float(np.max(np.abs(v))) + 1e-9
            extra_chars.append(ch)
            extra_cent.append(base64.b64encode(np.clip(np.round(v / nm * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii'))
            covered += 1
        counts[fid] = covered
        print('font', fid, 'covered', covered, 'elapsed', round(time.time() - t0, 1), flush=True)
    name = '长文本小字专家 · 24px印刷字形（同源特征）'
    extras = [e for e in (big.setdefault('prototypes', {}).get('extra') or []) if not str(e.get('name', '')).startswith('长文本小字专家')]
    extras.append({'name': name, 'charset': ''.join(extra_chars), 'centroid': extra_cent, 'fonts': counts, 'size': SIZE, 'same_source_feature': True})
    big['prototypes']['extra'] = extras
    json.dump(big, open(bigp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('TOTAL prototypes', len(extra_chars), 'saved', bigp, 'elapsed', round(time.time() - t0, 1), flush=True)

if __name__ == '__main__': main()
