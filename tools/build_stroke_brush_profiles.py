#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全字表笔锋/粗细（像素笔宽、粗细变化、起收笔笔锋）参考画像构建器。

数据来源：model/font_stroke_align_hd.bin 第 1 个字体家族（HarmonyOS Sans SC Regular）的 32×32 骨架
         + 同一字体按 64×64 归一化渲染墨迹后做欧氏距离变换（EDT）得到的局部像素笔宽。
输出：
  - model/stroke_brush_profiles.json  全 7165 字参考笔锋画像（w 均宽%、cv 粗细变异%、tip 起收笔锋比%、maxr 顿笔峰值比%、len 轨迹密度%）
  - web/stroke_brush_data.js          前端同源资源（window.__SJ_STROKE_BRUSH_DATA__）
  - reports/stroke_brush_profile_report.json
归一化口径：渲染墨迹按字包围盒等比缩放到 52/64 内区，宽度÷52 得相对字高百分比，因此对输入字号/分辨率缩放不敏感；
输入图片/像素轨迹用同样的 bbox 归一化，得到可直接比较的像素笔宽与笔锋曲线。
"""
import os, json, math, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 32; HB = 128; CAN = 64; INNER = 52

FONTS = [
    ('dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
    ('/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', 0),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2),
]

def load_fonts():
    out = []
    for p, idx in FONTS:
        p2 = p if os.path.isabs(p) else os.path.join(ROOT, p)
        if not os.path.isfile(p2): continue
        try:
            f = ImageFont.truetype(p2, 110, index=idx)
            out.append((f, p2))
        except Exception:
            pass
    return out


def render_ink(font, ch):
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 18)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    crop = Image.fromarray(a[minY:maxY + 1, minX:minX + (maxX - minX + 1)].astype(np.uint8))
    bw, bh = crop.size
    sc = min(INNER / max(1, bw), INNER / max(1, bh))
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    r = np.asarray(crop.resize((nw, nh), Image.LANCZOS), dtype=np.float32)
    hg = np.zeros((CAN, CAN), np.float32)
    ox, oy = (CAN - nw) // 2, (CAN - nh) // 2
    hg[oy:oy + nh, ox:ox + nw] = r
    # 与 HD 骨架同口径：HD 把细化骨架质心移到画布中心，这里把墨迹质心也移到中心再采样 EDT，避免质心/包围盒中心错位导致笔宽偏小
    ys, xs = np.where(hg > 20.0)
    if len(xs):
        dy = int(round((CAN - 1) / 2.0 - float(ys.mean()))); dx = int(round((CAN - 1) / 2.0 - float(xs.mean())))
        if dx or dy:
            sh = np.zeros_like(hg)
            y0, y1 = max(0, dy), min(CAN, CAN + dy); x0, x1 = max(0, dx), min(CAN, CAN + dx)
            sh[y0:y1, x0:x1] = hg[y0 - dy:y1 - dy, x0 - dx:x1 - dx]; hg = sh
    return hg > 20.0


def unpack_mask(raw):
    b = np.frombuffer(raw, np.uint8)
    bits = np.unpackbits(b, bitorder='little')[:N * N]
    return bits.reshape(N, N).astype(bool)


def profile_from(skel32, ink):
    edt = distance_transform_edt(ink)
    # 32 骨架放大到 64：每格覆盖 2×2，并取 3×3 邻域最大 EDT，抗 1px 对齐误差
    wide = edt
    pad = np.pad(wide, 1, mode='edge')
    loc = np.maximum.reduce([pad[1 + dy:1 + dy + CAN, 1 + dx:1 + dx + CAN] for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
    sk = np.repeat(np.repeat(skel32, 2, axis=0), 2, axis=1)
    ws = (2.0 * loc[sk] - 1.0).astype(np.float32)
    ws = ws[ws > 0.2]
    if ws.size == 0: return None
    mean_w = float(ws.mean()); std_w = float(ws.std())
    # 起收笔笔锋：32 骨架中 8 邻域仅 1 个邻居的端点（排除孤立点），取端点局部宽度与整体均宽比
    nb = np.zeros((N, N), np.int32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0: continue
            nb += np.roll(np.roll(skel32, dy, axis=0), dx, axis=1).astype(np.int32)
    ep = skel32 & (nb <= 1)
    if ep.any():
        ep64 = np.repeat(np.repeat(ep, 2, axis=0), 2, axis=1)
        ew = (2.0 * loc[ep64] - 1.0).astype(np.float32); ew = ew[ew > 0.2]
        tip = float(ew.mean() / mean_w) if ew.size and mean_w > 0 else 1.0
    else:
        tip = 1.0
    p95 = float(np.percentile(ws, 95))
    return [int(round(mean_w / INNER * 100)), int(round(min(1.5, std_w / max(1e-6, mean_w)) * 100)),
            int(round(min(1.65, max(0.35, tip)) * 100)), int(round(min(2.5, p95 / max(1e-6, mean_w)) * 100)),
            int(round(float(skel32.sum()) / INNER * 100))]


def main():
    t0 = time.time()
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', [])))
    C = len(charset)
    raw = open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin'), 'rb').read()
    fam0 = raw[:C * HB]
    fonts = load_fonts()
    if not fonts: raise SystemExit('no usable fonts')
    profiles = {}; missing = 0; cov = 0
    default = [9, 36, 86, 145, 100]
    for i, ch in enumerate(charset):
        skel = unpack_mask(fam0[i * HB:(i + 1) * HB])
        p = None
        if skel.any():
            for font, _ in fonts:
                try:
                    ink = render_ink(font, ch)
                except Exception:
                    ink = None
                if ink is not None and ink.any():
                    # 跳过明显缺字豆腐块（墨迹几乎填满整个内区且方方正正）
                    fill = float(ink.mean())
                    if fill > 0.48 and ch not in '口回田目日曰國国':
                        continue
                    p = profile_from(skel, ink)
                    if p is not None: cov += 1; break
        if p is None:
            missing += 1; p = default
        profiles[ch] = p
    out = {'format': 'shuangji-stroke-brush-profiles', 'version': '1.0', 'grid': N, 'render_grid': CAN,
           'inner': INNER, 'charset_size': C,
           'fields': ['width_pct', 'thickness_cv_pct', 'tip_ratio_pct', 'peak_ratio_pct', 'trajectory_density_pct'],
           'normalization': '字包围盒等比缩放到 52/64 内区；笔宽=局部欧氏距离变换宽(像素)÷52×100；起收笔锋=骨架端点均宽÷全笔均宽×100；粗细变化=笔宽标准差÷均宽×100；顿笔峰值=笔宽 P95÷均宽×100；轨迹密度=骨架像素数÷52×100。输入轨迹/图片同口径归一化后可直接比较。',
           'source': 'HarmonyOS Sans SC Regular 骨架 + 同字体 64×64 墨迹 EDT；符号/缺字回退 Noto/Droid',
           'covered': cov, 'fallback_default': missing, 'profiles': profiles}
    os.makedirs(os.path.join(ROOT, 'model'), exist_ok=True)
    jp = os.path.join(ROOT, 'model/stroke_brush_profiles.json')
    json.dump(out, open(jp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    js = ('/* 霜迹全字表笔锋/粗细参考画像（7165 字 · 像素笔宽/粗细变化/起收笔锋 · 归一化相对字高点） */\n'
          'window.__SJ_STROKE_BRUSH_DATA__ = %s;\n') % json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    wp = os.path.join(ROOT, 'web/stroke_brush_data.js')
    open(wp, 'w', encoding='utf-8').write(js)
    rep = {'format': out['format'], 'charset_size': C, 'covered': cov, 'fallback_default': missing,
           'bytes_json': os.path.getsize(jp), 'js_chars': len(js), 'elapsed_sec': round(time.time() - t0, 1),
           'samples': {c: profiles.get(c) for c in ['一', '十', '口', '日', '曰', '土', '士', '未', '末', '人', '入', '雪', 'r', 'A', '1'] if c in profiles}}
    json.dump(rep, open(os.path.join(ROOT, 'reports/stroke_brush_profile_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False)[:1500])

if __name__ == '__main__': main()
