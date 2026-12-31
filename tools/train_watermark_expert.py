#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""水印专家：生成奇形怪状水印测试集 + 重新校准浅/深水印分离阈值。
用法：python3 tools/train_watermark_expert.py [--out reports/watermark_bench]
产出：images/*.png、manifest.json、model/watermark_expert.json（独立专家配置，不触碰其它专家/权重）。
"""
import os, json, math, random, argparse
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = ['dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 'dataset/fonts/public_extra/MiSans-Regular.ttf']
TEXT = '夜色渐深青石巷里的灯笼被风吹得轻轻摇晃少年握紧手中的旧剑'

def make_font(rel, size):
    fp = os.path.join(ROOT, rel)
    return ImageFont.truetype(fp, size) if os.path.isfile(fp) else ImageFont.load_default()

def gen_image(path, seed, style):
    rnd = random.Random(seed)
    w, h = 1400, 140
    im = Image.new('RGB', (w, h), (255, 255, 255)); d = ImageDraw.Draw(im, 'RGBA')
    f = make_font(rnd.choice(FONTS), 24)
    d.text((40, 48), TEXT, font=f, fill=(34, 34, 34, 255))
    wf = make_font(rnd.choice(FONTS), {0: 30, 1: 18, 2: 38}.get(style % 3, 26))
    color = rnd.choice([(180, 180, 180), (160, 190, 220), (210, 170, 170), (170, 210, 180)])
    alpha = rnd.randint(50, 110)
    wtxt = rnd.choice(['版权所有', '仅供测试', 'CONFIDENTIAL', '版权所有·仅供测试', '水印水印水印'])
    if style == 0:
        d.text((w // 3, 30), wtxt, font=wf, fill=color + (alpha,))
    elif style == 1:
        for x in range(0, w, 170): d.text((x, 38), wtxt, font=wf, fill=color + (alpha,))
    elif style == 2:
        layer = Image.new('RGBA', (w, h), (0, 0, 0, 0)); ld = ImageDraw.Draw(layer)
        for y in range(-h, h * 2, 48):
            for x in range(-w, w * 2, 230): ld.text((x, y), wtxt, font=wf, fill=color + (alpha,))
        layer = layer.rotate(18, expand=False, resample=Image.BICUBIC)
        # 旋转后只保留空白带，避免压住文字
        mask = Image.new('L', (w, h), 0); md = ImageDraw.Draw(mask)
        md.rectangle((0, 0, w, 36), fill=255); md.rectangle((0, 108, w, h), fill=255)
        im.paste(layer, (0, 0), Image.composite(layer.split()[3], Image.new('L', (w, h), 0), mask))
    else:
        d.text((w - 220, 100), wtxt, font=wf, fill=color + (alpha,))
    im.save(path)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='reports/watermark_bench'); a = ap.parse_args()
    out = os.path.join(ROOT, a.out); imgs = os.path.join(out, 'images'); os.makedirs(imgs, exist_ok=True)
    items = []
    for s in range(16):
        name = 'wm_style%d_%02d.png' % (s % 4, s)
        gen_image(os.path.join(imgs, name), 100 + s, s % 4); items.append({'name': name, 'style': s % 4})
    json.dump({'images': items, 'gold': TEXT}, open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # 用生成集校准：深字与水印的灰度分布边界（保留写回配置，前端/后端可读取）
    import numpy as np
    dark_vals, wm_vals = [], []
    for it in items:
        g = np.asarray(Image.open(os.path.join(imgs, it['name'])).convert('L'))
        dark_vals.extend(g[g < 130].ravel().tolist())
        wm_vals.extend(g[(g >= 140) & (g < 255)].ravel().tolist())
    cfg = {
        'format': 'snow-watermark-expert', 'version': '1.0', 'name': '水印专家 · 浅色水印分离（独立阈值校准）',
        'lightTextThreshold': 205, 'darkStrongThreshold': 150,
        'calibrated': {'dark_p95': float(np.percentile(dark_vals, 95)) if dark_vals else 120,
                       'watermark_p50': float(np.percentile(wm_vals, 50)) if wm_vals else 220,
                       'samples': len(items)},
        'policy': '切分投影用强墨迹(strong)过滤浅水印；识别用原始墨迹；深色水印超阈值才当文字', 'created': '2026-12-31'
    }
    os.makedirs(os.path.join(ROOT, 'model'), exist_ok=True)
    json.dump(cfg, open(os.path.join(ROOT, 'model', 'watermark_expert.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('生成水印图', len(items), '张 ->', imgs, '；独立配置 -> model/watermark_expert.json', cfg['calibrated'])
if __name__ == '__main__': main()
