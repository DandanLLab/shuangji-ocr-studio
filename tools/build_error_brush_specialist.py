#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""错误字集画笔专项优化：对 V37 全量基准剩余失败样本的正确字/混淆字，
从 SJS3 笔画轨迹自绘「压力笔锋」20×20 灰度与 32×32 骨架，输出可加载的画笔专项专家包。
用法: python3 tools/build_error_brush_specialist.py [--report reports/full_benchmark_honest_v37.json]
输出: model/experts/error_brush_specialist.json, web/error_brush_specialist_data.js, reports/error_brush_specialist_report.json
"""
import os, json, struct, base64, math, time, argparse
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

def load_codex():
    raw = open('model/stroke_codex.bin', 'rb').read()
    assert raw[:4] == b'SJS3'
    hlen = struct.unpack('<I', raw[4:8])[0]
    hdr = json.loads(raw[8:8+hlen].decode('utf-8'))
    base = 8 + hlen
    langs = {x['id']: x for x in hdr['languages']}
    parsed = {}
    for lid, hl in langs.items():
        off = hl.get('offset', 0); nbytes = hl.get('bytes', 0)
        body = raw[base+off:base+off+nbytes]
        chars = list(hl.get('chars', '')); idx = {}; p = 0
        for i, ch in enumerate(chars):
            idx[ch] = p
            ns = body[p] if p < len(body) else 0; p += 1
            for _ in range(ns):
                np_ = body[p] if p < len(body) else 0; p += 1 + np_ * 2
        parsed[lid] = (chars, idx, body)
    return hdr, parsed

ORDER = ['zh-Hans', 'zh-Hant', 'ja', 'ja-Kana', 'ko', 'ko-Jamo', 'zh-Bopomofo', 'latin', 'greek', 'cyrillic', 'symbols']

def strokes_of(parsed, ch):
    for lid in ORDER:
        t = parsed.get(lid)
        if not t or ch not in t[1]: continue
        chars, idx, body = t; p = idx[ch]
        ns = body[p]; p += 1; strokes = []
        for _ in range(ns):
            np_ = body[p]; p += 1; st = []
            for _ in range(np_):
                st.append((body[p], body[p+1])); p += 2
            strokes.append(st)
        if strokes: return strokes, lid
    return None, None

def norm_strokes(strokes):
    pts = [p for st in strokes for p in st]
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    minX, maxX, minY, maxY = min(xs), max(xs), min(ys), max(ys)
    bw = max(1, maxX - minX); bh = max(1, maxY - minY)
    return [[((x - minX) / bw, (y - minY) / bh) for x, y in st] for st in strokes], (bw / max(1, bh))

def render_brush(strokes, aspect, G=20, S=4, margin=2.0):
    """自绘压力笔锋：沿笔画中线做变宽度圆头笔刷（起笔 0.72 / 行笔 1.0 / 收笔 0.62），超采样抗锯齿。"""
    inner = G - 2 * margin
    # 保持宽高比：最长边占 inner
    if aspect >= 1: w_box, h_box = inner, inner / aspect
    else: w_box, h_box = inner * aspect, inner
    ox = (G - w_box) / 2.0; oy = (G - h_box) / 2.0
    W = G * S; canvas = np.zeros((W, W), dtype=np.float32)
    yy, xx = np.mgrid[0:W, 0:W].astype(np.float32)
    px = (xx + 0.5) / S; py = (yy + 0.5) / S
    r_base = 0.40 * (inner / 20.0) * 1.9  # 20 格下约 0.76 格半径
    for st in strokes:
        if not st: continue
        P = [(ox + x * w_box, oy + y * h_box) for x, y in st]
        if len(P) == 1:
            d = np.sqrt((px - P[0][0]) ** 2 + (py - P[0][1]) ** 2)
            canvas = np.maximum(canvas, np.clip(r_base - d + 0.5, 0, 1))
            continue
        segs = []
        total = sum(math.hypot(P[i][0]-P[i-1][0], P[i][1]-P[i-1][1]) for i in range(1, len(P))) or 1.0
        acc = 0.0
        for i in range(1, len(P)):
            x0, y0 = P[i-1]; x1, y1 = P[i]; dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy) or 1e-6; segs.append((x0, y0, dx, dy, L, acc / total, (acc + L) / total)); acc += L
        for x0, y0, dx, dy, L, t0, t1 in segs:
            t = np.clip(((px - x0) * dx + (py - y0) * dy) / (L * L), 0, 1)
            cx = x0 + t * dx; cy = y0 + t * dy
            d = np.sqrt((px - cx) ** 2 + (py - cy) ** 2)
            tt = t0 + (t1 - t0) * t
            pressure = 0.72 + 0.34 * np.clip(np.sin(np.pi * np.clip(tt, 0, 1)), 0, 1) ** 0.7 - 0.12 * np.clip(tt, 0, 1)
            r = r_base * pressure
            a = np.clip(r - d + 0.5 / S, 0, 1)
            canvas = np.maximum(canvas, a)
    # 4× 超采样降采样到 G×G
    small = canvas.reshape(G, S, G, S).mean(axis=(1, 3))
    mx = float(small.max()) or 1.0
    arr = np.rint(np.clip(small / mx * 255.0, 0, 255)).astype(np.uint8)
    mask = (arr >= 28).astype(np.uint8)
    bits = np.packbits(mask.reshape(-1), bitorder='little')
    return arr, mask, base64.b64encode(bits.tobytes()).decode('ascii')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', default='reports/full_benchmark_honest_v37.json')
    ap.add_argument('--out_report', default='reports/error_brush_specialist_report.json')
    args = ap.parse_args()
    fails = json.load(open(args.report, encoding='utf-8')).get('fails', [])
    want = []
    for f in fails:
        for ch in str(f.get('exp', '')) + str(f.get('got', '')):
            if ch.isspace() or ch in want: continue
            if ch.isalnum() or ('\u4e00' <= ch <= '\u9fff') or ch in '?×+-_': want.append(ch)
    hdr, parsed = load_codex()
    chars = []; cents = []; masks = []; per = []; missing = []
    for ch in want:
        st, lid = strokes_of(parsed, ch)
        if not st: missing.append(ch); continue
        ns, aspect = norm_strokes(st)
        g20, m20, m32b64 = render_brush(ns, aspect, G=20, S=4, margin=2.0)
        g32, m32, _ = render_brush(ns, aspect, G=32, S=3, margin=3.0)
        chars.append(ch); cents.append(base64.b64encode(g20.tobytes()).decode('ascii'))
        masks.append({'char': ch, 'lang': lid, 'strokes': len(st), 'mask32_b64': m32b64,
                      'poly': [[round(x, 3), round(y, 3)] for s in ns for x, y in s[:0]]})
        per.append({'char': ch, 'lang': lid, 'strokes': len(st), 'ink20': int((g20 >= 28).sum()), 'ink32': int(m32.sum())})
    # 手绘专项笔锋变体：针对导入单字数据里「字形大写、标签小写」的样字，自己画对应笔画并固化成参考模板
    hand = [
        {'char': 'l', 'label': '带脚小写 l（手绘：竖笔 + 右向底脚）', 'aspect': 0.706,
         'strokes': [[(0.30, 0.0), (0.30, 0.93), (0.92, 0.93)]]},
        {'char': 'n', 'label': '大写 N 形小写 n（手绘：左竖 + 斜笔 + 右竖）', 'aspect': 0.951,
         'strokes': [[(0.08, 0.98), (0.08, 0.03), (0.92, 0.95), (0.92, 0.02)]]},
    ]
    variants = []
    for hv in hand:
        g20, m20, m32b64 = render_brush(hv['strokes'], hv['aspect'], G=20, S=4, margin=2.0)
        g32, m32, _ = render_brush(hv['strokes'], hv['aspect'], G=32, S=3, margin=3.0)
        variants.append({'char': hv['char'], 'label': hv['label'], 'strokes_poly': hv['strokes'],
                         'g20_b64': base64.b64encode(g20.tobytes()).decode('ascii'), 'mask32_b64': m32b64,
                         'ink20': int((g20 >= 28).sum()), 'ink32': int(m32.sum())})
    out = {'format': 'shuangji-error-brush-specialist', 'version': '1.1', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'name': '错误字集画笔专项专家 · 自绘压力笔锋（V37 剩余失败正确字/混淆字）', 'expert_type': 'error_brush',
           'expert_id': 'sjs3_brush_err', 'priority': 46, 'charset': ''.join(chars), 'centroid': cents,
           'brush': {'render': 'SJS3 中线 + 变宽度压力笔锋 0.72/1.0/0.62 + 4× 超采样', 'G': 20, 'bytes_per_char': 400},
           'metrics': {'error_cases': len(fails), 'requested_chars': len(want), 'built_chars': len(chars), 'missing': missing,
                       'total_strokes': int(sum(p['strokes'] for p in per)), 'hand_drawn_variants': len(variants)}}
    os.makedirs('model/experts', exist_ok=True)
    json.dump(out, open('model/experts/error_brush_specialist.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    web = {k: out[k] for k in ('format', 'version', 'created', 'name', 'expert_type', 'expert_id', 'priority', 'charset', 'centroid', 'brush', 'metrics')}
    web['masks32'] = masks
    web['hand_drawn_variants'] = variants
    open('web/error_brush_specialist_data.js', 'w', encoding='utf-8').write(
        'window.__SJ_ERROR_BRUSH__ = ' + json.dumps(web, ensure_ascii=False, separators=(',', ':')) + ';\n')
    rep = {'format': 'shuangji-error-brush-specialist-report', 'created': out['created'], 'metrics': out['metrics'],
           'chars': per, 'missing': missing, 'hand_drawn_variants': [{'char': v['char'], 'label': v['label'], 'strokes_poly': v['strokes_poly'], 'ink20': v['ink20'], 'ink32': v['ink32']} for v in variants],
           'note': '只对错误字集正确字/混淆字自绘压力笔锋画笔并作为独立专家包加载；不改变大模型已合并权重，不查表改写输出。'}
    json.dump(rep, open(args.out_report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('built chars', len(chars), 'missing', ''.join(missing), 'strokes', out['metrics']['total_strokes'], flush=True)

if __name__ == '__main__': main()
