#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全字体家族 × 全字表 笔锋/粗细/笔画形态画像（FBP1）。

针对“字体对应粗细变化、每一笔每一画粗细变化、码点整体粗细变化、笔锋/棱角/凌空断笔都要能识别”：
  - 对 28 个内置字体家族 × 7165 码点（model/font_stroke_align_hd.bin 对齐骨架 + 各家族真实字体 64×64 墨迹 EDT）
  - 每字 16 字节画像：
      w        整体平均像素笔宽（÷52 字号内区×100）
      cv       整字粗细变化率（笔宽标准差/均宽×100）
      tip      起收笔锋比（骨架端点均宽/整体均宽×100）
      peak     顿笔峰值比（笔宽 P95/均宽×100）
      density  轨迹密度（骨架像素数÷52×100）
      nst      分解笔画数（8 邻域端点/分叉拆笔，最多 255）
      sw[8]    逐笔平均笔宽相对整字均宽的百分比（按笔宽降序，>8 笔取前 8 大），识别“每一笔每一画粗细”
      corner   棱角/转折锐度（笔画内部转折角 >45° 的占比×100）
      detached 凌空/断笔度（连通骨架分支数 ÷ 总笔画数×100，越高越分离/飞白/悬空）
  - 另存每个字的骨架笔画折线（FST1）见 build_font_stroke_dataset.py。

输出：model/font_brush_profiles.bin（FBP1：magic + header_len<II> + JSON header + 家族×码点×20B）
      reports/font_brush_profiles_report.json
