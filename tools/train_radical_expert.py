#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部首专项专家训练（低权重特殊专家，同源 20×20 特征 + 每字几何画像）。

覆盖：CJK 部首补充 U+2E80–2EF3、康熙部首 U+2F00–2FD5、CJK 笔画 U+31C0–31EF、
常见基础部首字符（丨丿亅丶亻氵扌…）以及竖线中英混合混淆组（| l 1 I i Ⅰ 等）。
只生成独立专家 JSON；运行时按 expert_type=radical_specialist 低权重计分，且由几何画像门禁防止覆盖整字。
"""
import os, sys, glob, json, time, base64, argparse, unicodedata
import numpy as np
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_small_font_expert import feat_from_glyph
try:
    from fontTools.ttLib import TTFont
except Exception:
    TTFont = None

NAME = '部首专项专家 · 康熙/部首补充/CJK笔画与竖线中英混合（低权重同源特征）'
BASIC_RADICALS = '丨丿亅丶乀乁乙亅亠亻彳氵扌忄纟钅饣讠衤礻灬冫刂卩阝廴辶冖宀广疒'
VERT_LOOKALIKES = '|l1IiⅠ∣｜ǀㄧ'
SIZES = [20, 24, 32, 48, 64]
PREFERRED_FONTS = [
    'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf',
    '/usr/share/fonts/truetype/unifont/unifont.ttf',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/arphic/uming.ttc',
    '/usr/share/fonts/truetype/arphic/ukai.ttc',
    '/usr/share/fonts/opentype/ipaexfont-gothic/ipaexg.ttf',
    'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf',
    'dataset/fonts/public_extra/MiSans-Regular.ttf',
]
FONT_GLOBS = ['dataset/fonts/**/*.ttf', 'dataset/fonts/**/*.otf', 'dataset/fonts_noto/**/*.ttf',
              'dataset/fonts_harmonyos/**/*.ttf', '/usr/share/fonts/**/*.ttf', '/usr/share/fonts/**/*.ttc', '/usr/share/fonts/**/*.otf']

def is_assigned(ch):
    return unicodedata.category(ch) != 'Cn'

def build_charset():
    chars = []
    for lo, hi in [(0x2E80, 0x2EF3), (0x2F00, 0x2FD5), (0x31C0, 0x31EF)]:
        for cp in range(lo, hi + 1):
            ch = chr(cp)
            if is_assigned(ch): chars.append(ch)
    for ch in BASIC_RADICALS + VERT_LOOKALIKES:
        if ch not in chars: chars.append(ch)
    return chars

def font_cmap(fp):
    if TTFont is None: return None
    try: return set((TTFont(fp, fontNumber=0).getBestCmap() or {}).keys())
    except Exception: return None

def pick_fonts(chars):
    all_fonts = sorted(set(f for g in FONT_GLOBS for f in glob.glob(g, recursive=True)))
    cand = []
    want = set(ord(c) for c in chars)
    for fp in all_fonts:
        cm = font_cmap(fp)
        if cm is None: continue
        cov = len(want & cm)
        if cov >= 60: cand.append((cov, fp))
    cand.sort(key=lambda x: (-x[0], x[1]))
    picked = []
    for fp in PREFERRED_FONTS:
        if os.path.exists(fp) and fp not in picked:
            picked.append(fp)
    # 补充覆盖度最高但尚未选入的字体（最多到 10 个，保证全部部首都有覆盖）
    for cov, fp in cand:
        if len(picked) >= 10: break
        if fp not in picked: picked.append(fp)
    return picked

def glyph_geom(ch, fp, size):
    try:
        im = Image.new('L', (size * 3, size * 3), 255)
        f = ImageFont.truetype(fp, size)
        ImageDraw.Draw(im).text((size // 2, size // 2), ch, font=f, fill=0)
        a = 255.0 - np.asarray(im, dtype=np.float32)
        ys, xs = np.where(a > 20)
        if len(xs) == 0: return None
        w = int(xs.max() - xs.min() + 1); h = int(ys.max() - ys.min() + 1)
        area = float(w * h); ink = float((a > 20).sum())
        return {'aspect': w / max(1, h), 'hRatio': h / float(size), 'wRatio': w / float(size),
                'density': ink / max(1.0, area), 'areaRatio': ink / float(size * size)}
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='model/experts/radical_expert.json')
    ap.add_argument('--report', default='reports/radical_expert_report.json')
    ap.add_argument('--sizes', default=','.join(str(x) for x in SIZES))
    args = ap.parse_args()
    sizes = [int(x) for x in args.sizes.split(',') if x.strip()]
    chars_all = build_charset()
    fonts = pick_fonts(chars_all)
    print('target chars', len(chars_all), 'fonts', len(fonts), flush=True)
    proto_chars, cents = [], []
    per_char = {c: 0 for c in chars_all}; per_font = {}; geom_raw = {}; covered_chars = set()
    t0 = time.time()
    for fp in fonts:
        cm = font_cmap(fp); rel = os.path.relpath(fp, ROOT); cnt = 0
        for ch in chars_all:
            if cm is not None and ord(ch) not in cm: continue
            for sz in sizes:
                v = feat_from_glyph(ch, fp, sz)
                if v is None: continue
                v = np.asarray(v, dtype=np.float32)
                nm = float(np.max(np.abs(v))) + 1e-9
                q = np.clip(np.round(v / nm * 255.0), 0, 255).astype(np.uint8)
                if int(q.max()) == 0: continue
                proto_chars.append(ch); cents.append(base64.b64encode(q.tobytes()).decode('ascii'))
                per_char[ch] += 1; cnt += 1; covered_chars.add(ch)
                g = glyph_geom(ch, fp, sz)
                if g: geom_raw.setdefault(ch, []).append(g)
        per_font[rel] = cnt
        print('font', rel, 'covered prototypes', cnt, 'elapsed', round(time.time()-t0,1), flush=True)
    if not proto_chars: raise SystemExit('未生成任何部首原型')
    geom_profiles = {}
    for ch, gs in geom_raw.items():
        def rng(k):
            vs = sorted(g[k] for g in gs)
            return [round(vs[0], 4), round(vs[len(vs) // 2], 4), round(vs[-1], 4)]
        geom_profiles[ch] = {'aspect': rng('aspect'), 'hRatio': rng('hRatio'), 'wRatio': rng('wRatio'),
                             'density': rng('density'), 'areaRatio': rng('areaRatio'), 'n': len(gs)}
    out = {
        'name': NAME, 'expert_type': 'radical_specialist', 'expert_id': 'radical-specialist-v1', 'priority': 35,
        'weight': 0.88,
        'charset': ''.join(proto_chars), 'centroid': cents,
        'fonts': per_font, 'sizes': sizes,
        'same_source_feature': True,
        'feature': {'width': 20, 'height': 20, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True},
        'geom_profiles': geom_profiles,
        'metrics': {'prototypes': len(proto_chars), 'target_chars': len(chars_all), 'covered_chars': len(covered_chars),
                    'uncovered_chars': ''.join(c for c in chars_all if c not in covered_chars),
                    'fonts': sum(1 for v in per_font.values() if v), 'per_char': per_char,
                    'vertical_lookalikes': VERT_LOOKALIKES, 'basic_radicals': BASIC_RADICALS},
        'note': '部首低权重专项专家：特殊情况下才由几何画像+低权重计分生效，不覆盖普通整字；覆盖康熙部首/部首补充/CJK笔画/基础部首/竖线中英混合混淆组',
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    # 同时把轻量几何画像写进 runtime_logic，供前端低权重+几何门禁读取（运行时包/量化包都带 runtime_logic）
    rl_path = os.path.join(ROOT, 'model/runtime_logic.json')
    rl = json.load(open(rl_path, encoding='utf-8'))
    rl['radical_expert'] = {
        'enabled': True, 'expert_type': 'radical_specialist', 'score_weight': 0.88,
        'radical_only_ranges': [[0x2E80, 0x2EFF], [0x2F00, 0x2FD5], [0x31C0, 0x31EF]],
        'protect_whole_char': True,
        'geometry_guard': {'enabled': True, 'aspect_tolerance_lo': 0.45, 'aspect_tolerance_hi': 1.8,
                           'require_both_geom': False, 'min_samples': 1,
                           'note': '候选只在部首块/笔画块时启用画像门禁；整字候选一律不因部首专家提升'},
        'geom_profiles': geom_profiles,
        'vertical_lookalikes': VERT_LOOKALIKES,
        'note': '低权重部首专项专家：权重只作用于 radical_specialist 专家原型；整字优先保护，例外是输入字形本身就是部首/竖线类字符',
    }
    json.dump(rl, open(rl_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    rep = {'format': 'shuangji-radical-expert', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'out': args.out, 'prototypes': len(proto_chars), 'target_chars': len(chars_all),
           'covered_chars': len(covered_chars), 'uncovered_chars': ''.join(c for c in chars_all if c not in covered_chars),
           'fonts': per_font, 'sizes': sizes, 'elapsed_s': round(time.time()-t0, 1)}
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('saved', args.out, 'prototypes', len(proto_chars), 'covered', len(covered_chars), '/', len(chars_all), 'elapsed', round(time.time()-t0,1), flush=True)

if __name__ == '__main__': main()
