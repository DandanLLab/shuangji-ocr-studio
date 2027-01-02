#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成部首专项全面精准测试集（GT=正确答案）：
1) 全部训练覆盖目标：康熙部首/部首补充/CJK笔画/基础部首/竖线ASCII混淆字符各 1 张（干净方块单字）；
2) 竖线中英混合专项：| l 1 I i Ⅰ 丨 丿 亅 丶 多字体多字号 + 整行「丨|l1Ⅰ丿li」；
3) 整字保护回归：含部首的常见整字，必须仍识别为整字，不被部首专家抢占。
输出 dataset/radical_test/{images,manifest.json}。"""
import os, json, time, unicodedata, string
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = 'dataset/radical_test'
BASIC_RADICALS = '丨丿亅丶乀乁乙亅亠亻彳氵扌忄纟钅饣讠衤礻灬冫刂卩阝廴辶冖宀广疒'
VERT = '|l1IiⅠ∣｜ǀㄧ'
FONTS = [
    ('lxgw', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
    ('noto_serif', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'),
    ('noto_sans', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'),
    ('wqy', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc'),
    ('harmonyos', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),
    ('misans', 'dataset/fonts/public_extra/MiSans-Regular.ttf'),
]
WHOLE = '他们汉打情红钱饭说衫社热冰刀那远家病广休江找怕组织银馆话裤神照冷分别郊院安疼床'
VERT_TEST = '丨|l1I iⅠ丿亅丶'.replace(' ', '')
MIXED = '丨|l1Ⅰ丿li'

def cmap_of(fp):
    try: return set((TTFont(fp, fontNumber=0).getBestCmap() or {}).keys())
    except Exception: return set()

def render_square(fp, ch, size, box=128):
    f = ImageFont.truetype(fp, size)
    im = Image.new('L', (box, box), 255); d = ImageDraw.Draw(im)
    bb = d.textbbox((0, 0), ch, font=f)
    w = bb[2] - bb[0]; h = bb[3] - bb[1]
    d.text(((box - w) / 2 - bb[0], (box - h) / 2 - bb[1]), ch, font=f, fill=0)
    return im

def render_line(fp, text, size, pad=14):
    f = ImageFont.truetype(fp, size)
    tmp = Image.new('L', (10, 10), 255); d0 = ImageDraw.Draw(tmp)
    bb = d0.textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    W = tw + pad * 2; H = int(size * 1.7) + pad * 2
    im = Image.new('L', (W, H), 255); d = ImageDraw.Draw(im)
    d.text((pad - bb[0], (H - th) // 2 - bb[1]), text, font=f, fill=0)
    return im

def main():
    os.makedirs(OUT + '/images', exist_ok=True)
    recs = []; idx = 0
    def add(im, gt, category, font, size, extra=None):
        nonlocal idx
        idx += 1
        rel = f'images/rt_{idx:04d}.png'
        im.save(OUT + '/' + rel)
        r = {'id': f'rt-{idx:04d}', 'image': rel, 'width': im.width, 'height': im.height,
             'gt': gt, 'category': category, 'font': font, 'size': size, 'clean': True,
             'source': 'synthetic_radical_test_v1'}
        if extra: r.update(extra)
        recs.append(r)
    # 1) 全部目标字符覆盖（用全覆盖字体 LXGW 56px）
    lxgw = FONTS[0][1]; cm = cmap_of(lxgw)
    seen = set()
    for lo, hi, cat in [(0x2E80, 0x2EF3, 'supplement'), (0x2F00, 0x2FD5, 'kangxi'), (0x31C0, 0x31EF, 'strokes')]:
        for cp in range(lo, hi + 1):
            ch = chr(cp)
            if unicodedata.category(ch) == 'Cn' or ch in seen or ord(ch) not in cm: continue
            seen.add(ch); add(render_square(lxgw, ch, 56), ch, cat, 'lxgw', 56)
    for ch in BASIC_RADICALS:
        if ch in seen or ord(ch) not in cm: continue
        seen.add(ch); add(render_square(lxgw, ch, 56), ch, 'basic', 'lxgw', 56)
    for ch in VERT:
        if ch in seen or ord(ch) not in cm: continue
        seen.add(ch); add(render_square(lxgw, ch, 56), ch, 'vertical_lookalike', 'lxgw', 56)
    # 2) 竖线中英混合专项：多字体多字号单字 + 整行
    for fid, fp in FONTS:
        cmf = cmap_of(fp)
        for ch in VERT_TEST:
            if ord(ch) not in cmf: continue
            for sz in (32, 48, 64):
                add(render_square(fp, ch, sz), ch, 'vertical_lookalike_multi', fid, sz)
        if all(ord(ch) in cmf for ch in MIXED):
            for sz in (32, 48, 64):
                add(render_line(fp, MIXED, sz), MIXED, 'vertical_mixed_line', fid, sz)
    # 3) 整字保护回归：多字体（常见整字仍须识别为整字）
    for fid, fp in FONTS[:3]:
        cmf = cmap_of(fp)
        for ch in WHOLE:
            if ord(ch) not in cmf: continue
            add(render_square(fp, ch, 48), ch, 'whole_char_protect', fid, 48)
    manifest = {'format': 'shuangji-radical-precise-test', 'version': '1.0',
                'created': time.strftime('%Y-%m-%d %H:%M:%S'),
                'note': '部首专项全面精准测试：全部部首覆盖 + 竖线中英混合混淆组 + 含部首常见整字保护回归；GT 为填入的正确答案。',
                'count': len(recs), 'images': recs}
    json.dump(manifest, open(OUT + '/manifest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    from collections import Counter
    print('generated', len(recs), Counter(r['category'] for r in recs))

if __name__ == '__main__': main()