用法：python3 tools/build_font_brush_profiles.py [--jobs 4] [--families id1,id2]
"""
import os, sys, json, struct, time, math, argparse, importlib.util
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt, label

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 32; HB = 128; CAN = 64; INNER = 52; MAXS = 8; FIELDS = 16


def _fams():
    spec = importlib.util.spec_from_file_location('bfa', os.path.join(ROOT, 'tools/build_font_stroke_align.py'))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod.FAMS


def _fonts():
    return [('dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0),
            ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
            ('/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', 0),
            ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2)]


def _load_font(path, idx):
    p = path if os.path.isabs(path) else os.path.join(ROOT, path)
    if not os.path.isfile(p): return None
    try: return ImageFont.truetype(p, 110, index=int(idx or 0))
    except Exception: return None


def _render_ink(font, ch):
    im = Image.new('L', (160, 160), 255)
    ImageDraw.Draw(im).text((24, 18), ch, font=font, fill=0)
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 18)
    if len(xs) == 0: return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    crop = Image.fromarray(a[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)); bw, bh = crop.size
    sc = min(INNER / max(1, bw), INNER / max(1, bh))
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    r = np.asarray(crop.resize((nw, nh), Image.LANCZOS), dtype=np.float32)
    hg = np.zeros((CAN, CAN), np.float32); ox, oy = (CAN - nw) // 2, (CAN - nh) // 2
    hg[oy:oy + nh, ox:ox + nw] = r
    ys, xs = np.where(hg > 20.0)
    if len(xs):
        dy = int(round((CAN - 1) / 2.0 - float(ys.mean()))); dx = int(round((CAN - 1) / 2.0 - float(xs.mean())))
        if dx or dy:
            sh = np.zeros_like(hg); y0s, y1s = max(0, dy), min(CAN, CAN + dy); x0s, x1s = max(0, dx), min(CAN, CAN + dx)
            sh[y0s:y1s, x0s:x1s] = hg[y0s - dy:y1s - dy, x0s - dx:x1s - dx]; hg = sh
    return hg > 20.0


def _unpack(raw):
    b = np.frombuffer(raw, np.uint8)
    return np.unpackbits(b, bitorder='little')[:1024].reshape(N, N).astype(bool)


def _trace(mask, trace_fn):
    try: return trace_fn(mask)
    except Exception: return []


def _turn_stats(strokes):
    turns = []
    for st in strokes:
        if len(st) < 3: continue
        for i in range(1, len(st) - 1):
            a, b, c = st[i - 1], st[i], st[i + 1]
            v1 = (b[1] - a[1], b[0] - a[0]); v2 = (c[1] - b[1], c[0] - b[0])  # 注意 st 为 (y,x)
            n1 = math.hypot(*v1); n2 = math.hypot(*v2)
            if n1 < 1e-6 or n2 < 1e-6: continue
            cosv = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
            turns.append(math.degrees(math.acos(cosv)))
    if not turns: return 0
    return int(round(100.0 * sum(1 for t in turns if t >= 45.0) / len(turns)))


def process_family(args):
    fi, fid, name, rel_path, fidx, chars, trace_mod = args
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import build_font_stroke_dataset as FST
    raw = open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin'), 'rb').read()
    C = len(chars); base = fi * C * HB
    font = _load_font(rel_path, fidx)
    fbs = []
    if font is None:
        for p, ix in _fonts():
            font = _load_font(p, ix)
            if font is not None: break
    if font is None: raise RuntimeError('no font for ' + str(fid))
    fallback_fonts = [f for f in (_load_font(p, ix) for p, ix in _fonts()) if f is not None]
    out = bytearray(); covered = 0; total_w = 0
    for ci, ch in enumerate(chars):
        seg = raw[base + ci * HB: base + (ci + 1) * HB]
        skel = _unpack(seg) if any(seg) else None
        if skel is None or not skel.any():
            out.extend(bytes(FIELDS)); continue
        ink = None
        for f in [font] + fallback_fonts:
            try: ink = _render_ink(f, ch)
            except Exception: ink = None
            if ink is not None and ink.any():
                if float(ink.mean()) > 0.48 and ch not in '口回田目日曰國国': continue
                break
        if ink is None or not ink.any():
            out.extend(bytes(FIELDS)); continue
        edt = distance_transform_edt(ink)
        pad = np.pad(edt, 1, mode='edge')
        loc = np.maximum.reduce([pad[1 + dy:1 + dy + CAN, 1 + dx:1 + dx + CAN] for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
        sk = np.repeat(np.repeat(skel, 2, axis=0), 2, axis=1)
        ws = np.maximum(0.5, 2.0 * loc[sk] - 1.0)
        if ws.size == 0:
            out.extend(bytes(FIELDS)); continue
        mean_w = float(ws.mean()); sd = float(ws.std()); p95 = float(np.percentile(ws, 95))
        nb = np.zeros((N, N), np.int32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0: continue
                nb += np.roll(np.roll(skel, dy, axis=0), dx, axis=1).astype(np.int32)
        ep = skel & (nb <= 1)
        if ep.any():
            ep64 = np.repeat(np.repeat(ep, 2, axis=0), 2, axis=1)
            ew = np.maximum(0.5, 2.0 * loc[ep64] - 1.0)
            tip = float(ew.mean() / mean_w) if ew.size and mean_w > 0 else 1.0
        else:
            tip = 1.0
        strokes = FST.trace_mask_strokes(skel)
        nst = len(strokes)
        sw = []
        for st in strokes:
            vals = []
            for (y, x) in st:
                yy = min(CAN - 1, y * 2); xx = min(CAN - 1, x * 2)
                vals.append(2.0 * float(loc[yy, xx]) - 1.0)
            if vals: sw.append(max(0.5, float(np.mean(vals))) / mean_w * 100.0)
        sw = sorted(sw, reverse=True)[:MAXS]
        swq = ([int(round(min(250.0, max(15.0, v)))) for v in sw] + [0] * MAXS)[:MAXS]
        corner = _turn_stats(strokes)
        ncomp = int(label(skel, structure=np.ones((3, 3), int))[1])
        detached = int(round(min(100.0, 100.0 * max(0, ncomp - 1) / max(1, nst))))
        vals = [int(round(mean_w / INNER * 100)), int(round(min(150.0, sd / max(1e-6, mean_w) * 100))),
                int(round(min(165.0, max(35.0, tip)) * 100)), int(round(min(250.0, p95 / max(1e-6, mean_w) * 100))),
                int(round(float(skel.sum()) / INNER * 100)), min(255, nst)] + swq + [corner, detached]
        for i, v in enumerate(vals):
            out.append(max(0, min(255, int(v))))
        covered += 1; total_w += mean_w
    return fi, fid, name, bytes(out), covered, total_w


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--jobs', type=int, default=4); ap.add_argument('--families', default='')
    a = ap.parse_args(); t0 = time.time()
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', '')))
    fams = _fams(); want = set(x.strip() for x in a.families.split(',') if x.strip())
    tasks = []; meta = []
    for fi, (fid, name, p, idx) in enumerate(fams):
        if want and fid not in want: continue
        tasks.append((fi, fid, name, p, idx, charset, None)); meta.append(fi)
    import concurrent.futures as cf
    results = {}
    with cf.ProcessPoolExecutor(max_workers=max(1, min(a.jobs, len(tasks)))) as ex:
        futs = [ex.submit(process_family, t) for t in tasks]
        for fut in cf.as_completed(futs):
            fi, fid, name, data, cov, tw = fut.result()
            results[fi] = (fid, name, data, cov, tw)
            print('font_brush', fid, cov, '/', len(charset), 'bytes', len(data), 'elapsed %.0fs' % (time.time() - t0), flush=True)
    hfams = []; data_blob = bytearray()
    for fi in sorted(results):
        fid, name, data, cov, tw = results[fi]
        hfams.append({'index': len(hfams), 'source_index': fi, 'id': fid, 'name': name, 'charset_size': len(charset),
                      'covered': cov, 'data_start': len(data_blob), 'bytes': len(data)})
        data_blob.extend(data)
    header = {'format': 'FBP1', 'version': '1.0', 'charset_size': len(charset), 'charset': charset,
              'bytes_per_char': FIELDS, 'max_per_stroke': MAXS,
              'fields': ['w', 'cv', 'tip', 'peak', 'density', 'nst', 'sw0..sw7', 'corner', 'detached'],
              'normalization': '笔宽=EDT局部宽度(px)÷52×100；逐笔宽=该笔均宽÷整字均宽×100（降序前8）；起收笔锋=骨架端点均宽÷整字均宽×100；顿笔峰值=P95÷均宽×100；粗细变化=std÷均宽×100；棱角=内部转折≥45°占比×100；凌空断笔=连通分支数÷笔画数×100。',
              'source': '28 字体家族 × 7165 码点：HD 32×32 骨架 + 同家族字体 64×64 墨迹 EDT + 8邻域追踪笔画',
              'families': hfams}
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    out = b'FBP1' + struct.pack('<I', len(hb)) + hb + bytes(data_blob)
    op = os.path.join(ROOT, 'model/font_brush_profiles.bin'); open(op, 'wb').write(out)
    rep = {'format': 'FBP1', 'families': len(hfams), 'charset_size': len(charset), 'bytes_per_char': FIELDS,
           'cells': sum(int(h.get('covered') or 0) for h in hfams), 'max_cells': len(hfams) * len(charset),
           'file_bytes': len(out), 'families_detail': hfams, 'elapsed_sec': round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(ROOT, 'reports/font_brush_profiles_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('FONT_BRUSH_PROFILES', json.dumps({k: rep[k] for k in ('families','charset_size','cells','max_cells','file_bytes','elapsed_sec')}, ensure_ascii=False), flush=True)

if __name__ == '__main__': main()
