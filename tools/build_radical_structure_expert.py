#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字根结构专家：用全量 CJK 字根拆解树（IDS）合成 20×20 同源特征原型，覆盖全部 31,036 个汉字。

- 叶子字根：优先用项目/系统字体真实渲染（与字体同源：ink-bbox → 16 内框 → 20×20 → 质心对齐 → L2）；
- 无 Unicode 编码的手绘元件（HD-01…HD-58）：使用 model/handdrawn_components.json 的描摹小图；
- 按 IDS 结构（⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻…）逐层拼合，生成独立于整字字体渲染的“字根合成”原型；
- 输出 model/experts/radical_structure_expert.json，可并入大模型 prototypes.extra。
"""
import os, sys, json, base64, io, math, time, gzip, struct, argparse
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_alnum_captcha_expert import feature_like_frontend

CANVAS = 160
BG = 248
LEAF_MARGIN = 5
BOX_MARGIN = 1

LEAF_FONTS = [
    ('dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
    ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
    ('/usr/share/fonts/truetype/arphic/ukai.ttc', 0),
    ('/usr/share/fonts/truetype/arphic/uming.ttc', 0),
    ('/usr/share/fonts/truetype/unifont/unifont.ttf', 0),
    ('/usr/share/fonts/truetype/unifont/unifont_upper.ttf', 0),
    ('/usr/share/fonts/truetype/freefont/FreeSerif.ttf', 0),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0),
]

EXTRA_LEAF_TREE = {
    '𠶮': ['⿱', '吉', '古'],
    '𢎘': ['⿱', '𠃌', '㇉'],
    '𩰋': ['⿰', '丨', '王'],
    '𩰊': ['⿰', '王', '亅'],
}

_font_cache = {}
_cmap_cache = {}


def get_font(path, idx, size):
    key = (path, idx, size)
    f = _font_cache.get(key)
    if f is None:
        f = ImageFont.truetype(path, size, index=idx or 0)
        _font_cache[key] = f
    return f


def get_cmap(path, idx):
    key = (path, idx)
    cm = _cmap_cache.get(key)
    if cm is None:
        try:
            if path.endswith('.ttc'):
                c = TTCollection(path, lazy=True)
                f = c.fonts[min(idx or 0, len(c.fonts) - 1)]
                cm = set((f.getBestCmap() or {}).keys()); c.close()
            else:
                f = TTFont(path, lazy=True); cm = set((f.getBestCmap() or {}).keys()); f.close()
        except Exception:
            cm = set()
        _cmap_cache[key] = cm
    return cm


def ink_bbox(im):
    a = np.asarray(im.convert('L'), dtype=np.uint8)
    ys, xs = np.where(a < 240)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def render_leaf_unicode(ch):
    for path, idx in LEAF_FONTS:
        if not os.path.isfile(path):
            continue
        if ord(ch[0]) not in get_cmap(path, idx):
            continue
        try:
            size = 128
            font = get_font(path, idx, size)
            big = Image.new('L', (size * 3, size * 3), BG)
            d = ImageDraw.Draw(big)
            bb = d.textbbox((0, 0), ch, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if tw <= 0 or th <= 0:
                continue
            if tw > size * 2.2 or th > size * 2.2:
                size = max(16, int(size * min(size * 2.2 / tw, size * 2.2 / th)))
                font = get_font(path, idx, size)
                bb = d.textbbox((0, 0), ch, font=font)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
            d.text((size // 2 - bb[0], size // 2 - bb[1]), ch, font=font, fill=0)
            box = ink_bbox(big)
            if not box:
                continue
            return big.crop(box), os.path.relpath(path, ROOT) if path.startswith(ROOT) else path
        except Exception:
            continue
    return None, None


def render_leaf_handdrawn(comp):
    try:
        data = comp.get('_data_uri') or ''
        b64 = data.split(',', 1)[1] if ',' in data else data
        im = Image.open(io.BytesIO(base64.b64decode(b64))).convert('L')
        box = ink_bbox(im)
        if not box:
            return None
        return im.crop(box)
    except Exception:
        return None


def fit_into(tile, box_w, box_h, margin):
    """把 leaf/subtree 墨迹等比缩放，返回目标尺寸的 L 图（BG 底，无墨迹透明近似）。"""
    tw = max(1, box_w - 2 * margin)
    th = max(1, box_h - 2 * margin)
    a = np.asarray(tile.convert('L'), dtype=np.uint8)
    ink = 255.0 - a.astype(np.float32)
    ink[ink <= 20] = 0.0
    ys, xs = np.where(ink > 0)
    if len(xs) == 0:
        return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    crop = tile.crop((x0, y0, x1, y1))
    bw, bh = x1 - x0, y1 - y0
    sc = min(tw / max(1, bw), th / max(1, bh))
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    r = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new('L', (box_w, box_h), BG)
    out.paste(r, ((box_w - nw) // 2, (box_h - nh) // 2))
    return out


def child_boxes(idc, n, box):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0

    def bx(a, b, c, d):
        return (x0 + a * w, y0 + b * h, x0 + c * w, y0 + d * h)
    if idc == '⿰' and n == 2: return [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
    if idc == '⿲' and n == 3: return [bx(0, 0, 1/3, 1), bx(1/3, 0, 2/3, 1), bx(2/3, 0, 1, 1)]
    if idc == '⿱' and n == 2: return [bx(0, 0, 1, .5), bx(0, .5, 1, 1)]
    if idc == '⿳' and n == 3: return [bx(0, 0, 1, 1/3), bx(0, 1/3, 1, 2/3), bx(0, 2/3, 1, 1)]
    if idc == '⿴' and n == 2: return [box, bx(.14, .14, .86, .86)]
    if idc == '⿹' and n == 2: return [bx(0, 0, 1, .74), bx(.15, .68, .85, 1)]
    if idc == '⿸' and n == 2: return [bx(0, 0, .76, .58), bx(.18, .24, 1, 1)]
    if idc == '⿺' and n == 2: return [bx(0, .38, .82, 1), bx(.18, 0, 1, .80)]
    if idc == '⿵' and n == 2: return [bx(0, 0, 1, .44), bx(.16, .22, .84, .9)]
    if idc == '⿶' and n == 2: return [bx(0, .55, 1, 1), bx(.16, .12, .84, .78)]
    if idc == '⿷' and n == 2: return [bx(0, 0, .45, 1), bx(.22, .15, .95, .9)]
    if idc == '⿻' and n == 2: return [box, box]
    if idc == '⿼' and n == 2: return [bx(0, .45, .58, 1), bx(.3, 0, 1, .62)]
    if idc == '⿽' and n == 2: return [bx(.42, .45, 1, 1), bx(0, 0, .7, .62)]
    if idc == '⿾' and n == 2: return [box, box]
    if idc == '⿿' and n == 2: return [box, box]
    if n == 2: return [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
    return [box] * n


def quant(feature):
    v = np.asarray(feature, dtype=np.float32)
    n = float(np.linalg.norm(v))
    if n <= 1e-6:
        return None
    m = v / n
    mx = float(np.max(np.abs(m))) or 1.0
    u = np.clip(np.round(m / mx * 255.0), 0, 255).astype(np.uint8)
    if int(u.max()) == 0:
        return None
    return base64.b64encode(u.tobytes()).decode('ascii')



_sjs3_cache = None

def load_sjs3():
    global _sjs3_cache
    if _sjs3_cache is not None:
        return _sjs3_cache
    raw = open('model/stroke_codex.bin', 'rb').read()
    assert raw[:4] == b'SJS3'
    hlen = struct.unpack('<I', raw[4:8])[0]
    hdr = json.loads(raw[8:8 + hlen].decode('utf-8'))
    base = 8 + hlen
    langs = {x['id']: x for x in hdr['languages']}
    parsed = {}
    for lid, hl in langs.items():
        off = hl.get('offset', 0); nbytes = hl.get('bytes', 0)
        body = raw[base + off:base + off + nbytes]
        chars = list(hl.get('chars', '')); idx = {}; p = 0
        for i, c in enumerate(chars):
            idx[c] = p
            ns = body[p] if p < len(body) else 0; p += 1
            for _ in range(ns):
                np = body[p] if p < len(body) else 0; p += 1 + np * 2
        parsed[lid] = (idx, body)
    _sjs3_cache = parsed
    return parsed

def render_stroke_leaf(ch):
    parsed = load_sjs3()
    order = ['zh-Hans', 'zh-Hant', 'ja', 'ja-Kana', 'ko', 'ko-Jamo', 'zh-Bopomofo', 'latin', 'greek', 'cyrillic', 'symbols', 'font-fallback', 'font-ext']
    strokes = None
    for lid in order:
        t = parsed.get(lid)
        if not t or ch not in t[0]:
            continue
        idx, body = t; p = idx[ch]
        ns = body[p]; p += 1; sts = []
        for _ in range(ns):
            np = body[p]; p += 1; st = []
            for _ in range(np):
                st.append((body[p], body[p + 1])); p += 2
            sts.append(st)
        strokes = sts; break
    if not strokes:
        return None
    pts = [pt for st in strokes for pt in st]
    if not pts:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    bw, bh = max(1, maxx - minx), max(1, maxy - miny)
    margin = 8; sc = min((CANVAS - 2 * margin) / bw, (CANVAS - 2 * margin) / bh)
    ox = (CANVAS - bw * sc) / 2.0; oy = (CANVAS - bh * sc) / 2.0
    im = Image.new('L', (CANVAS, CANVAS), BG)
    dr = ImageDraw.Draw(im)
    for st in strokes:
        if not st:
            continue
        line = [((x - minx) * sc + ox, (y - miny) * sc + oy) for x, y in st]
        if len(line) == 1:
            x, y = line[0]; dr.ellipse((x - 1.5, y - 1.5, x + 1.5, y + 1.5), fill=0)
        else:
            dr.line(line, fill=0, width=2, joint='curve')
    box = ink_bbox(im)
    if not box:
        return None
    return im.crop(box)

def load_runtime_meta():
    with gzip.open('web/big_model_runtime.bin.gz', 'rb') as f:
        prefix = f.read(12)
        hlen = struct.unpack('<I', prefix[8:12])[0]
        h = json.loads(f.read(hlen))
        cs = h['meta']['charset']
        l0 = next((x for x in h['model']['lists'] if x['name'] == 'centroid'), h['model']['lists'][0])
        f.seek(12 + hlen + int(l0['offsetBytes']))
        raw = f.read(int(l0['lenBytes']))
    return cs, raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='model/radical_decomposition.json')
    ap.add_argument('--handdrawn', default='model/handdrawn_components.json')
    ap.add_argument('--out', default='model/experts/radical_structure_expert.json')
    ap.add_argument('--report', default='reports/radical_structure_expert_report.json')
    ap.add_argument('--sample-png', default='reports/radical_structure_samples.png')
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    t0 = time.time()
    D = json.load(open(args.data, encoding='utf-8'))
    E = D['entries']
    H = json.load(open(args.handdrawn, encoding='utf-8'))
    hd = {}
    for tok, comp in H.get('components', {}).items():
        code = comp.get('code')
        if code:
            tile = render_leaf_handdrawn(comp)
            if tile is not None:
                hd[code] = tile
    print('handdrawn tiles', len(hd), flush=True)
    charset, centroid_raw = load_runtime_meta()
    cmap_set = set(charset)
    DIM = 400
    if len(centroid_raw) < len(charset) * DIM:
        raise SystemExit('runtime centroid size mismatch')
    centroid_by_char = {ch: centroid_raw[i*DIM:(i+1)*DIM] for i, ch in enumerate(charset)}

    leaf_cache = {}
    leaf_fonts = {}
    subtree_cache = {}
    missing_leaf = Counter()

    def get_leaf(tok):
        if tok in hd:
            return hd[tok], 'handdrawn'
        if tok in leaf_cache:
            return leaf_cache[tok], leaf_fonts.get(tok)
        if not isinstance(tok, str) or len(tok) < 1:
            return None, None
        tile, fname = render_leaf_unicode(tok)
        if tile is None:
            tile = render_stroke_leaf(tok)
            fname = 'SJS3_stroke_fallback' if tile is not None else None
        if tile is None:
            missing_leaf[tok] += 1
            leaf_cache[tok] = None
            return None, None
        leaf_cache[tok] = tile
        leaf_fonts[tok] = fname
        return tile, fname

    def render_node(node):
        key = json.dumps(node, ensure_ascii=False, separators=(',', ':')) if isinstance(node, list) else None
        if key is not None and key in subtree_cache:
            return subtree_cache[key]
        canvas = Image.new('L', (CANVAS, CANVAS), BG)
        if isinstance(node, str) and node in EXTRA_LEAF_TREE:
            return render_node(EXTRA_LEAF_TREE[node])
        if isinstance(node, str):
            tile, fname = get_leaf(node)
            if tile is None:
                return None
            out = fit_into(tile, CANVAS, CANVAS, LEAF_MARGIN)
            if key is not None:
                subtree_cache[key] = out
            return out
        if not isinstance(node, list) or len(node) < 2:
            if key is not None:
                subtree_cache[key] = None
            return None
        idc = node[0]
        kids = node[1:]
        boxes = child_boxes(idc, len(kids), (0, 0, CANVAS, CANVAS))
        state = np.full((CANVAS, CANVAS), BG, dtype=np.uint8)
        any_ok = False
        for kid, b in zip(kids, boxes):
            sub = render_node(kid)
            if sub is None:
                continue
            x0, y0, x1, y1 = [int(round(v)) for v in b]
            bw, bh = max(1, x1 - x0), max(1, y1 - y0)
            fit = fit_into(sub, bw, bh, BOX_MARGIN)
            if fit is None:
                continue
            fa = np.asarray(fit, dtype=np.uint8)
            ys = slice(max(0, y0), min(CANVAS, y0 + bh)); xs = slice(max(0, x0), min(CANVAS, x0 + bw))
            cur = state[ys, xs]
            hh = min(cur.shape[0], fa.shape[0]); ww = min(cur.shape[1], fa.shape[1])
            if hh > 0 and ww > 0:
                state[ys.start:ys.start+hh, xs.start:xs.start+ww] = np.minimum(cur[:hh, :ww], fa[:hh, :ww])
            any_ok = True
        out = Image.fromarray(state, 'L') if any_ok else None
        if key is not None:
            subtree_cache[key] = out
        return out

    items = list(E.items())
    if args.limit:
        items = items[:args.limit]
    proto_chars, cents, cosines, failed = [], [], [], []
    missing_chars = []
    font_use = Counter()
    root_use = Counter()
    for ch, e in items:
        tree = e.get('tree')
        if not tree:
            missing_chars.append(ch); continue
        tile = render_node(tree)
        if tile is None:
            missing_chars.append(ch); continue
        feat = feature_like_frontend(tile, 20)
        b64 = quant(feat)
        if b64 is None:
            missing_chars.append(ch); continue
        proto_chars.append(ch); cents.append(b64)
        if ch in centroid_by_char:
            a = np.frombuffer(centroid_by_char[ch], dtype=np.uint8).astype(np.float32)
            b = np.frombuffer(base64.b64decode(b64), dtype=np.uint8).astype(np.float32)
            den = (np.linalg.norm(a) * np.linalg.norm(b)) or 1
            cosines.append(float(a @ b / den))
        for r in e.get('roots', []) or []:
            root_use[r] += 1
        if len(proto_chars) % 4000 == 0:
            print('rendered', len(proto_chars), 'elapsed', round(time.time()-t0, 1), flush=True)
    cs = np.array(cosines) if cosines else np.zeros(1, dtype=np.float32)
    print('structure expert chars', len(proto_chars), 'failed', len(missing_chars), 'elapsed', round(time.time()-t0, 1),
          'cos mean %.3f med %.3f p10 %.3f' % (cs.mean(), np.median(cs), np.percentile(cs, 10)), flush=True)
    out = {
        'name': '字根结构专家 · 全量 CJK 字根 IDS 同源合成（31036 字）',
        'expert_type': 'radical_structure', 'expert_id': 'radical-structure-full', 'priority': 36,
        'weight': 0.92,
        'charset': ''.join(proto_chars), 'centroid': cents,
        'same_source_feature': True,
        'feature': {'width': 20, 'height': 20, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True, 'compositor': 'IDS tree -> root glyph/handdrawn tiles -> 20x20 same-source'},
        'metrics': {
            'chars': len(proto_chars), 'target': len(items), 'failed': len(missing_chars), 'failed_chars': ''.join(missing_chars),
            'unique_roots_used': len(root_use), 'handdrawn_components_available': len(hd),
            'handdrawn_components_used': sum(1 for r in root_use if r in hd),
            'mean_cos_to_glyph_centroid': round(float(cs.mean()), 4),
            'median_cos_to_glyph_centroid': round(float(np.median(cs)), 4),
            'p10_cos_to_glyph_centroid': round(float(np.percentile(cs, 10)), 4),
            'leaf_fonts': {k: v for k, v in sorted(Counter(leaf_fonts.values()).items())},
            'missing_leaves': missing_leaf.most_common(30),
        },
        'note': '字根结构专家：叶子用项目/系统开源字体真实渲染或手绘未编码元件，按 IDS 结构逐层拼合成 20×20 同源特征；用于覆盖全部 31,036 个 CJK 汉字的字根/结构笔画，不替代字体整字原型。'
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    rep = {'format': 'shuangji-radical-structure-expert-report', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'chars': len(proto_chars), 'target': len(items), 'failed': len(missing_chars),
           'failed_chars_sample': missing_chars[:30], 'unique_roots_used': len(root_use),
           'handdrawn_used': sum(1 for r in root_use if r in hd), 'handdrawn_available': len(hd),
           'cosine_mean': round(float(cs.mean()), 4), 'cosine_median': round(float(np.median(cs)), 4),
           'cosine_p10': round(float(np.percentile(cs, 10)), 4),
           'leaf_fonts': dict(Counter(leaf_fonts.values())), 'missing_leaves': missing_leaf.most_common(30),
           'elapsed_s': round(time.time() - t0, 1), 'bytes': os.path.getsize(args.out)}
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # 样张：展示若干典型字根合成结果，便于人工核对
    try:
        samples = ['一','好','照','鑫','龘','森','与','鸟','谢','國','龍','鬱','𪚥','體','馨']
        cell = 96; cols = 5; rows = (len(samples) + cols - 1) // cols
        sheet = Image.new('L', (cols * cell, rows * cell), 255)
        for i, ch in enumerate(samples):
            e = E.get(ch)
            if not e: continue
            im = render_node(e.get('tree'))
            if im is None: continue
            th = fit_into(im, cell - 8, cell - 8, 0)
            if th is not None:
                sheet.paste(th, ((i % cols) * cell + 4, (i // cols) * cell + 4))
        sheet.save(args.sample_png)
    except Exception as ex:
        print('sample png skipped', ex)
    print('wrote', args.out, round(os.path.getsize(args.out) / 1048576, 2), 'MB', flush=True)


if __name__ == '__main__':
    main()
