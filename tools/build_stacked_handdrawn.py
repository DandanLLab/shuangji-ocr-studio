#!/usr/bin/env python3
"""为所有重叠/叠字（结构树里同一节点下出现重复部件）生成逐层手绘/描摹示意。

覆盖：
- 递归检测重复部件：只要结构树任意节点有 >=2 个完全相同的子结构即算叠字
  （如 林=木木、鑫=金+鍂(金金)、龘=龍×3、𪚥=龍×4）；
- 为叠字本身及其所有下级部件生成手绘风小图（楷体优先，缺字用宋体，
  所有字体都没有的极生僻叠字用其下级部件按 IDC 布局合成）；
- 输出按层展开：第 0 层是整字，第 1 层是直接下级，第 2 层……直到原子部件。

不涉及识别模型，只为字根查询页的叠字层级展示提供示意。
"""
import argparse
import base64
import io
import json
import os
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTCollection

IDCS = set('⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽⿾⿿')
FONTS = [
    ('/usr/share/fonts/truetype/arphic/ukai.ttc', 0, 'AR PL UKai CN'),
    ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2, 'Noto Serif CJK SC'),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2, 'Noto Sans CJK SC'),
]


def is_rep(node):
    if not isinstance(node, list):
        return False
    kids = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in node[1:]]
    if len(kids) >= 2 and len(kids) != len(set(kids)):
        return True
    return any(is_rep(x) for x in node[1:])


