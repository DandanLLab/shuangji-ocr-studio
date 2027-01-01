#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建强制基准清单（通用数据集 + 易错/踩坑专项）。

每次修改模型、训练或识别逻辑后都要跑 `python3 tools/mandatory_gate.py`：
  - 通用数据集（universal）任何一条识别失败 => 强制基准不通过（弹出失败提示，退出码 1）；
  - 易错/踩坑专项（21 条弱项 + 最后 4 条验证码）任何一条失败 => 强制基准不通过；
  - 结果写 reports/mandatory_benchmark_result.json 与 web/mandatory_gate_status.js。

用法：
  python3 tools/build_mandatory_manifest.py
"""
import json, os, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(p):
    with open(os.path.join(ROOT, p), encoding='utf-8') as f:
        return json.load(f)


def key(x):
    return (x.get('dataset', ''), str(x.get('id', '')), x.get('image', ''))


def main():
    base = load('reports/bench_manifest/manifest.json')
    universal = [x for x in base if x.get('dataset') == 'universal' and str(x.get('label', '')).strip()]
    error21 = load('reports/error21_manifest.json')
    last4 = load('reports/last4_manifest.json')

    pitfall_keys = []
    seen_pk = set()
    for x in error21 + last4:
        k = key(x)
        if k not in seen_pk:
            seen_pk.add(k)
            pitfall_keys.append(k)
    pitfall_set = set(pitfall_keys)

    records = []
    seen = set()

    def add(x, role):
        k = key(x)
        if k in seen:
            # 已收录：合并角色标记
            for r in records:
                if key(r) == k:
                    if role not in r['mandatory_role'].split('+'):
                        r['mandatory_role'] = r['mandatory_role'] + '+' + role
                    break
            return
        seen.add(k)
        r = dict(x)
        r['mandatory_role'] = role
        records.append(r)

    # 通用数据集优先
    for x in universal:
        add(x, 'universal')
    # 易错专项（与 universal 重叠的条目合并为 universal+pitfall）
    for x in error21 + last4:
        add(x, 'pitfall')

    out = {
        'format': 'shuangji-mandatory-benchmark',
        'version': '1.0',
        'updated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'description': '霜迹强制基准：通用数据集全量 + 易错/踩坑专项。任何一条失败即强制基准不通过。',
        'policy': {
            'universal_dataset': 'universal',
            'priority': 'universal_first',
            'fail_on_any_universal_failure': True,
            'fail_on_any_pitfall_failure': True,
            'popup_on_fail': True,
            'other_datasets_optional': True,
            'note': '通用数据集识别失败任意一条即弹出“强制基准不通过”；其他追加数据集不作为强制门禁。'
        },
        'universal_count': len([r for r in records if 'universal' in r['mandatory_role'].split('+')]),
        'pitfall_count': len(pitfall_keys),
        'total': len(records),
        'pitfall_keys': [{'dataset': k[0], 'id': k[1], 'image': k[2]} for k in pitfall_keys],
        'records': records,
    }
    p = os.path.join(ROOT, 'model/mandatory_benchmark.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print('MANDATORY_MANIFEST', out['total'], 'universal', out['universal_count'], 'pitfall', out['pitfall_count'], '->', p)


if __name__ == '__main__':
    main()
