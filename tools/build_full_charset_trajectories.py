#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补齐全字表 / 全数据集的笔画轨迹兜底（SJS3.1）。

作用：
  1. 统计大模型 charset（7165 字）与全部数据集标签字符在 model/stroke_codex.bin 中的覆盖；
  2. 对缺失字符（如全角 ０-９Ａ-Ｚａ-ｚ、中文标点/符号、℃℉№〒 等 124 个）用开源字体字形骨架
     生成细化笔画轨迹（Zhang-Suen 骨架 → 路径追踪 → RDP + 步长加密，最多 32 点/笔）；
  3. 以独立语言块 `font-fallback`（全字表字体骨架轨迹）追加进 stroke_codex.bin / stroke_codex_data.js；
  4. 输出 reports/full_charset_trajectory_report.json（覆盖 100% 校验）。

用法：python3 tools/build_full_charset_trajectories.py
"""
import os, sys, json, struct, base64, glob, math, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CODEX = os.path.join(ROOT, 'model', 'stroke_codex.bin')
JS_OUT = os.path.join(ROOT, 'web', 'stroke_codex_data.js')
SOURCES = os.path.join(ROOT, 'model', 'stroke_codex_sources.json')
REPORT = os.path.join(ROOT, 'reports', 'full_charset_trajectory_report.json')

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection

FONT_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/arphic/uming.ttc',
    os.path.join(ROOT, 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
]
FONT_CMAP = None


def _cmap_index():
    """建立 char -> (font_path, font_index) 的可用字体映射。"""
    global FONT_CMAP
    if FONT_CMAP is not None:
        return FONT_CMAP
    mp = {}
    for path in FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        try:
            if path.lower().endswith('.ttc'):
                col = TTCollection(path)
                for idx, f in enumerate(col.fonts):
                    try:
                        for cp in f.getBestCmap().keys():
                            mp.setdefault(cp, (path, idx))
                    except Exception:
                        pass
            else:
                f = TTFont(path, fontNumber=0)
                for cp in f.getBestCmap().keys():
                    mp.setdefault(cp, (path, 0))
        except Exception:
            continue
    FONT_CMAP = mp
    return mp


def zhang_suen(img):
    im = (img > 0).astype(np.uint8).copy()
    changed = True; guard = 0
    while changed and guard < 80:
        guard += 1; changed = False
        for step in (0, 1):
            P = np.pad(im, 1)
            p2 = P[:-2, 1:-1]; p3 = P[:-2, 2:]; p4 = P[1:-1, 2:]; p5 = P[2:, 2:]
            p6 = P[2:, 1:-1]; p7 = P[2:, :-2]; p8 = P[1:-1, :-2]; p9 = P[:-2, :-2]
            B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            A = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.uint8) for i in range(8))
            if step == 0:
                m1 = p2 * p4 * p6; m2 = p4 * p6 * p8
            else:
                m1 = p2 * p4 * p8; m2 = p2 * p6 * p8
            rm = (im == 1) & (B >= 2) & (B <= 6) & (A == 1) & (m1 == 0) & (m2 == 0)
            if rm.any():
                im[rm] = 0; changed = True
    return im


def _rdp(points, eps):
    if len(points) <= 2:
        return points
    a = np.array(points[0], float); b = np.array(points[-1], float)
    ab = b - a; L = float(np.linalg.norm(ab))
    arr = np.array(points, float)
    if L < 1e-9:
        d = np.linalg.norm(arr - a, axis=1)
    else:
        d = np.abs((arr[:, 0] - a[0]) * ab[1] - (arr[:, 1] - a[1]) * ab[0]) / L
    i = int(np.argmax(d))
    if d[i] > eps:
        return _rdp(points[:i + 1], eps)[:-1] + _rdp(points[i:], eps)
    return [points[0], points[-1]]


def _densify(points, step=6.0, max_pts=32):
    if len(points) <= 1:
        return points
    out = [points[0]]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]; x1, y1 = points[i]
        dx = x1 - x0; dy = y1 - y0; L = math.hypot(dx, dy)
        n = max(1, int(math.ceil(L / step)))
        for k in range(1, n + 1):
            t = k / n; pt = (x0 + dx * t, y0 + dy * t)
            if pt != out[-1]: out.append(pt)
    if len(out) > max_pts:
        arr = np.array(out, float)
        seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)]); total = cum[-1]
        if total > 0:
            ts = np.linspace(0, total, max_pts)
            out = [(float(x), float(y)) for x, y in zip(np.interp(ts, cum, arr[:, 0]), np.interp(ts, cum, arr[:, 1]))]
        else:
            out = out[:max_pts]
    return out


def skeleton_paths(sk):
    """1px 骨架图 → 若干条有序折线（从端点/分叉点/环起点沿未访问边追踪）。"""
    ys, xs = np.where(sk > 0)
    pts = set((int(x), int(y)) for x, y in zip(xs, ys))
    if not pts:
        return []
    nbrs = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]

    def neighbors(p):
        x, y = p
        return [(x + dx, y + dy) for dx, dy in nbrs if (x + dx, y + dy) in pts]

    deg = {p: len(neighbors(p)) for p in pts}
    edges = set()

    def ekey(a, b):
        return (a, b) if a <= b else (b, a)

    starts = [p for p in pts if deg[p] == 1] + [p for p in pts if deg[p] >= 3] + list(pts)
    paths = []
    for st in starts:
        for nb in neighbors(st):
            k = ekey(st, nb)
            if k in edges:
                continue
            edges.add(k); path = [st, nb]; prev = st; cur = nb
            while True:
                cand = [q for q in neighbors(cur) if ekey(cur, q) not in edges]
                if not cand:
                    break
                # 优先沿着度<=2的连续点走；分叉时取第一个未访问边（后续从分叉点另起路径）
                nxt = None
                order = sorted(cand, key=lambda q: (deg[q] > 2, abs(q[0] - cur[0]) + abs(q[1] - cur[1])))
                nxt = order[0]
                edges.add(ekey(cur, nxt)); path.append(nxt); prev, cur = cur, nxt
                if cur == st:
                    break
            if len(path) >= 2:
                paths.append(path)
    # 孤立单像素骨架点（如 ∴ ∵ ．的细点）也要成为一笔单点轨迹，避免漏字
    seen = set()
    for path in paths:
        seen.update(path)
    for p in pts:
        if p not in seen:
            paths.append([p])
    return paths


def font_char_strokes(ch, size=176, canvas=224):
    """用字体字形骨架生成某字符的细化笔画轨迹（存储坐标 0..255，图像方向 y 向下）。"""
    if ch.isspace():
        return []
    mp = _cmap_index(); fp = mp.get(ord(ch))
    if not fp:
        return []
    path, idx = fp
    try:
        font = ImageFont.truetype(path, size, index=idx)
    except Exception:
        try:
            font = ImageFont.truetype(path, size)
        except Exception:
            return []
    im = Image.new('L', (canvas, canvas), 0); dr = ImageDraw.Draw(im)
    try:
        bb = dr.textbbox((0, 0), ch, font=font)
        w = bb[2] - bb[0]; h = bb[3] - bb[1]
        dr.text(((canvas - w) / 2 - bb[0], (canvas - h) / 2 - bb[1]), ch, fill=255, font=font)
    except Exception:
        return []
    a = np.asarray(im)
    mask = a > 90
    if not mask.any():
        return []
    ys, xs = np.where(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    pad = 6
    x0 = max(0, x0 - pad); y0 = max(0, y0 - pad); x1 = min(canvas - 1, x1 + pad); y1 = min(canvas - 1, y1 + pad)
    crop = mask[y0:y1 + 1, x0:x1 + 1]
    sk = zhang_suen(crop.astype(np.uint8))
    paths = skeleton_paths(sk)
    if not paths:
        return []
    ch_, cw_ = crop.shape
    span = max(1, max(ch_, cw_))
    sc = 248.0 / span  # 留 4 边距映射到 4..252
    ox = (255 - cw_ * sc) / 2.0; oy = (255 - ch_ * sc) / 2.0
    strokes = []
    for path in paths:
        pts = [((x * sc + ox), (y * sc + oy)) for x, y in path]
        pts = _rdp(pts, 0.65)
        pts = _densify(pts, step=6.0, max_pts=32)
        q = []
        for x, y in pts:
            px = int(round(min(255, max(0, x)))); py = int(round(min(255, max(0, y))))
            if not q or q[-1] != [px, py]:
                q.append([px, py])
        if q:
            strokes.append(q)
    return strokes[:255]


def _needed_chars():
    needed = set()
    try:
        bm = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
        needed.update(bm.get('charset') or '')
    except Exception:
        pass
    try:
        man = json.load(open(os.path.join(ROOT, 'model/mandatory_benchmark.json'), encoding='utf-8'))
        for r in man.get('records') or []:
            needed.update(str(r.get('label') or ''))
    except Exception:
        pass
    for fp in glob.glob(os.path.join(ROOT, 'dataset', '**', '*.jsonl'), recursive=True):
        try:
            for line in open(fp, encoding='utf-8'):
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                for k in ('label', 'text', 'char'):
                    v = r.get(k)
                    if isinstance(v, str):
                        needed.update(v)
        except Exception:
            continue
    return needed


def pack_strokes(strokes):
    b = bytearray()
    b.append(min(255, len(strokes)))
    for st in strokes:
        st = st[:255]
        b.append(len(st))
        for x, y in st:
            b.append(int(x) & 255); b.append(int(y) & 255)
    return bytes(b)


def main():
    raw = open(CODEX, 'rb').read()
    assert raw[:4] == b'SJS3', '需要 SJS3 码表'
    hlen = struct.unpack_from('<I', raw, 4)[0]
    header = json.loads(raw[8:8 + hlen].decode('utf-8'))
    base = 8 + hlen
    old_langs = header.get('languages') or []
    # 保留除旧 fallback 外的全部块
    kept = []
    existing = set()
    for L in old_langs:
        if L.get('id') == 'font-fallback':
            continue
        block = raw[base + int(L.get('offset', 0)): base + int(L.get('offset', 0)) + int(L.get('bytes', 0))]
        kept.append((L, block))
        existing.update(L.get('chars') or '')
    need = _needed_chars()
    missing_all = sorted(need - existing)
    # 空白字符给空笔画占位；其余必须有字体骨架轨迹
    fallback_chars = []; fallback_strokes = []; failed = []
    for ch in missing_all:
        if ch.isspace():
            fallback_chars.append(ch); fallback_strokes.append([]); continue
        st = font_char_strokes(ch)
        if not st:
            failed.append(ch); continue
        fallback_chars.append(ch); fallback_strokes.append(st)
    # 重新拼 body + header（全部块偏移重算）
    body = bytearray(); new_langs = []
    for L, block in kept:
        off = len(body); body += block
        L = dict(L); L['offset'] = off; L['bytes'] = len(block)
        new_langs.append(L)
    if fallback_chars:
        block = bytearray(); chars = []
        for ch, st in zip(fallback_chars, fallback_strokes):
            chars.append(ch); block += pack_strokes(st)
        off = len(body); body += block
        new_langs.append({'id': 'font-fallback', 'name': '全字表字体骨架轨迹',
                          'desc': '字体字形骨架细化轨迹兜底：补齐 7165 全字表与全部数据集缺失字符（全角字母数字/中文标点/符号等）',
                          'sources': ['NotoSansCJK / DejaVu / UMing 字体骨架（Zhang-Suen 细化 + 路径追踪）'],
                          'chars': ''.join(chars), 'n': len(chars), 'offset': off, 'bytes': len(block)})
        existing.update(fallback_chars)
    header['languages'] = new_langs
    header['total_chars'] = sum(int(x.get('n') or 0) for x in new_langs)
    header['fallback_language'] = 'font-fallback'
    header['version'] = header.get('version') or '3.1'
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJS3' + struct.pack('<I', len(hb)) + hb + bytes(body)
    open(CODEX, 'wb').write(payload)
    js = '// 多语言笔画码表 SJS3.1 细化高清版：%d 种语言/书写系统、%d 字条，全部 RDP eps=1.2 + 轨迹步长≤22/1024 加密（每笔最多 32 点）+ 8bit(256 格) 量化，%d 字节\n' % (len(new_langs), header['total_chars'], len(payload))
    js += 'window.__SHUANGJI_STROKE_CODEX_B64__=%s;\n' % json.dumps(base64.b64encode(payload).decode('ascii'))
    open(JS_OUT, 'w', encoding='utf-8').write(js)
    # 更新 sources 元数据
    try:
        sd = json.load(open(SOURCES, encoding='utf-8'))
        langs_meta = sd.get('languages', {}).get('languages', {}) if isinstance(sd.get('languages'), dict) else {}
        for L in new_langs:
            old = langs_meta.get(L['id'], {}) if isinstance(langs_meta, dict) else {}
            if not isinstance(old, dict): old = {}
            old.update({'name': L.get('name'), 'bytes': L['bytes'], 'n': L['n'], 'chars': L.get('chars') if L['id'] == 'font-fallback' else old.get('chars', '')})
            if isinstance(langs_meta, dict) and isinstance(langs_meta.get('languages'), dict):
                langs_meta['languages'][L['id']] = old
        if isinstance(sd.get('languages'), dict):
            sd['languages']['version'] = header['version']
            sd['languages']['bytes'] = len(body)
            sd['languages']['total_chars'] = header['total_chars']
            if isinstance(sd['languages'].get('languages'), dict):
                sd['languages']['languages'][header['fallback_language']] = {
                    'name': '全字表字体骨架轨迹', 'bytes': new_langs[-1]['bytes'], 'n': new_langs[-1]['n']}
        sd['full_charset_fallback'] = True
        json.dump(sd, open(SOURCES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception as e:
        print('sources update skipped:', e)
    # 覆盖校验
    after = set()
    for L in new_langs:
        after.update(L.get('chars') or '')
    miss_after_big = []
    try:
        cs = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8')).get('charset') or ''
        miss_after_big = [ch for ch in cs if ch not in after]
    except Exception:
        pass
    rep = {
        'format': 'shuangji-full-charset-trajectory-report', 'created': __import__('time').strftime('%Y-%m-%d %H:%M:%S'),
        'codex_version': header.get('version'), 'rdp_eps': header.get('rdp_eps'), 'max_points_per_stroke': header.get('max_points_per_stroke'),
        'needed_chars': len(need), 'existing_before': len(existing) - len(fallback_chars), 'generated_missing': len(fallback_chars),
        'failed': failed, 'total_entries': header['total_chars'], 'languages': len(new_langs),
        'big_charset_missing_after': len(miss_after_big), 'big_charset_coverage': round((len(miss_after_big) == 0) and 1.0 or (1 - len(miss_after_big) / max(1, len(need))), 4),
        'bytes': len(payload), 'js_bytes': len(js),
        'fallback_chars': ''.join(fallback_chars),
    }
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    json.dump(rep, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: rep[k] for k in ('needed_chars', 'generated_missing', 'failed', 'total_entries', 'languages', 'big_charset_missing_after', 'bytes', 'js_bytes')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
