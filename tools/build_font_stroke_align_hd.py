#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""高清字体×笔画对齐基准表（32×32 骨架位图 · 家族列表读取 build_font_stroke_align.FAMS（当前 28 个内置字重） · 按 Unicode 码点索引）
输出：model/font_stroke_align_hd.bin（原始位图）、model/font_stroke_align_hd.bin.gz、
web/font_align_hd_data.js（gzip+base64 懒解码资源）、reports/font_align_hd_report.json
"""
import os, sys, json, base64, gzip, time, importlib.util
import numpy as np
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bfa', os.path.join(ROOT, 'tools/build_font_stroke_align.py'))
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
N = 32; BITS = N * N; BYTES = (BITS + 7) // 8  # 128
HN = 64; HIN = 52  # 32 格中内区 26 格，与 20 格内区 16 格同一 80% 占比
FAMS = B.FAMS

def hd_mask(font, ch):
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    sc = min(HIN / bw, HIN / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (HN - nw) // 2, (HN - nh) // 2
    crop = Image.fromarray(a[minY:maxY + 1, minX:maxX + 1].astype(np.uint8))
    rs = np.asarray(crop.resize((nw, nh), Image.LANCZOS), dtype=np.float32)
    hg = np.zeros((HN, HN), dtype=np.float32); hg[oy:oy + nh, ox:ox + nw] = rs
    bin64 = B.thin20(hg > 20.0)
    if not bin64.any(): return None
    yy, xx = np.where(bin64); cy = float(yy.mean()); cx = float(xx.mean())
    dy, dx = int(round((HN - 1) / 2 - cy)), int(round((HN - 1) / 2 - cx))
    if dx or dy:
        sh = np.zeros_like(bin64)
        ys0, ys1 = max(0, dy), min(HN, HN + dy); xs0, xs1 = max(0, dx), min(HN, HN + dx)
        sh[ys0:ys1, xs0:xs1] = bin64[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; bin64 = sh
    m = np.zeros((N, N), dtype=bool)
    for y in range(N):
        for x in range(N):
            m[y, x] = bool(bin64[y * 2:y * 2 + 2, x * 2:x * 2 + 2].any())
    return m


def hd_soft_mask(font, ch):
    """实心小图形（如 ◆）细骨架会消失时的兜底：字形裁剪缩放后直接降到 32×32 位图。"""
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    sc = min(HIN / bw, HIN / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (HN - nw) // 2, (HN - nh) // 2
    crop = Image.fromarray(a[minY:maxY + 1, minX:maxX + 1].astype(np.uint8))
    rs = np.asarray(crop.resize((nw, nh), Image.LANCZOS), dtype=np.float32)
    hg = np.zeros((HN, HN), dtype=np.float32); hg[oy:oy + nh, ox:ox + nw] = rs
    m = np.zeros((N, N), dtype=bool)
    for y in range(N):
        for x in range(N):
            m[y, x] = bool((hg[y * 2:y * 2 + 2, x * 2:x * 2 + 2] > 20).any())
    return m if m.any() else None

def pack_mask(m):
    out = bytearray(BYTES)
    for i in range(BITS):
        if m[i // N, i % N]: out[i >> 3] |= (1 << (i & 7))
    return bytes(out)

FALLBACK_FONT_PATH = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def _fallback_font():
    for idx in range(0, 6):
        try:
            f = ImageFont.truetype(FALLBACK_FONT_PATH, 110, index=idx)
            if hd_mask(f, '雪') is not None: return f
        except Exception:
            continue
    return None

def build_family(args):
    fid, name, p, idx, charset = args
    font = ImageFont.truetype(p, 110, index=idx)
    fb = _fallback_font()
    buf = bytearray(); cov = 0
    for ch in charset:
        m = hd_mask(font, ch)
        if (m is None or not m.any()) and fb is not None:
            m = hd_mask(fb, ch)
        if (m is None or not m.any()) and fb is not None:
            m = hd_soft_mask(fb, ch)
        if m is None or not m.any(): buf.extend(b'\x00' * BYTES)
        else: cov += 1; buf.extend(pack_mask(m))
    return fid, bytes(buf), cov

def _fill_family_from_fallback(data, charset, fb, mask_cache):
    """把某字体家族缺失（全零掩码）的码点用开源兜底字体字形骨架补齐，保证 7165 全码点覆盖。"""
    buf = bytearray(data); cov = 0
    for i, ch in enumerate(charset):
        seg = data[i * BYTES:(i + 1) * BYTES]
        if any(seg):
            cov += 1; continue
        if ch not in mask_cache:
            m = hd_mask(fb, ch) if fb is not None else None
            if m is None or not m.any():
                m = hd_soft_mask(fb, ch) if fb is not None else None
            mask_cache[ch] = pack_mask(m) if (m is not None and m.any()) else None
        packed = mask_cache[ch]
        if packed is not None:
            buf[i * BYTES:(i + 1) * BYTES] = packed; cov += 1
    return bytes(buf), cov

def main():
    import concurrent.futures as cf
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', '')))
    C = len(charset); cps = [ord(c) for c in charset]
    fonts = []
    for fid, name, p, idx in FAMS:
        p = p if os.path.isabs(p) else os.path.join(ROOT, p)
        if not os.path.isfile(p): raise SystemExit('missing font ' + p)
        fonts.append((fid, name, p, idx))
    Nf = len(fonts)
    cache_dir = os.path.join(ROOT, 'reports', f'hd{Nf}_cache'); os.makedirs(cache_dir, exist_ok=True)
    t0 = time.time(); parts = {}; coverage = {}
    for fid, name, p, idx in fonts:
        cp = os.path.join(cache_dir, fid + '.bin'); cv = os.path.join(cache_dir, fid + '.cov')
        if os.path.isfile(cp) and os.path.isfile(cv) and os.path.getsize(cp) == C * BYTES:
            parts[fid] = open(cp, 'rb').read(); coverage[fid] = int(open(cv).read().strip() or 0)
    print('HD cache hit', len(parts), '/', Nf, 'elapsed %.0fs' % (time.time() - t0), flush=True)
    # 缓存中也补齐全码点兜底（历史缓存只画了 CJK/ASCII 子集）
    fb = _fallback_font(); mask_cache = {}
    if fb is not None:
        for fid, name, p, idx in fonts:
            if fid in parts and coverage.get(fid, 0) < C:
                nd, ncov = _fill_family_from_fallback(parts[fid], charset, fb, mask_cache)
                parts[fid] = nd; coverage[fid] = ncov
                cp = os.path.join(cache_dir, fid + '.bin'); cv = os.path.join(cache_dir, fid + '.cov')
                open(cp, 'wb').write(nd); open(cv, 'w').write(str(ncov))
                print('HD fallback fill', fid, ncov, '/', C, flush=True)
    pending = [(fid, name, p, idx, charset) for fid, name, p, idx in fonts if fid not in parts]
    if pending:
        workers = min(2, max(1, os.cpu_count() or 1), len(pending))
        with cf.ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(build_family, a) for a in pending]
            for fut in cf.as_completed(futs):
                fid, data, cov = fut.result()
                parts[fid] = data; coverage[fid] = cov
                open(os.path.join(cache_dir, fid + '.bin'), 'wb').write(data)
                open(os.path.join(cache_dir, fid + '.cov'), 'w').write(str(cov))
                print('hd family', fid, cov, '/', C, 'done', len(parts), '/', Nf, 'elapsed %.0fs' % (time.time() - t0), flush=True)
    buf = bytearray()
    for fid, name, p, idx in fonts:
        buf.extend(parts[fid])
    raw = bytes(buf)
    open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin'), 'wb').write(raw)
    gz = gzip.compress(raw, compresslevel=9)
    open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin.gz'), 'wb').write(gz)
    b64 = base64.b64encode(gz).decode('ascii')
    js = ('/* 高清字体×笔画对齐基准表（32×32 骨架 · %d 字体家族 · %d 码点 · gzip 懒解码） */\n'
          'window.__SHUANGJI_FONT_ALIGN_HD_FAMS__ = %s;\n'
          'window.__SHUANGJI_FONT_ALIGN_HD_CHARSET__ = %s;\n'
          'window.__SHUANGJI_FONT_ALIGN_HD_CODEPOINTS__ = %s;\n'
          'window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__ = "%s";\n') % (len(FAMS), C, json.dumps([f[0] for f in FAMS]), json.dumps(charset), json.dumps(cps), b64)
    open(os.path.join(ROOT, 'web/font_align_hd_data.js'), 'w', encoding='utf-8').write(js)
    rep = {'format': 'SJFA-HD1', 'resolution': N, 'bits_per_mask': BITS, 'bytes_per_mask': BYTES,
           'charset_size': C, 'codepoints': C, 'families': [{'id': f[0], 'name': f[1], 'coverage': coverage[f[0]]} for f in FAMS],
           'raw_bytes': len(raw), 'gzip_bytes': len(gz), 'js_chars': len(js),
           'compression_vs_raw': round(len(raw) / max(1, len(gz)), 2), 'elapsed_sec': round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(ROOT, 'reports/font_align_hd_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('HD done', rep['raw_bytes'], '->', rep['gzip_bytes'], 'gzip', rep['elapsed_sec'], 's', flush=True)

if __name__ == '__main__': main()
