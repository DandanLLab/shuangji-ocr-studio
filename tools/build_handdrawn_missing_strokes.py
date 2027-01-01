#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""缺失字符集手绘笔画构建：对已安装字符集里 SJS3 没有笔画数据的 124 个字符（全角数字/字母、中文标点、数学与图形符号），
从本地开源字体（优先 LXGW WenKai / Noto Sans CJK / HarmonyOS / MiSans / DejaVu）检索覆盖字形，
描摹骨架并生成「手绘压力笔锋」20×20 模板、20×20 骨架和笔迹折线，输出独立专家包与前端数据。
用法: python3 tools/build_handdrawn_missing_strokes.py
输出: model/experts/handdrawn_missing_stroke_expert.json, web/handdrawn_stroke_data.js, reports/handdrawn_missing_stroke_report.json
"""
import os, sys, json, struct, base64, glob, time, importlib.util
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
spec = importlib.util.spec_from_file_location('bfa', 'tools/build_font_stroke_align.py')
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
spec2 = importlib.util.spec_from_file_location('bb', 'tools/build_error_brush_specialist.py')
BB = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(BB)

def sjs3_covered():
    raw = open('model/stroke_codex.bin', 'rb').read(); hl = struct.unpack('<I', raw[4:8])[0]
    hdr = json.loads(raw[8:8+hl].decode('utf-8')); s = set()
    for x in hdr['languages']: s.update(x.get('chars', ''))
    return s

def font_candidates():
    pri = [
        ('dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 'LXGW WenKai / OFL-1.1'),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 'Noto Sans CJK / OFL-1.1'),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 'Noto Sans CJK / OFL-1.1'),
        ('dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 'HarmonyOS Sans / OFL-1.1'),
        ('dataset/fonts/public_extra/MiSans-Regular.ttf', 'MiSans / OFL-1.1'),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'DejaVu Sans / Bitstream Vera'),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'DejaVu Sans Bold / Bitstream Vera'),
        ('/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf', 'Noto Sans Symbols2 / OFL-1.1'),
        ('/usr/share/fonts/truetype/noto/NotoSansSymbols-Regular.ttf', 'Noto Sans Symbols / OFL-1.1'),
    ]
    out = []
    for p, lic in pri:
        if not os.path.isfile(p): continue
        if p.lower().endswith('.ttc'):
            try:
                col = TTCollection(p)
                for i, ft in enumerate(col.fonts[:4]):
                    out.append((p, i, lic, set((ft.getBestCmap() or {}).keys())))
            except Exception: pass
        else:
            try:
                ft = TTFont(p, lazy=True); out.append((p, 0, lic, set((ft.getBestCmap() or {}).keys())))
            except Exception: pass
    # 项目其它开源字体兜底
    for p in sorted(glob.glob('dataset/fonts/**/*.ttf', recursive=True)):
        if any(p == x[0] for x in out) or not os.path.isfile(p): continue
        try:
            ft = TTFont(p, lazy=True); out.append((p, 0, '项目随包开源字体', set((ft.getBestCmap() or {}).keys())))
        except Exception: pass
    return out

def trace_skeleton(mask):
    """把 20×20 骨架像素按 8 邻接追踪成笔迹折线（归一化 0..1）。"""
    pts = {(int(x), int(y)) for y, x in zip(*np.where(mask))}
    def nbrs(p):
        x, y = p; return [(x+dx, y+dy) for dy in (-1,0,1) for dx in (-1,0,1) if (dx or dy) and (x+dx, y+dy) in pts]
    deg = {p: len(nbrs(p)) for p in pts}
    starts = [p for p in sorted(pts, key=lambda q: (deg[q] != 1, q[1], q[0])) if deg[p] == 1] + [p for p in sorted(pts, key=lambda q: (q[1], q[0])) if deg[p] > 2] + [p for p in sorted(pts, key=lambda q: (q[1], q[0]))]
    used = set(); paths = []
    for s in starts:
        if s in used: continue
        cur = s; path = [s]; used.add(s)
        while True:
            cand = [q for q in nbrs(cur) if q not in used]
            if not cand: break
            cand.sort(key=lambda q: (abs(q[0]-cur[0])+abs(q[1]-cur[1]), q[1], q[0]))
            nxt = cand[0]; path.append(nxt); used.add(nxt); cur = nxt
        if len(path) >= 1: paths.append([(x / 19.0, y / 19.0) for x, y in path])
    return paths

def main():
    covered = sjs3_covered()
    chars = json.load(open('model/big_model.json', encoding='utf-8'))['charset']
    missing = [c for c in chars if c not in covered]
    cands = font_candidates()
    rows = []; cent = []; hand = []; skels = []; font_used = {}; unresolved = []
    for ch in missing:
        cp = ord(ch); pick = None
        for p, idx, lic, cm in cands:
            if cp in cm: pick = (p, idx, lic); break
        if not pick:
            unresolved.append(ch); continue
        p, idx, lic = pick
        try:
            font = ImageFont.truetype(p, 110, index=idx)
            af = B.area_feature(font, ch)
            mk = B.mask_of(font, ch)
        except Exception:
            unresolved.append(ch); continue
        if af is None: unresolved.append(ch); continue
        grid, mx = af
        g20 = np.rint(np.clip(grid / max(1e-6, mx) * 255.0, 0, 255)).astype(np.uint8)
        if mk is None: mk = np.zeros((20, 20), dtype=bool)
        paths = trace_skeleton(mk)
        ys, xs = np.where(mk)
        if len(xs) > 0:
            asp = max(1, int(xs.max() - xs.min() + 1)) / max(1, int(ys.max() - ys.min() + 1))
        else: asp = 1.0
        if paths:
            hg, _, _ = BB.render_brush(paths, asp, G=20, S=4, margin=2.0)
        else:
            hg = g20.copy()
        fonts_name = os.path.basename(p) + (f'#{idx}' if idx else '')
        font_used[fonts_name] = font_used.get(fonts_name, 0) + 1
        rows.append(ch); cent.append(base64.b64encode(g20.tobytes()).decode('ascii'))
        hand.append(base64.b64encode(hg.tobytes()).decode('ascii'))
        skels.append({'char': ch, 'font': fonts_name, 'license': lic, 'codepoint': f'U+{cp:04X}',
                      'strokes': len(paths), 'skeleton20_b64': base64.b64encode(np.packbits(mk.reshape(-1), bitorder='little').tobytes()).decode('ascii'),
                      'paths': [[[round(x, 3), round(y, 3)] for x, y in path] for path in paths[:16]]})
    created = time.strftime('%Y-%m-%d %H:%M:%S')
    meta = {'format': 'shuangji-handdrawn-stroke-pack', 'version': '1.0', 'created': created,
            'name': '缺失字符集手绘笔画专家 · 开源字体骨架描摹 + 压力笔锋', 'expert_type': 'handdrawn_stroke',
            'expert_id': 'handdrawn_missing_124', 'priority': 44, 'charset': ''.join(rows),
            'centroid': cent, 'handdrawn_centroid': hand,
            'metrics': {'installed_charset': len(chars), 'sjs3_covered': len(chars) - len(missing), 'missing': len(missing),
                        'built': len(rows), 'unresolved': len(unresolved), 'fonts_used': font_used,
                        'total_traced_strokes': int(sum(r['strokes'] for r in skels))}}
    os.makedirs('model/experts', exist_ok=True)
    json.dump(meta, open('model/experts/handdrawn_missing_stroke_expert.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    web = dict(meta); web['strokes'] = skels; web['unresolved'] = unresolved
    open('web/handdrawn_stroke_data.js', 'w', encoding='utf-8').write(
        'window.__SJ_HANDDRAWN_STROKE__ = ' + json.dumps(web, ensure_ascii=False, separators=(',', ':')) + ';\n')
    rep = {'format': 'shuangji-handdrawn-stroke-report', 'created': created, 'metrics': meta['metrics'],
           'unresolved': unresolved, 'rows': [{k: s[k] for k in ('char','font','license','codepoint','strokes')} for s in skels],
           'note': '缺失 124 字（全角数字/字母、中文标点、符号）从本地开源字体检索覆盖，骨架细化后追踪为笔迹折线，再用压力笔锋重绘；所有来源与许可写入报告。'}
    json.dump(rep, open('reports/handdrawn_missing_stroke_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('missing', len(missing), 'built', len(rows), 'unresolved', ''.join(unresolved), 'strokes', meta['metrics']['total_traced_strokes'], 'fonts', font_used, flush=True)

if __name__ == '__main__': main()
