#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练其他公开/开源字体数据包并注入通用大模型 prototypes.extra：
- 小米 MiSans（10 字重，取各字重特征平均质心）
- 霞鹜文楷 LXGW WenKai / 得意黑 Smiley Sans / 站酷小薇 ZCOOL XiaoWei（分字体原型，合并一个 extra 包）
特征与前端 glyphFeatureFromSlice 完全一致。"""
import os, sys, json, time, base64
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from train_noto_fonts import frontend_feature

EXTRA_DIR = os.path.join(ROOT, 'dataset', 'fonts', 'public_extra')
MISANS_WEIGHTS = ['Thin', 'ExtraLight', 'Light', 'Normal', 'Regular', 'Medium', 'Semibold', 'Demibold', 'Bold', 'Heavy']
SINGLE = [
    ('lxgw-wenkai', '霞鹜文楷 LXGW WenKai', 'LXGWWenKai-Regular.ttf'),
    ('smiley-sans', '得意黑 Smiley Sans', 'SmileySans-Oblique.ttf'),
    ('zcool-xiaowei', '站酷小薇 ZCOOL XiaoWei', 'ZCOOLXiaoWei-Regular.ttf'),
]

def pack(mat):
    mx = np.max(mat, axis=1, keepdims=True) + 1e-9
    return [base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(mat / mx * 255), 0, 255).astype(np.uint8)]

def main():
    bigp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(bigp, encoding='utf-8'))
    chars = list(dict.fromkeys(big['charset'])); C = len(chars); D = 400
    t0 = time.time()
    extras = []
    # 小米 MiSans 多字重平均质心
    mpaths = [os.path.join(EXTRA_DIR, f'MiSans-{w}.ttf') for w in MISANS_WEIGHTS]
    mpaths = [p for p in mpaths if os.path.isfile(p)]
    if mpaths:
        # 全部 10 个字重分别保留原型，避免中间字重被平均抹平
        rep = MISANS_WEIGHTS
        rpaths = [os.path.join(EXTRA_DIR, f'MiSans-{w}.ttf') for w in rep if os.path.isfile(os.path.join(EXTRA_DIR, f'MiSans-{w}.ttf'))]
        if not rpaths: rpaths = mpaths
        per_chars = ''.join(chars) * len(rpaths); per_cent = []; t1 = time.time()
        for p in rpaths:
            mat = np.zeros((C, D), dtype=np.float32)
            for ci, ch in enumerate(chars):
                v = frontend_feature(ch, p, 0)
                if float(np.linalg.norm(v)) > 0: mat[ci] = v / float(np.linalg.norm(v))
            per_cent.extend(pack(mat))
            print('MiSans 字重', os.path.basename(p), '完成', flush=True)
        extras.append({'name': '小米 MiSans 字体数据包（全 10 字重分原型）', 'charset': per_chars, 'centroid': per_cent,
                       'fonts': [{'name': os.path.basename(p), 'covered': C} for p in rpaths]})
        print('MiSans 完成', len(rpaths), '全字重 /', round(time.time() - t1, 1), 's', flush=True)
    # 其他开源字体：分字体原型合并为一个 extra
    per_chars = ''; per_cent = []; font_meta = []
    for fid, label, fn in SINGLE:
        p = os.path.join(EXTRA_DIR, fn)
        if not os.path.isfile(p): print('跳过缺失字体', fn, flush=True); continue
        t1 = time.time(); mat = np.zeros((C, D), dtype=np.float32)
        for ci, ch in enumerate(chars):
            v = frontend_feature(ch, p, 0)
            if float(np.linalg.norm(v)) > 0: mat[ci] = v / float(np.linalg.norm(v))
        per_chars += ''.join(chars); per_cent.extend(pack(mat))
        covered = int(np.sum(np.linalg.norm(mat, axis=1) > 0))
        font_meta.append({'id': fid, 'name': label, 'file': fn, 'covered': covered})
        print(label, '完成 覆盖', covered, '/', round(time.time() - t1, 1), 's', flush=True)
    if per_cent:
        extras.append({'name': '其他开源字体数据包（霞鹜文楷 / 得意黑 / 站酷小薇 · 分字体原型）',
                       'charset': per_chars, 'centroid': per_cent, 'fonts': font_meta})
    ex = big.get('prototypes', {}).get('extra') or []
    names = {e['name'] for e in extras} | {'小米 MiSans 字体数据包（10 字重）'}
    ex = [e for e in ex if e.get('name') not in names] + extras
    big['prototypes']['extra'] = ex
    json.dump(big, open(bigp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    model = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': '开源/可商用字体扩展数据包（MiSans + 霞鹜文楷 + 得意黑 + 站酷小薇）',
             'charset': ''.join(chars), 'charset_size': C, 'extras': [{'name': e['name'], 'fonts': e.get('fonts', [])} for e in extras],
             'created_at': '2026-12-31'}
    json.dump(model, open(os.path.join(ROOT, 'model', 'extra_public_fonts_model.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('扩展公开字体数据包完成，用时', round(time.time() - t0, 1), 's', flush=True)

if __name__ == '__main__':
    main()
