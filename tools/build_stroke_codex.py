#!/usr/bin/env python3
"""构建多语言离线笔画码表 v3.1（SJS3）：全部笔画中线/骨架点做细粒度 RDP + 8bit 坐标量化。

数据源（全部开放许可）：
1. MakeMeAHanzi graphics.txt（Arphic Public License）：中文简体/繁体常见字 9,574 字基线
2. AnimCJK graphicsZhHans/ZhHant/Ja/JaKana/Ko（Arphic Public License / LGPL-3.0）：简中/繁中/日文汉字/假名/韩文汉字
3. hanzi-writer-data-youyin（代码 MIT，数据沿用上游开放许可）：拉丁/希腊/西里尔/谚文字母/注音/假名/中日韩补充
4. DejaVuSans-Bold 骨架（Bitstream Vera 许可）：ASCII 英文数字符号补充

输出 model/stroke_codex.bin（SJS2，单文件多语言）+ web/stroke_codex_data.js。
"""
import base64, glob, json, os, struct, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = '/tmp'
RDP_EPS = 1.2      # v3.1 细化：eps 3.0 -> 1.2，保留撇捺钩与转折曲率
MAX_STROKE_POINTS = 32  # v3.1 细化：每笔最多 16 -> 32 点
DENSIFY_STEP = 22.0    # v3.1 细化：沿 RDP 折线按 <=22/1024 步长插值加密轨迹采样，直线段也有连续轨迹点
MMH_SRC = os.path.join(TMP, 'graphics.txt')
ANIM_DIR = os.path.join(TMP, 'animcjk')
YOUYIN_DIR = os.path.join(TMP, 'youyin')
FONT_CANDIDATES = [
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    os.path.join(ROOT, 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
]
ASCII = ''.join(chr(c) for c in range(33, 127) if chr(c).isalnum() or chr(c) in '+-×=?!@#$%&*()[]{}<>/\\|.,;:\'_"')
ANIM_FILES = {
    'zh-Hant': ('graphicsZhHant.txt', '繁体中文字形（AnimCJK svgsZhHant）'),
    'ja': ('graphicsJa.txt', '日文汉字（AnimCJK svgsJa）'),
    'ja-Kana': ('graphicsJaKana.txt', '日文平假名/片假名（AnimCJK svgsJaKana）'),
    'ko': ('graphicsKo.txt', '韩文汉字（AnimCJK svgsKo）'),
}
ANIM_HANS_FILE = ('graphicsZhHans.txt', '简体中文补充（AnimCJK svgsZhHans）')


def download(url, path, timeout=180):
    if os.path.exists(path) and os.path.getsize(path) > 100:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print('DOWNLOAD', url, '->', path, flush=True)
    with urllib.request.urlopen(url, timeout=timeout) as r, open(path, 'wb') as f:
        f.write(r.read())
    return path


def ensure_sources():
    download('https://raw.githubusercontent.com/skishore/makemeahanzi/master/graphics.txt', MMH_SRC)
    for fn, _ in [ANIM_HANS_FILE] + list(ANIM_FILES.values()):
        download('https://raw.githubusercontent.com/parsimonhi/animCJK/master/' + fn, os.path.join(ANIM_DIR, fn))
    os.makedirs(YOUYIN_DIR, exist_ok=True)
    n = 63
    for i in range(n):
        download('https://raw.githubusercontent.com/madladsquad/hanzi-writer-data-youyin/master/character-map-chunks/character-map-full-%d.json' % i,
                 os.path.join(YOUYIN_DIR, 'chunk_%d.json' % i), timeout=120)


def rdp(points, eps=14.0):
    if len(points) <= 2:
        return points
    a = np.array(points[0], float); b = np.array(points[-1], float)
    ab = b - a; L = np.linalg.norm(ab)
    arr = np.array(points, float)
    if L < 1e-6:
        d = np.linalg.norm(arr - a, axis=1)
    else:
        d = np.abs((arr[:, 0] - a[0]) * ab[1] - (arr[:, 1] - a[1]) * ab[0]) / L
    i = int(np.argmax(d))
    if d[i] > eps:
        return rdp(points[:i + 1], eps)[:-1] + rdp(points[i:], eps)
    return [points[0], points[-1]]


def densify(points, step=DENSIFY_STEP, max_pts=MAX_STROKE_POINTS):
    """沿折线按步长插值加密轨迹点（保留端点），超限时按弧长均匀重采样到 max_pts。"""
    if not points:
        return points
    if len(points) == 1:
        return points
    out = [points[0]]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]; x1, y1 = points[i]
        dx = x1 - x0; dy = y1 - y0
        L = float(np.hypot(dx, dy))
        n = max(1, int(np.ceil(L / step)))
        for k in range(1, n + 1):
            t = k / n
            pt = (x0 + dx * t, y0 + dy * t)
            if pt != out[-1]:
                out.append(pt)
    if len(out) > max_pts:
        arr = np.array(out, float)
        seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        total = cum[-1]
        if total > 0:
            ts = np.linspace(0.0, total, max_pts)
            xs = np.interp(ts, cum, arr[:, 0]); ys = np.interp(ts, cum, arr[:, 1])
            out = [(float(x), float(y)) for x, y in zip(xs, ys)]
        else:
            out = out[:max_pts]
    return out


