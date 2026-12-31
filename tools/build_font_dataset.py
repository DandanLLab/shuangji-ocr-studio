#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描项目字体目录（dataset/fonts/** 与 dataset/fonts_harmonyos），解析码表字符数，生成 project_fonts.json 清单，
并输出 web/builtin_fonts_data.js 供前端自动注册为字体数据集（纯离线）。"""
import os, json, struct
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def ttf_cmap_count(data):
    try:
        num = struct.unpack('>H', data[4:6])[0]; off = 0
        for i in range(num):
            rec = 12 + i * 16; tag = data[rec:rec+4]
            if tag == b'cmap': off = struct.unpack('>I', data[rec+8:rec+12])[0]; break
        if not off: return 0
        n = struct.unpack('>H', data[off+2:off+4])[0]; cps = set()
        for i in range(n):
            r = off + 4 + i * 8; sub = off + struct.unpack('>I', data[r+4:r+8])[0]
            fmt = struct.unpack('>H', data[sub:sub+2])[0]
            if fmt == 12:
                ng = struct.unpack('>I', data[sub+12:sub+16])[0]
                for g in range(ng):
                    st, en, gid = struct.unpack('>III', data[sub+16+g*12:sub+28+g*12])
                    if en - st < 30000: cps.update(range(st, en+1))
            elif fmt == 4:
                seg = struct.unpack('>H', data[sub+6:sub+8])[0] // 2
                eo = sub + 14; so = eo + seg*2 + 2
                for s in range(seg):
                    en = struct.unpack('>H', data[eo+s*2:eo+s*2+2])[0]; st = struct.unpack('>H', data[so+s*2:so+s*2+2])[0]
                    if st <= en and en != 0xFFFF and en - st < 30000: cps.update(range(st, en+1))
        return len([c for c in cps if c >= 0x20])
    except Exception: return 0
def main():
    fonts = []
    for root in ['dataset/fonts', 'dataset/fonts_harmonyos']:
        base = os.path.join(ROOT, root)
        for dp, _, fs in os.walk(base):
            for f in fs:
                if f.lower().endswith(('.ttf', '.otf', '.woff', '.woff2')):
                    p = os.path.join(dp, f)
                    try: data = open(p, 'rb').read()
                    except Exception: continue
                    fonts.append({'name': f, 'file': os.path.relpath(p, ROOT), 'size': len(data), 'cmapChars': ttf_cmap_count(data) if f.lower().endswith(('.ttf', '.otf')) else 0, 'family': os.path.splitext(f)[0]})
    out = {'format': 'shuangji-project-fonts', 'version': 1, 'count': len(fonts), 'fonts': fonts, 'note': '项目字体目录扫描清单：前端自动注册为字体数据集；离线导入 TTF/OTF 即可渲染字形原型，开启后端时可直接调用服务端字体文件路径。'}
    json.dump(out, open(os.path.join(ROOT, 'dataset', 'fonts', 'project_fonts.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    js = 'window.__SHUANGJI_BUILTIN_FONTS__ = ' + json.dumps(fonts, ensure_ascii=False) + ';\n'
    open(os.path.join(ROOT, 'web', 'builtin_fonts_data.js'), 'w', encoding='utf-8').write(js)
    print('扫描项目字体：', len(fonts), '个 →', 'web/builtin_fonts_data.js')
if __name__ == '__main__': main()
