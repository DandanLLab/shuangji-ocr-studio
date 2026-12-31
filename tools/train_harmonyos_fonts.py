#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练华为 HarmonyOS Sans SC 字体数据包（7 字重），生成独立模型并注入通用大模型 prototypes.extra。
用法：python3 tools/train_harmonyos_fonts.py
"""
import os, sys, json, time, base64, shutil
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import train_common_glyph as T
from train_noto_fonts import frontend_feature
FDIR = os.path.join(ROOT, 'dataset', 'fonts', 'harmonyos')
PKG = os.path.join(ROOT, 'dataset', 'fonts_harmonyos')
MODEL = os.path.join(ROOT, 'model')
WEIGHTS = ['Thin', 'Light', 'Regular', 'Medium', 'Semibold', 'Bold', 'Black']
def main():
    for w in WEIGHTS:
        p = os.path.join(FDIR, 'HarmonyOS_SansSC_%s.ttf' % w)
        if not os.path.isfile(p): raise SystemExit('缺少字体 ' + p)
    bigp = os.path.join(MODEL, 'big_model.json')
    big = json.load(open(bigp, encoding='utf-8'))
    chars = list(dict.fromkeys(big.get('charset', '')))
    C = len(chars); D = T.FEAT_SIZE * T.FEAT_SIZE
    t0 = time.time(); cent = np.zeros((C, D), dtype=np.float32)
    fonts = []
    for w in WEIGHTS:
        fonts.append({'id': 'harmonyos-sans-sc-' + w.lower(), 'name': 'HarmonyOS Sans SC ' + w, 'file': 'HarmonyOS_SansSC_%s.ttf' % w, 'group': 'sans', 'path': os.path.join(FDIR, 'HarmonyOS_SansSC_%s.ttf' % w), 'index': 0})
    # 用 font cmap 过滤真实支持的字
    import font_tools
    cmaps = {f['id']: T.best_cmap_codes(f) for f in fonts}
    # 全部 7 个字重分别保留原型（平均质心仍写入独立模型文件）
    rep = WEIGHTS
    rfonts = [f for f in fonts if any(f['id'].endswith('-' + w.lower()) for w in rep)]
    per_chars = ''; per_cent = []; covered_f = {}
    for f in rfonts:
        mat = np.zeros((C, D), dtype=np.float32)
        for ci, ch in enumerate(chars):
            if ord(ch) not in cmaps[f['id']]: continue
            v = frontend_feature(ch, f['path'], 0)
            nm = float(np.linalg.norm(v))
            if nm > 0: mat[ci] = v / nm
        covered_f[f['id']] = int(np.sum(np.linalg.norm(mat, axis=1) > 0))
        per_chars += ''.join(chars)
        mx = np.max(mat, axis=1, keepdims=True) + 1e-9
        per_cent.extend(base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(mat / mx * 255), 0, 255).astype(np.uint8))
    # 平均质心（供独立模型文件）
    cent = np.zeros((C, D), dtype=np.float32)
    for ci, ch in enumerate(chars):
        vs = []
        for f in fonts:
            if ord(ch) not in cmaps[f['id']]: continue
            v = frontend_feature(ch, f['path'], 0)
            nm = float(np.linalg.norm(v))
            if nm > 0: vs.append(v / nm)
        if vs:
            v = np.mean(vs, axis=0); nm = float(np.linalg.norm(v)); cent[ci] = v / nm if nm > 0 else v
    mx = np.max(cent, axis=1, keepdims=True) + 1e-9
    packed = [base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(cent / mx * 255), 0, 255).astype(np.uint8)]
    covered = int(np.sum(np.linalg.norm(cent, axis=1) > 0))
    extra = {'name': '华为 HarmonyOS Sans SC 字体数据包（全 7 字重分原型）', 'charset': per_chars, 'centroid': per_cent,
             'fonts': [{'name': f['name'], 'covered': covered_f.get(f['id'], 0)} for f in rfonts]}
    # 生成独立模型文件
    model = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': '华为 HarmonyOS Sans SC 常见字体模型（7 字重）',
             'charset': ''.join(chars), 'charset_size': C,
             'feature': {'type': 'gray', 'width': T.FEAT_SIZE, 'height': T.FEAT_SIZE, 'normalize': 'l2', 'aspect': 'preserve', 'order': 'row-major'},
             'fonts': [{k: f[k] for k in ('id', 'name', 'file', 'group')} for f in fonts],
             'prototypes': {'centroid': packed},
             'metrics': {'charset_size': C, 'covered': covered, 'font_count': len(fonts), 'weights': WEIGHTS, 'elapsed_sec': round(time.time() - t0, 1)},
             'created_at': '2026-12-31'}
    os.makedirs(MODEL, exist_ok=True)
    json.dump(model, open(os.path.join(MODEL, 'harmonyos_font_model.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    # 注入大模型 extra（同名覆盖，避免重复注入膨胀）
    ex_list = [e for e in (big.get('prototypes', {}).get('extra') or []) if e.get('name') != extra['name'] and '华为 HarmonyOS Sans SC 字体数据包' not in str(e.get('name'))]
    ex_list.append(extra)
    big.setdefault('prototypes', {})['extra'] = ex_list
    big.setdefault('weights', {}).setdefault('sources', [])
    if not any(s.get('file') == 'harmonyos_font_model.json' for s in big['weights']['sources']):
        big['weights']['sources'].append({'file': 'harmonyos_font_model.json', 'name': '华为 HarmonyOS Sans SC 字体数据包', 'chars': C, 'added': 0, 'extra': True})
    json.dump(big, open(bigp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    # 数据集包：manifest + 字表 + 训练样本记录（20x20 特征，供重新训练/检查）
    os.makedirs(PKG, exist_ok=True)
    with open(os.path.join(PKG, 'charset.txt'), 'w', encoding='utf-8') as fh: fh.write('\n'.join(chars) + '\n')
    with open(os.path.join(PKG, 'glyph_samples.jsonl'), 'w', encoding='utf-8') as fh:
        for i, ch in enumerate(chars):
            if np.linalg.norm(cent[i]) <= 0: continue
            fh.write(json.dumps({'text': ch, 'label': ch, 'font_pack': 'harmonyos-sans-sc', 'category': 'font_corpus', 'feature_size': T.FEAT_SIZE, 'feature_b64': packed[i]}, ensure_ascii=False, separators=(',', ':')) + '\n')
    shutil.copyfile(os.path.join(ROOT, 'dataset', 'fonts', 'harmonyos', 'LICENSE.txt'), os.path.join(PKG, 'LICENSE.txt')) if os.path.isfile(os.path.join(ROOT, 'dataset', 'fonts', 'harmonyos', 'LICENSE.txt')) else None
    manifest = {'id': 'fonts_harmonyos', 'name': '华为 HarmonyOS Sans SC 字体数据包（7 字重）', 'category': 'font_corpus',
                'description': '华为 HarmonyOS Sans SC 简体中文 7 字重字体 + 以现有通用字表渲染的 20×20 归一化特征样本，训练原型已并入通用大模型 prototypes.extra，加载大模型即自动生效',
                'fonts': [{k: f[k] for k in ('id', 'name', 'file', 'group')} for f in fonts], 'font_dir': '../fonts/harmonyos',
                'charset_size': C, 'covered': covered, 'samples': covered, 'weights': WEIGHTS,
                'training': {'injected_into': 'model/big_model.json', 'extra_name': extra['name'], 'model_file': 'model/harmonyos_font_model.json'}}
    json.dump(manifest, open(os.path.join(PKG, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # 字体分类补齐
    fc = {'id': 'harmonyos_sans', 'name': '华为 HarmonyOS Sans 字体数据包', 'desc': '华为 HarmonyOS Sans SC 7 字重字体与字形特征样本，供大模型字体识别辅助'}
    cats = json.load(open(os.path.join(ROOT, 'dataset', 'categories.json'), encoding='utf-8'))
    if not any(cat.get('id') == 'harmonyos_sans' for cat in cats.get('categories', [])): cats.setdefault('categories', []).append(fc)
    cats.setdefault('assign', {})['fonts_harmonyos'] = 'font_corpus'; cats['assign']['fonts'] = 'font_corpus'
    json.dump(cats, open(os.path.join(ROOT, 'dataset', 'categories.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('HarmonyOS 字体数据包训练完成：', C, '字 / 覆盖', covered, '字 / 字体', len(fonts), '个 / 用时', round(time.time() - t0, 1), 's')
if __name__ == '__main__': main()
