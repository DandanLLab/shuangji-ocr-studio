#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字体字形 ↔ 高清笔画库 耦合/修复表（V35 高清版）
- 读取 model/stroke_codex.bin（SJS3 8bit/256 格高清笔画库）
- 把每个码点的笔画渲染为 32×32 骨架位图（26/32 内区居中 + 质心对齐）
- 与 model/font_stroke_align_hd.bin 中全部 12 个开源字体家族的 32×32 字体骨架逐字对齐
- 计算 12 家族 F1 对齐分（±1 格容差），选出最佳字体、标记缺失/低分条目
- 低分或缺失条目在运行时回退到耦合字体字形（修复锚点），并输出紧凑耦合表
输出：model/font_stroke_coupling.bin、web/font_stroke_coupling_data.js、reports/font_stroke_coupling_report.json
"""
import os, json, struct, gzip, base64, time
import numpy as np
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 32; BITS = N * N; BYTES = BITS // 8; INNER = 26
REPAIR_THR = 45  # 0..255；低于此分或缺失笔画则用耦合字体字形修复锚点

def load_codex():
    raw = open(os.path.join(ROOT, 'model/stroke_codex.bin'), 'rb').read()
    assert raw[:4] == b'SJS3', 'need SJS3 codex'
    hlen = struct.unpack('<I', raw[4:8])[0]
    header = json.loads(raw[8:8 + hlen].decode('utf-8'))
    body = raw[8 + hlen:]
    out = {}
    for lang in header['languages']:
        p = lang['offset']; chars = lang['chars']
        for ch in chars:
            if ch in out:
                # 仍需跳过该字条字节
                pass
            ns = body[p]; p += 1
            strokes = []
            for _ in range(ns):
                np_ = body[p]; p += 1
                st = []
                for _ in range(np_):
                    st.append((body[p], body[p + 1])); p += 2
                strokes.append(st)
            if ch not in out:
                out[ch] = strokes
    return header, out

def raster_codex(strokes):
    if not strokes: return None
    xs = []; ys = []
    for st in strokes:
        for x, y in st: xs.append(x); ys.append(y)
    if not xs: return None
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    bw = max(1, maxx - minx); bh = max(1, maxy - miny)
    sc = min(INNER / bw, INNER / bh)
    ox = (N - bw * sc) / 2.0; oy = (N - bh * sc) / 2.0
    m = np.zeros((N, N), dtype=bool)
    def plot(x, y):
        ix = int(np.floor((x - minx) * sc + ox)); iy = int(np.floor((y - miny) * sc + oy))
        if 0 <= ix < N and 0 <= iy < N: m[iy, ix] = True
    for st in strokes:
        if not st: continue
        if len(st) == 1: plot(*st[0]); continue
        for i in range(1, len(st)):
            x0, y0 = st[i - 1]; x1, y1 = st[i]
            dx, dy = x1 - x0, y1 - y0
            steps = max(1, int(np.ceil(np.hypot(dx, dy) * sc * 2)))
            for k in range(steps + 1): plot(x0 + dx * k / steps, y0 + dy * k / steps)
    # 质心对齐（与字体骨架表一致）
    yy, xx = np.where(m)
    if len(xx) == 0: return None
    dy = int(round((N - 1) / 2 - yy.mean())); dx = int(round((N - 1) / 2 - xx.mean()))
    if dx or dy: m = ndimage.shift(m.astype(np.uint8), (dy, dx), order=0, mode='constant', cval=0).astype(bool)
    return m

def unpack_masks(raw, fams, C):
    a = np.frombuffer(raw, dtype=np.uint8).reshape(fams, C, BYTES)
    bits = np.unpackbits(a, axis=2, bitorder='little')  # (F,C,1024)
    return bits.reshape(fams, C, N, N).astype(bool)

def main():
    t0 = time.time()
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', '')))
    C = len(charset)
    rep0 = json.load(open(os.path.join(ROOT, 'reports/font_align_hd_report.json'), encoding='utf-8'))
    fams = [f['id'] for f in rep0['families']]
    F = len(fams)
    raw_font = open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin'), 'rb').read()
    font_masks = unpack_masks(raw_font, F, C)
    print('loaded font masks', font_masks.shape, 'elapsed %.1fs' % (time.time() - t0), flush=True)

    header, codex = load_codex()
    print('codex', header['version'], len(codex), 'elapsed %.1fs' % (time.time() - t0), flush=True)

    codex_m = np.zeros((C, N, N), dtype=bool)
    has_codex = np.zeros(C, dtype=bool)
    for ci, ch in enumerate(charset):
        st = codex.get(ch)
        if st:
            m = raster_codex(st)
            if m is not None and m.any():
                codex_m[ci] = m; has_codex[ci] = True
    print('codex raster', int(has_codex.sum()), '/', C, 'elapsed %.1fs' % (time.time() - t0), flush=True)

    # 1 格容差双向 F1（与运行时 32×32 锚点 1.05 格盒式容差同口径）
    kern = np.ones((1, 3, 3), dtype=bool)
    md = ndimage.binary_dilation(codex_m, structure=kern)
    cm_sum = codex_m.reshape(C, -1).sum(axis=1).astype(np.float32)
    scores = np.zeros((F, C), dtype=np.float32)
    for f in range(F):
        fm = font_masks[f]
        fmd = ndimage.binary_dilation(fm, structure=kern)
        fm_sum = fm.reshape(C, -1).sum(axis=1).astype(np.float32)
        # 精确 1 格盒式容差：dilate 用 3×3 只覆盖 chebyshev<=1，等价的盒式 ±1 格
        prec = (codex_m & fmd).reshape(C, -1).sum(axis=1).astype(np.float32) / np.maximum(1, cm_sum)
        rec = (fm & md).reshape(C, -1).sum(axis=1).astype(np.float32) / np.maximum(1, fm_sum)
        den = prec + rec
        f1 = np.where(den > 0, 2 * prec * rec / np.maximum(den, 1e-6), 0.0)
        # 无笔画/无字形置 0（缺失码点字体掩码全 0 时 fm_sum=0 已自然为 0）
        scores[f] = f1
        if (f + 1) % 3 == 0: print('  fam', f + 1, '/', F, 'elapsed %.1fs' % (time.time() - t0), flush=True)

    best_f = np.argmax(scores, axis=0).astype(np.uint8)
    best_s = scores[best_f, np.arange(C)]
    best_q = np.clip(np.round(best_s * 255), 0, 255).astype(np.uint8)
    font_has = font_masks.reshape(F, C, -1).sum(axis=2).max(axis=0) > 0
    # 需要修复 = 笔画缺失 或 对齐分低；只有存在耦合字体字形时才实际回退修复，否则保留原笔画
    needs_fix = (~has_codex) | (best_q < REPAIR_THR)
    repaired = needs_fix & font_has
    no_anchor = needs_fix & (~font_has)
    unresolved = (~has_codex) & (~font_has)
    # 每字 (F+2) 字节：F 个家族分（F 动态=对齐表 families 数）+ 最佳家族索引(1B) + flags(bit0 repaired, bit1 hasCodex, bit2 fontAvailable)
    rec = bytearray()
    q_all = np.clip(np.round(scores * 255), 0, 255).astype(np.uint8)
    for ci in range(C):
        rec.extend(q_all[:, ci].tobytes())
        rec.append(int(best_f[ci]))
        flags = (1 if repaired[ci] else 0) | (2 if has_codex[ci] else 0) | (4 if font_has[ci] else 0)
        rec.append(flags)
    # 二进制文件：magic FSC1 + u32 hlen + header json + records
    hdr = {'format': 'FSC1', 'resolution': N, 'charset_size': C, 'families': fams,
           'bytes_per_char': F + 2, 'repair_threshold': REPAIR_THR, 'charset': charset}
    hb = json.dumps(hdr, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    raw = b'FSC1' + struct.pack('<I', len(hb)) + hb + bytes(rec)
    open(os.path.join(ROOT, 'model/font_stroke_coupling.bin'), 'wb').write(raw)
    gz = gzip.compress(raw, compresslevel=9)
    b64 = base64.b64encode(gz).decode('ascii')
    js = ('/* 字体字形 ↔ 高清笔画库耦合修复表（32×32 · %d 码点 · %d 字体家族 · 每字 F+2B · gzip 懒解码） */\n'
          'window.__SHUANGJI_COUPLING_FAMS__ = %s;\n'
          'window.__SHUANGJI_COUPLING_GZ_B64__ = "%s";\n') % (C, F, json.dumps(fams), b64)
    open(os.path.join(ROOT, 'web/font_stroke_coupling_data.js'), 'w', encoding='utf-8').write(js)

    # 报告
    fam_stats = []
    for f, fid in enumerate(fams):
        fam_stats.append({'id': fid, 'best_count': int((best_f == f).sum()),
                          'mean_score': round(float(scores[f].mean()), 4)})
    low = []
    for ci, ch in enumerate(charset):
        if needs_fix[ci]:
            low.append({'ch': ch, 'cp': ord(ch), 'hasCodex': bool(has_codex[ci]), 'fontAvailable': bool(font_has[ci]),
                        'repaired': bool(repaired[ci]),
                        'bestFam': fams[int(best_f[ci])], 'bestScore': int(best_q[ci]),
                        'reason': 'missing_codex' if not has_codex[ci] else 'low_score'})
    rep = {'format': 'FSC1', 'resolution': N, 'charset_size': C, 'families': F,
           'codex_version': header['version'], 'codex_charset_covered': int(has_codex.sum()),
           'codex_missing': int((~has_codex).sum()),
           'mean_best_score': round(float(best_s.mean()), 4),
           'median_best_score': round(float(np.median(best_s)), 4),
           'repair_threshold': REPAIR_THR, 'repair_candidates': int(needs_fix.sum()),
           'repaired_count': int(repaired.sum()),
           'repaired_missing_codex': int(((~has_codex) & font_has).sum()),
           'repaired_low_score': int((has_codex & (best_q < REPAIR_THR) & font_has).sum()),
           'no_anchor_count': int(no_anchor.sum()),
           'unresolved_missing_codex': int(unresolved.sum()),
           'font_available': int(font_has.sum()),
           'fam_stats': fam_stats,
           'low_examples': low[:80],
           'raw_bytes': len(raw), 'gzip_bytes': len(gz), 'js_chars': len(js),
           'elapsed_sec': round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(ROOT, 'reports/font_stroke_coupling_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('COUPLING DONE', 'mean', rep['mean_best_score'], 'repaired', rep['repaired_count'], 'missing', rep['codex_missing'],
          'raw', len(raw), 'gz', len(gz), 'elapsed', rep['elapsed_sec'], flush=True)

if __name__ == '__main__': main()