def quantize(medians):
    """笔画中线 → RDP eps=1.2 细粒度简化 → 轨迹步长加密(<=22/1024) → 每笔最多 32 点 → 8bit(0..255/grid 256) 坐标，y 轴翻到图像方向。"""
    strokes = []
    for st in medians or []:
        if not st:
            continue
        pts = [(float(p[0]), float(p[1])) for p in st if len(p) >= 2]
        if not pts:
            continue
        p = rdp(pts, RDP_EPS)
        p = densify(p, DENSIFY_STEP, MAX_STROKE_POINTS)
        q = []
        for x, y in p:
            px = min(255, max(0, int(round(x * 255 / 1023))))
            py = min(255, max(0, int(round((1023 - y) * 255 / 1023))))
            if not q or q[-1] != (px, py):
                q.append((px, py))
        if q:
            strokes.append(q)
    if len(strokes) > 255:
        strokes = strokes[:255]
    return strokes


def read_graphics_txt(path):
    out = {}
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        ch = d.get('character'); med = d.get('medians')
        if not med or not isinstance(ch, str) or len(ch) != 1:
            continue
        out[ch] = med
    return out


def read_youyin():
    plain = {}; jp = {}; ko = {}
    for f in sorted(glob.glob(os.path.join(YOUYIN_DIR, 'chunk_*.json'))):
        try:
            arr = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        for r in arr:
            ch = r.get('char', ''); c = r.get('content') or {}; med = c.get('medians')
            if not med:
                continue
            if len(ch) == 1:
                plain[ch] = med
            elif len(ch) == 4 and ch[1] == '-':
                if ch.endswith('-jp'):
                    jp[ch[0]] = med
                elif ch.endswith('-ko'):
                    ko[ch[0]] = med
    return plain, jp, ko


def zhang_suen(img):
    im = (img > 0).astype(np.uint8).copy()
    changed = True
    while changed:
        changed = False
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


def ascii_strokes(font_path):
    font = ImageFont.truetype(font_path, 96)
    out = {}
    for ch in ASCII:
        img = Image.new('L', (140, 140), 0); dr = ImageDraw.Draw(img)
        try:
            dr.text((18, 12), ch, fill=255, font=font)
        except Exception:
            continue
        a = np.array(img)
        if not (a > 80).any():
            continue
        sk = zhang_suen((a > 80).astype(np.uint8))
        ys, xs = np.where(sk > 0)
        if not len(xs):
            continue
        x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
        w = max(1, x1 - x0); h = max(1, y1 - y0); s = max(w, h)
        pts = []
        for x, y in zip(xs, ys):
            nx = 5 + (x - x0) / s * 53 + (53 - w / s * 53) / 2
            ny = 5 + (y - y0) / s * 53 + (53 - h / s * 53) / 2
            pts.append((int(round(nx)), int(round(ny))))
        pts = list(dict.fromkeys(pts))
        if len(pts) > 180:
            idx = np.linspace(0, len(pts) - 1, 180).round().astype(int)
            pts = [pts[i] for i in idx]
        out[ch] = [[[x, y]] for x, y in pts]
    return out


def pack_strokes(strokes):
    b = bytearray()
    b.append(min(255, len(strokes)))
    for st in strokes:
        b.append(len(st))
        for x, y in st:
            b.append(x); b.append(y)
    return bytes(b)


