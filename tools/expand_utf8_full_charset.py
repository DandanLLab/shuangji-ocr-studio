#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用完整的 UTF-8（Unicode）字符库扩充霜迹大模型字表，并专训每个新字符的基础字形原型。

- 字符库来源：本机全部可用字体的 cmap 并集
    Noto Sans CJK SC / HarmonyOS Sans SC / MiSans / 霞鹜文楷 / DejaVu Sans / FreeSerif /
    GNU Unifont (+ unifont_upper) 等，覆盖 BMP 与 SIP 扩展区（CJK Ext-B/C/D/F…）。
- 过滤：去掉控制符(Cc)/格式符(Cf)/代理区(Cs)/私用区(Co)/未分配(Cn)/组合记号(M*)/空白(Z*)，
  只保留 字母(L*) 数字(N*) 标点(P*) 符号(S*)。
- 每个新字符：按字体优先级选第一个能覆盖它的字体，渲染 96×96 → 复刻前端 20×20 双线性归一化
  特征（feature_like_frontend）→ 量化 uint8 400 字节原型 → 追加到 model/big_model.json 的
  charset / prototypes.centroid；by_group 三个风格组按同长度补零占位（不污染原 7165 字）。
- 可重复运行（已存在的字自动跳过）。--dry-run 只统计不写盘。
用法：python3 tools/expand_utf8_full_charset.py [--dry-run] [--limit N]
"""
import os, sys, json, base64, shutil, unicodedata, argparse, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from train_alnum_captcha_expert import feature_like_frontend

BIG = os.path.join(ROOT, 'model', 'big_model.json')
REPORT = os.path.join(ROOT, 'reports', 'utf8_full_charset_expand_report.json')
EXTRA_TXT = os.path.join(ROOT, 'dataset', 'common_chars_utf8_extra.txt')

FONTS = [
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2, 'NotoSansCJK-SC'),
    (os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'), 0, 'HarmonyOS-SansSC'),
    (os.path.join(ROOT, 'dataset/fonts/public_extra/MiSans-Regular.ttf'), 0, 'MiSans'),
    (os.path.join(ROOT, 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'), 0, 'LXGWWenKai'),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0, 'DejaVuSans'),
    ('/usr/share/fonts/truetype/freefont/FreeSerif.ttf', 0, 'FreeSerif'),
    ('/usr/share/fonts/truetype/unifont/unifont.ttf', 0, 'Unifont'),
    ('/usr/share/fonts/truetype/unifont/unifont_upper.ttf', 0, 'UnifontUpper'),
]


def load_cmaps():
    out = []
    for path, idx, name in FONTS:
        if not os.path.isfile(path):
            print('skip missing font', path); continue
        try:
            if path.endswith('.ttc'):
                c = TTCollection(path, lazy=True)
                f = c.fonts[min(idx, len(c.fonts) - 1)]
                cm = set(f.getBestCmap().keys()); c.close()
            else:
                f = TTFont(path, lazy=True); cm = set(f.getBestCmap().keys()); f.close()
            out.append((path, idx, name, cm))
            print('font', name, 'cmap', len(cm))
        except Exception as e:
            print('font load fail', name, e)
    return out


def keep_cp(cp):
    ch = chr(cp)
    cat = unicodedata.category(ch)
    if cat[0] not in ('L', 'N', 'P', 'S'):
        return False
    return True


def block_of(cp):
    if cp < 0x80: return 'ASCII'
    if cp < 0x250: return 'LatinExt/IPA'
    if cp < 0x370: return 'Greek/Coptic'
    if cp < 0x400: return 'Cyrillic'
    if cp < 0x530: return 'Armenian/Hebrew'
    if cp < 0x600: return 'Arabic'
    if cp < 0x700: return 'Syriac/Thaana'
    if cp < 0x900: return 'Indic-Other'
    if cp < 0xE00: return 'Indic'
    if cp < 0x1000: return 'Thai/Lao/Tibetan'
    if cp < 0x2000: return 'OtherScripts'
    if cp < 0x2B00: return 'Punct/Symbols'
    if cp < 0x3000: return 'Arrows/Math/Box'
    if cp < 0x4E00: return 'CJK-Punct/Kana/etc'
    if cp < 0xA000: return 'CJK-Unified'
    if cp < 0xAC00: return 'Yi/HangulCompat'
    if cp < 0xD800: return 'Hangul'
    if cp < 0xE000: return 'Surrogates'
    if cp < 0xF900: return 'PrivateUse'
    if cp < 0x10000: return 'CJK-Compat/Specials'
    return 'SupplementaryPlanes'


def render_tile(ch, path, idx, size=44, W=96, H=96):
    try:
        font = ImageFont.truetype(path, size, index=idx or 0)
        tile = Image.new('L', (W, H), 248)
        d = ImageDraw.Draw(tile)
        bb = d.textbbox((0, 0), ch, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= 0 or th <= 0:
            return None
        if tw > W - 8 or th > H - 8:
            sc = min((W - 8) / tw, (H - 8) / th)
            size2 = max(8, int(size * sc))
            font = ImageFont.truetype(path, size2, index=idx or 0)
            bb = d.textbbox((0, 0), ch, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text(((W - tw) // 2 - bb[0], (H - th) // 2 - bb[1]), ch, font=font, fill=38)
        return tile
    except Exception:
        return None


def quant(feature):
    v = np.asarray(feature, dtype=np.float32)
    n = float(np.linalg.norm(v))
    if n <= 1e-6:
        return None
    m = v / n
    mx = float(np.max(np.abs(m))) or 1.0
    u = np.clip(np.round(m / mx * 255.0), 0, 255).astype(np.uint8)
    if int(u.max()) == 0:
        return None
    return base64.b64encode(u.tobytes()).decode('ascii')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()

    t0 = time.time()
    big = json.load(open(BIG, encoding='utf-8'))
    old_charset = big['charset']
    old_set = set(old_charset)
    cmaps = load_cmaps()
    union = set()
    for _, _, _, cm in cmaps:
        union |= cm

    new_cps = sorted(cp for cp in union if cp not in (0x20,) and keep_cp(cp) and chr(cp) not in old_set)
    print('union printable new chars:', len(new_cps), 'old charset:', len(old_charset))
    if a.limit:
        new_cps = new_cps[:a.limit]

    # 每个字模用的字体：按 FONTS 顺序找第一个覆盖它的
    def pick_font(cp):
        for path, idx, name, cm in cmaps:
            if cp in cm:
                return path, idx, name
        return None

    added_chars, added_cents, failed = [], [], []
    font_used = {}
    for i, cp in enumerate(new_cps):
        ch = chr(cp)
        pf = pick_font(cp)
        if not pf:
            failed.append(cp); continue
        path, idx, name = pf
        tile = render_tile(ch, path, idx)
        if tile is None:
            failed.append(cp); continue
        u = quant(feature_like_frontend(tile, 20))
        if u is None:
            failed.append(cp); continue
        added_chars.append(ch); added_cents.append(u)
        font_used[name] = font_used.get(name, 0) + 1
        if (i + 1) % 5000 == 0:
            print('progress', i + 1, '/', len(new_cps), 'added', len(added_chars), round(time.time() - t0, 1), 's')

    print('rendered prototypes', len(added_chars), 'failed', len(failed), 'fonts used', font_used)
    blocks = {}
    for ch in added_chars:
        b = block_of(ord(ch)); blocks[b] = blocks.get(b, 0) + 1
    print('blocks', dict(sorted(blocks.items(), key=lambda kv: -kv[1])))

    rep = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'old_charset_len': len(old_charset), 'added': len(added_chars), 'failed': len(failed),
        'new_charset_len': len(old_charset) + len(added_chars),
        'fonts_used': font_used, 'blocks': blocks,
        'new_codepoint_range': [hex(ord(added_chars[0])) if added_chars else None,
                                hex(ord(added_chars[-1])) if added_chars else None],
    }
    print(json.dumps(rep, ensure_ascii=False))

    if a.dry_run:
        print('dry-run, not saved'); return

    # 备份
    bak = BIG + '.bak_before_utf8_full'
    if not os.path.isfile(bak):
        shutil.copy2(BIG, bak)
        print('backup ->', bak)

    big['charset'] = old_charset + ''.join(added_chars)
    proto = big['prototypes']
    proto['centroid'] = list(proto.get('centroid', [])) + added_cents
    z = base64.b64encode(bytes(400)).decode('ascii')
    for g in ('sans', 'serif', 'kai'):
        if g in proto.get('by_group', {}):
            proto['by_group'][g] = list(proto['by_group'][g]) + [z] * len(added_chars)
    if isinstance(big.get('weights', {}).get('labels'), int):
        big['weights']['labels'] = len(big['charset'])

    tmp = BIG + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(big, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, BIG)
    with open(EXTRA_TXT, 'w', encoding='utf-8') as f:
        f.write(''.join(added_chars))
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    json.dump(rep, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('SAVED', BIG, 'charset ->', len(big['charset']), 'time', round(time.time() - t0, 1), 's')


if __name__ == '__main__':
    main()
