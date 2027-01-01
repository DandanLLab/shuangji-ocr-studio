#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把通用大模型里“已经训练并合并”的小模型自动降级标注为专家模型（不删除原型、不改识别权重）。
- 基线 glyph_model.json 保留 role=base；其余 weights.sources 条目全部 role=expert、demoted_to_expert=true、expert_ref 指向对应专家或分组原型。
- 配合 tools/auto_merge_models.py 的自动降级逻辑：以后新训练/合并进 big_model 的小模型自动追加为 prototypes.extra 专家条目。
用法: python3 tools/demote_merged_to_experts.py [--embed]"""
import os, sys, json, time, argparse, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIG = os.path.join(ROOT, 'model', 'big_model.json')

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--embed', action='store_true'); a = ap.parse_args()
    b = json.load(open(BIG, encoding='utf-8'))
    extras = b.get('prototypes', {}).get('extra', []) or []
    extra_names = [e.get('name', '') for e in extras]
    by_group = b.get('prototypes', {}).get('by_group', {}) or {}
    ws = b.get('weights') or {}
    srcs = ws.get('sources') or []
    demoted = 0
    for s in srcs:
        fn = str(s.get('file') or '')
        if fn == 'glyph_model.json':
            s['role'] = 'base'; s['demoted_to_expert'] = False; continue
        s['role'] = 'expert'; s['demoted_to_expert'] = True; demoted += 1
        ref = None
        if fn in extra_names: ref = 'extra:' + fn
        else:
            for pref, key in (('glyph_model_sans.json', 'sans'), ('glyph_model_serif.json', 'serif'), ('glyph_model_kai.json', 'kai')):
                if fn == pref and key in by_group: ref = 'group:' + key; break
            if ref is None and fn == 'harmonyos_font_model.json':
                for nm in extra_names:
                    if nm.startswith('华为 HarmonyOS'): ref = 'extra:' + nm; break
            if ref is None:
                for nm in extra_names:
                    if fn.lower().replace('.json', '') in nm.lower(): ref = 'extra:' + nm; break
        s['expert_ref'] = ref or ('expert_ref_pending')
    ws['demotion_policy'] = 'trained-merged-models-auto-expert'
    ws['demoted_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    b['weights'] = ws
    tmp = BIG + '.tmp'
    json.dump(b, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, BIG)
    print('demoted sources:', demoted, 'total sources:', len(srcs), 'extras:', len(extras), flush=True)
    if a.embed:
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'embed_big_model.py')], cwd=ROOT, check=False)
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build_standalone.py')], cwd=ROOT, check=False)

if __name__ == '__main__':
    main()
