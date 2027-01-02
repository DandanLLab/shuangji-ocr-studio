#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成教师反哺/三元对比用的干净长文本图（GT=填入的正确答案）。
输出 dataset/teacher_long_text/{images,manifest.json}；图片为单行印刷体，已知正确文本。"""
import os, json, time, glob
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = 'dataset/teacher_long_text'
LINES = [
    ('一二三亖-_——测试', '横线与一二三亖'),
    ('春眠不觉晓，处处闻啼鸟。', '古诗'),
    ('夜来风雨声，花落知多少。', '古诗'),
    ('大家好，这个是一个测试。', '问候'),
    ('学而时习之，不亦说乎？', '论语'),
    ('长文本切分与教师模型反哺训练。', '长文本'),
    ('横线符号一二三亖下划线破折号。', '横线符号'),
    ('1234567890-_——ABCabc。', '混排'),
]
FONTS = [
    ('misans', 'dataset/fonts/public_extra/MiSans-Regular.ttf'),
    ('harmonyos', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),
    ('lxgw', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
    ('zcool', 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf'),
]
SIZES = [24, 34]
PAD = 14

def cmap_of(fp):
    try: return set((TTFont(fp, fontNumber=0).getBestCmap() or {}).keys())
    except Exception: return set()

def main():
    os.makedirs(OUT + '/images', exist_ok=True)
    recs = []
    idx = 0
    for font_id, fp in FONTS:
        cm = cmap_of(fp)
        for sz in SIZES:
            for line, topic in LINES:
                if any(ord(ch) not in cm for ch in line):
                    continue
                font = ImageFont.truetype(fp, sz)
                tmp = Image.new('L', (10, 10), 255)
                d = ImageDraw.Draw(tmp)
                bb = d.textbbox((0, 0), line, font=font)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                W = tw + PAD * 2
                H = int(sz * 1.7) + PAD * 2
                im = Image.new('L', (W, H), 255)
                ImageDraw.Draw(im).text((PAD - bb[0], (H - th) // 2 - bb[1]), line, font=font, fill=0)
                idx += 1
                rel = f'images/line_{idx:03d}.png'
                im.save(OUT + '/' + rel)
                recs.append({
                    'id': f'line-{idx:03d}', 'image': rel, 'width': W, 'height': H,
                    'gt': line, 'topic': topic, 'font': font_id, 'font_file': fp, 'size': sz,
                    'clean': True, 'source': 'synthetic_clean_long_text_v1',
                })
    manifest = {
        'format': 'shuangji-teacher-long-text-dataset', 'version': '1.0',
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'note': '干净单行长文本；gt 为我们填入的正确答案，用于 本地OCR/教师OCR/正确答案 三元对比与教师切片反哺训练。',
        'images': recs,
    }
    json.dump(manifest, open(OUT + '/manifest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('generated', len(recs), 'images ->', OUT)

if __name__ == '__main__': main()
