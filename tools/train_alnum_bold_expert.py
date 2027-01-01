#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练英文数字粗体字形专家：面向验证码常见的 DejaVu/Liberation/Noto/Lato/DejaVu Condensed 粗体字形。
用干净的 20×20 灰度特征取多字体平均原型，避免旧 captcha_model 用带噪/旋转/JPEG 样本平均导致的模糊。
输出与 model/big_model.json prototypes.extra 兼容的专家 JSON（charset + base64 uint8 centroid）。
用法：python3 tools/train_alnum_bold_expert.py [--out model/experts/alnum_bold_expert.json]
"""
import os, sys, json, base64, argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from predict_glyph import feature_from_image

FONTS = [
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf',
    '/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf',
    '/usr/share/fonts/truetype/lato/Lato-Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf',
]
CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'

def render(ch, font, size, rot):
    tile = Image.new('L', (96, 96), 250)
    d = ImageDraw.Draw(tile)
    try:
        bb = d.textbbox((0, 0), ch, font=font)
    except Exception:
        bb = (0, 0, size, size)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((96 - tw) // 2 - bb[0], (96 - th) // 2 - bb[1]), ch, font=font, fill=35)
    if rot:
        tile = tile.rotate(rot, resample=Image.Resampling.BICUBIC, fillcolor=250)
    return feature_from_image(tile.convert('RGB'), 20)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'experts', 'alnum_bold_expert.json')); a = ap.parse_args()
    fonts = [ImageFont.truetype(p, s) for p in FONTS if os.path.exists(p) for s in (34, 40, 46)]
    if not fonts: raise SystemExit('未找到 LATIN_FONTS')
    cents, rows = [], []
    for ch in CHARS:
        vecs = []
        for f in fonts:
            for rot in (-4, 0, 4):
                v = render(ch, f, f.size, rot)
                n = float(np.linalg.norm(v)) + 1e-9
                vecs.append(v / n)
        m = np.mean(vecs, axis=0)
        m = m / (np.linalg.norm(m) + 1e-9)
        mx = float(np.max(np.abs(m))) + 1e-9
        u = np.clip(np.round(m / mx * 255), 0, 255).astype(np.uint8)
        rows.append(u); cents.append(m)
    # 自检：干净粗体渲染 1-shot 准确率
    C = np.stack(cents); ok = 0; tot = 0; bad = []
    for ch in CHARS:
        for p in FONTS:
            if not os.path.exists(p): continue
            f = ImageFont.truetype(p, 40)
            v = render(ch, f, 40, 0); v = v / (np.linalg.norm(v) + 1e-9)
            sc = C @ v; j = int(np.argmax(sc)); tot += 1
            if CHARS[j] == ch: ok += 1
            else: bad.append((ch, CHARS[j], round(float(sc[j]), 3), round(float(sc[CHARS.index(ch)]), 3)))
    out = {
        'name': '英文数字粗体字形专家（DejaVu/Liberation/Noto/Lato 五字体）',
        'expert_type': 'alnum_bold', 'expert_id': 'alnum_bold_62', 'priority': 47,
        'charset': CHARS,
        'centroid': [base64.b64encode(u.tobytes()).decode('ascii') for u in rows],
        'metrics': {'clean_top1': ok / max(1, tot), 'tested': tot, 'confusions': bad[:12], 'fonts': len(FONTS)}
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('WROTE', a.out, 'chars', len(CHARS), 'clean_top1', ok, '/', tot, 'bad', bad[:6])

if __name__ == '__main__':
    main()
