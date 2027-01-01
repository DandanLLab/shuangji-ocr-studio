#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 快速训练工具：用系统字体快速训练一小套自定义字形原型模型。
用法示例：
  python3 tools/quick_train.py --text "雪花噪点清一二三四五" --out model/custom_model.json
  python3 tools/quick_train.py --chars-file dataset/common_chars_fontcmap.txt --limit 300 --font-group sans --out model/quick_sans.json
  python3 tools/quick_train.py --font-cmap-only --limit 200 --out model/cmap_quick.json
"""
import os, sys, json, time, argparse, base64
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import train_common_glyph as core

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', default='', help='直接给一段文字（自动去重，只取单个汉字）')
    ap.add_argument('--chars-file', default='', help='字表文件，每行一个或多个字')
    ap.add_argument('--font-cmap-only', action='store_true', help='用核心字体 cmap 码表生成通用字表（7051 字：中日英数字标点）')
    ap.add_argument('--selected-cmap', action='store_true', help='用当前所选字体的码表交集生成字表（适合直接丢入奇怪/自定义字体，自动适配它认识的字）')
    ap.add_argument('--font-file', action='append', default=[], help='额外字体文件 path[:face_index[:sans|serif|kai]]，可重复；.ttc 自动枚举 face')
    ap.add_argument('--font-dir', action='append', default=[], help='额外字体目录，递归扫描 .ttf/.otf/.ttc')
    ap.add_argument('--all-faces', action='store_true', help='TTC 枚举全部 face')
    ap.add_argument('--only-custom-fonts', action='store_true', help='只使用 --font-file / --font-dir 指定的字体，不混入内置字体')
    ap.add_argument('--limit', type=int, default=0, help='最多取多少个字')
    ap.add_argument('--fonts', default='', help='字体序号，逗号分隔，如 0,1,5；默认全部')
    ap.add_argument('--font-group', default='', choices=['', 'sans', 'serif', 'kai'], help='只选某一类字体')
    ap.add_argument('--out', default='', help='输出模型路径（默认：仓库 model/quick_model.json；设置 SHUANGJI_DATA_DIR 时为 <DATA_DIR>/models/quick_model.json）')
    ap.add_argument('--name', default='快速训练 · 自定义字形模型')
    ap.add_argument('--no-val', action='store_true')
    a = ap.parse_args()
    fonts = list(core.FONTS)
    if a.font_file or a.font_dir:
        specs = []
        for spec in a.font_file: specs += [x.strip() for x in spec.split(',') if x.strip()]
        extra = core.font_tools.discover_fonts(specs, a.font_dir, all_faces=a.all_faces)
        fonts = extra if a.only_custom_fonts else (extra + fonts)
    if a.fonts:
        idxs = [int(x) for x in a.fonts.split(',') if x.strip().isdigit()]
        fonts = [fonts[i] for i in idxs if 0 <= i < len(fonts)]
    if a.font_group:
        fonts = [f for f in fonts if f['group'] == a.font_group]
    if not fonts: sys.exit('没有可用字体')
    # 字表
    chars = []
    if a.text:
        chars = [c for c in a.text if not c.isspace()]
    elif a.font_cmap_only:
        chars, _meta = core.build_charset_from_fonts()
    elif a.selected_cmap:
        inter = set.intersection(*[core.best_cmap_codes(f) for f in fonts]) if fonts else set()
        punct = '，。、；：？！…—·“”‘’（）【】《》〈〉「」『』〔〕～￥％＋－＝'
        chars = [chr(cp) for cp in sorted(inter) if (0x4E00 <= cp <= 0x9FFF or 0x3040 <= cp <= 0x30FF or 0x21 <= cp <= 0x7E or 0x3000 <= cp <= 0x303F)]
        chars += [c for c in punct if ord(c) in inter and c not in chars]
    elif a.chars_file and os.path.exists(a.chars_file):
        raw = open(a.chars_file, encoding='utf-8').read()
        chars = [c for c in raw if not c.isspace()]
    else:
        sys.exit('请指定 --text / --chars-file / --font-cmap-only / --selected-cmap 之一')
    chars = list(dict.fromkeys(chars))
    if not chars: sys.exit('没有可用字符')
    if a.limit: chars = chars[:a.limit]
    C = len(chars); D = core.FEAT_SIZE ** 2
    t0 = time.time()
    cent = np.zeros((C, D), np.float32)
    gp = {g: np.zeros((C, D), np.float32) for g in ('sans', 'serif', 'kai')}
    cmaps = {f['id']: core.best_cmap_codes(f) for f in fonts}
    seen = np.zeros(C, dtype=np.int32)
    for fi, font in enumerate(fonts):
        cm = cmaps[font['id']]
        for ci, ch in enumerate(chars):
            if ord(ch) not in cm: continue
            v0 = core.glyph_feature(ch, font['path'], font['index'])
            v1 = core.glyph_feature(ch, font['path'], font['index'], size=90, angle=2.0, dx=1, dy=-1)
            cent[ci] += v0 + v1; gp[font['group']][ci] += v0 + v1; seen[ci] += 1
        print(f'  字体 {fi+1}/{len(fonts)} {font["id"]} 完成 · {time.time()-t0:.1f}s', flush=True)
    missing = [chars[i] for i in range(C) if seen[i] == 0]
    if missing: sys.exit('以下字符在所有所选字体中缺字：' + ''.join(missing[:20]))
    cent /= np.linalg.norm(cent, axis=1, keepdims=True) + 1e-9
    for g in gp:
        gp[g] /= np.linalg.norm(gp[g], axis=1, keepdims=True) + 1e-9
        if np.allclose(gp[g], 0): gp[g] = cent
    def pack(arr):
        mx = np.max(arr, axis=1, keepdims=True) + 1e-9
        return [base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(arr / mx * 255), 0, 255).astype(np.uint8)]
    # 自检：每个字用随机字体+扰动渲染，统计 Top-1
    acc_c = acc_g = tot = 0
    if not a.no_val:
        for ci, ch in enumerate(chars):
            elig = [f for f in fonts if ord(ch) in cmaps[f['id']]]
            if not elig: continue
            f = elig[(ci * 3 + 1) % len(elig)]
            v = core.glyph_feature(ch, f['path'], f['index'], size=88 + (ci % 3) * 4, angle=(-2.0, 2.5, -1.5)[ci % 3], dx=(-1, 0, 1)[ci % 3], dy=(1, 0, -1)[ci % 3], blur=0.6, noise_seed=ci if ci % 5 == 0 else None)
            acc_c += int((cent @ v).argmax() == ci)
            sg = np.max([gp[g] @ v for g in gp], axis=0)
            acc_g += int(sg.argmax() == ci); tot += 1
    model = {
        'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': a.name,
        'charset': ''.join(chars), 'charset_size': C, 'charset_source': 'quick_train.py',
        'feature': {'type': 'gray', 'width': core.FEAT_SIZE, 'height': core.FEAT_SIZE, 'normalize': 'l2', 'aspect': 'preserve', 'order': 'row-major'},
        'fonts': [{k: f[k] for k in ('id', 'name', 'group')} for f in fonts],
        'groups': ['sans', 'serif', 'kai'],
        'prototypes': {'centroid': pack(cent), 'by_group': {g: pack(gp[g]) for g in ('sans', 'serif', 'kai')}},
        'metrics': {'charset_size': C, 'fonts': len(fonts), 'val_samples': tot, 'val_top1_centroid': round(acc_c / tot, 4) if tot else None, 'val_top1_group': round(acc_g / tot, 4) if tot else None},
        'created_at': time.strftime('%Y-%m-%d')
    }
    try:
        import training_paths as _tp
        _ws = _tp.workspace(create=True)
        _env_mode = _ws.get('mode') == 'data_dir'
    except Exception:
        _ws = {'models': os.path.join(core.ROOT, 'model')}; _env_mode = False
    if not a.out:
        out = os.path.join(_ws['models'], 'quick_model.json')
    elif os.path.isabs(a.out):
        out = a.out
    elif _env_mode:
        out = os.path.join(os.getcwd(), a.out)
    else:
        out = os.path.join(core.ROOT, a.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(model, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'快速训练完成：{C} 字 / {len(fonts)} 字体 → {out} · {time.time()-t0:.1f}s' + (f' · 自检 Top-1={max(acc_c,acc_g)/tot:.1%}' if tot else ''))
if __name__ == '__main__':
    main()
