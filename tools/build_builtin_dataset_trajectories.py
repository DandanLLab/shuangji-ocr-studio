#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为前端内置全部数据集生成可直接食用的轨迹索引（model/builtin_dataset_trajectories.json）。

每条内置数据集的每个标签字符都从 SJS3.1 细化码表解析出笔画轨迹（直接 strokes 数组），
后端 / 前端 / 第三方脚本无需重新解析字体或图像，直接 strokes → recognize_trajectory() 即可。
"""
import os, sys, json, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend'))
import stroke_trajectory as st

def collect_labels(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ('label', 'text') and isinstance(v, str):
                out.update(v)
            else:
                collect_labels(v, out)
    elif isinstance(o, list):
        for x in o: collect_labels(x, out)

def main():
    codex = st.get_codex()
    s = open('web/builtin_datasets_data.js', encoding='utf-8').read()
    ds = json.loads(s[s.index('['):s.rindex(']') + 1])
    char_map = {}; datasets = []; missing = []
    for d in ds:
        labels = set(); collect_labels(d, labels)
        miss = [c for c in labels if not codex.has(c)]
        missing.extend([(d.get('id'), c) for c in miss])
        for ch in labels:
            if ch not in char_map and codex.has(ch):
                sts = codex.strokes(ch) or []
                lid, _ = codex.resolve(ch)
                char_map[ch] = {'lang': lid, 'stroke_count': len(sts), 'point_count': sum(len(x) for x in sts),
                                'strokes': [[[int(x), int(y)] for x, y in st_] for st_ in sts]}
        datasets.append({'id': d.get('id'), 'name': d.get('name'), 'images': len(d.get('images') or []),
                         'label_chars': len(labels), 'chars': ''.join(sorted(labels)),
                         'trajectory_covered': len(labels) - len(miss), 'missing': ''.join(miss)})
    out = {'format': 'shuangji-builtin-dataset-trajectories', 'version': '1.0',
           'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'codex_version': codex.version,
           'grid': codex.grid, 'datasets': datasets, 'unique_chars': len(char_map),
           'coverage': {'datasets': len(datasets), 'missing_chars': len(missing)},
           'direct_use': "recognize_trajectory({'strokes': char_trajectory['<char>']['strokes']})",
           'chars': char_map}
    json.dump(out, open('model/builtin_dataset_trajectories.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('DATASET_TRAJ', len(datasets), 'datasets, unique chars', len(char_map), 'missing', len(missing), 'bytes', os.path.getsize('model/builtin_dataset_trajectories.json'))
    if missing: sys.exit(1)

if __name__ == '__main__':
    main()
