#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹后端 · 独立笔画轨迹识别引擎（不依赖前端 JS，不依赖浏览器）。

直接读取并解析 model/stroke_codex.bin（SJS3 / SJS3.1 细化笔画轨迹码表）：
  - 每条笔画保留 8bit(256 格) 坐标、RDP eps=1.2、每笔最多 32 点（SJS3.1）；
  - 支持“直接吃轨迹”：strokes / medians / trajectory / points / pixels 或 image_base64 / image_path；
  - 支持“直接识别轨迹”：用大模型原型先粗筛候选，再用细化笔画轨迹做双向距离变换 + 投影轮廓精排；
  - 支持把各种数据集里的轨迹统一转换成霜迹笔画轨迹格式（normalize_trajectory）。

命令行：
  python3 backend/stroke_trajectory.py --info
  python3 backend/stroke_trajectory.py --image path/to.png --topk 10
  python3 backend/stroke_trajectory.py --trajectory traj.json --topk 10
  python3 backend/stroke_trajectory.py --convert-jsonl in.jsonl out.jsonl
"""
import os, sys, json, math, base64, tempfile, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np

CODEX_PATH = os.path.join(ROOT, 'model', 'stroke_codex.bin')
_CODEX_CACHE = {}
_INDEX_CACHE = {}


# ---------------------------------------------------------------------------
# SJS3 / SJS3.1 笔画码表解析（纯 Python + numpy，独立于 web/stroke_codex.js）
# ---------------------------------------------------------------------------
class StrokeCodex:
    def __init__(self, path=None):
        self.path = path or CODEX_PATH
        raw = open(self.path, 'rb').read()
        if raw[:3] != b'SJS' or len(raw) < 12:
            raise ValueError('不是有效的笔画码表：%s' % self.path)
        self.magic = raw[:4].decode('ascii', 'replace')
        hlen = int.from_bytes(raw[4:8], 'little')
        self.header = json.loads(raw[8:8 + hlen].decode('utf-8'))
        self.version = str(self.header.get('version') or '3.0')
        self.grid = int(self.header.get('grid') or 256)
        self.rdp_eps = self.header.get('rdp_eps')
        self.max_points = self.header.get('max_points_per_stroke')
        self.languages = self.header.get('languages') or []
        self.order = []
        self.maps = {}
        base = 8 + hlen
        if raw[:4] == b'SJS3' or raw[:4] == b'SJS2':
            for hl in self.languages:
                lid = hl.get('id') or 'default'
                body = raw[base + int(hl.get('offset') or 0): base + int(hl.get('offset') or 0) + int(hl.get('bytes') or 0)]
                chars = hl.get('chars') or ''
                self.maps[lid] = self._parse_block(body, chars)
                self.order.append(lid)
                self.maps[lid]['meta'] = hl
        else:
            # SJS1 旧版：单语言，chars 在 header
            body = raw[base:]
            chars = self.header.get('chars') or ''
            self.maps['default'] = self._parse_block(body, chars)
            self.order.append('default')
        self._strokes_cache = {}

    @staticmethod
    def _parse_block(body, chars):
        chars = list(chars)
        n = len(chars)
        offsets = [0] * (n + 1)
        p = 0
        blen = len(body)
        for i in range(n):
            offsets[i] = p
            if p >= blen:
                break
            ns = body[p]; p += 1
            for _ in range(ns):
                if p >= blen:
                    break
                np_ = body[p]; p += 1
                p += np_ * 2
        offsets[n] = p
        index = {ch: i for i, ch in enumerate(chars)}
        return {'chars': chars, 'index': index, 'offsets': offsets, 'body': body, 'n': n}

    def _decode_strokes(self, lid, idx):
        key = (lid, idx)
        if key in self._strokes_cache:
            return self._strokes_cache[key]
        m = self.maps[lid]
        body = m['body']; p = m['offsets'][idx] if idx < len(m['offsets']) else len(body)
        strokes = []
        if p < len(body):
            ns = body[p]; p += 1
            for _ in range(ns):
                if p >= len(body):
                    break
                np_ = body[p]; p += 1
                st = []
                for _ in range(np_):
                    if p + 1 >= len(body):
                        break
                    st.append((body[p], body[p + 1])); p += 2
                if st:
                    strokes.append(st)
        self._strokes_cache[key] = strokes
        return strokes

    def resolve(self, ch, lang=None):
        if lang and lang in self.maps:
            m = self.maps[lang]
            if ch in m['index']:
                return lang, m['index'][ch]
        for lid in self.order:
            m = self.maps[lid]
            if ch in m['index']:
                return lid, m['index'][ch]
        return None, -1

    def strokes(self, ch, lang=None):
        lid, idx = self.resolve(ch, lang)
        if not lid:
            return None
        return self._decode_strokes(lid, idx)

    def has(self, ch, lang=None):
        lid, _ = self.resolve(ch, lang)
        return bool(lid)

    def all_chars(self):
        out = set()
        for lid in self.order:
            out.update(self.maps[lid]['chars'])
        return out

    def info(self):
        return {
            'path': os.path.relpath(self.path, ROOT).replace(os.sep, '/'),
            'magic': self.magic,
            'version': self.version,
            'grid': self.grid,
            'bit_depth': self.header.get('bit_depth'),
            'rdp_eps': self.rdp_eps,
            'max_points_per_stroke': self.max_points,
            'languages': len(self.order),
            'entries': sum(self.maps[x]['n'] for x in self.order),
            'language_stats': [
                {'id': lid, 'name': (self.maps[lid].get('meta') or {}).get('name', lid),
                 'n': self.maps[lid]['n'], 'bytes': len(self.maps[lid]['body'])}
                for lid in self.order
            ],
            'note': self.header.get('note'),
        }


def get_codex(path=None):
    p = os.path.abspath(path or CODEX_PATH)
    if p not in _CODEX_CACHE:
        _CODEX_CACHE[p] = StrokeCodex(p)
    return _CODEX_CACHE[p]


# ---------------------------------------------------------------------------
# 几何：渲染 / 骨架化 / 距离变换相似度（与 web/stroke_codex.js 同口径）
# ---------------------------------------------------------------------------
def _bbox(strokes):
    minx = miny = 1e18; maxx = maxy = -1e18; any_pt = False
    for st in strokes:
        for x, y in st:
            any_pt = True
            if x < minx: minx = x
            if x > maxx: maxx = x
            if y < miny: miny = y
            if y > maxy: maxy = y
    return (minx, miny, maxx, maxy) if any_pt else None


def _poly_len(st):
    total = 0.0
    for i in range(1, len(st or [])):
        dx = float(st[i][0]) - float(st[i - 1][0]); dy = float(st[i][1]) - float(st[i - 1][1])
        total += math.hypot(dx, dy)
    return total


def stroke_geometry(strokes):
    """轨迹几何指纹：笔画数、包围盒宽高比、总轨迹相对长度、逐笔中心位置/长度（保持笔画顺序）。
    位置/长度都相对本字包围盒归一化，因此对平移、整数缩放、坐标网格不同都不敏感，
    却能区分形近字「上下左右位置」「宽高」「每一笔长短」的差异（如 土/士、未/末、己/已/巳、日/曰）。
    """
    clean = [[(float(p[0]), float(p[1])) for p in st] for st in (strokes or []) if st]
    bb = _bbox(clean)
    if not bb:
        return None
    minx, miny, maxx, maxy = bb
    w = max(1e-6, maxx - minx); h = max(1e-6, maxy - miny); diag = math.hypot(w, h)
    lens = [_poly_len(st) for st in clean]
    maxlen = max(lens) if lens and max(lens) > 0 else 1.0
    total = sum(lens) or 1.0
    desc = []
    for st, ln in zip(clean, lens):
        cx = sum(p[0] for p in st) / max(1, len(st)); cy = sum(p[1] for p in st) / max(1, len(st))
        desc.append({'cx': (cx - minx) / w, 'cy': (cy - miny) / h, 'len': ln / maxlen, 'len_share': ln / total})
    return {'n': len(clean), 'aspect': w / h, 'total_rel': total / max(1e-6, diag), 'strokes': desc,
            'len_sorted': sorted(l / maxlen for l in lens)}


def stroke_geometry_similarity(g1, g2):
    """两套轨迹几何指纹的相似度（0..1）。顺序敏感项判定每笔长短/位置，多笔集合项兜底笔画顺序差异。"""
    if not g1 or not g2:
        return 0.0
    n1, n2 = g1['n'], g2['n']
    count_sim = 1.0 if n1 == n2 else max(0.0, 1.0 - abs(n1 - n2) / max(1, max(n1, n2)))
    log_ar = abs(math.log(max(1e-3, min(1e3, g1['aspect'])) / max(1e-3, min(1e3, g2['aspect']))))
    aspect_sim = math.exp(-min(3.0, log_ar))
    total_sim = min(g1['total_rel'], g2['total_rel']) / max(1e-9, max(g1['total_rel'], g2['total_rel']))
    s1, s2 = g1['strokes'], g2['strokes']
    m = min(len(s1), len(s2))
    if m > 0:
        pos_terms = []; len_terms = []
        for i in range(m):
            a, b = s1[i], s2[i]
            d = math.hypot(a['cx'] - b['cx'], a['cy'] - b['cy'])
            pos_terms.append(math.exp(-d / 0.22))
            len_terms.append(min(a['len'], b['len']) / max(1e-9, max(a['len'], b['len'])))
        pos_mean = sum(pos_terms) / len(pos_terms)
        len_order = sum(len_terms) / len(len_terms)
        # 排序后长度集合相似度：识别「同长度被调换位置」的 土/士 等，同时容忍不同数据源笔画顺序差异
        ls1, ls2 = g1['len_sorted'], g2['len_sorted']
        mm = min(len(ls1), len(ls2))
        len_set = sum(min(ls1[i], ls2[i]) / max(1e-9, max(ls1[i], ls2[i])) for i in range(mm)) / mm if mm else 0.0
        # 笔画数不同时按覆盖比例折减位置/长度项
        cover = m / max(1, max(n1, n2))
    else:
        pos_mean = len_order = len_set = 0.0; cover = 0.0
    # 顺序敏感（每笔位置+长短）占主体；排序集合只作弱兜底
    stroke_sim = cover * (0.50 * pos_mean + 0.36 * len_order + 0.14 * len_set)
    return max(0.0, min(1.0, 0.18 * count_sim + 0.20 * aspect_sim + 0.16 * total_sim + 0.46 * stroke_sim))


def render_strokes(strokes, grid=20):
    """把任意坐标的笔画折线渲染成 grid×grid 二值掩码（先 bbox 等比缩放居中，留 2 格边距）。"""
    bb = _bbox(strokes or [])
    if not bb:
        return None
    minx, miny, maxx, maxy = bb
    bw = max(1.0, maxx - minx); bh = max(1.0, maxy - miny)
    G = int(grid)
    sc = min((G - 4.0) / bw, (G - 4.0) / bh)
    ox = (G - bw * sc) / 2.0; oy = (G - bh * sc) / 2.0
    out = np.zeros((G, G), np.float32)

    def plot(x, y):
        ix = int(math.floor((x - minx) * sc + ox)); iy = int(math.floor((y - miny) * sc + oy))
        ix = max(0, min(G - 1, ix)); iy = max(0, min(G - 1, iy))
        out[iy, ix] = 1.0

    for st in strokes:
        if not st:
            continue
        if len(st) == 1:
            plot(st[0][0], st[0][1]); continue
        for i in range(1, len(st)):
            x0, y0 = st[i - 1][0], st[i - 1][1]
            x1, y1 = st[i][0], st[i][1]
            dx = x1 - x0; dy = y1 - y0
            steps = max(1, int(math.ceil(math.hypot(dx, dy) * sc * 1.5)))
            for k in range(steps + 1):
                t = k / steps
                plot(x0 + dx * t, y0 + dy * t)
    return out


def render_char(codex, ch, grid=20, lang=None):
    st = codex.strokes(ch, lang)
    if not st:
        return None
    return render_strokes(st, grid)


def _thin(bin_arr):
    """Zhang-Suen 细化（与前端 20×20 thin20 相同规则）。"""
    im = (bin_arr > 0).astype(np.uint8).copy()
    G = im.shape[0]
    changed = True; guard = 0
    while changed and guard < 20:
        guard += 1; changed = False
        for step in (0, 1):
            P = np.pad(im, 1)
            p2 = P[:-2, 1:-1]; p3 = P[:-2, 2:]; p4 = P[1:-1, 2:]; p5 = P[2:, 2:]
            p6 = P[2:, 1:-1]; p7 = P[2:, :-2]; p8 = P[1:-1, :-2]; p9 = P[:-2, :-2]
            B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            A = np.zeros_like(B)
            for i in range(8):
                A += ((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.uint8)
            if step == 0:
                m1 = p2 * p4 * p6; m2 = p4 * p6 * p8
            else:
                m1 = p2 * p4 * p8; m2 = p2 * p6 * p8
            rm = (im == 1) & (B >= 2) & (B <= 6) & (A == 1) & (m1 == 0) & (m2 == 0)
            if rm.any():
                im[rm] = 0; changed = True
    return im.astype(np.uint8)


def input_points(feature, G=20):
    """20×20 特征 → 细化骨架点 + 权重（返回 Nx3: x,y,weight）。"""
    f = np.asarray(feature, np.float32).reshape(G, G)
    mx = float(f.max()) if f.size else 0.0
    th = max(0.06, mx * 0.22)
    ink = f >= th
    if not ink.any():
        return np.zeros((0, 3), np.float32)
    sk = _thin(ink.astype(np.uint8)) > 0
    ys, xs = np.where(sk)
    if len(xs) == 0:
        ys, xs = np.where(ink)
    w = np.maximum(0.15, f[ys, xs])
    return np.stack([xs + 0.5, ys + 0.5, w], axis=1).astype(np.float32)


def _points_from_mask(mask):
    ys, xs = np.where(mask > 0)
    return np.stack([xs + 0.5, ys + 0.5], axis=1).astype(np.float32)


def similarity_with_points(cmask, feature, ipts, G=20):
    if cmask is None:
        return 0.0
    cpts = _points_from_mask(cmask)
    if cpts.size == 0 or ipts.size == 0:
        return 0.0
    # 对称最近距离（高斯衰减，抵抗噪点与粗细变化）
    diff = cpts[None, :, :] - ipts[:, None, :2]  # (Ni,Nc,2)
    d2 = (diff ** 2).sum(axis=2)
    dmin_i = np.sqrt(d2.min(axis=1))
    s1 = float((np.exp(-dmin_i / 2.2) * ipts[:, 2]).sum() / max(1e-9, ipts[:, 2].sum()))
    d2c = d2.min(axis=0)
    s2 = float(np.exp(-np.sqrt(d2c) / 2.2).mean())
    # 水平/垂直投影轮廓余弦
    f = np.asarray(feature, np.float32).reshape(G, G)
    ph = f.sum(axis=1); pv = f.sum(axis=0)
    chh = cmask.sum(axis=1); cv = cmask.sum(axis=0)
    def cos(a, b):
        d = float((a * b).sum()); na = float((a * a).sum()); nb = float((b * b).sum())
        return d / max(1e-9, math.sqrt(na) * math.sqrt(nb))
    proj = (cos(ph, chh) + cos(pv, cv)) / 2.0
    # 几何补充项：宽高比（aspect）、相对质心位置（pos）、骨架轨迹长度/密度（len）
    # 在 20×20 归一化坐标里比较，对应形近字「上下左右位置 / 宽高 / 轨迹长短」差异（如 土/士、未/末、己/已/巳、日/曰）
    geo = 0.5
    try:
        def _geo_pts(pts_x, pts_y):
            xs = np.asarray(pts_x, np.float32); ys = np.asarray(pts_y, np.float32)
            if xs.size == 0: return None
            x0, x1 = float(xs.min()), float(xs.max()); y0, y1 = float(ys.min()), float(ys.max())
            w = max(1.0, x1 - x0); h = max(1.0, y1 - y0)
            return {'aspect': w / h, 'cx': (float(xs.mean()) - x0) / w, 'cy': (float(ys.mean()) - y0) / h,
                    'len_rel': float(xs.size) / max(1.0, math.hypot(w, h))}
        cg = _geo_pts(cpts[:, 0], cpts[:, 1]); ig = _geo_pts(ipts[:, 0], ipts[:, 1])
        if cg and ig:
            ar = math.exp(-min(2.5, abs(math.log(max(1e-3, min(1e3, cg['aspect'])) / max(1e-3, min(1e3, ig['aspect']))))))
            pd = math.hypot(cg['cx'] - ig['cx'], cg['cy'] - ig['cy'])
            ps = math.exp(-pd / 0.28)
            ls = min(cg['len_rel'], ig['len_rel']) / max(1e-6, max(cg['len_rel'], ig['len_rel']))
            geo = 0.34 * ar + 0.36 * ps + 0.30 * ls
    except Exception:
        geo = 0.5
    return max(0.0, 0.31 * s1 + 0.31 * s2 + 0.24 * proj + 0.14 * geo)


def similarity_char(codex, ch, feature, G=20, lang=None, ipts=None):
    mask = render_char(codex, ch, G, lang)
    if mask is None:
        return 0.0
    if ipts is None:
        ipts = input_points(feature, G)
    return similarity_with_points(mask, feature, ipts, G)


# ---------------------------------------------------------------------------
# 轨迹格式统一：各种数据集的 strokes / medians / trajectory / points / pixels
# ---------------------------------------------------------------------------
def _num_list(x):
    if isinstance(x, np.ndarray):
        return x.tolist()
    return x


def normalize_strokes(obj):
    """从多种轨迹结构提取笔画折线 [[x,y]...]。支持 dict(strokes/medians/trajectory/paths/points)、
    嵌套列表、扁平 [x0,y0,x1,y1,...]、以及 {pixels,w,h} 像素轨迹（转成栅格采样折线）。"""
    obj = _num_list(obj)
    if isinstance(obj, dict):
        for k in ('strokes', 'medians', 'trajectory', 'trajectories', 'paths', 'glyph_strokes'):
            if k in obj and obj[k] is not None:
                val = obj[k]
                if k == 'trajectory' and isinstance(val, dict):
                    return normalize_strokes(val)
                return normalize_strokes(val)
        if 'points' in obj and obj['points'] is not None:
            return normalize_strokes({'strokes': [obj['points']]})
        if 'pixels' in obj and obj['pixels'] is not None:
            return _strokes_from_pixels(obj['pixels'], obj.get('w'), obj.get('h'))
        return []
    if not isinstance(obj, (list, tuple)):
        return []
    if len(obj) == 0:
        return []
    def is_pt(p):
        return isinstance(p, (list, tuple, np.ndarray)) and len(p) >= 2 and isinstance(p[0], (int, float, np.floating, np.integer))
    # 扁平坐标数组 [x0,y0,x1,y1,...]
    if all(isinstance(v, (int, float, np.floating, np.integer)) for v in obj) and len(obj) % 2 == 0:
        pts = [[float(obj[i]), float(obj[i + 1])] for i in range(0, len(obj), 2)]
        return [pts] if pts else []
    # 单条折线 [[x,y],...]
    if all(is_pt(p) for p in obj):
        return [[[float(p[0]), float(p[1])] for p in obj]]
    # 多条笔画 [[[x,y],...], ...]
    strokes = []
    for st in obj:
        if not st:
            continue
        if all(is_pt(p) for p in st):
            strokes.append([[float(p[0]), float(p[1])] for p in st])
        elif isinstance(st, dict):
            strokes.extend(normalize_strokes(st))
        elif all(isinstance(v, (int, float, np.floating, np.integer)) for v in st) and len(st) % 2 == 0:
            strokes.append([[float(st[i]), float(st[i + 1])] for i in range(0, len(st), 2)])
    return strokes


def _strokes_from_pixels(pixels, w=None, h=None):
    """像素轨迹（如去噪轨迹数据集 pixels=[x0,y0,...]）→ 栅格轨迹折线（按行采样，归一化到 bbox）。"""
    arr = np.asarray(pixels, np.float32)
    if arr.size < 2:
        return []
    pts = arr[: (arr.size // 2) * 2].reshape(-1, 2)
    if len(pts) == 0:
        return []
    # 按 y 行聚合中心线，限制点数，作为“轨迹线”输入渲染/识别
    ys = np.round(pts[:, 1]).astype(np.int64)
    order = np.argsort(ys, kind='stable')
    pts = pts[order]; ys = ys[order]
    rows = []
    start = 0
    for i in range(1, len(ys) + 1):
        if i == len(ys) or ys[i] != ys[start]:
            chunk = pts[start:i]
            rows.append([float(chunk[:, 0].mean()), float(chunk[:, 1].mean())])
            start = i
    if len(rows) > 64:
        idx = np.linspace(0, len(rows) - 1, 64).round().astype(int)
        rows = [rows[i] for i in idx]
    return [rows]


def quantize_strokes(strokes, grid=256, margin=8):
    """把任意坐标的笔画统一量化成 0..255 网格（保持宽高比，居中，留 margin）。"""
    strokes = [[(float(x), float(y)) for x, y in st] for st in strokes if st]
    bb = _bbox(strokes)
    if not bb:
        return []
    minx, miny, maxx, maxy = bb
    bw = max(1e-6, maxx - minx); bh = max(1e-6, maxy - miny)
    inner = grid - margin * 2
    sc = min(inner / bw, inner / bh)
    ox = (grid - bw * sc) / 2.0; oy = (grid - bh * sc) / 2.0
    out = []
    for st in strokes:
        q = []
        for x, y in st:
            px = int(round(min(grid - 1, max(0, (x - minx) * sc + ox))))
            py = int(round(min(grid - 1, max(0, (y - miny) * sc + oy))))
            if not q or q[-1] != [px, py]:
                q.append([px, py])
        if len(q) > 255:
            idx = np.linspace(0, len(q) - 1, 255).round().astype(int)
            q = [q[i] for i in idx]
        if q:
            out.append(q)
    return out


def normalize_trajectory(obj, grid=256):
    """转换任意数据集轨迹为标准霜迹笔画轨迹格式（shuangji-stroke-trajectory v1.0）。

    归一化口径：坐标按包围盒等比缩放到 grid 网格居中；若输入点带 [x,y,width] 笔宽或 brush 画像，
    同步输出归一化笔锋/粗细画像 brush（笔宽÷包围盒最大边×100、粗细变异、起收笔锋、顿笔峰值、轨迹密度），
    因此不同分辨率/字号的轨迹与笔锋可以直接互相比对。
    """
    raw_brush = None
    try:
        if isinstance(obj, dict):
            if isinstance(obj.get('brush'), dict):
                raw_brush = brush_profile(None, obj.get('brush'))
            elif isinstance(obj.get('strokes'), list):
                raw_brush = brush_profile(obj.get('strokes'))
    except Exception:
        raw_brush = None
    strokes = normalize_strokes(obj)
    q = quantize_strokes(strokes, grid=grid, margin=8)
    out = {
        'format': 'shuangji-stroke-trajectory',
        'version': '1.0',
        'grid': grid,
        'bit_depth': 8,
        'stroke_count': len(q),
        'point_count': sum(len(s) for s in q),
        'strokes': q,
    }
    if raw_brush:
        out['brush'] = raw_brush
    return out


# ---------------------------------------------------------------------------
# 大模型原型预筛 + 细化轨迹精排
# ---------------------------------------------------------------------------
def _load_index(model_path=None):
    import model_file_engine as mfe
    key = os.path.abspath(model_path or mfe.DEFAULT_MODEL)
    if key not in _INDEX_CACHE:
        m, mp = mfe.load_model_file(model_path)
        idx = mfe.build_index(m); idx['path'] = mp
        _INDEX_CACHE[key] = idx
    return _INDEX_CACHE[key]


def model_candidates(feature_grid, index, topn=60):
    """用大模型原型矩阵给候选字打分（与前端原型点积同口径），返回 {char: (score, group)}。"""
    q = np.asarray(feature_grid, np.float32).reshape(-1)
    norm = float(np.linalg.norm(q)) or 1.0
    q = q / norm
    best = {}
    for name, cs, mat, norms in index['groups']:
        if mat.shape[1] != q.size:
            continue
        scores = (mat @ q) / norms
        k = min(topn, len(scores))
        if k <= 0:
            continue
        idxs = np.argpartition(-scores, k - 1)[:k]
        for ci in idxs:
            ci = int(ci)
            ch = cs[ci] if ci < len(cs) else ''
            if not ch:
                continue
            sc = float(scores[ci])
            if ch not in best or sc > best[ch][0]:
                best[ch] = (sc, name)
    return best


def _feature_from_image(path, n=20):
    import model_file_engine as mfe
    v = mfe.extract_feature(path, n=n, binary=False)
    if v is None:
        return None
    return np.asarray(v, np.float32).reshape(n, n)


def _feature_from_pixels(obj, n=20):
    """像素轨迹（pixels + w/h）→ n×n 骨架特征：先按 bbox 归一化散布，再 1px 膨胀/最大池化。"""
    arr = np.asarray(obj.get('pixels') or [], np.float32)
    if arr.size < 2:
        return None
    pts = arr[: (arr.size // 2) * 2].reshape(-1, 2)
    if len(pts) < 2:
        return None
    mn = pts.min(axis=0); mx = pts.max(axis=0); span = np.maximum(1.0, mx - mn)
    hi = 64
    canvas = np.zeros((hi, hi), np.float32)
    gx = np.clip(((pts[:, 0] - mn[0]) / span[0] * (hi - 1)).round().astype(int), 0, hi - 1)
    gy = np.clip(((pts[:, 1] - mn[1]) / span[1] * (hi - 1)).round().astype(int), 0, hi - 1)
    canvas[gy, gx] = 1.0
    # 1px 十字膨胀，避免稀疏点阈值化后丢线
    dil = canvas.copy()
    dil[1:, :] = np.maximum(dil[1:, :], canvas[:-1, :]); dil[:-1, :] = np.maximum(dil[:-1, :], canvas[1:, :])
    dil[:, 1:] = np.maximum(dil[:, 1:], canvas[:, :-1]); dil[:, :-1] = np.maximum(dil[:, :-1], canvas[:, 1:])
    # 面积池化到 n×n
    step = hi // n
    small = dil.reshape(n, step, n, step).max(axis=(1, 3))
    # 居中到 n×n 画布（bbox 已经铺满）
    s = float(small.sum()) or 1.0
    return small / s


def _pearson(a, b):
    a = np.asarray(a, np.float32).ravel(); b = np.asarray(b, np.float32).ravel()
    if a.size != b.size or a.size == 0:
        return 0.0
    a = a - float(a.mean()); b = b - float(b.mean())
    na = float(np.linalg.norm(a)); nb = float(np.linalg.norm(b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _model_root(root=None):
    if root:
        return root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mask_to_32(payload):
    """把任意噪声轨迹输入（32×32 feature、pixels+w/h、归一化 blocks、mask_base64）转成 32×32 掩码。"""
    def from_arr(arr, n):
        arr = np.asarray(arr, np.float32)
        if arr.size == 1024:
            return arr.reshape(32, 32)
        if arr.size in (400, 256, 784, 900, 1600, 4096):
            s = int(round(math.sqrt(arr.size)))
            a2 = arr.reshape(s, s)
            # 面积池化到 32×32
            ys = (np.arange(32) * s // 32); xs = ys.copy()
            return a2[np.ix_(ys, xs)]
        return None
    if payload.get('feature') is not None:
        m = from_arr(payload.get('feature'), 32)
        if m is not None: return m
    if payload.get('mask') is not None:
        m = from_arr(payload.get('mask'), 32)
        if m is not None: return m
    if payload.get('mask_base64'):
        raw = base64.b64decode(str(payload.get('mask_base64')))
        arr = np.frombuffer(raw, np.uint8)
        if payload.get('mask_size'):
            s = int(payload.get('mask_size')); 
            if s * s == arr.size:
                m = arr.reshape(s, s).astype(np.float32)
                if s != 32: m = m[np.ix_((np.arange(32) * s // 32), (np.arange(32) * s // 32))]
                return m
        if arr.size == 1024: return arr.reshape(32, 32).astype(np.float32)
    if payload.get('blocks') is not None and isinstance(payload.get('blocks'), list):
        m = np.zeros((32, 32), np.float32)
        for b in payload.get('blocks') or []:
            if not isinstance(b, dict): continue
            try:
                x = float(b.get('x', 0)); y = float(b.get('y', 0)); w = float(b.get('w', 0)); h = float(b.get('h', 0))
            except Exception:
                continue
            x0 = max(0, min(31, int(round(x * 32)))); y0 = max(0, min(31, int(round(y * 32))))
            x1 = max(x0 + 1, min(32, int(round((x + w) * 32)))); y1 = max(y0 + 1, min(32, int(round((y + h) * 32))))
            m[y0:y1, x0:x1] = 1.0
        return m
    if payload.get('pixels') is not None:
        px = payload.get('pixels') or []; w = int(payload.get('w') or 0); h = int(payload.get('h') or 0)
        m = np.zeros((32, 32), np.float32)
        if w > 0 and h > 0:
            for i in range(0, len(px) - 1, 2):
                try:
                    gx = max(0, min(31, int(float(px[i]) * 32 / w))); gy = max(0, min(31, int(float(px[i + 1]) * 32 / h)))
                    m[gy, gx] = 1.0
                except Exception:
                    pass
        return m if m.any() else None
    return None


def noise_trajectory_predict(payload, root=None):
    """大模型直接吃噪声轨迹：噪声掩码/坐标块/像素轨迹/去噪轨迹指纹 → 噪声原型分类 + 模型侧去噪决策。

    payload 支持：
      - {'fp','w','h'}：去噪轨迹记忆指纹（匹配 model/noise_trajectory_model.json 的轨迹模式）
      - {'feature'|'mask': 1024/400/256...}：噪声掩码
      - {'blocks': [{x,y,w,h}...]}：归一化噪声块轨迹（0..1）
      - {'pixels': [x0,y0,...], 'w':..,'h':..}：像素噪声轨迹
      - {'image_base64'}：噪声小图（可选，转掩码）
    返回 label / noise_score / is_noise / decision（erase|keep）/ policy（模型侧 noise_policy 与阈值）。
    """
    if not isinstance(payload, dict):
        payload = {}
    rt = _model_root(root)
    out = {'ok': True, 'format': 'shuangji-noise-trajectory-predict', 'version': '1.0',
           'model': 'noise_model.json + noise_trajectory_model.json + runtime_logic.json#noise_policy'}
    try:
        nm = json.load(open(os.path.join(rt, 'model', 'noise_model.json'), encoding='utf-8'))
    except Exception as e:
        return {'ok': False, 'error': '噪声原型模型加载失败：' + str(e)}
    try:
        logic = json.load(open(os.path.join(rt, 'model', 'runtime_logic.json'), encoding='utf-8'))
        policy = logic.get('noise_policy') or {}
    except Exception:
        policy = {}
    min_score = float(policy.get('noise_model_min_score', 0.55))
    out['policy'] = {'noise_model_min_score': min_score,
                     'protect_near_glyph_px': policy.get('protect_near_glyph_px', 2),
                     'when_to_denoise': policy.get('decision_notes') or policy.get('notes') or []}
    # 1) 去噪轨迹记忆指纹/模式匹配（大模型自带的噪声轨迹模型）
    try:
        tm = json.load(open(os.path.join(rt, 'model', 'noise_trajectory_model.json'), encoding='utf-8'))
        pats = tm.get('patterns') or []
        fp = payload.get('fp') or payload.get('fingerprint')
        if fp:
            for pat in pats:
                if str(pat.get('fp')) == str(fp):
                    out.update({'label': '去噪轨迹模型精确匹配', 'noise_score': 1.0, 'is_noise': True,
                                'decision': 'erase', 'reason': '匹配已训练去噪轨迹模式（' + str(len(pat.get('blocks') or [])) + ' 个轨迹块）',
                                'trajectory_pattern': {'fp': fp, 'blocks': len(pat.get('blocks') or [])},
                                'candidates': [{'label': '去噪轨迹模型精确匹配', 'score': 1.0}]})
                    return out
        if payload.get('blocks') is not None:
            # 与训练轨迹块布局的粗略匹配：块数 + 块中心平均距离
            qblocks = payload.get('blocks') or []
            best = None
            for pat in pats:
                pblocks = pat.get('blocks') or []
                if not pblocks or not qblocks: continue
                nsim = min(len(pblocks), len(qblocks)) / max(1, max(len(pblocks), len(qblocks)))
                ds = []
                for i in range(min(len(pblocks), len(qblocks))):
                    a = pblocks[i]; b = qblocks[i]
                    try:
                        ax = float(a.get('x', 0)) + float(a.get('w', 0)) / 2; ay = float(a.get('y', 0)) + float(a.get('h', 0)) / 2
                        bx = float(b.get('x', 0)) + float(b.get('w', 0)) / 2; by = float(b.get('y', 0)) + float(b.get('h', 0)) / 2
                        ds.append(math.hypot(ax - bx, ay - by))
                    except Exception:
                        pass
                if ds:
                    sc = nsim * math.exp(-(sum(ds) / len(ds)) / 0.08)
                    if not best or sc > best[0]: best = (sc, pat.get('fp'))
            if best and best[0] >= 0.72:
                out.update({'label': '去噪轨迹模型模式匹配', 'noise_score': round(best[0], 4), 'is_noise': True,
                            'decision': 'erase', 'reason': '噪声块布局匹配去噪轨迹模式 ' + str(best[1]),
                            'trajectory_pattern': {'fp': best[1], 'score': round(best[0], 4)},
                            'candidates': [{'label': '去噪轨迹模型模式匹配', 'score': round(best[0], 4)}]})
                return out
    except Exception:
        pass
    # 2) 噪声原型模型（32×32 掩码 Pearson 相关，均值中心化避免全黑/全白高分）
    mask = _mask_to_32(payload)
    if mask is None:
        return {'ok': False, 'error': '未提供可分类的噪声轨迹（feature/mask/blocks/pixels/fp）'}
    out['trajectory'] = {'source': 'mask', 'grid': 32, 'ink_ratio': round(float((mask > 0).mean()), 4)}
    protos = []
    for p in nm.get('prototypes') or []:
        try:
            raw = base64.b64decode(p.get('b64', ''))
            arr = np.frombuffer(raw, np.uint8).astype(np.float32)
            s = int(nm.get('mask_size') or 32)
            if arr.size != s * s: continue
            protos.append((p.get('label') or 'noise', arr.reshape(s, s)))
        except Exception:
            continue
    if not protos:
        return {'ok': False, 'error': '噪声原型模型为空'}
    scored = []
    for label, pmat in protos:
        if pmat.shape != mask.shape:
            ys = (np.arange(32) * pmat.shape[0] // 32); xs = ys.copy(); pmat = pmat[np.ix_(ys, xs)]
        scored.append({'label': label, 'score': round(_pearson(mask, pmat), 4)})
    scored.sort(key=lambda x: -x['score'])
    top = scored[0]
    is_noise = bool(top['score'] >= min_score)
    # 若请求带 near_glyph 标记（靠近大字笔画），按模型 noise_policy 保护笔画不擦
    near = bool(payload.get('near_glyph') or payload.get('nearGlyph'))
    if near:
        decision, reason = 'keep', '模型 noise_policy：靠近字形笔画的内点（protect_near_glyph_px=%s）不按噪点擦除' % policy.get('protect_near_glyph_px', 2)
    elif is_noise:
        decision, reason = 'erase', '噪声原型相似度 %.3f ≥ 模型阈值 %.2f（%s）' % (top['score'], min_score, top['label'])
    else:
        decision, reason = 'keep', '噪声原型相似度 %.3f < 模型阈值 %.2f，更像文字笔画/保留' % (top['score'], min_score)
    out.update({'label': top['label'], 'noise_score': top['score'], 'is_noise': is_noise,
                'decision': decision, 'reason': reason, 'candidates': scored})
    return out


# ---------------------------------------------------------------------------
# 笔锋 / 粗细画像（与前端 web/stroke_codex.js、tools/build_stroke_brush_profiles.py 同口径）
# 归一化：坐标按自身包围盒最大边=1；笔宽=局部半径像素÷包围盒最大边×100（参考画像用 64×64 墨迹 EDT÷52×100）。
# ---------------------------------------------------------------------------
_BRUSH_CACHE = {}
_BRUSH_FIELDS = ('width_pct', 'thickness_cv_pct', 'tip_ratio_pct', 'peak_ratio_pct', 'trajectory_density_pct')


def _brush_profiles(root=None):
    rt = root or ROOT
    jp = os.path.join(rt, 'model', 'stroke_brush_profiles.json')
    if jp not in _BRUSH_CACHE:
        try:
            _BRUSH_CACHE[jp] = json.load(open(jp, encoding='utf-8')).get('profiles') or {}
        except Exception:
            _BRUSH_CACHE[jp] = {}
    return _BRUSH_CACHE[jp]


def reference_brush(ch, root=None):
    p = _brush_profiles(root).get(ch)
    if not p or len(p) < 5:
        return None
    return {'width_pct': float(p[0]), 'thickness_cv_pct': float(p[1]), 'tip_ratio_pct': float(p[2]),
            'peak_ratio_pct': float(p[3]), 'trajectory_density_pct': float(p[4]), 'source': 'reference'}


_FONT_BRUSH_CACHE = {}


def _font_brush_resource(root=None):
    """加载全字体家族×全字表笔锋画像 FBP1（28 家族 × 7165 字 × 20B）。"""
    rt = root or ROOT
    bp = os.path.join(rt, 'model', 'font_brush_profiles.bin')
    if bp not in _FONT_BRUSH_CACHE:
        try:
            raw = open(bp, 'rb').read()
            if raw[:4] != b'FBP1': raise ValueError('bad FBP1')
            hlen = int.from_bytes(raw[4:8], 'little')
            h = json.loads(raw[8:8 + hlen].decode('utf-8'))
            data = raw[8 + hlen:]
            fams = {f.get('id'): f for f in (h.get('families') or [])}
            _FONT_BRUSH_CACHE[bp] = {'header': h, 'data': data, 'families': fams, 'charset': h.get('charset') or '',
                                     'bpc': int(h.get('bytes_per_char') or 20)}
        except Exception:
            _FONT_BRUSH_CACHE[bp] = None
    return _FONT_BRUSH_CACHE[bp]


def font_brush_families(root=None):
    res = _font_brush_resource(root)
    if not res: return []
    return [{'id': f.get('id'), 'name': f.get('name'), 'charset_size': f.get('charset_size'), 'covered': f.get('covered')} for f in (res['header'].get('families') or [])]


def reference_brush_font(ch, family=None, root=None):
    """取指定字体家族的逐字/逐笔笔锋画像；family 为空或不存在时返回 None。"""
    res = _font_brush_resource(root)
    if not res or not family: return None
    f = res['families'].get(str(family))
    if not f: return None
    ci = res['charset'].find(ch)
    if ci < 0: return None
    bpc = res['bpc']; off = int(f.get('data_start') or 0) + ci * bpc
    b = res['data'][off:off + bpc]
    if len(b) < 20 or b[0] == 0: return None
    sw = [float(x) for x in b[6:14] if x]
    return {'width_pct': float(b[0]), 'thickness_cv_pct': float(b[1]), 'tip_ratio_pct': float(b[2]),
            'peak_ratio_pct': float(b[3]), 'trajectory_density_pct': float(b[4]), 'strokes': int(b[5]),
            'stroke_widths_pct': sw, 'corner_pct': float(b[14]), 'detached_pct': float(b[15]),
            'font_family': str(family), 'source': 'reference_font'}


def _turn_stats_strokes(strokes):
    turns = []
    for st in (strokes or []):
        if not st or len(st) < 3: continue
        for i in range(1, len(st) - 1):
            a, b, c = st[i - 1], st[i], st[i + 1]
            v1 = (float(b[0]) - float(a[0]), float(b[1]) - float(a[1]))
            v2 = (float(c[0]) - float(b[0]), float(c[1]) - float(b[1]))
            n1 = math.hypot(*v1); n2 = math.hypot(*v2)
            if n1 < 1e-6 or n2 < 1e-6: continue
            cosv = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
            turns.append(math.degrees(math.acos(cosv)))
    if not turns: return None
    return round(100.0 * sum(1 for t in turns if t >= 45.0) / len(turns), 2)


def brush_profile(strokes, brush=None):
    """从显式笔宽轨迹点 [x,y,width] 或调用方给定 brush 字典得到归一化笔锋画像；无笔宽返回 None。"""
    if isinstance(brush, dict) and brush.get('width_pct') is not None:
        return {k: float(brush.get(k) or 0) for k in _BRUSH_FIELDS} | {'source': brush.get('source') or 'caller'}
    if isinstance(brush, (list, tuple)) and len(brush) >= 5:
        return {'width_pct': float(brush[0]), 'thickness_cv_pct': float(brush[1]), 'tip_ratio_pct': float(brush[2]),
                'peak_ratio_pct': float(brush[3]), 'trajectory_density_pct': float(brush[4]), 'source': 'caller'}
    if not strokes:
        return None
    pts_all = []; ws_raw = []; xs = []; ys = []; stroke_eps = []
    for st in strokes:
        if not st:
            continue
        cur = []
        for p in st:
            try:
                x = float(p[0]); y = float(p[1])
            except Exception:
                continue
            xs.append(x); ys.append(y); cur.append((x, y))
            if len(p) >= 3:
                try:
                    w = float(p[2])
                except Exception:
                    w = 0.0
                if w > 0:
                    ws_raw.append(w); pts_all.append(w)
        if len(cur) >= 2 and len(st[0]) >= 3 and len(st[-1]) >= 3:
            try:
                aw = float(st[0][2]); bw = float(st[-1][2])
                if aw > 0: stroke_eps.append(aw)
                if bw > 0: stroke_eps.append(bw)
            except Exception:
                pass
    if not ws_raw or not xs:
        return None
    span = max(1e-6, max(xs) - min(xs), max(ys) - min(ys))
    wPct = np.asarray(ws_raw, np.float32) / span * 100.0
    mean = float(wPct.mean())
    if mean <= 0:
        return None
    cv = float(wPct.std() / mean * 100.0)
    p95 = float(np.percentile(wPct, 95))
    tip = 1.0
    if stroke_eps:
        tip = (float(np.mean(stroke_eps)) / span * 100.0) / mean
    total_len = 0.0
    for st in strokes:
        pts = [(float(p[0]), float(p[1])) for p in (st or []) if p is not None and len(p) >= 2]
        for i in range(1, len(pts)):
            total_len += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
    # 每一笔的粗细：各笔平均笔宽 ÷ 整字均宽×100，降序取前 8（与字体家族画像 sw0..sw7 同口径）
    sws = []
    for st in strokes:
        vals = []
        for p in (st or []):
            if len(p) >= 3:
                try:
                    w = float(p[2])
                    if w > 0: vals.append(w)
                except Exception:
                    pass
        if vals: sws.append((sum(vals) / len(vals)) / max(1e-6, span * mean / 100.0) * 100.0)
    sws = sorted(sws, reverse=True)[:8]
    out = {'width_pct': round(mean, 2), 'thickness_cv_pct': round(min(150.0, cv), 2),
           'tip_ratio_pct': round(min(165.0, max(35.0, tip * 100.0)), 2),
           'peak_ratio_pct': round(min(250.0, p95 / mean * 100.0), 2),
           'trajectory_density_pct': round(total_len / span * 100.0, 2), 'source': 'input'}
    if sws:
        out['strokes'] = len([st for st in strokes if st])
        out['stroke_widths_pct'] = [round(min(250.0, max(15.0, x)), 2) for x in sws]
    cs = _turn_stats_strokes(strokes)
    if cs is not None: out['corner_pct'] = cs
    return out


def brush_profile_from_mask(mask, G=20):
    """从 G×G 墨迹掩码提取归一化笔锋画像（EDT + 骨架端点，与前端 brushProfileFromMask / 参考画像同口径）。"""
    arr = np.asarray(mask, np.float32).reshape(G, G)
    ys, xs = np.where(arr > 0.06)
    if xs.size < 2:
        return None
    minx, maxx, miny, maxy = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    span = float(max(1e-6, maxx - minx + 1, maxy - miny + 1))
    binm = arr > max(0.06, float(arr.max()) * 0.22)
    ys, xs = np.where(binm)
    if xs.size < 2:
        return None
    sk = _thin(binm.astype(np.uint8)) > 0
    sks = np.argwhere(sk)
    if sks.size == 0:
        sks = np.argwhere(binm)
    # 骨架像素到背景（含画布外 2 格边界）的欧氏距离
    bg = np.argwhere(~binm)
    pad_pts = []
    for y in (-2, -1, G, G + 1):
        for x in range(-2, G + 2): pad_pts.append((y, x))
    for x in (-2, -1, G, G + 1):
        for y in range(-2, G + 2): pad_pts.append((y, x))
    bgall = np.vstack([bg, np.asarray(pad_pts, np.int32)]) if bg.size else np.asarray(pad_pts, np.int32)
    d2 = ((sks[:, None, :].astype(np.float32) - bgall[None, :, :].astype(np.float32)) ** 2).sum(axis=2)
    dist = np.sqrt(d2.min(axis=1))
    ws = np.maximum(0.5, 2.0 * dist - 1.0).astype(np.float32)
    mean = float(ws.mean())
    if mean <= 0:
        return None
    sd = float(ws.std())
    p95 = float(np.percentile(ws, 95))
    # 8 邻域邻接数 <=1 的骨架端点为起收笔
    epw = []
    sk_set = set((int(y), int(x)) for y, x in sks)
    for idx, (y, x) in enumerate(sks):
        nb = 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0: continue
                if (int(y) + dy, int(x) + dx) in sk_set: nb += 1
        if nb <= 1: epw.append(float(ws[idx]))
    tip = (sum(epw) / len(epw) / mean) if epw else 1.0
    scale = 100.0 / span
    # 骨架连通分支/断笔（凌空、飞白、断笔）与逐区域粗细
    try:
        from scipy.ndimage import label as _ndlabel
        ncomp = int(_ndlabel(sk.astype(np.uint8), structure=np.ones((3, 3), int))[1])
    except Exception:
        ncomp = 1
    out = {'width_pct': round(mean * scale, 2), 'thickness_cv_pct': round(min(150.0, sd / mean * 100.0), 2),
           'tip_ratio_pct': round(min(165.0, max(35.0, tip * 100.0)), 2),
           'peak_ratio_pct': round(min(250.0, p95 / mean * 100.0), 2),
           'trajectory_density_pct': round(len(sks) * scale, 2), 'components': ncomp,
           'detached_pct': round(min(100.0, 100.0 * max(0, ncomp - 1) / max(1, len(epw) // 2 or ncomp)), 2),
           'source': 'mask'}
    return out


def brush_similarity(a, b):
    if not a or not b:
        return 0.0
    wa = max(0.5, float(a.get('width_pct') or 0)); wb = max(0.5, float(b.get('width_pct') or 0))
    width_sim = math.exp(-min(3.0, abs(math.log(wa / wb))))
    cv_sim = max(0.0, 1.0 - min(1.0, abs(float(a.get('thickness_cv_pct') or 0) - float(b.get('thickness_cv_pct') or 0)) / 80.0))
    tip_sim = max(0.0, 1.0 - min(1.0, abs(float(a.get('tip_ratio_pct') or 100) - float(b.get('tip_ratio_pct') or 100)) / 80.0))
    peak_sim = max(0.0, 1.0 - min(1.0, abs(float(a.get('peak_ratio_pct') or 100) - float(b.get('peak_ratio_pct') or 100)) / 100.0))
    da = max(1.0, float(a.get('trajectory_density_pct') or 0)); db = max(1.0, float(b.get('trajectory_density_pct') or 0))
    den_sim = min(da, db) / max(da, db)
    base = 0.34 * width_sim + 0.18 * cv_sim + 0.18 * tip_sim + 0.12 * peak_sim + 0.18 * den_sim
    # 附加：每一笔每一画的粗细（逐笔宽度向量）+ 棱角 + 凌空断笔（双方都有时生效，避免单边捏造）
    extra = 0.0; avail = 0.0
    sa = a.get('stroke_widths_pct'); sb = b.get('stroke_widths_pct')
    if isinstance(sa, (list, tuple)) and sa and isinstance(sb, (list, tuple)) and sb:
        m = min(len(sa), len(sb)); diffs = []
        for i in range(m):
            va = max(1.0, float(sa[i])); vb = max(1.0, float(sb[i]))
            diffs.append(abs(va - vb))
        # 笔数不同按覆盖折减
        cover = m / max(1, max(len(sa), len(sb)))
        sw_sim = max(0.0, 1.0 - min(1.0, (sum(diffs) / m) / 80.0)) * cover
        extra += 0.08 * sw_sim; avail += 0.08
    if a.get('corner_pct') is not None and b.get('corner_pct') is not None:
        c_sim = max(0.0, 1.0 - min(1.0, abs(float(a.get('corner_pct') or 0) - float(b.get('corner_pct') or 0)) / 60.0))
        extra += 0.04 * c_sim; avail += 0.04
    if a.get('detached_pct') is not None and b.get('detached_pct') is not None:
        d_sim = max(0.0, 1.0 - min(1.0, abs(float(a.get('detached_pct') or 0) - float(b.get('detached_pct') or 0)) / 60.0))
        extra += 0.03 * d_sim; avail += 0.03
    if avail > 0:
        # 把附加项按权重并入，不改变原有主分量相对比例上限
        total_w = 1.0 - avail
        return max(0.0, min(1.0, base * total_w + extra))
    return max(0.0, min(1.0, base))


def recognize_trajectory(payload, candidates=None, topk=10, model_path=None, lang=None, topn=60):
    """后端直接识别轨迹 / 图片 / 特征向量。

    payload 支持：
      - {'image_path': '...'} 或 {'image_base64': '...'}：直接识别图片（含笔画轨迹复核）
      - {'strokes'|'medians'|'trajectory'|'points': ...}：直接吃轨迹
      - {'pixels': [...], 'w':..., 'h':...}：像素轨迹（去噪轨迹/骨架点集）
      - {'feature': [...400]}：20×20 特征
    返回：primary、text、candidates（含 model_score / stroke_sim / rank_score）、trajectory 信息。
    """
    if not isinstance(payload, dict):
        payload = {'strokes': payload}
    codex = get_codex()
    G = 20
    tinfo = {'source': 'unknown', 'grid': G, 'stroke_count': 0, 'point_count': 0,
             'codex_version': codex.version, 'rdp_eps': codex.rdp_eps, 'max_points_per_stroke': codex.max_points}
    tmp_path = None
    feature_grid = None
    converted = None
    source = ''
    try:
        if payload.get('image_base64') or payload.get('image_path') or payload.get('image'):
            source = 'image'
            path = payload.get('image_path') or payload.get('image')
            if not path:
                b64 = str(payload.get('image_base64') or '')
                if ',' in b64 and b64.startswith('data:'):
                    b64 = b64.split(',', 1)[1]
                raw = base64.b64decode(b64)
                tf = tempfile.NamedTemporaryFile(suffix='.png', delete=False); tf.write(raw); tf.close()
                tmp_path = path = tf.name
            feature_grid = _feature_from_image(path, G)
            tinfo['source'] = 'image'
        elif payload.get('feature') is not None:
            source = 'feature'
            arr = np.asarray(payload['feature'], np.float32)
            if arr.size == G * G:
                feature_grid = arr.reshape(G, G)
            elif arr.size == 400:
                feature_grid = arr.reshape(G, G)
            else:
                # 可能是 40×40 等，面积池化到 20×20
                s = int(round(math.sqrt(arr.size)))
                if s * s == arr.size:
                    step = s // G
                    if step >= 1 and s % G == 0:
                        feature_grid = arr.reshape(G, step, G, step).max(axis=(1, 3))
            if feature_grid is not None:
                feature_grid = feature_grid.astype(np.float32)
                feature_grid = feature_grid / (float(np.linalg.norm(feature_grid)) or 1.0)
            tinfo['source'] = 'feature'
        else:
            source = 'strokes'
            strokes = normalize_strokes(payload)
            if not strokes and payload.get('pixels') is not None:
                feature_grid = _feature_from_pixels(payload, G)
                strokes = _strokes_from_pixels(payload.get('pixels'), payload.get('w'), payload.get('h'))
                source = 'pixels'
            if strokes:
                converted = normalize_trajectory({'strokes': strokes}, grid=256)
                tinfo['stroke_count'] = converted['stroke_count']
                tinfo['point_count'] = converted['point_count']
                # 渲染成 20×20 供模型粗筛 + 轨迹相似度
                mask = render_strokes(strokes, G)
                if feature_grid is None and mask is not None:
                    feature_grid = mask.astype(np.float32)
            elif feature_grid is None:
                return {'ok': False, 'error': '未提供可识别轨迹（strokes/medians/trajectory/points/pixels/image_base64）'}
            if feature_grid is not None and converted is None:
                converted = normalize_trajectory({'strokes': _skeleton_strokes_from_feature(feature_grid, payload.get('w'), payload.get('h'))}, grid=256)
                tinfo['stroke_count'] = converted['stroke_count']
                tinfo['point_count'] = converted['point_count']
            tinfo['source'] = source
        if feature_grid is None:
            return {'ok': False, 'error': '未检测到有效墨迹/轨迹（空白）'}

        # 候选粗筛：优先大模型原型（除非调用方显式给 candidates）
        base_scores = {}
        idx = None
        try:
            idx = _load_index(model_path)
            base_scores = model_candidates(feature_grid, idx, topn=max(topn, 80))
        except Exception as e:
            idx = None
            if not candidates:
                return {'ok': False, 'error': '大模型原型加载失败：' + str(e)}
        if candidates:
            cand_list = [str(c) for c in candidates if c]
        else:
            cand_list = sorted(base_scores.keys(), key=lambda ch: -base_scores[ch][0])[:max(topn, 80)]

        ipts = input_points(feature_grid, G)
        gin_geo = None
        if source == 'strokes':
            try:
                gin_geo = stroke_geometry(strokes)
            except Exception:
                gin_geo = None
        # 输入笔锋画像：显式笔宽轨迹点 / 调用方 brush / 图像与特征掩码 EDT 提取
        input_brush = None
        try:
            if isinstance(payload.get('brush'), (dict, list, tuple)):
                input_brush = brush_profile(None, payload.get('brush'))
            if input_brush is None and isinstance(payload.get('strokes'), list):
                input_brush = brush_profile(payload.get('strokes'))
            if input_brush is None and feature_grid is not None:
                input_brush = brush_profile_from_mask(feature_grid, G)
        except Exception:
            input_brush = None
        if input_brush:
            tinfo['brush'] = input_brush
        rows = []
        for ch in cand_list:
            ms, group = base_scores.get(ch, (0.0, ''))
            geo_sim = None
            brush_sim = None
            if codex.has(ch, lang):
                shape_sim = similarity_char(codex, ch, feature_grid, G, lang=lang, ipts=ipts)
                cstrokes = codex.strokes(ch, lang) or []
                nstrokes = len(cstrokes)
                if source == 'strokes':
                    try:
                        geo_sim = stroke_geometry_similarity(gin_geo, stroke_geometry(cstrokes)) if gin_geo else None
                    except Exception:
                        geo_sim = None
                if input_brush:
                    fam = payload.get('font') or payload.get('font_family') or payload.get('fontFamily')
                    rb = reference_brush_font(ch, fam) if fam else None
                    if rb is None:
                        rb = reference_brush(ch)
                    if rb:
                        brush_sim = brush_similarity(input_brush, rb)
                # 三路并重：形状 + 几何（上下左右位置/宽高/每笔长短）+ 笔锋（像素笔宽/起收笔锋/顿笔粗细变化）
                if geo_sim is not None and brush_sim is not None:
                    sim = 0.56 * shape_sim + 0.34 * geo_sim + 0.10 * brush_sim
                elif geo_sim is not None:
                    sim = 0.62 * shape_sim + 0.38 * geo_sim
                elif brush_sim is not None:
                    sim = 0.90 * shape_sim + 0.10 * brush_sim
                else:
                    sim = shape_sim
            else:
                sim = 0.0; nstrokes = 0; shape_sim = 0.0
            # 轨迹输入更信任笔画轨迹；图片输入模型原型稍重，但保留轨迹强修正
            wm = 0.42 if source in ('strokes', 'pixels') else 0.62
            rank_score = wm * float(ms) + (1.0 - wm) * float(sim)
            row = {'char': ch, 'score': round(rank_score, 4), 'model_score': round(float(ms), 4),
                   'stroke_sim': round(float(sim), 4), 'strokes': nstrokes, 'group': group}
            if source == 'strokes':
                row['shape_sim'] = round(float(shape_sim), 4); row['geo_sim'] = round(float(geo_sim), 4) if geo_sim is not None else 0.0
            if brush_sim is not None:
                row['brush_sim'] = round(float(brush_sim), 4)
            rows.append(row)
        rows.sort(key=lambda x: (-x['score'], -x['stroke_sim']))
        top = rows[:max(1, int(topk))]
        return {
            'ok': True,
            'primary': top[0]['char'] if top else '',
            'text': top[0]['char'] if top else '',
            'candidates': top,
            'trajectory': tinfo,
            'stroke_codex': {'version': codex.version, 'grid': codex.grid, 'rdp_eps': codex.rdp_eps,
                             'max_points_per_stroke': codex.max_points},
            'converted_trajectory': converted,
        }
    finally:
        if tmp_path:
            try: os.unlink(tmp_path)
            except Exception: pass


def _skeleton_strokes_from_feature(feature_grid, w=None, h=None):
    """特征图骨架 → 轨迹折线（用于把图片/特征/像素轨迹统一转换成笔画轨迹格式）。"""
    G = feature_grid.shape[0]
    ipts = input_points(feature_grid, G)
    if len(ipts) == 0:
        return []
    pts = [[float(x), float(y)] for x, y, _ in ipts]
    if len(pts) > 255:
        idx = np.linspace(0, len(pts) - 1, 255).round().astype(int)
        pts = [pts[i] for i in idx]
    return [pts]


def convert_jsonl(in_path, out_path):
    """把各种轨迹数据集的 JSONL 统一转换成霜迹笔画轨迹 JSONL。"""
    n = 0
    with open(in_path, encoding='utf-8') as f, open(out_path, 'w', encoding='utf-8') as g:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            traj = normalize_trajectory(rec)
            if traj['stroke_count'] <= 0:
                continue
            out = {'id': rec.get('id'), 'label': rec.get('label') or rec.get('text') or rec.get('char') or '',
                   'source': rec.get('source') or rec.get('dataset') or '',
                   'format': traj['format'], 'version': traj['version'], 'grid': traj['grid'],
                   'stroke_count': traj['stroke_count'], 'point_count': traj['point_count'], 'strokes': traj['strokes']}
            g.write(json.dumps(out, ensure_ascii=False, separators=(',', ':')) + '\n')
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description='霜迹后端 · 独立笔画轨迹识别引擎')
    ap.add_argument('--image', default='', help='图片路径，直接识别图片（含轨迹复核）')
    ap.add_argument('--trajectory', default='', help='轨迹 JSON 文件路径（strokes/medians/points/pixels）')
    ap.add_argument('--convert-jsonl', nargs=2, metavar=('IN', 'OUT'), help='把轨迹数据集 JSONL 转成霜迹笔画轨迹 JSONL')
    ap.add_argument('--topk', type=int, default=10)
    ap.add_argument('--model', default=None)
    ap.add_argument('--info', action='store_true', help='输出码表版本/精度/语言统计')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.info:
        print(json.dumps(get_codex().info(), ensure_ascii=False, indent=1)); return
    if a.convert_jsonl:
        n = convert_jsonl(a.convert_jsonl[0], a.convert_jsonl[1])
        print(json.dumps({'ok': True, 'converted': n, 'out': a.convert_jsonl[1]}, ensure_ascii=False)); return
    if a.self_test:
        codex = get_codex()
        print(json.dumps({'ok': True, 'codex': codex.info()}, ensure_ascii=False)[:600]); return
    if a.image:
        res = recognize_trajectory({'image_path': a.image}, topk=a.topk, model_path=a.model)
    elif a.trajectory:
        payload = json.load(open(a.trajectory, encoding='utf-8'))
        res = recognize_trajectory(payload, topk=a.topk, model_path=a.model)
    else:
        ap.error('需要 --image / --trajectory / --convert-jsonl / --info / --self-test')
        return
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