def main():
    ensure_sources()
    print('loading sources...', flush=True)
    mmh = read_graphics_txt(MMH_SRC)
    anim_hans = read_graphics_txt(os.path.join(ANIM_DIR, ANIM_HANS_FILE[0]))
    anim = {k: read_graphics_txt(os.path.join(ANIM_DIR, v[0])) for k, v in ANIM_FILES.items()}
    yy_plain, yy_jp, yy_ko = read_youyin()
    font_path = next((x for x in FONT_CANDIDATES if os.path.exists(x)), None)
    asc = ascii_strokes(font_path) if font_path else {}
    print('mmh', len(mmh), 'animHans', len(anim_hans), {k: len(v) for k, v in anim.items()}, 'yyPlain', len(yy_plain), 'yyJp', len(yy_jp), 'yyKo', len(yy_ko), 'ascii', len(asc), flush=True)

    def cjk_only(d): return {k: v for k, v in d.items() if 0x3400 <= ord(k) <= 0x9FFF or 0x20000 <= ord(k) <= 0x2FFFF}
    def is_in(ch, a, b): return a <= ord(ch) <= b

    langs = []
    def add_lang(lid, name, desc, sources, med_dict):
        entries = {}
        for ch, med in med_dict.items():
            q = quantize(med)
            if q:
                entries[ch] = q
        langs.append({'id': lid, 'name': name, 'desc': desc, 'sources': sources, 'entries': entries})

    # 1) 简体中文：MakeMeAHanzi 基线 → AnimCJK ZhHans 补字形/缺字 → Youyin 汉字补缺字
    d = dict(mmh)
    for ch, med in anim_hans.items():
        d.setdefault(ch, med)
    for ch, med in cjk_only(yy_plain).items():
        d.setdefault(ch, med)
    add_lang('zh-Hans', '简体中文', 'MakeMeAHanzi 基线 + AnimCJK 简体 + Youyin 罕见字补充', ['MakeMeAHanzi (Arphic Public License)', 'AnimCJK svgsZhHans (Arphic Public License)', 'hanzi-writer-data-youyin (数据沿用上游开放许可)'], d)

    # 2) 繁体中文：AnimCJK ZhHant（台湾常用标准字形）；缺字运行时回退 zh-Hans 的 MakeMeAHanzi 繁体字
    add_lang('zh-Hant', '繁体中文', 'AnimCJK 繁体标准字形（台湾常用国字）', ['AnimCJK svgsZhHant (Arphic Public License)'], anim['zh-Hant'])

    # 3) 日文汉字：AnimCJK Ja → Youyin -jp 变体 → Youyin 汉字补充
    d = dict(anim['ja'])
    for ch, med in yy_jp.items():
        d.setdefault(ch, med)
    add_lang('ja', '日文汉字', 'AnimCJK 日本汉字（常用/人名用/汉字检定） + Youyin -jp 地区变体补充', ['AnimCJK svgsJa (Arphic Public License)', 'hanzi-writer-data-youyin -jp 变体'], d)

    # 4) 日文假名：AnimCJK 假名 + Youyin 假名补充
    d = dict(anim['ja-Kana'])
    for ch, med in yy_plain.items():
        if is_in(ch, 0x3040, 0x30FF):
            d.setdefault(ch, med)
    add_lang('ja-Kana', '日文假名', '平假名/片假名笔顺', ['AnimCJK svgsJaKana (LGPL-3.0)', 'hanzi-writer-data-youyin 假名'], d)

    # 5) 韩文汉字：AnimCJK Ko + Youyin -ko 变体
    d = dict(anim['ko'])
    for ch, med in yy_ko.items():
        d.setdefault(ch, med)
    add_lang('ko', '韩文汉字', 'AnimCJK 韩国汉字（Hanja） + Youyin -ko 变体', ['AnimCJK svgsKo (Arphic Public License)', 'hanzi-writer-data-youyin -ko 变体'], d)

    # 6) 韩文谚文字母：Youyin Hangul jamo
    d = {ch: med for ch, med in yy_plain.items() if is_in(ch, 0x1100, 0x11FF) or is_in(ch, 0x3130, 0x318F) or is_in(ch, 0xA960, 0xA97F) or is_in(ch, 0xD7B0, 0xD7FF)}
    add_lang('ko-Jamo', '韩文谚文字母', '韩文谚文单体字母笔顺（非整音节）', ['hanzi-writer-data-youyin (Hangul jamo)'], d)

    # 7) 注音符号：Youyin Bopomofo
    d = {ch: med for ch, med in yy_plain.items() if is_in(ch, 0x3100, 0x312F) or is_in(ch, 0x31A0, 0x31BF)}
    add_lang('zh-Bopomofo', '注音符号', '注音/ㄅㄆㄇㄈ 与扩展注音', ['hanzi-writer-data-youyin (Bopomofo)'], d)

    # 8) 拉丁字母及扩展
    d = {}
    for ch, med in yy_plain.items():
        if is_in(ch, 0x0020, 0x024F) or is_in(ch, 0x1E00, 0x1EFF) or is_in(ch, 0x02B0, 0x02FF):
            d[ch] = med
    for ch, strokes in asc.items():
        d.setdefault(ch, strokes)
    add_lang('latin', '拉丁字母/数字', 'Youyin 拉丁字母及扩展 + DejaVuSans-Bold 骨架补充', ['hanzi-writer-data-youyin (Latin)', 'DejaVuSans-Bold 骨架 (Bitstream Vera 许可)'], d)

    # 9) 希腊字母
    d = {ch: med for ch, med in yy_plain.items() if is_in(ch, 0x0370, 0x03FF) or is_in(ch, 0x1F00, 0x1FFF)}
    add_lang('greek', '希腊字母', 'Greek and Coptic + Greek Extended', ['hanzi-writer-data-youyin (Greek)'], d)

    # 10) 西里尔字母
    d = {ch: med for ch, med in yy_plain.items() if is_in(ch, 0x0400, 0x052F) or is_in(ch, 0x1C80, 0x1C8F) or is_in(ch, 0x2DE0, 0x2DFF) or is_in(ch, 0xA640, 0xA69F)}
    add_lang('cyrillic', '西里尔字母', '俄语等西里尔字母笔顺', ['hanzi-writer-data-youyin (Cyrillic)'], d)

    # 11) 其它符号字符（未归入以上语言的 Youyin 单字符，保证“全部量化”）
    used = set()
    for it in langs:
        used.update(it['entries'].keys())
    cjk_set = set(cjk_only(yy_plain).keys())
    d = {ch: med for ch, med in yy_plain.items() if ch not in used and ch not in cjk_set}
    if d:
        add_lang('symbols', '其它符号', '未归入以上语言的数学/标点/修饰符号', ['hanzi-writer-data-youyin 其它字符'], d)

    # 打包 SJS3 高清版：语言顺序即默认回退顺序（中文优先，再其它语言）
    body = bytearray(); header_langs = []; stats = {}
    for it in langs:
        block = bytearray(); chars = []
        for ch, strokes in it['entries'].items():
            chars.append(ch); block += pack_strokes(strokes)
        off = len(body); body += block
        header_langs.append({'id': it['id'], 'name': it['name'], 'desc': it['desc'], 'sources': it['sources'],
                             'chars': ''.join(chars), 'n': len(chars), 'offset': off, 'bytes': len(block)})
        stats[it['id']] = {'n': len(chars), 'bytes': len(block)}
        print(it['id'], it['name'], 'chars', len(chars), 'bytes', len(block), flush=True)
    header = {'format': 'snow-stroke-codex', 'version': '3.1', 'grid': 256, 'bit_depth': 8, 'rdp_eps': RDP_EPS, 'max_points_per_stroke': MAX_STROKE_POINTS, 'total_chars': sum(x['n'] for x in header_langs),
              'languages': header_langs,
              'note': 'HD all strokes quantized: RDP eps=1.2, densified trajectory step<=22/1024, max 32 points/stroke, 8-bit x/y (0..255, grid 256), max 255 strokes. Sources: MakeMeAHanzi/AnimCJK (Arphic Public License / LGPL-3.0), Youyin (MIT code; upstream data licenses), DejaVu (Bitstream Vera).'}
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJS3' + struct.pack('<I', len(hb)) + hb + bytes(body)
    os.makedirs(os.path.join(ROOT, 'model'), exist_ok=True)
    open(os.path.join(ROOT, 'model/stroke_codex.bin'), 'wb').write(payload)
    js = '// 多语言笔画码表 SJS3.1 细化高清版：%d 种语言/书写系统、%d 字条，全部 RDP eps=1.2 + 轨迹步长≤22/1024 加密（每笔最多 32 点）+ 8bit(256 格) 量化，%d 字节\n' % (len(langs), header['total_chars'], len(payload))
    js += 'window.__SHUANGJI_STROKE_CODEX_B64__=%s;\n' % json.dumps(base64.b64encode(payload).decode('ascii'))
    open(os.path.join(ROOT, 'web/stroke_codex_data.js'), 'w', encoding='utf-8').write(js)
    json.dump({'version': '3.1', 'grid': 256, 'bit_depth': 8, 'rdp_eps': RDP_EPS, 'max_points_per_stroke': MAX_STROKE_POINTS, 'bytes': len(payload), 'js_chars': len(js), 'total_chars': header['total_chars'], 'languages': stats},
              open(os.path.join(ROOT, 'reports/stroke_codex_v3_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('WROTE', len(payload), 'bytes; js', len(js), 'chars; langs', len(langs), 'total', header['total_chars'])


if __name__ == '__main__':
    main()
