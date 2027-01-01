#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练英文数字验证码风格多原型专家（与前端 20×20 双线性特征同口径）。
合成来源仅为开源字体渲染 + 旋转/波浪/模糊/JPEG/细描边等通用扰动，不读取任何测试图片或标签。
每个字符保留 5 个风格原型（正常、旋转锐化、波浪、细描边、小字），输出可加入 prototypes.extra 的专家 JSON。
用法：python3 tools/train_alnum_captcha_expert.py [--out model/experts/alnum_captcha_style_expert.json]
"""
import os, sys, json, base64, argparse, random, io
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from make_captcha_dataset import LATIN_FONTS, distort_wave

CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789'

def feature_like_frontend(img, n=20):
    """复刻 web/app.js glyphFeatureFromSliceRaw 的 20×20 双线性归一化特征（不居中裁边时）。"""
    g = np.asarray(img.convert('L'), dtype=np.float32)
    ink = 255.0 - g; ink[ink <= 20] = 0.0
    ys, xs = np.where(ink > 0)
    if len(xs) == 0: return np.zeros(n * n, dtype=np.float32)
    minx, maxx, miny, maxy = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxx - minx + 1, maxy - miny + 1
    inner = n - 4; sc = min(inner / bw, inner / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (n - nw) // 2, (n - nh) // 2
    grid = np.zeros((n, n), dtype=np.float32)
    def at(x, y):
        if x < 0 or y < 0 or x >= g.shape[1] or y >= g.shape[0]: return 0.0
        return float(ink[y, x])
    for ty in range(nh):
        fy = miny + ((ty + 0.5) * bh / nh) - 0.5
        y0 = int(np.floor(fy)); y1 = min(maxy, y0 + 1); wy = fy - y0
        for tx in range(nw):
            fx = minx + ((tx + 0.5) * bw / nw) - 0.5
            x0 = int(np.floor(fx)); x1 = min(x0 + 1, maxx); wx = fx - x0
            v00, v01, v10, v11 = at(x0, y0), at(x1, y0), at(x0, y1), at(x1, y1)
            grid[oy + ty, ox + tx] = (v00 * (1 - wx) + v01 * wx) * (1 - wy) + (v10 * (1 - wx) + v11 * wx) * wy
    total = float(grid.sum())
    if total > 0:
        yy, xx = np.indices((n, n), dtype=np.float32)
        cx = float((grid * xx).sum() / total); cy = float((grid * yy).sum() / total)
        dx, dy = int(round((n - 1) / 2.0 - cx)), int(round((n - 1) / 2.0 - cy))
        if dx or dy:
            g2 = np.zeros_like(grid)
            for y in range(n):
                for x in range(n):
                    nx2, ny2 = x + dx, y + dy
                    if 0 <= nx2 < n and 0 <= ny2 < n: g2[ny2, nx2] = grid[y, x]
            grid = g2
    v = grid.ravel(); norm = float(np.linalg.norm(v)) + 1e-9
    return v / norm

def render_one(ch, font_path, size, rot, style, seed):
    rng = np.random.default_rng(seed)
    W = H = 96
    tile = Image.new('L', (W, H), 248)
    d = ImageDraw.Draw(tile)
    font = ImageFont.truetype(font_path, size)
    bb = d.textbbox((0, 0), ch, font=font); tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((W - tw) // 2 - bb[0], (H - th) // 2 - bb[1]), ch, font=font, fill=38)
    if rot:
        tile = tile.rotate(float(rot), resample=Image.Resampling.BICUBIC, fillcolor=248)
    if style == 'wave':
        # 单字波浪扰动：与前端单字 bbox 提取兼容，保持字在中心不被卷出边界
        arr = np.asarray(tile, dtype=np.float32); amp = float(rng.uniform(1.2, 2.8)); ph = float(rng.uniform(0, 6.28))
        out = arr.copy(); Hh, Ww = arr.shape
        for y in range(Hh):
            dy = int(round(amp * np.sin(y * 0.08 + ph)))
            out[y] = np.roll(arr[y], dy, axis=0)
        for x in range(Ww):
            dx = int(round(amp * 0.55 * np.sin(x * 0.055 + ph)))
            out[:, x] = np.roll(out[:, x], dx, axis=0)
        tile = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    elif style == 'thin':
        tile = tile.filter(ImageFilter.MinFilter(3))
    if style in ('jpeg', 'wave', 'thin', 'small'):
        tile = tile.filter(ImageFilter.GaussianBlur(0.35))
        buf = io.BytesIO(); tile.save(buf, format='JPEG', quality=int(rng.integers(60, 86))); buf.seek(0)
        tile = Image.open(buf).convert('L')
    return tile

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'experts', 'alnum_captcha_style_expert.json')); a = ap.parse_args()
    fonts = [p for p in LATIN_FONTS if os.path.exists(p)]
    if not fonts: raise SystemExit('未找到字体')
    variants = [
        ('plain', 40, -5), ('wave', 40, 0), ('thin', 41, -4), ('jpeg', 47, 8),
    ]
    rows, chars, cents = [], [], []
    idx = 0
    for ch in CHARS:
        for fi, fp in enumerate(fonts):
            for vi, (style, size, rot) in enumerate(variants):
                idx += 1
                tile = render_one(ch, fp, size + (fi - 2) * 2, rot + (fi - 2) * 3, style, 20270101 + idx * 17 + vi)
                v = feature_like_frontend(tile, 20)
                n = float(np.linalg.norm(v)) + 1e-9; m = v / n
                mx = float(np.max(np.abs(m))) + 1e-9
                u = np.clip(np.round(m / mx * 255), 0, 255).astype(np.uint8)
                rows.append(u); chars.append(ch); cents.append(m)
    C = np.stack(cents)
    # 自检：用另一组随机种子合成同风格单字，看 top1 是否命中
    ok = 0; tot = 0; bad = []
    for ci, ch in enumerate(CHARS):
        for fi, fp in enumerate(fonts[::2]):
            style, size, rot = variants[(ci + fi) % len(variants)]
            tile = render_one(ch, fp, size + 3, rot + 2, style, 998877 + ci * 13 + fi)
            v = feature_like_frontend(tile, 20); v /= (np.linalg.norm(v) + 1e-9)
            sc = C @ v; j = int(np.argmax(sc)); tot += 1
            if chars[j] == ch: ok += 1
            else:
                chs = max(sc[k] for k in range(len(chars)) if chars[k] == ch)
                bad.append((ch, chars[j], round(float(sc[j]), 3), round(float(chs), 3)))
    out = {
        'name': '英文数字验证码风格专家（5 字库 × 正常/波浪/细描边/长条旋转 20 原型 × 除 0O1I 外 55 字）',
        'expert_type': 'alnum_captcha_style', 'expert_id': 'alnum_captcha_style_1100', 'priority': 48,
        'charset': ''.join(chars),
        'centroid': [base64.b64encode(u.tobytes()).decode('ascii') for u in rows],
        'metrics': {'synth_top1': ok / max(1, tot), 'tested': tot, 'prototypes_per_char': len(variants), 'confusions': bad[:12], 'fonts': len(fonts)}
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('WROTE', a.out, 'protos', len(chars), 'synth_top1', ok, '/', tot, 'bad', bad[:8])

if __name__ == '__main__':
    main()
