#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用前端 glyphFeatureFromSlice 实际提取的 20×20 同源特征（reports/same_source/part*.json）
重训 ddddocr_teacher / llm_synth 数据集专家原型，写入 model/big_model.json → prototypes.extra。"""
import os, json, base64, glob, time
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def pack_row(v):
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v)) or 1.0
    v = v / n
    mx = float(v.max()) + 1e-9
    return base64.b64encode(np.clip(np.round(v / mx * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii')

def main():
    recs = []
    for p in sorted(glob.glob(os.path.join(ROOT, 'reports/same_source/part*.json'))):
        try: recs += json.load(open(p, encoding='utf-8')).get('records', [])
        except Exception as e: print('skip', p, e)
    by = {}
    for r in recs:
        if not r.get('feat') or len(r['feat']) != 400: continue
        by[(r['dataset'], r['id'])] = r
    recs = list(by.values())
    mp = os.path.join(ROOT, 'model', 'big_model.json')
    big = json.load(open(mp, encoding='utf-8'))
    charset = set(big.get('charset') or '')
    extras = big.setdefault('prototypes', {}).setdefault('extra', [])
    names_new = []
    for ds, label in [('imported_ddddocr_teacher', '弱项修复专家 · 极小带噪单字（同源特征）'), ('imported_llm_synth', '弱项修复专家 · 合成字形（同源特征）')]:
        names_new.append(label)
        chars = []; cents = []; skipped = 0
        used_ids = set()
        for r in recs:
            if r.get('dataset') != ds: continue
            lab = str(r.get('label') or '').strip()
            if len(lab) != 1 or lab not in charset or r['id'] in used_ids: skipped += 1; continue
            used_ids.add(r['id'])
            chars.append(lab); cents.append(pack_row(r['feat']))
        # 删除旧的同数据集原型（旧特征口径），替换为同源特征原型
        pref_old = ('内置数据集样本原型 · ' + ('ddddocr_teacher' if ds == 'imported_ddddocr_teacher' else 'llm_synth'), '弱项修复专家 · ' + ('极小带噪单字' if ds == 'imported_ddddocr_teacher' else '合成字形'))
        extras[:] = [e for e in extras if not str(e.get('name', '')).startswith(pref_old)]
        extras.append({'name': label, 'charset': ''.join(chars), 'centroid': cents, 'dataset': ds, 'count': len(chars), 'same_source_feature': True})
        print(label, '同源原型', len(chars), 'skipped', skipped, flush=True)
    json.dump(big, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('saved', mp, 'extras', len(extras), 'collected_total', len(recs), flush=True)

if __name__ == '__main__': main()
