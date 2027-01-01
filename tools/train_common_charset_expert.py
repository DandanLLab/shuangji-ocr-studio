#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""常见字符集专训：拉丁字母 / 拉丁字母+数字 / 符号 / 特殊符号 / 常见 UTF-8 字符（希腊字母、拉丁扩展）
多字体多风格 20×20 原型专家（与前端 glyphFeature 同口径，可直接加入大模型 prototypes.extra）。

字符组：
  latin       A-Z a-z
  digits      0-9
  ascii_sym   ASCII 标点（!"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~）
  fullwidth   全角 ！-～ 字母数字符号（在字表内的）
  cjk_punct   中文标点（，。、；：？！…—～·“”‘’（）【】《》「」『』）
  math_sym    数学/箭头/单位符号 ≤≥≠≈∞±×÷°′″℃‰→←↑↓↔∑∏∫√∂∈∉⊂⊃∪∩∀∃
  special     特殊符号 ★☆●○■□▲△▼▽◆◇§¶©®™№€£¥¢₩₹♪♫
  greek       Α-Ω α-ω
  latin_ext   À-ÿ 拉丁扩展字母

用法：
  python3 tools/train_common_charset_expert.py
输出：model/experts/common_charset_expert.json（再用 tools/register_expert.py add --file ... --replace --embed）
"""
import os, sys, json, base64, argparse, random, io
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fontTools.ttLib import TTFont, TTCollection

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from train_alnum_captcha_expert import feature_like_frontend

BIG = os.path.join(ROOT, 'model', 'big_model.json')
OUT = os.path.join(ROOT, 'model', 'experts', 'common_charset_expert.json')

FONTS = [
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 0),
    ('/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf', 0),
    ('/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf', 0),
    ('/usr/share/fonts/truetype/lato/Lato-Bold.ttf', 0),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf', 0),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0),
    ('/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf', 0),
    (os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'), 0),
    (os.path.join(ROOT, 'dataset/fonts/public_extra/MiSans-Regular.ttf'), 0),
    (os.path.join(ROOT, 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'), 0),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
]


def group_chars():
    import string
    g = {}
    g['latin'] = string.ascii_uppercase + string.ascii_lowercase
    g['digits'] = string.digits
    g['ascii_sym'] = string.punctuation
    g['fullwidth'] = ''.join(chr(c) for c in range(0xFF01, 0xFF5F))
    g['cjk_punct'] = '，。、；：？！…—～·“”‘’（）【】《》「」『』〈〉〔〕'
    g['math_sym'] = '≤≥≠≈∞±×÷°′″℃‰→←↑↓↔↕∑∏∫√∂∈∉⊂⊃∪∩∀∃'
    g['special'] = '★☆●○■□▲△▼▽◆◇§¶©®™№€£¥¢₩₹♪♫'
    g['greek'] = ''.join(chr(c) for c in range(0x391, 0x3AA)) + ''.join(chr(c) for c in range(0x3B1, 0x3CA)) + 'ς'
    g['latin_ext'] = ''.join(chr(c) for c in range(0xC0, 0x100))
    return g


def load_font_cmaps(fonts):
    out = []
    for path, idx in fonts:
        if not os.path.isfile(path):
            print('missing', path); continue
        try:
            if path.endswith('.ttc'):
                c = TTCollection(path, lazy=True)
                f = c.fonts[min(idx, len(c.fonts) - 1)]; cm = set(f.getBestCmap().keys()); c.close()
            else:
                f = TTFont(path, lazy=True); cm = set(f.getBestCmap().keys()); f.close()
            out.append((path, idx, cm))
        except Exception as e:
            print('cmap fail', path, e)
    return out


def render_tile(ch, path, idx, size=44, stroke=0, W=96, H=96):
    try:
        font = ImageFont.truetype(path, size, index=idx or 0)
        tile = Image.new('L', (W, H), 248)
        d = ImageDraw.Draw(tile)
        bb = d.textbbox((0, 0), ch, font=font, stroke_width=stroke)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= 0 or th <= 0: return None
        if tw > W - 6 or th > H - 6:
            sc = min((W - 6) / tw, (H - 6) / th)
            size2 = max(8, int(size * sc)); stroke = 0
            font = ImageFont.truetype(path, size2, index=idx or 0)
            bb = d.textbbox((0, 0), ch, font=font); tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if tw <= 0 or th <= 0: return None
        d.text(((W - tw) // 2 - bb[0], (H - th) // 2 - bb[1]), ch, font=font, fill=38, stroke_width=stroke, stroke_fill=38)
        return tile
    except Exception:
        return None


def quant(feature):
    v = np.asarray(feature, dtype=np.float32)
    n = float(np.linalg.norm(v))
    if n <= 1e-6: return None
    m = v / n
    mx = float(np.max(np.abs(m))) or 1.0
    u = np.clip(np.round(m / mx * 255.0), 0, 255).astype(np.uint8)
    if int(u.max()) == 0: return None
    return base64.b64encode(u.tobytes()).decode('ascii')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()
    big = json.load(open(BIG, encoding='utf-8'))
    bigset = set(big['charset'])
    groups = group_chars()
    chars, group_of = [], {}
    for gname, s in groups.items():
        for ch in s:
            if ch in bigset and ch not in group_of:
                group_of[ch] = gname; chars.append(ch)
    print('expert chars', len(chars), {g: sum(1 for c in chars if group_of[c] == g) for g in groups})
    fcms = load_font_cmaps(FONTS)

    variants = [('plain', 44, 0), ('bold', 44, 1), ('small', 28, 0)]
    proto_chars, cents = [], []
    confus = []
    for ch in chars:
        for path, idx, cm in fcms:
            if ord(ch) not in cm: continue
            for vname, size, stroke in variants:
                tile = render_tile(ch, path, idx, size=size, stroke=stroke)
                if tile is None: continue
                u = quant(feature_like_frontend(tile, 20))
                if u is None: continue
                proto_chars.append(ch); cents.append(u)
    print('prototypes', len(proto_chars), 'chars covered', len(set(proto_chars)), '/', len(chars))

    # 自检：留出字体渲染测 top1（用不同种子/不同尺寸）
    M = np.stack([np.frombuffer(base64.b64decode(c), dtype=np.uint8).astype(np.float32) for c in cents])
    M /= (np.linalg.norm(M, axis=1, keepdims=True) + 1e-9)
    lab = np.array([ord(c) for c in proto_chars])
    ok = tot = 0
    for ch in chars[::2]:
        for path, idx, cm in fcms[::3]:
            if ord(ch) not in cm: continue
            tile = render_tile(ch, path, idx, size=36, stroke=0)
            if tile is None: continue
            v = np.asarray(feature_like_frontend(tile, 20), dtype=np.float32); v = v / (np.linalg.norm(v) + 1e-9)
            sc = M @ v; j = int(np.argmax(sc)); tot += 1
            if proto_chars[j] == ch: ok += 1
            else: confus.append([ch, proto_chars[j], round(float(sc[j]), 3)])
    print('self-test top1', ok, '/', tot, 'bad', confus[:12])

    out = {
        'name': '常见字符集专训 · 拉丁字母/数字/符号/特殊符号/希腊字母/拉丁扩展（多字体多风格 20×20 原型）',
        'expert_type': 'common_charset', 'expert_id': 'common-charset-utf8', 'priority': 52,
        'charset': ''.join(proto_chars),
        'centroid': cents,
        'metrics': {'chars': len(chars), 'prototypes': len(proto_chars), 'fonts': len(fcms),
                    'variants': [v[0] for v in variants], 'synth_top1': ok / max(1, tot), 'tested': tot,
                    'groups': {g: sum(1 for c in chars if group_of[c] == g) for g in groups},
                    'confusions': confus[:16]}
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('WROTE', a.out, round(os.path.getsize(a.out) / 1048576, 2), 'MB')


if __name__ == '__main__':
    main()
