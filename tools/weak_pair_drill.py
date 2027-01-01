#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""弱项专训：按基准失败字对增量训练针对性重排器，只追加/替换同名弱项字对，不改 big_model 与其它专家。
用法: python3 tools/weak_pair_drill.py [--pairs "花:雪,噪:雪,..."] [--report reports/weak_pair_drill_report.json]"""
import os, sys, json, time, argparse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_targeted_reranker import train_pair

DEFAULT_PAIRS = [('花', '雪'), ('噪', '雪'), ('点', '雪'), ('清', '雪'), ('字', '雪')]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pairs', default='')
    ap.add_argument('--report', default='reports/weak_pair_drill_report.json')
    args = ap.parse_args()
    pairs = [tuple(x.split(':', 1)) for x in args.pairs.split(',') if ':' in x] if args.pairs else DEFAULT_PAIRS
    rp = os.path.join(ROOT, 'model', 'targeted_reranker.json')
    out = json.load(open(rp, encoding='utf-8'))
    existing = {frozenset((p['a'], p['b'])) for p in out.get('pairs', [])}
    added = []
    t0 = time.time()
    for a, b in pairs:
        if a == b: continue
        if frozenset((a, b)) in existing:
            print('SKIP existing', a, b); continue
        r = train_pair(a, b)
        r['drill'] = 'weak_pair_drill'
        out['pairs'].append(r); added.append(r); existing.add(frozenset((a, b)))
        print('TRAIN', a, b, 'samples', r['samples'], 'acc', r['train_acc'], 'threshold', r['threshold'], flush=True)
    out['version'] = '1.1' if added else out.get('version', '1.0')
    out['note'] = '只在候选命中同一字对时启用；不改 big_model/其它专家；弱项专训由 tools/weak_pair_drill.py 增量追加'
    json.dump(out, open(rp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    open(os.path.join(ROOT, 'web', 'targeted_reranker.js'), 'w', encoding='utf-8').write(
        'window.__SHUANGJI_TARGETED_RERANKER__ = ' + json.dumps(out, ensure_ascii=False, separators=(',', ':')) + ';\n')
    rep = {'format': 'shuangji-weak-pair-drill', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'requested_pairs': [list(p) for p in pairs], 'added_pairs': added,
           'total_pairs': len(out.get('pairs', [])), 'elapsed_s': round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(ROOT, args.report), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('SAVED pairs', len(out.get('pairs', [])), 'added', len(added), 'elapsed', round(time.time() - t0, 1), flush=True)

if __name__ == '__main__':
    main()
