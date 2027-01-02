#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""横线/横画字符专项专家训练（同源 20×20 特征）。

覆盖用户点名的 `- _ — —— =`（等号）以及同类横线符号与汉字 一/二/三/亖：
只从包内字体的 cmap 真实覆盖字符生成多字体多字号 20×20 原型，输出独立专家 JSON
（可继续用 register_expert.py add 并入统一大模型 prototypes.extra，不改其它专家）。
用法：python3 tools/train_horizontal_line_expert.py [--out model/experts/horizontal_line_expert.json]
"""
import os, sys, json, glob, time, base64, argparse
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_small_font_expert import feat_from_glyph
try:
    from fontTools.ttLib import TTFont
except Exception:
    TTFont = None

NAME = '横线字符专项专家 · 一二三亖/破折号/下划线/连字符（多字体多字号同源特征）'
CHARS = ['-', '_', '=', '‐', '‑', '‒', '–', '—', '―', '−', '﹣', '－', '＿', '‾', '一', '二', '三', '亖']
SIZES = [18, 20, 22, 24, 26, 28, 32, 36, 42, 48, 56, 64]
FONT_GLOBS = ['dataset/fonts/**/*.ttf', 'dataset/fonts_noto/**/*.ttf', 'dataset/fonts_harmonyos/**/*.ttf',
              '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', '/usr/share/fonts/truetype/arphic-gbsn00lp/gbsn00lp.ttf']

def font_cmap(fp):
    if TTFont is None: return None
    try:
        return set((TTFont(fp, fontNumber=0).getBestCmap() or {}).keys())
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='model/experts/horizontal_line_expert.json')
    ap.add_argument('--report', default='reports/horizontal_line_expert_report.json')
    args = ap.parse_args()
    fonts = sorted(set(f for g in FONT_GLOBS for f in glob.glob(g, recursive=True)))
    chars, cents = [], []
    per_char = {c: 0 for c in CHARS}
    per_font = {}
    t0 = time.time()
    for fp in fonts:
        cm = font_cmap(fp)
        rel = os.path.relpath(fp, ROOT)
        cnt = 0
        for ch in CHARS:
            if cm is not None and ord(ch) not in cm:
                continue
            for sz in SIZES:
                v = feat_from_glyph(ch, fp, sz)
                if v is None: continue
                v = np.asarray(v, dtype=np.float32)
                nm = float(np.max(np.abs(v))) + 1e-9
                q = np.clip(np.round(v / nm * 255.0), 0, 255).astype(np.uint8)
                if int(q.max()) == 0: continue
                chars.append(ch); cents.append(base64.b64encode(q.tobytes()).decode('ascii'))
                per_char[ch] += 1; cnt += 1
        per_font[rel] = cnt
    if not chars: raise SystemExit('未生成任何原型：请检查字体与字符覆盖')
    out = {
        'name': NAME,
        'expert_type': 'horizontal_line',
        'expert_id': 'horizontal-line-v1',
        'priority': 58,
        'charset': ''.join(chars),
        'centroid': cents,
        'fonts': per_font,
        'sizes': SIZES,
        'same_source_feature': True,
        'feature': {'width': 20, 'height': 20, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True},
        'metrics': {'chars': len(CHARS), 'prototypes': len(chars), 'fonts': sum(1 for v in per_font.values() if v), 'per_char': per_char},
        'note': '横线/横画字符专项（含等于号 = 与一/二/三/亖/-/_/—）：只增加/替换本专家，不改其它专家与识别主规则；含 clean 无噪点渲染同源特征',
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    rep = {'format': 'shuangji-horizontal-line-expert', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'out': args.out, 'prototypes': len(chars), 'chars': len(CHARS), 'fonts': len(fonts),
           'per_char': per_char, 'per_font': per_font, 'elapsed_s': round(time.time() - t0, 1)}
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('saved', args.out, 'prototypes', len(chars), 'chars', len(CHARS), 'fonts', len(fonts), 'elapsed', round(time.time()-t0,1), flush=True)
    print('per_char', per_char, flush=True)

if __name__ == '__main__':
    main()
