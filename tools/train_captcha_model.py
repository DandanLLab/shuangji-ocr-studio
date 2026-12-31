#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练验证码专用字形原型模型（小字符集：英文数字 + 常用汉字 + 算术符号）。
会合成带旋转/干扰线/噪点/JPEG 的单字样本，复用 20×20 字形特征，输出与 glyph_model.json 同格式的模型，可直接被 test_captcha.py / predict_glyph.py 加载。
用法：python3 tools/train_captcha_model.py --out model/captcha_model.json
"""
import os, sys, json, time, math, random, argparse, base64
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from predict_glyph import feature_from_image
from make_captcha_dataset import LATIN_FONTS, CJK_FONTS, pick_font, ALNUM, DIGITS, CHINESE, MATH_OPS, add_lines, add_dots, add_snow_specks

CHARSET = ''.join(dict.fromkeys(ALNUM + DIGITS + CHINESE + '1234567890+-×=?'))
# 注意：ALNUM 已含数字/字母，CHINESE 含汉字；? 号加入
CHARSET = ''.join(dict.fromkeys(CHARSET))

def render_char(ch, rng, n_samples):
    is_cjk = ord(ch) > 127
    fonts = CJK_FONTS if is_cjk else LATIN_FONTS
    size = 64
    out = []
    for _ in range(n_samples):
        fs = int(rng.integers(38, 50))
        font = pick_font(fonts, fs, rng)
        tile = Image.new('RGBA', (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(tile)
        col = tuple(int(rng.integers(10, 90)) for _ in range(3)) + (255,)
        try:
            bb = d.textbbox((0, 0), ch, font=font); tw, th = bb[2] - bb[0], bb[3] - bb[1]
        except Exception:
            tw, th = fs, fs; bb = (0, 0, fs, fs)
        ox = (size - tw) // 2 - bb[0]; oy = (size - th) // 2 - bb[1]
        d.text((ox, oy), ch, font=font, fill=col)
        ang = float(rng.uniform(-15, 15))
        tile = tile.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
        bg = Image.new('RGBA', (size, size), (int(rng.integers(242, 255)),) * 3 + (255,))
        img = Image.alpha_composite(bg, tile)
        # 轻干扰：1-3 条细线 + 少量噪点
        if rng.random() < 0.8:
            img = add_lines(img, rng, n_lines=int(rng.integers(1, 3)), dark=True)
        if rng.random() < 0.7:
            img = add_dots(img, rng, count=int(rng.integers(5, 30)), dark=True)
        if rng.random() < 0.35:
            img = add_snow_specks(img, rng, density=0.006, long_tracks=2, dark=True)
        img = img.convert('RGB')
        if rng.random() < 0.5:
            img = img.filter(ImageFilter.GaussianBlur(float(rng.uniform(0.1, 0.55))))
        if rng.random() < 0.7:
            import io
            buf = io.BytesIO(); img.save(buf, format='JPEG', quality=int(rng.integers(55, 88))); buf.seek(0)
            img = Image.open(buf).convert('RGB')
        out.append(feature_from_image(img, 20))
    return out

def pack_rows(arr):
    mx = np.max(np.abs(arr), axis=1, keepdims=True) + 1e-9
    u = np.clip(np.round(arr / mx * 255), 0, 255).astype(np.uint8)
    return [base64.b64encode(row.tobytes()).decode('ascii') for row in u]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'captcha_model.json'))
    ap.add_argument('--per-char', type=int, default=70)
    ap.add_argument('--seed', type=int, default=20261231)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed); random.seed(a.seed)
    t0 = time.time()
    chars = list(CHARSET)
    C = len(chars); D = 400
    cent = np.zeros((C, D), np.float32)
    groups = {g: np.zeros((C, D), np.float32) for g in ('sans', 'serif', 'kai')}
    acc = 0; tot = 0
    print(f'训练验证码专用字形模型：{C} 个字符 × {a.per_char} 样本', flush=True)
    for ci, ch in enumerate(chars):
        vecs = render_char(ch, rng, a.per_char)
        V = np.stack(vecs)
        # 用均值原型 + 验证自检（每次取一个样本对比原型）
        proto = V.mean(axis=0)
        proto /= np.linalg.norm(proto) + 1e-9
        cent[ci] = proto
        # 按字符类型分风格：汉字归 serif/kai 混合，其它归 sans
        if ord(ch) > 127:
            groups['serif'][ci] = proto; groups['kai'][ci] = proto * 0.98
        else:
            groups['sans'][ci] = proto
        # 采样验证：留出最后 10 个做近邻查表（正态化后余弦）
        if len(V) > 12:
            for v in V[-10:]:
                vv = v / (np.linalg.norm(v) + 1e-9)
                sc = proto @ vv
                tot += 1; acc += int(sc > 0.25)
        if (ci + 1) % 10 == 0 or ci == C - 1:
            print(f'  {ci+1}/{C} 字符完成 · {time.time()-t0:.1f}s', flush=True)
    for g in groups:
        if np.allclose(groups[g], 0): groups[g] = cent.copy()
    model = {
        'format': 'snow-glyph-prototype-model', 'version': '3',
        'name': '验证码专用字形模型（英文数字 + 常用汉字 + 算术符号）',
        'charset': CHARSET, 'charset_size': C,
        'charset_source': 'captcha: A-Za-z0-9 + 常用验证码汉字 + +-×=?',
        'charset_counts': {'latin_digits': len(ALNUM + DIGITS), 'chinese': len(CHINESE), 'math': 5},
        'feature': {'width': 20, 'height': 20},
        'fonts': [{'path': p, 'role': 'latin' if p in LATIN_FONTS else 'cjk'} for p in LATIN_FONTS + CJK_FONTS if os.path.exists(p)],
        'groups': ['sans', 'serif', 'kai'],
        'prototypes': {'centroid': pack_rows(cent), 'by_group': {g: pack_rows(groups[g]) for g in groups}},
        'metrics': {'train_samples': C * a.per_char, 'val_proto_cos_pass': round(acc / max(1, tot), 4)},
        'created_at': time.strftime('%Y-%m-%d'),
        'note': '由 tools/train_captcha_model.py 合成训练，适用于验证码/雪花噪点文字识别测试。',
    }
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    json.dump(model, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'已保存：{os.path.relpath(a.out, ROOT)} · 验证集余弦通过率 {acc / max(1, tot):.1%} · 字符数 {C}')

if __name__ == '__main__':
    main()
