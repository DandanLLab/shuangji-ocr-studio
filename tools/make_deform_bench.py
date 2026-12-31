#!/usr/bin/env python3
"""生成字形变形基准：旋转/斜切/模糊/噪点/低对比/细体 + 斜体装饰字体。
用途：验证笔画码表与字形编码在非训练分布上的鲁棒性。"""
import json, os, random
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'reports/deform_bench')
FONTS = [
    os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),
    os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf'),
    os.path.join(ROOT, 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
    os.path.join(ROOT, 'dataset/fonts/public_extra/MiSans-Regular.ttf'),
    os.path.join(ROOT, 'dataset/fonts/public_extra/SmileySans-Oblique.ttf'),
    os.path.join(ROOT, 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf'),
]
CHARS = list('雪花噪点清字数入密信样证') + list('ABCabc789')


def render(ch, font, size=72):
    im = Image.new('L', (128, 128), 255); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(font, size)
    bb = d.textbbox((0, 0), ch, font=f)
    x = (128 - (bb[2] - bb[0])) / 2 - bb[0]; y = (128 - (bb[3] - bb[1])) / 2 - bb[1]
    d.text((x, y), ch, fill=0, font=f)
    return np.array(im)


def affine(im, angle=0, shear=0, dx=0, dy=0):
    M = cv2.getRotationMatrix2D((64, 64), angle, 1.0)
    if shear:
        M[0, 1] += shear
    M[0, 2] += dx; M[1, 2] += dy
    return cv2.warpAffine(im, M, (128, 128), borderValue=255)


def main():
    os.makedirs(os.path.join(OUT, 'images'), exist_ok=True)
    random.seed(20270101)
    records = []; k = 0
    for ci, ch in enumerate(CHARS):
        font = FONTS[ci % len(FONTS)]
        base = render(ch, font)
        variants = [
            ('clean', base),
            ('rot-12', affine(base, -12)),
            ('rot+12', affine(base, 12)),
            ('shear+', affine(base, 0, 0.22)),
            ('shear-', affine(base, 0, -0.22)),
            ('blur', cv2.GaussianBlur(base, (5, 5), 1.2)),
            ('thin', cv2.erode(base, np.ones((2, 2), np.uint8))),
        ]
        noisy = np.clip(base.astype(np.float32) + np.random.default_rng(100 + ci).normal(0, 28, base.shape), 0, 255).astype(np.uint8)
        variants.append(('noise', noisy))
        low = np.clip(base.astype(np.float32) * 0.45 + 140, 0, 255).astype(np.uint8)
        variants.append(('lowcontrast', low))
        for name, arr in variants:
            fn = 'd%04d_%s_%s.png' % (k, name, ch if ch.isalnum() else 'c')
            fp = os.path.join(OUT, 'images', fn)
            cv2.imwrite(fp, arr)
            records.append({'dataset': 'deform_bench', 'id': 'deform-%04d' % k, 'image': fp, 'label': ch, 'kind': 'deform_' + name,
                            'source': os.path.basename(font), 'alias': []})
            k += 1
    json.dump(records, open(os.path.join(OUT, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('generated', len(records), 'images ->', OUT)


if __name__ == '__main__':
    main()
