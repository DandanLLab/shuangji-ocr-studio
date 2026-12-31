#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字体文件工具箱（纯本地，无需联网）：
  1) 查看字体 / TTC 里的所有 face、家族名、风格、cmap 支持字数；
  2) 切分 TTC 为独立的 TTF/OTF 字体文件；
  3) 导出任意字体的码表字符集（cjk / kana / ascii / all），用于自定义/奇怪字体的训练；
  4) 按字表裁剪字体子集（fontTools.subset），减小字体体积、统一字表。

用法：
  python3 tools/font_tools.py list  /path/foo.ttc
  python3 tools/font_tools.py split /path/foo.ttc -o dataset/custom_fonts
  python3 tools/font_tools.py cmap  /path/foo.ttf --mode all --out dataset/custom_chars.txt
  python3 tools/font_tools.py subset /path/foo.ttf --chars-file dataset/common_chars_fontcmap.txt -o dataset/custom_fonts/foo-subset.ttf
"""
import os, sys, argparse, json
from fontTools.ttLib import TTFont, TTCollection

def load_fonts(path, index=None):
    """返回 [(face_index, TTFont)]；TTF/OTF index 固定 0，TTC 默认全部 face。"""
    if path.lower().endswith(('.ttc', '.otc')):
        coll = TTCollection(path)
        idxs = [index] if index is not None else list(range(len(coll.fonts)))
        return [(i, coll.fonts[i]) for i in idxs if 0 <= i < len(coll.fonts)]
    return [(0, TTFont(path))]

def face_info(font, idx=0):
    cm = font.getBestCmap() or {}
    cjk = sum(1 for cp in cm if 0x4E00 <= cp <= 0x9FFF)
    kana = sum(1 for cp in cm if 0x3040 <= cp <= 0x30FF)
    ascii_n = sum(1 for cp in cm if 0x21 <= cp <= 0x7E)
    name = font['name'].getDebugName(4) if 'name' in font else ''
    family = font['name'].getDebugName(1) if 'name' in font else ''
    style = font['name'].getDebugName(2) if 'name' in font else ''
    is_cff = 'CFF ' in font or 'CFF2' in font
    return {'index': idx, 'name': name, 'family': family, 'style': style, 'cjk': cjk, 'kana': kana, 'ascii': ascii_n,
            'all_chars': len(cm), 'kind': 'otf' if is_cff else 'ttf'}

def guess_group(name):
    s = name.lower()
    if any(k in s for k in ('kai', '楷', 'ukai', 'bkai', 'brush', 'hand', 'script')):
        return 'kai'
    if any(k in s for k in ('serif', 'song', 'sung', 'ming', 'simsun', 'fangsong', '仿宋', '宋', '明', 'roman')):
        return 'serif'
    return 'sans'

def split_ttc(path, out_dir, index=None):
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    outs = []
    for i, f in load_fonts(path, index):
        info = face_info(f, i)
        ext = '.otf' if info['kind'] == 'otf' else '.ttf'
        safe = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in (info['name'] or f'face{i}'))
        out = os.path.join(out_dir, f'{base}-{i:02d}-{safe}{ext}')
        f.save(out)
        outs.append({'path': out, 'index': 0, **info})
        print(f'[split] face {i} {info["name"]} → {out}')
    return outs

def char_set(font, mode='all'):
    cm = font.getBestCmap() or {}
    if mode == 'cjk': return [chr(cp) for cp in sorted(cm) if 0x4E00 <= cp <= 0x9FFF]
    if mode == 'kana': return [chr(cp) for cp in sorted(cm) if 0x3040 <= cp <= 0x30FF]
    if mode == 'ascii': return [chr(cp) for cp in sorted(cm) if 0x21 <= cp <= 0x7E]
    if mode == 'common':
        # 通用常用：CJK + ASCII 可打印 + 假名 + 常用标点，按码位排序
        out = []
        for cp in sorted(cm):
            if 0x4E00 <= cp <= 0x9FFF or 0x3040 <= cp <= 0x30FF or 0x21 <= cp <= 0x7E or 0x3000 <= cp <= 0x303F or 0xFF00 <= cp <= 0xFFEF:
                out.append(chr(cp))
        return out
    return [chr(cp) for cp in sorted(cm) if cp >= 0x20 and cp != 0x7F and not (0xE000 <= cp <= 0xF8FF)]

def subset_font(path, chars, out_path, index=0):
    from fontTools import subset
    _, font = load_fonts(path, index)[0]
    opts = subset.Options()
    opts.layout_features = ['*']
    opts.name_IDs = ['*']
    opts.notdef_outline = True
    opts.recalc_bounds = True
    opts.drop_tables += ['DSIG']
    sub = subset.Subsetter(options=opts)
    sub.populate(text=''.join(chars))
    sub.subset(font)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    font.save(out_path)

def parse_font_spec(spec):
    """支持 path、path:index、path:index:group；Windows 盘符不在此环境。"""
    parts = spec.split(':')
    path = parts[0]
    index = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    group = parts[2] if len(parts) > 2 and parts[2] in ('sans', 'serif', 'kai') else None
    return path, index, group

def discover_fonts(paths, dirs, all_faces=False, verbose=True):
    """扫描字体文件/目录，返回可直接塞进 FONTS 的字体条目。
    对 .ttc 默认只取「简体/日文/英文主 face」或全部 face（all_faces=True）；支持任意奇怪字体。"""
    files = []
    for p in paths or []:
        files.append(p)
    for d in dirs or []:
        for root, _, names in os.walk(d):
            for n in sorted(names):
                if n.lower().endswith(('.ttf', '.otf', '.ttc', '.otc')):
                    files.append(os.path.join(root, n))
    entries = []
    seen = set()
    for spec in files:
        path, forced_idx, forced_group = parse_font_spec(spec)
        if not os.path.exists(path):
            print(f'[skip] 字体不存在: {path}', file=sys.stderr); continue
        try:
            fonts = load_fonts(path, forced_idx if (forced_idx or os.path.splitext(path)[1].lower() not in ('.ttc', '.otc')) else None)
        except Exception as e:
            print(f'[skip] 无法读取字体 {path}: {e}', file=sys.stderr); continue
        if os.path.splitext(path)[1].lower() in ('.ttc', '.otc') and forced_idx == 0 and ':' not in spec:
            fonts = load_fonts(path, None)
        candidates = []
        for i, f in fonts:
            info = face_info(f, i)
            if info['all_chars'] < 2: continue
            # 非全 face 模式：TTC 只取常用 SC/JP/英文主 face（排除 Mono 等重复项），但奇怪字体/小字体全保留
            if (not all_faces) and len(fonts) > 2:
                nm = (info['name'] or '').lower()
                is_mono = 'mono' in nm
                is_minor = any(x in nm for x in (' kr ', ' tc ', ' hk ')) or nm.endswith((' kr', ' tc', ' hk'))
                if is_mono or is_minor: continue
            candidates.append((i, f, info))
        for i, f, info in candidates:
            fid = os.path.splitext(os.path.basename(path))[0] + (f'-f{i}' if os.path.splitext(path)[1].lower() in ('.ttc', '.otc') else '') + '-' + ''.join(ch.lower() if ch.isalnum() else '-' for ch in (info['name'] or 'font'))[:40]
            fid = fid.strip('-')
            if fid in seen: continue
            seen.add(fid)
            group = forced_group or guess_group(info['name'] or info['family'] or '')
            entries.append({'id': fid, 'name': info['name'] or fid, 'group': group, 'path': os.path.abspath(path), 'index': i})
            if verbose:
                print(f'[font] {fid} · {info["name"]} · group={group} · cjk={info["cjk"]} kana={info["kana"]} ascii={info["ascii"]} (face {i})', flush=True)
    return entries

def main():
    ap = argparse.ArgumentParser(description='字体工具箱：查看 / 切分 TTC / 导出码表 / 裁剪子集')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('list'); p.add_argument('path'); p.add_argument('--index', type=int, default=None)
    p = sub.add_parser('split'); p.add_argument('path'); p.add_argument('-o', '--out', default='dataset/custom_fonts'); p.add_argument('--index', type=int, default=None)
    p = sub.add_parser('cmap'); p.add_argument('path'); p.add_argument('--index', type=int, default=0); p.add_argument('--mode', default='common', choices=['cjk', 'kana', 'ascii', 'common', 'all']); p.add_argument('--out', default='')
    p = sub.add_parser('subset'); p.add_argument('path'); p.add_argument('--index', type=int, default=0); p.add_argument('--chars-file', required=True); p.add_argument('-o', '--out', required=True)
    a = ap.parse_args()
    if a.cmd == 'list':
        res = []
        for i, f in load_fonts(a.path, a.index):
            info = face_info(f, i); res.append(info)
            print(f'face {i}: {info["name"]} | family={info["family"]} style={info["style"]} | cjk={info["cjk"]} kana={info["kana"]} ascii={info["ascii"]} all={info["all_chars"]} kind={info["kind"]}')
        if not res: sys.exit('没有可用 face')
    elif a.cmd == 'split':
        split_ttc(a.path, a.out, a.index)
    elif a.cmd == 'cmap':
        _, f = load_fonts(a.path, a.index)[0]
        chars = char_set(f, a.mode)
        if a.out:
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            open(a.out, 'w', encoding='utf-8').write('\n'.join(chars) + '\n')
            print(f'已写出 {len(chars)} 字 → {a.out}')
        else:
            print(f'共 {len(chars)} 字:', ''.join(chars[:120]) + ('…' if len(chars) > 120 else ''))
    elif a.cmd == 'subset':
        chars = [c for c in open(a.chars_file, encoding='utf-8').read() if not c.isspace()]
        subset_font(a.path, chars, a.out, a.index)
        print(f'已裁剪子集 {len(chars)} 字 → {a.out}')

if __name__ == '__main__':
    main()