def leaves(node):
    if isinstance(node, str):
        return [node]
    out = []
    for x in node[1:]:
        out += leaves(x)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='model/radical_decomposition.json')
    ap.add_argument('--out-js', default='web/stacked_handdrawn.js')
    ap.add_argument('--report', default='reports/stacked_handdrawn_report.json')
    ap.add_argument('--size', type=int, default=128)
    ap.add_argument('--max-images', type=int, default=0, help='调试用：只处理前 N 个叠字')
    args = ap.parse_args()

    D = json.load(open(args.data, encoding='utf-8'))
    E = D['entries']
    # 叠字：结构树任意节点有重复子结构，或递归字根归一常见偏旁后全部相同
    # （鑫=金金金、犇=牛牛牛、羴=羊羊羊 等品字/叠字形）。
    NORM = str.maketrans({'牜': '牛', '⺶': '羊', '氵': '水', '扌': '手', '忄': '心',
                          '灬': '火', '艹': '艸', '亻': '人', '彳': '人', '礻': '示',
                          '衤': '衣', '刂': '刀', '讠': '言', '钅': '金', '饣': '食',
                          '纟': '糸', '糹': '糸', '⺮': '竹', '⺼': '肉'})

    def pure_rep(e):
        r = [x.translate(NORM) for x in (e.get('roots') or [])]
        return len(r) >= 2 and len(set(r)) == 1
    stacked = sorted(c for c, e in E.items() if is_rep(e.get('tree')) or pure_rep(e))
    if args.max_images:
        stacked = stacked[:args.max_images]

    cmaps = {}
    for p, idx, name in FONTS:
        try:
            cmaps[name] = TTCollection(p).fonts[idx].getBestCmap()
        except Exception:
            cmaps[name] = {}
    font_cache = {}

    def font_for(ch, size):
        cp = ord(ch)
        for p, idx, name in FONTS:
            if cp in cmaps.get(name, {}):
                key = (name, size)
                if key not in font_cache:
                    font_cache[key] = ImageFont.truetype(p, size, index=idx)
                return font_cache[key], name
        return None, None

    img_cache = {}

    def png_data_uri(img):
        buf = io.BytesIO()
        img.save(buf, format='PNG', optimize=True)
        return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

    def draw_font_char(ch, size):
        f, name = font_for(ch, size * 2)
        if not f:
            return None, None
        S = size * 2
        img = Image.new('L', (S, S), 255)
        dr = ImageDraw.Draw(img)
        bbox = dr.textbbox((0, 0), ch, font=f)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (S - w) // 2 - bbox[0]
        y = (S - h) // 2 - bbox[1]
        dr.text((x, y), ch, font=f, fill=0)
        # 轻微留白 + 缩放到 size
        img = img.resize((size, size), Image.LANCZOS)
        img = img.point(lambda p: 255 if p > 235 else (0 if p < 95 else p))
        return img, name

    def svg_uri(svg):
        return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')

    def compose_svg(ch, stack):
        """用下级部件按 IDC 布局合成缺字叠字的手绘示意（递归）。"""
        if ch in stack:
            return None
        e = E.get(ch)
        if not e or not isinstance(e.get('tree'), list):
            return None
        tree = e['tree']
        idc = tree[0]
        kids = tree[1:]
        imgs = []
        for k in kids:
            if isinstance(k, str):
                img = get_img(k, stack | {ch})
            else:
                # 子树：用虚拟节点递归
                sub = render_tree_node(k, stack | {ch})
                img = sub
            if not img:
                continue
            imgs.append(img)
        if len(imgs) != len(kids):
            return None
        def place(x, y, w, h):
            return (x, y, w, h)
        # viewBox 0 0 100 100
        rects = []
        n = len(imgs)
        def bx(a, b, c, d):
            return (a * 100, b * 100, (c - a) * 100, (d - b) * 100)
        if idc == '⿰' and n == 2:
            rects = [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
        elif idc == '⿲' and n == 3:
            rects = [bx(0, 0, 1 / 3, 1), bx(1 / 3, 0, 2 / 3, 1), bx(2 / 3, 0, 1, 1)]
        elif idc == '⿱' and n == 2:
            rects = [bx(0, 0, 1, .5), bx(0, .5, 1, 1)]
        elif idc == '⿳' and n == 3:
            rects = [bx(0, 0, 1, 1 / 3), bx(0, 1 / 3, 1, 2 / 3), bx(0, 2 / 3, 1, 1)]
        elif idc == '⿴' and n == 2:
            # 包围结构：外框铺满，内部居中缩小
            rects = [bx(0, 0, 1, 1), bx(.2, .2, .8, .8)]
        elif idc == '⿹' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .62, .75, 1)]
        elif idc == '⿸' and n == 2:
            rects = [bx(0, 0, .9, .9), bx(.42, .42, 1, 1)]
        elif idc == '⿺' and n == 2:
            rects = [bx(0, 0, .9, .9), bx(.42, 0, 1, .58)]
        elif idc == '⿵' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .28, .75, .82)]
        elif idc == '⿶' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .18, .75, .72)]
        elif idc == '⿷' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.3, .22, .82, .82)]
        elif idc == '⿻' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.08, .08, .92, .92)]
        else:
            rects = [bx(i / n, 0, (i + 1) / n, 1) for i in range(n)]
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">']
        for img, r in zip(imgs, rects):
            x, y, w, h = r
            parts.append('<image href="%s" x="%.2f" y="%.2f" width="%.2f" height="%.2f" preserveAspectRatio="xMidYMid meet"/>' % (img, x, y, w, h))
        parts.append('</svg>')
        return svg_uri(''.join(parts))

    def render_tree_node(node, stack):
        if isinstance(node, str):
            return get_img(node, stack)
        # 构造临时结构递归：复用 compose 逻辑
        tmp_ch = '__tmp__' + str(abs(hash(json.dumps(node, ensure_ascii=False, sort_keys=True))) % 1000000)
        # 不写回 E；直接在本地渲染 SVG
        return compose_nodes(node, stack)

    def compose_nodes(node, stack):
        idc = node[0]
        kids = node[1:]
        imgs = []
        for k in kids:
            if isinstance(k, str):
                imgs.append(get_img(k, stack))
            else:
                imgs.append(compose_nodes(k, stack))
        if any(x is None for x in imgs):
            return None
        # 复用 compose_svg 的布局代码：构造伪 entry
        fake = {'tree': node}
        return _layout_svg(idc, imgs)

    def _layout_svg(idc, imgs):
        n = len(imgs)
        def bx(a, b, c, d):
            return (a * 100, b * 100, (c - a) * 100, (d - b) * 100)
        if idc == '⿰' and n == 2:
            rects = [bx(0, 0, .5, 1), bx(.5, 0, 1, 1)]
        elif idc == '⿲' and n == 3:
            rects = [bx(0, 0, 1 / 3, 1), bx(1 / 3, 0, 2 / 3, 1), bx(2 / 3, 0, 1, 1)]
        elif idc == '⿱' and n == 2:
            rects = [bx(0, 0, 1, .5), bx(0, .5, 1, 1)]
        elif idc == '⿳' and n == 3:
            rects = [bx(0, 0, 1, 1 / 3), bx(0, 1 / 3, 1, 2 / 3), bx(0, 2 / 3, 1, 1)]
        elif idc == '⿴' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.2, .2, .8, .8)]
        elif idc == '⿹' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .62, .75, 1)]
        elif idc == '⿸' and n == 2:
            rects = [bx(0, 0, .9, .9), bx(.42, .42, 1, 1)]
        elif idc == '⿺' and n == 2:
            rects = [bx(0, 0, .9, .9), bx(.42, 0, 1, .58)]
        elif idc == '⿵' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .28, .75, .82)]
        elif idc == '⿶' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.25, .18, .75, .72)]
        elif idc == '⿷' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.3, .22, .82, .82)]
        elif idc == '⿻' and n == 2:
            rects = [bx(0, 0, 1, 1), bx(.08, .08, .92, .92)]
        else:
            rects = [bx(i / n, 0, (i + 1) / n, 1) for i in range(n)]
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">']
        for img, (x, y, w, h) in zip(imgs, rects):
            parts.append('<image href="%s" x="%.2f" y="%.2f" width="%.2f" height="%.2f" preserveAspectRatio="xMidYMid meet"/>' % (img, x, y, w, h))
        parts.append('</svg>')
        return svg_uri(''.join(parts))

    def get_img(ch, stack=frozenset()):
        if ch in img_cache:
            return img_cache[ch]
        img, fname = draw_font_char(ch, args.size)
        if img is not None:
            uri = png_data_uri(img)
            img_cache[ch] = uri
            return uri
        # 字体缺字：按下级结构合成
        uri = compose_svg(ch, stack)
        if uri:
            img_cache[ch] = uri
        else:
            img_cache[ch] = None
        return img_cache[ch]

    # 收集所有叠字的递归层级（每个层级保留顺序与重复次数）
    def levels_of(ch):
        levels = []
        seen_depth = set()

        def walk(node, depth):
            if isinstance(node, str):
                return
            # 将当前节点的子部件展平到 depth 层
            vals = [x for x in leaves(node) if isinstance(x, str)]
            while len(levels) <= depth:
                levels.append([])
            levels[depth].extend(vals)

        # 用递归深度：根整字第 0 层，直接下级第 1 层……
        levels = [[ch]]
        frontier = [E[ch]['tree']]
        depth = 0
        max_depth = 12
        while frontier and depth < max_depth:
            next_nodes = []
            next_chars = []
            for node in frontier:
                if isinstance(node, str):
                    continue
                for k in node[1:]:
                    if isinstance(k, str):
                        next_chars.append(k)
                    else:
                        # 子树：它的叶子直接算下一层的部件
                        next_chars.extend(leaves(k))
                        next_nodes.append(k)
            # 同时把字符串子部件的内部结构放到更下一层
            deeper = []
            for c in next_chars:
                e = E.get(c)
                if e and isinstance(e.get('tree'), list):
                    deeper.append(e['tree'])
            # 记录当前层
            if next_chars:
                levels.append(next_chars)
            frontier = [x for x in next_nodes if isinstance(x, list)] + deeper
            depth += 1
            # 防止深层无限展开
        return levels

    def clean_levels(ch):
        """按深度展开：返回 [[ch], [直接部件...], [各部件子部件...], ...]"""
        out = [[ch]]
        frontier = [E[ch]['tree']]
        for _ in range(12):
            nxt = []
            new_frontier = []
            for node in frontier:
                if not isinstance(node, list):
                    continue
                for k in node[1:]:
                    if isinstance(k, str):
                        if not k.startswith('HD-'):
                            nxt.append(k)
                    else:
                        # 同一层里的嵌套子树直接展平到当前层，不再重复排到下一层
                        nxt.extend(x for x in leaves(k) if not x.startswith('HD-'))
            # 字符串部件的自身结构进入下一层
            for c in nxt:
                e = E.get(c)
                if e and isinstance(e.get('tree'), list):
                    new_frontier.append(e['tree'])
            if not nxt:
                break
            out.append(nxt)
            frontier = new_frontier
            if len(out) > 12:
                break
        return out

    chars = OrderedDict()
    all_needed = set()
    for c in stacked:
        lv = clean_levels(c)
        chars[c] = {'ids': E[c].get('ids'), 'levels': lv}
        for lev in lv:
            for x in lev:
                all_needed.add(x)

    images = {}
    missing = []
    for ch in sorted(all_needed):
        uri = get_img(ch, frozenset())
        if uri:
            images[ch] = uri
        else:
            missing.append(ch)
    out_chars = {}
    for c, info in chars.items():
        out_chars[c] = {
            'ids': info['ids'],
            'levels': [
                [{'ch': x, 'img': images.get(x)} for x in lev]
                for lev in info['levels']
            ],
        }
        # 缩略：只保留 JSON 可用字段
    meta = {
        'format': 'shuangji-stacked-handdrawn-v1',
        'note': '所有重叠/叠字及其逐层下级的手绘/描摹示意；楷体优先，缺字用宋体或下级部件按 IDC 合成；仅查询展示，不参与识别。',
        'stacked_count': len(stacked),
        'image_count': len(images),
        'missing_image_count': len(missing),
        'missing': missing,
        'chars': out_chars,
    }
    os.makedirs(os.path.dirname(args.out_js) or '.', exist_ok=True)
    with open(args.out_js, 'w', encoding='utf-8') as f:
        f.write('/* 霜迹叠字逐层手绘示意（由 tools/build_stacked_handdrawn.py 生成；仅查询展示） */\n')
        f.write('window.__SJ_STACKED_HANDDRAWN__=' + json.dumps(meta, ensure_ascii=False, separators=(',', ':')) + ';\n')
    rep = {k: v for k, v in meta.items() if k != 'chars'}
    rep['sample'] = {c: out_chars[c]['levels'] for c in list(out_chars)[:5]}
    rep['time'] = __import__('time').strftime('%Y-%m-%d %H:%M:%S')
    os.makedirs(os.path.dirname(args.report) or '.', exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('stacked', len(stacked), 'images', len(images), 'missing', len(missing), 'js_bytes', os.path.getsize(args.out_js))

if __name__ == '__main__':
    main()
