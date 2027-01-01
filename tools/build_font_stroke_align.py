#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字体×笔画对齐基准表：
把 8 个内置字体家族的每个字，用与前端一致的 20×20 归一化几何做「面积采样」，
二值化并细化成骨架，按家族打包成紧凑位图。
运行时与输入骨架做双向倒角距离 + 投影余弦，给单字精排提供字体级笔画对齐分。
输出：model/font_stroke_align.bin、web/font_align_data.js、reports/font_align_report.json
"""
import os, sys, json, base64, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 20; INNER = 16; BITS = N * N; BYTES = (BITS + 7) // 8  # 50
FAMS = [
    ('harmonyos', 'HarmonyOS Sans SC', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0),
    ('notosans', 'Noto Sans SC', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
    ('notoserif', 'Noto Serif SC', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2),
    ('ukai', 'AR PL UKai CN', '/usr/share/fonts/truetype/arphic/ukai.ttc', 0),
    ('misans', 'MiSans', 'dataset/fonts/public_extra/MiSans-Regular.ttf', 0),
    ('lxgw', 'LXGW WenKai', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
    ('smiley', 'Smiley Sans', 'dataset/fonts/public_extra/SmileySans-Oblique.ttf', 0),
    ('zcool', 'ZCOOL XiaoWei', 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf', 0),
    ('wqyzenhei', 'WenQuanYi Zen Hei', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', 0),
    ('droidsans', 'Droid Sans Fallback', '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', 0),
    ('uming', 'AR PL UMing CN', '/usr/share/fonts/truetype/arphic/uming.ttc', 0),
    ('gkai', 'AR PL KaitiM GB', '/usr/share/fonts/truetype/arphic-gkai00mp/gkai00mp.ttf', 0),
    # V36：补齐内置 24 套基准字体的全部字重，避免仅 Regular 参与高清对齐导致 Thin/Bold/Oblique 锚点偏移
    ('harmonyos_thin', 'HarmonyOS Sans SC Thin', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Thin.ttf', 0),
    ('harmonyos_light', 'HarmonyOS Sans SC Light', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Light.ttf', 0),
    ('harmonyos_medium', 'HarmonyOS Sans SC Medium', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Medium.ttf', 0),
    ('harmonyos_semibold', 'HarmonyOS Sans SC Semibold', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Semibold.ttf', 0),
    ('harmonyos_bold', 'HarmonyOS Sans SC Bold', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf', 0),
    ('harmonyos_black', 'HarmonyOS Sans SC Black', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Black.ttf', 0),
    ('notosans_bold', 'Noto Sans SC Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2),
    ('misans_thin', 'MiSans Thin', 'dataset/fonts/public_extra/MiSans-Thin.ttf', 0),
    ('misans_extralight', 'MiSans ExtraLight', 'dataset/fonts/public_extra/MiSans-ExtraLight.ttf', 0),
    ('misans_light', 'MiSans Light', 'dataset/fonts/public_extra/MiSans-Light.ttf', 0),
    ('misans_normal', 'MiSans Normal', 'dataset/fonts/public_extra/MiSans-Normal.ttf', 0),
    ('misans_medium', 'MiSans Medium', 'dataset/fonts/public_extra/MiSans-Medium.ttf', 0),
    ('misans_semibold', 'MiSans Semibold', 'dataset/fonts/public_extra/MiSans-Semibold.ttf', 0),
    ('misans_demibold', 'MiSans Demibold', 'dataset/fonts/public_extra/MiSans-Demibold.ttf', 0),
    ('misans_bold', 'MiSans Bold', 'dataset/fonts/public_extra/MiSans-Bold.ttf', 0),
    ('misans_heavy', 'MiSans Heavy', 'dataset/fonts/public_extra/MiSans-Heavy.ttf', 0),
]

def thin20(binimg):
    img = binimg.astype(np.uint8).copy()
    for _ in range(30):
        changed = False
        for step in (0, 1):
            P = np.pad(img, 1)
            p2 = P[:-2, 1:-1]; p3 = P[:-2, 2:]; p4 = P[1:-1, 2:]; p5 = P[2:, 2:]
            p6 = P[2:, 1:-1]; p7 = P[2:, :-2]; p8 = P[1:-1, :-2]; p9 = P[:-2, :-2]
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            A = np.zeros_like(img, dtype=np.int16)
            for a, b in zip(seq[:-1], seq[1:]): A += ((a == 0) & (b == 1)).astype(np.int16)
            B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            if step == 0: cond = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else: cond = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            rm = (img == 1) & (B >= 2) & (B <= 6) & (A == 1) & cond
            if rm.any(): img[rm] = 0; changed = True
        if not changed: break
    return img.astype(bool)

def area_feature(font, ch, sub=4):
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    sc = min(INNER / bw, INNER / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (N - nw) // 2, (N - nh) // 2
    grid = np.zeros((N, N), dtype=np.float32)
    for ty in range(nh):
        y0 = minY + ty * bh / nh; y1 = minY + (ty + 1) * bh / nh
        yy0 = max(0, int(np.floor(y0))); yy1 = min(160, max(yy0 + 1, int(np.ceil(y1))))
        for tx in range(nw):
            x0 = minX + tx * bw / nw; x1 = minX + (tx + 1) * bw / nw
            xx0 = max(0, int(np.floor(x0))); xx1 = min(160, max(xx0 + 1, int(np.ceil(x1))))
            patch = a[yy0:yy1, xx0:xx1]
            # 面积最大采样：只要笔画穿过该格就保留，抵抗细体/单点采样混叠
            grid[oy + ty, ox + tx] = float(patch.max()) if patch.size else 0.0
    # 与前端一致的质心居中
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.indices((N, N)); cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((N - 1) / 2 - cy)), int(round((N - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0, ys1 = max(0, dy), min(N, N + dy); xs0, xs1 = max(0, dx), min(N, N + dx)
            g2[ys0:ys1, xs0:xs1] = grid[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; grid = g2
    mx = float(grid.max())
    if mx <= 0: return None
    return grid, mx

def mask_of(font, ch):
    # 先在 40×40 高分辨率网格上细化，再 2×2 面积合并回 20×20，避免粗字重相邻笔画在 20×20 面积采样时先粘连成实心块
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    HN = 40; HIN = 32
    sc = min(HIN / bw, HIN / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (HN - nw) // 2, (HN - nh) // 2
    crop = Image.fromarray(a[minY:maxY + 1, minX:maxX + 1].astype(np.uint8))
    rs = np.asarray(crop.resize((nw, nh), Image.LANCZOS), dtype=np.float32)
    hg = np.zeros((HN, HN), dtype=np.float32); hg[oy:oy + nh, ox:ox + nw] = rs
    bin40 = thin20(hg > 20.0)
    if not bin40.any(): return None
    # 骨架质心居中到 40×40 中心（与前端特征质心居中同口径）
    yy, xx = np.where(bin40); cy = float(yy.mean()); cx = float(xx.mean())
    dy, dx = int(round((HN - 1) / 2 - cy)), int(round((HN - 1) / 2 - cx))
    if dx or dy:
        shifted = np.zeros_like(bin40)
        ys0, ys1 = max(0, dy), min(HN, HN + dy); xs0, xs1 = max(0, dx), min(HN, HN + dx)
        shifted[ys0:ys1, xs0:xs1] = bin40[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; bin40 = shifted
    m = np.zeros((N, N), dtype=bool)
    for y in range(N):
        for x in range(N):
            m[y, x] = bool(bin40[y * 2:y * 2 + 2, x * 2:x * 2 + 2].any())
    return m

def pack_mask(m):
    out = bytearray(BYTES)
    for i in range(BITS):
        if m[i // N, i % N]: out[i >> 3] |= (1 << (i & 7))
    return bytes(out)

def main():
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', '')))
    C = len(charset)
    fonts = []
    for fid, name, p, idx in FAMS:
        p = p if os.path.isabs(p) else os.path.join(ROOT, p)
        if not os.path.isfile(p): raise SystemExit('missing font ' + p)
        fonts.append((fid, name, ImageFont.truetype(p, 110, index=idx)))
    t0 = time.time()
    buf = bytearray()
    coverage = {}
    for fi, (fid, name, font) in enumerate(fonts):
        cov = 0
        for ci, ch in enumerate(charset):
            if not (0x3400 <= ord(ch) <= 0x9fff or ord(ch) >= 0xF900 or (ord(ch) < 128 and ch.isalnum())):
                buf.extend(b'\x00' * BYTES); continue
            m = mask_of(font, ch)
            if m is None or not m.any(): buf.extend(b'\x00' * BYTES)
            else:
                cov += 1; buf.extend(pack_mask(m))
        coverage[fid] = cov
        print('family', fid, 'coverage', cov, '/', C, 'elapsed %.0fs' % (time.time() - t0), flush=True)
    binp = os.path.join(ROOT, 'model/font_stroke_align.bin')
    open(binp, 'wb').write(bytes(buf))
    b64 = base64.b64encode(bytes(buf)).decode('ascii')
    js = ('/* 字体×笔画对齐基准表（8 字体家族 · %d 字 · 20×20 骨架位图） */\n'
          'window.__SHUANGJI_FONT_ALIGN_FAMS__ = %s;\n'
          'window.__SHUANGJI_FONT_ALIGN_CHARSET__ = %s;\n'
          'window.__SHUANGJI_FONT_ALIGN_B64__ = "%s";\n') % (C, json.dumps([f[0] for f in FAMS]), json.dumps(charset), b64)
    open(os.path.join(ROOT, 'web/font_align_data.js'), 'w', encoding='utf-8').write(js)
    rep = {'format': 'SJFA1', 'charset_size': C, 'families': [{'id': f[0], 'name': f[1], 'coverage': coverage[f[0]]} for f in FAMS],
           'bits': BITS, 'bytes_per_mask': BYTES, 'bin_bytes': len(buf), 'js_chars': len(js),
           'elapsed_sec': round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(ROOT, 'reports/font_align_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('done', rep['bin_bytes'], 'bytes', rep['elapsed_sec'], 's')

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--preview':
        font = ImageFont.truetype(os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Thin.ttf'), 110, index=0)
        for ch in '花荪':
            m = mask_of(font, ch)
            print('--- HarmonyOS Thin', ch)
            for y in range(N): print(''.join('#' if m[y, x] else '.' for x in range(N)))
        font2 = ImageFont.truetype(os.path.join(ROOT, 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'), 110, index=0)
        m2 = mask_of(font2, '花')
        print('--- HarmonyOS Regular 花')
        for y in range(N): print(''.join('#' if m2[y, x] else '.' for x in range(N)))
    else:
        main()
