#!/usr/bin/env python3
"""V38.1 扩展字表笔画补齐：对 UTF-8 扩充字表里缺轨迹的字符，
用字体字形（unifont / unifont_upper / FreeSerif / DejaVuSans）→ 细化骨架 → 路径追踪 → 量化，
写入 stroke_codex 新语言块 'font-ext'；其它语言块原样保留。"""
import json, struct, base64, os, shutil, sys, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, 'model/stroke_codex.bin')
JS = os.path.join(ROOT, 'web/stroke_codex_data.js')
EXTRA = os.path.join(ROOT, 'dataset/common_chars_utf8_extra.txt')
FONTS = ['/usr/share/fonts/truetype/unifont/unifont.ttf',
         '/usr/share/fonts/truetype/unifont/unifont_upper.ttf',
         '/usr/share/fonts/truetype/freefont/FreeSerif.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']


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


def components(pts):
    s = set(pts); comps = []
    while s:
        seed = s.pop(); stack = [seed]; comp = [seed]
        while stack:
            x, y = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (x + dx, y + dy)
                    if q in s:
                        s.remove(q); stack.append(q); comp.append(q)
        comps.append(comp)
    comps.sort(key=lambda c: (-len(c), min(c)))
    return comps


def order_path(comp):
    pts = set(comp)
    def nbs(p):
        return [q for q in pts if q != p and abs(q[0] - p[0]) <= 1 and abs(q[1] - p[1]) <= 1]
    # 端点：邻居数为 1
    ends = [p for p in comp if len(nbs(p)) <= 1]
    cur = min(ends) if ends else comp[0]
    path = [cur]; used = {cur}
    while True:
        cand = [q for q in nbs(cur) if q not in used]
        if not cand:
            rest = [p for p in comp if p not in used]
            if not rest:
                break
            # 断开的分支：跳到最近未访问点继续
            cur = min(rest, key=lambda p: (p[0] - cur[0]) ** 2 + (p[1] - cur[1]) ** 2)
            used.add(cur); path.append(cur); continue
        nxt = cand[0]
        used.add(nxt); path.append(nxt); cur = nxt
    return path


def sample(path, n=32):
    if len(path) <= n:
        return path
    arr = np.array(path, float)
    seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    if total <= 0:
        return path[:n]
    ts = np.linspace(0, total, n)
    xs = np.interp(ts, cum, arr[:, 0]); ys = np.interp(ts, cum, arr[:, 1])
    out = [(float(x), float(y)) for x, y in zip(xs, ys)]
    return out


def glyph_strokes(ch, fonts):
    for fp in fonts:
        try:
            font = ImageFont.truetype(fp, 56)
            img = Image.new('L', (74, 74), 0); dr = ImageDraw.Draw(img)
            dr.text((8, 6), ch, fill=255, font=font)
            a = np.array(img)
            if not (a > 80).any():
                continue
            sk = zhang_suen((a > 80).astype(np.uint8))
            ys, xs = np.where(sk > 0)
            if not len(xs):
                continue
            x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
            w = max(1, x1 - x0); h = max(1, y1 - y0); s = max(w, h)
            pts = [(int(x), int(y)) for x, y in zip(xs, ys)]
            comps = components(pts)
            strokes = []
            for c in comps[:255]:
                path = order_path(c)
                path = sample(path, 32)
                q = []
                for x, y in path:
                    nx = int(round(6 + (x - x0) / s * 243 + (243 - w / s * 243) / 2))
                    ny = int(round(6 + (y - y0) / s * 243 + (243 - h / s * 243) / 2))
                    nx = min(255, max(0, nx)); ny = min(255, max(0, ny))
                    if not q or q[-1] != (nx, ny):
                        q.append((nx, ny))
                if q:
                    strokes.append(q)
            if strokes:
                return strokes
        except Exception:
            continue
    return None


def pack_entry(strokes):
    b = bytearray()
    b.append(min(255, len(strokes)))
    for st in strokes:
        st = st[:255]
        b.append(len(st))
        for x, y in st:
            b.append(int(x)); b.append(int(y))
    return bytes(b)


def main():
    data = open(BIN, 'rb').read()
    assert data[:4] == b'SJS3'
    hl = struct.unpack('<I', data[4:8])[0]
    hdr = json.loads(data[8:8 + hl])
    body = data[8 + hl:]

    # 已覆盖字符
    covered = set()
    for L in hdr['languages']:
        covered.update(L['chars'])

    extra = list(dict.fromkeys(open(EXTRA, encoding='utf-8').read().strip()))
    missing = [c for c in extra if c not in covered]
    print('extra', len(extra), 'covered', len(extra) - len(missing), 'missing', len(missing), flush=True)

    fonts = [f for f in FONTS if os.path.exists(f)]
    block = bytearray(); chars = []; fail = 0
    for i, ch in enumerate(missing):
        st = glyph_strokes(ch, fonts)
        if not st:
            fail += 1; continue
        chars.append(ch); block += pack_entry(st)
        if (i + 1) % 5000 == 0:
            print('progress', i + 1, '/', len(missing), 'ok', len(chars), 'fail', fail, flush=True)

    new_lang = {'id': 'font-ext', 'name': '扩展字表字体骨架', 'desc': 'UTF-8 扩充字表缺字用 unifont/FreeSerif/DejaVu 字形骨架补齐',
                'sources': ['unifont (GPL+FE)', 'unifont_upper', 'FreeSerif (GPL+FE)', 'DejaVuSans'],
                'chars': ''.join(chars), 'n': len(chars), 'offset': len(body), 'bytes': len(block)}
    body += bytes(block)
    langs = list(hdr['languages']) + [new_lang]
    hdr['languages'] = langs
    hdr['total_chars'] = sum(x['n'] for x in langs)

    hb = json.dumps(hdr, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJS3' + struct.pack('<I', len(hb)) + hb + bytes(body)

    if not os.path.exists(BIN + '.bak_before_font_ext'):
        shutil.copy2(BIN, BIN + '.bak_before_font_ext')
        shutil.copy2(JS, JS + '.bak_before_font_ext')
    open(BIN, 'wb').write(payload)
    js = '// 多语言笔画码表 SJS3.1 细化高清版（V38.1 font-ext 扩展字表补齐）\n'
    js += 'window.__SHUANGJI_STROKE_CODEX_B64__=%s;\n' % json.dumps(base64.b64encode(payload).decode('ascii'))
    open(JS, 'w', encoding='utf-8').write(js)
    print('DONE added', len(chars), 'fail', fail, 'bytes', len(payload), flush=True)


if __name__ == '__main__':
    main()
