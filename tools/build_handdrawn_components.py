#!/usr/bin/env python3
"""手绘/描摹未编码字根元件。

上游 CHISE/CJKVI/BabelStone 都没有给部分 CDP/GT 部件分配 Unicode 码点。
本脚本在「不伪造 Unicode 字符、不改写上游 IDS」的前提下，为这些部件生成
楷体/宋体描摹小图（手绘示意）并分配内部根码 HD-01..HD-NN，供字根查询页
展示和字根码表使用。

- 只覆盖仍含 ◇ 的汉字所用到的未编码元件；
- 原始 ids 字段保持上游文本；tree/roots 中的 ◇ 替换为 HD-xx；
- 生成的 PNG 是从包含该部件的代表字按 IDS 区域裁切、清理、缩放的示意图，
  不是字体文件，也不代表 Unicode 编码。
"""
import argparse
import base64
import collections
import json
import os
import re

from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTCollection

IDCS = set('⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽⿾⿿')
FONTS = [
    ('/usr/share/fonts/truetype/arphic/ukai.ttc', 0, 'AR PL UKai CN'),
    ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2, 'Noto Serif CJK SC'),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2, 'Noto Sans CJK SC'),
]
# 个别代表字/裁切框手动指定，避免裁到相邻部件。
OVERRIDES = {
    '&CDP-8BBF;': {'char': '与', 'box': (0.0, 0.0, 1.0, 0.62)},
    '&CDP-8964;': {'char': '鸟', 'box': (0.0, 0.0, 1.0, 0.70)},
    '&CDP-88F1;': {'char': '在', 'box': (0.0, 0.0, 0.62, 0.50)},
    '&CDP-8C78;': {'char': '囙', 'box': (0.22, 0.22, 0.78, 0.78)},
}


def decode_entity_token(t):
    if t.startswith('&'):
        m = re.search(r'\+([0-9A-Fa-f]{4,6});$', t)
        if m:
            try:
                return chr(int(m.group(1), 16))
            except ValueError:
                return t
    return t


def parse_ids(s):
    toks = []
    i = 0
    while i < len(s):
        if s[i] == '&':
            j = s.find(';', i)
            if j < 0:
                toks.append(s[i]); i += 1; continue
            toks.append(s[i:j + 1]); i = j + 1
        else:
            toks.append(s[i]); i += 1
    toks = [decode_entity_token(t) for t in toks]
    it = iter(toks)

    def parse():
        t = next(it)
        if t in IDCS:
            n = 3 if t in '⿲⿳' else 2
            return [t] + [parse() for _ in range(n)]
        return t
    try:
        return parse()
    except StopIteration:
        return None


def depth(node, target, d=0):
    if isinstance(node, str):
        return d if node == target else None
    if isinstance(node, list):
        for x in node[1:]:
            r = depth(x, target, d + 1)
            if r is not None:
                return r
    return None


