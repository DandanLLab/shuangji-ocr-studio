#!/usr/bin/env python3
"""V38.1 拉丁字母/数字笔画轨迹范围性修复：
按审计名单（偏差>0.90 的 35 个字母/数字）重写 latin 语言块轨迹，
其余字符与其它语言块原样保留，重新打包 SJS3（model/stroke_codex.bin + web/stroke_codex_data.js）。
"""
import json, struct, base64, math, os, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, 'model/stroke_codex.bin')
JS = os.path.join(ROOT, 'web/stroke_codex_data.js')


def arc(cx, cy, rx, ry, t0, t1, step=14):
    n = max(2, int(abs(t1 - t0) / step))
    return [(cx + rx * math.cos(math.radians(t0 + (t1 - t0) * i / n)),
             cy + ry * math.sin(math.radians(t0 + (t1 - t0) * i / n))) for i in range(n + 1)]


def P(*pts):
    return [(float(x), float(y)) for x, y in pts]


def ellipse(cx, cy, rx, ry, step=14):
    return arc(cx, cy, rx, ry, 0, 360, step)


# 坐标统一为 256 网格（y 向下）：大写 25..230，小写 x-height 85..225，下伸 250
NEW = {
    # ---- 大写 ----
    'I': [P((127, 25), (127, 230))],
    'L': [P((60, 25), (60, 222), (205, 222))],
    'M': [P((40, 230), (40, 28), (128, 155), (215, 28), (215, 230))],
    'U': [P((50, 25), (50, 150)) + arc(128, 150, 78, 75, 180, 0) + P((205, 150), (205, 25))],
    'K': [P((60, 25), (60, 230)), P((210, 25), (60, 125)), P((100, 100), (215, 230))],
    'H': [P((55, 25), (55, 230)), P((205, 25), (205, 230)), P((55, 128), (205, 128))],
    'R': [P((55, 25), (55, 230)),
          P((55, 28), (140, 28)) + arc(140, 76, 50, 48, -90, 90) + P((140, 124), (55, 124)),
          P((115, 124), (210, 230))],
    'N': [P((60, 230), (60, 25), (195, 230), (195, 25))],
    'W': [P((35, 25), (85, 230), (128, 60), (170, 230), (220, 25))],
    'C': [arc(130, 128, 80, 100, 40, 320)],
    'S': [arc(125, 78, 60, 50, 300, 180) + arc(125, 175, 62, 52, 180, -40)],
    'G': [arc(128, 128, 85, 100, 45, 320) + P((210, 128), (128, 128))],
    'O': [ellipse(128, 128, 72, 102)],
    '0': [ellipse(128, 128, 68, 102)],
    'Z': [P((45, 30), (210, 30), (45, 225), (215, 225))],
    '3': [arc(120, 82, 62, 57, 200, 440), arc(120, 170, 68, 58, 280, 520)],
    '5': [P((195, 30), (70, 30), (62, 120)), arc(115, 160, 68, 68, 250, 510)],
    '9': [ellipse(115, 95, 62, 62), P((177, 90), (177, 170)) + arc(115, 175, 62, 55, 0, 120)],
    # ---- 小写 ----
    'o': [ellipse(128, 155, 68, 70)],
    'c': [arc(130, 155, 68, 70, 45, 315)],
    'e': [P((165, 155), (40, 155)) + arc(102, 155, 63, 70, 180, 540)],
    'a': [arc(102, 155, 62, 68, 60, 350), P((170, 85), (170, 225))],
    'u': [P((48, 85), (48, 160)) + arc(108, 160, 60, 62, 180, 0) + P((168, 160), (168, 225)),
          P((168, 85), (168, 225))],
    'n': [P((48, 85), (48, 225)), arc(110, 148, 62, 60, 180, 360) + P((172, 148), (172, 225))],
    'm': [P((45, 85), (45, 225)), arc(97, 148, 52, 58, 180, 360) + P((149, 148), (149, 225)),
          arc(152, 150, 55, 55, 180, 360) + P((207, 150), (207, 225))],
    'r': [P((60, 85), (60, 225)), arc(115, 128, 55, 42, 190, 330)],
    'h': [P((50, 25), (50, 225)), arc(112, 148, 62, 60, 180, 360) + P((174, 148), (174, 225))],
    'j': [P((120, 40), (120, 55)), P((120, 85), (120, 210)) + arc(95, 212, 25, 25, 0, 120)],
    't': [P((60, 88), (150, 88)), P((95, 45), (95, 200)) + arc(118, 200, 23, 25, 180, 0)],
    'g': [ellipse(105, 150, 60, 62), P((168, 85), (168, 235)) + arc(140, 235, 28, 25, 0, 120)],
    'p': [P((55, 85), (55, 245)), ellipse(112, 155, 60, 68)],
    'q': [ellipse(112, 155, 60, 68), P((170, 85), (170, 245))],
    'y': [P((55, 85), (125, 215)), P((200, 85), (70, 255))],
    'f': [P((95, 225), (95, 55), (110, 32), (140, 30)), P((55, 88), (150, 88))],
    's': [arc(125, 115, 55, 32, 300, 180) + arc(125, 188, 55, 35, 180, -40)],
    'z': [P((50, 85), (200, 85), (50, 220), (205, 220))],
}


def q_strokes(strokes):
    out = []
    for st in strokes:
        pts = []
        for x, y in st:
            px = min(255, max(0, int(round(x))))
            py = min(255, max(0, int(round(y))))
            if not pts or pts[-1] != (px, py):
                pts.append((px, py))
        if pts:
            out.append(pts)
    return out[:255]


def pack(strokes):
    b = bytearray()
    b.append(min(255, len(strokes)))
    for st in strokes:
        b.append(len(st))
        for x, y in st:
            b.append(x)
            b.append(y)
    return bytes(b)


def main():
    data = open(BIN, 'rb').read()
    assert data[:4] == b'SJS3'
    hl = struct.unpack('<I', data[4:8])[0]
    hdr = json.loads(data[8:8 + hl])
    body = data[8 + hl:]

    langs = hdr['languages']
    li = next(i for i, L in enumerate(langs) if L['id'] == 'latin')
    L = langs[li]
    blk = body[L['offset']:L['offset'] + L['bytes']]

    # 解析 latin 块
    pos = 0
    entries = {}
    order = []
    for ch in L['chars']:
        ns = blk[pos]; pos += 1
        strokes = []
        for _ in range(ns):
            n = blk[pos]; pos += 1
            pts = [(blk[pos + 2 * j], blk[pos + 2 * j + 1]) for j in range(n)]
            pos += 2 * n
            strokes.append(pts)
        entries[ch] = strokes
        order.append(ch)
    print('latin chars', len(order), 'parsed', pos, 'expected', len(blk))

    # 打补丁
    patched = 0
    for ch, strokes in NEW.items():
        if ch not in entries:
            order.append(ch)
        entries[ch] = q_strokes(strokes)
        patched += 1
    # 重建 latin 块
    new_blk = bytearray()
    for ch in order:
        new_blk += pack(entries[ch])

    # 重建所有语言块（latin 之后的语言 offset 会变）
    new_body = bytearray()
    new_langs = []
    for i, Lg in enumerate(langs):
        if i == li:
            b = bytes(new_blk)
            e = dict(Lg)
        else:
            b = body[Lg['offset']:Lg['offset'] + Lg['bytes']]
            e = dict(Lg)
        e['offset'] = len(new_body)
        e['bytes'] = len(b)
        e['chars'] = ''.join(order) if i == li else Lg['chars']
        e['n'] = len(e['chars'])
        new_body += b
        new_langs.append(e)

    hdr['languages'] = new_langs
    hdr['total_chars'] = sum(x['n'] for x in new_langs)
    hb = json.dumps(hdr, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJS3' + struct.pack('<I', len(hb)) + hb + bytes(new_body)

    # 备份
    if not os.path.exists(BIN + '.bak_before_latin_patch'):
        shutil.copy2(BIN, BIN + '.bak_before_latin_patch')
        shutil.copy2(JS, JS + '.bak_before_latin_patch')

    open(BIN, 'wb').write(payload)
    js = '// 多语言笔画码表 SJS3.1 细化高清版（V38.1 拉丁字母/数字轨迹修复）\n'
    js += 'window.__SHUANGJI_STROKE_CODEX_B64__=%s;\n' % json.dumps(base64.b64encode(payload).decode('ascii'))
    open(JS, 'w', encoding='utf-8').write(js)
    print('patched', patched, 'bytes', len(payload), '->', BIN)


if __name__ == '__main__':
    main()