def child_boxes(idc, n, box):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0

    def bx(a, b, c, d):
        return (x0 + a * w, y0 + b * h, x0 + c * w, y0 + d * h)
    if idc == '⿰' and n == 2:
        return [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
    if idc == '⿲' and n == 3:
        return [bx(0, 0, 1 / 3, 1), bx(1 / 3, 0, 2 / 3, 1), bx(2 / 3, 0, 1, 1)]
    if idc == '⿱' and n == 2:
        return [bx(0, 0, 1, .5), bx(0, .5, 1, 1)]
    if idc == '⿳' and n == 3:
        return [bx(0, 0, 1, 1 / 3), bx(0, 1 / 3, 1, 2 / 3), bx(0, 2 / 3, 1, 1)]
    if idc == '⿴' and n == 2:
        return [box, bx(.14, .14, .86, .86)]
    if idc == '⿹' and n == 2:
        return [bx(0, 0, 1, .74), bx(.15, .68, .85, 1)]
    if idc == '⿸' and n == 2:
        return [bx(0, 0, .76, .58), bx(.18, .24, 1, 1)]
    if idc == '⿺' and n == 2:
        return [bx(0, .38, .82, 1), bx(.18, 0, 1, .80)]
    if idc == '⿵' and n == 2:
        return [bx(0, 0, 1, .44), bx(.16, .22, .84, .9)]
    if idc == '⿶' and n == 2:
        return [bx(0, .55, 1, 1), bx(.16, .12, .84, .78)]
    if idc == '⿷' and n == 2:
        return [bx(0, 0, .45, 1), bx(.22, .15, .95, .9)]
    if idc == '⿻' and n == 2:
        return [box, box]
    if n == 2:
        return [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
    return [box] * n


def find_bbox(node, target, box=(0, 0, 1, 1), path=()):
    if isinstance(node, str):
        return (box, path) if node == target else None
    if isinstance(node, list):
        idc = node[0]
        kids = node[1:]
        boxes = child_boxes(idc, len(kids), box)
        for idx, (k, b) in enumerate(zip(kids, boxes)):
            r = find_bbox(k, target, b, path + (idx,))
            if r:
                return r
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='model/radical_decomposition.json')
    ap.add_argument('--out-json', default='model/handdrawn_components.json')
    ap.add_argument('--out-js', default='web/handdrawn_components.js')
    ap.add_argument('--out-png-dir', default='')
    ap.add_argument('--size', type=int, default=96)
    ap.add_argument('--report', default='reports/handdrawn_components_report.json')
    args = ap.parse_args()

    D = json.load(open(args.data, encoding='utf-8'))
    E = D['entries']
    # 收集仍含 ◇ 的条目里的占位符（排除 &U-...+2FF1; 这类 IDC 实体）
    ph = collections.defaultdict(list)
    for c, e in E.items():
        if '◇' not in e.get('ids', '') and '◇' not in ''.join(e.get('roots', [])):
            continue
        for tok in re.findall(r'&[^;\s]+;', e.get('ids', '')):
            if decode_entity_token(tok) != tok:
                continue  # 是 Unicode IDC/字符实体，不是未编码元件
            if c not in ph[tok]:
                ph[tok].append(c)

    cmaps = {}
    font_cache = {}
    for p, idx, name in FONTS:
        try:
            cmaps[name] = TTCollection(p).fonts[idx].getBestCmap()
        except Exception:
            cmaps[name] = {}

    def pick_font(ch, size):
        cp = ord(ch)
        for p, idx, name in FONTS:
            if cp in cmaps.get(name, {}):
                key = (name, size)
                if key not in font_cache:
                    font_cache[key] = ImageFont.truetype(p, size, index=idx)
                return font_cache[key], name
        p, idx, name = FONTS[-1]
        key = (name, size)
        if key not in font_cache:
            font_cache[key] = ImageFont.truetype(p, size, index=idx)
        return font_cache[key], name

    items = {}
    buckets = []
    for order, tok in enumerate(sorted(ph, key=lambda m: (-len(ph[m]), m))):
        code = 'HD-%02d' % (order + 1)
        ov = OVERRIDES.get(tok, {})
        cand = []
        for c in ph[tok]:
            e = E[c]
            t = parse_ids(e.get('ids', ''))
            if not t:
                continue
            d = depth(t, tok)
            if d is not None:
                cand.append((d, len(e.get('ids', '')), c, t, e))
        if ov.get('char') and ov['char'] in E:
            c = ov['char']; t = parse_ids(E[c]['ids']); d = depth(t, tok)
            if t and d is not None:
                cand = [(d, len(E[c]['ids']), c, t, E[c])]
        if not cand:
            print('NO CANDIDATE', tok, ph[tok])
            continue
        d, _, c, t, e = min(cand)
        found = find_bbox(t, tok)
        if not found:
            print('NO BBOX', tok, c)
            continue
        box, path = found
        if ov.get('box'):
            box = ov['box']
        S = 512
        img = Image.new('L', (S, S), 255)
        dr = ImageDraw.Draw(img)
        fnt, fname = pick_font(c, S)
        dr.text((0, 0), c, font=fnt, fill=0)
        bb = (max(0, int(box[0] * S)), max(0, int(box[1] * S)),
              min(S, int(box[2] * S)), min(S, int(box[3] * S)))
        if bb[2] <= bb[0] or bb[3] <= bb[1]:
            print('BAD BOX', tok, c, box)
            continue
        crop = img.crop(bb)
        tb = crop.point(lambda p: 255 if p < 230 else 0).getbbox()
        if not tb:
            print('EMPTY CROP', tok, c, fname)
            continue
        crop = crop.crop(tb)
        w, h = crop.size
        s = max(w, h)
        pad = max(2, int(s * 0.08))
        sq = Image.new('L', (s + 2 * pad, s + 2 * pad), 255)
        sq.paste(crop, ((s - w) // 2 + pad, (s - h) // 2 + pad))
        sq = sq.resize((args.size, args.size), Image.LANCZOS)
        # 清理为纯白底 + 深色墨迹，增强手绘描摹感
        sq = sq.point(lambda p: 255 if p > 235 else (0 if p < 90 else p))
        rel = code + '.png'
        if args.out_png_dir:
            os.makedirs(args.out_png_dir, exist_ok=True)
            sq.save(os.path.join(args.out_png_dir, rel))
        import io
        buf = io.BytesIO(); sq.save(buf, format='PNG', optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        items[tok] = {
            'code': code,
            'token': tok,
            'label': '「%s」中的未编码部件' % c,
            'source_char': c,
            'crop_box': [round(x, 3) for x in box],
            'path': list(path),
            'font': fname,
            'png': rel,
            'note': '手绘/描摹示意（按代表字 IDS 区域裁切），不是 Unicode 编码，不参与识别。',
            '_data_uri': 'data:image/png;base64,' + b64,
        }
        buckets.append((tok, code, c, d, path, fname, len(ph[tok])))
        print(code, tok, 'from', c, 'path', path, 'font', fname, 'png', len(b64))

    if len(items) != len(ph):
        print('WARN mapped', len(items), 'of', len(ph))
    meta = {
        'format': 'shuangji-handdrawn-components-v1',
        'note': '为上游未编码 CDP/GT 部件分配内部手绘根码；PNG 为楷体/宋体代表字按 IDS 区域裁切的手绘示意，非 Unicode 编码。',
        'count': len(items),
        'components': items,
    }
    os.makedirs(os.path.dirname(args.out_json) or '.', exist_ok=True)
    json.dump(meta, open(args.out_json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if args.out_js:
        os.makedirs(os.path.dirname(args.out_js) or '.', exist_ok=True)
        js_items = {}
        for tok, it in items.items():
            js_items[tok] = {k: v for k, v in it.items() if k != '_data_uri'}
            js_items[tok]['code'] = it['code']
            js_items[tok]['label'] = it['label']
            js_items[tok]['png'] = it['_data_uri']
        with open(args.out_js, 'w', encoding='utf-8') as f:
            f.write('/* 霜迹未编码字根元件手绘示意（由 tools/build_handdrawn_components.py 生成；非 Unicode 编码） */\n')
            f.write('window.__SJ_HANDDRAWN_COMPONENTS__=')
            json.dump({'format': meta['format'], 'note': meta['note'], 'count': len(js_items),
                       'byToken': js_items}, f, ensure_ascii=False, separators=(',', ':'))
            f.write(';\n')
    report = {
        'time': __import__('time').strftime('%Y-%m-%d %H:%M:%S'),
        'data': args.data,
        'unresolved_placeholders': len(ph),
        'mapped_placeholders': len(items),
        'unresolved_chars': sum(1 for e in E.values() if '◇' in e.get('ids', '') or '◇' in ''.join(e.get('roots', []))),
        'components': [
            {'code': code, 'token': tok, 'source_char': c, 'depth': d, 'path': list(path), 'font': fname, 'count': n}
            for tok, code, c, d, path, fname, n in buckets
        ],
    }
    os.makedirs(os.path.dirname(args.report) or '.', exist_ok=True)
    json.dump(report, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('mapped', len(items), '/', len(ph))

if __name__ == '__main__':
    main()
