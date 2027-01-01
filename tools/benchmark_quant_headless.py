#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全部 8 档 PQ 量化模型基准回归（无头 Node 引擎，复用 web/app.js 同一套识别规则）。
用法：python3 tools/benchmark_quant_headless.py [--batch 40] [--ids pq8-40,...] [--merge]
输出：reports/quant_bench_work/<id>.json 与 reports/all_quant_benchmark_result.json
"""
import argparse, json, os, subprocess, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, 'reports', 'quant_bench_work')

def build_subset(n_univ=100):
    man = json.load(open(os.path.join(ROOT, 'model/mandatory_benchmark.json'), encoding='utf-8'))
    recs = man['records']; has = lambda r, k: k in (r.get('mandatory_role') or '').split('+')
    pit = [r for r in recs if has(r, 'pitfall')]; uni = [r for r in recs if has(r, 'universal')]
    last = [r for r in recs if r.get('id') in {'imp-ddddocr_teacher-00010-2','imp-ddddocr_teacher-00011-3','imp-ddddocr_teacher-00012-2','imp-ddddocr_teacher-00057-2'}]
    if len(uni) > n_univ:
        step = len(uni) / float(n_univ); uni = [uni[int(i * step)] for i in range(n_univ)]
    seen = set(); out = []
    for r in pit + last + uni:
        k = r.get('id') or r.get('image')
        if k in seen: continue
        seen.add(k); out.append(r)
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--batch', type=int, default=40); ap.add_argument('--ids', default=''); ap.add_argument('--merge', action='store_true')
    a = ap.parse_args(); os.makedirs(WORK, exist_ok=True)
    qm = json.load(open(os.path.join(ROOT, 'model/quant_variants_manifest.json'), encoding='utf-8'))
    all_ids = [v['id'] for v in qm.get('variants', [])]
    ids = [x.strip() for x in a.ids.split(',') if x.strip()] or all_ids
    subset = build_subset(100)
    out_path = os.path.join(ROOT, 'reports/all_quant_benchmark_result.json')
    results = {}
    if a.merge and os.path.exists(out_path):
        try:
            prev = json.load(open(out_path, encoding='utf-8'))
            for k, v in (prev.get('variants') or {}).items():
                if k in all_ids and k not in ids: results[k] = v
        except Exception: pass
    for qid in ids:
        out_file = os.path.join(WORK, qid + '.json'); log_file = os.path.join(WORK, qid + '.log')
        # 每次运行一个批次，rc=3 表示未跑完继续下一批
        for attempt in range(20):
            cmd = ['node', '--max-old-space-size=1800', 'tools/headless_quant_bench.mjs', '--quant', qid, '--batch', str(a.batch), '--resume', '--out', out_file]
            with open(log_file, 'ab') as lf:
                p = subprocess.run(cmd, cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
            rc = p.returncode
            if rc != 3: break
        recs = []; meta = {}
        if os.path.exists(out_file):
            try:
                d = json.load(open(out_file, encoding='utf-8')); recs = d.get('records') or []; meta = d
            except Exception as e: pass
        got_map = {(r.get('dataset'), r.get('id'), r.get('image')): r for r in recs}
        passed = 0; fails = []; missing = 0
        for r in subset:
            k = (r.get('dataset'), r.get('id'), r.get('image')); rr = got_map.get(k)
            if not rr: missing += 1; fails.append({'id': r.get('id'), 'label': r.get('label'), 'got': None, 'reason': 'missing'}); continue
            if rr.get('got') == r.get('label'): passed += 1
            else: fails.append({'id': r.get('id'), 'label': r.get('label'), 'got': rr.get('got'), 'ms': rr.get('ms'), 'timeout': rr.get('timeout')})
        loaded_ok = bool(meta.get('loadedOk')) and meta.get('loadedQuant') == qid
        ok = (passed == len(subset)) and not fails and missing == 0 and loaded_ok
        results[qid] = {'id': qid, 'total': len(subset), 'passed': passed, 'missing': missing, 'failed': len(fails), 'failures': fails[:20],
                        'page_errors': [], 'meta_quant': [meta.get('loadedQuant') or ''], 'loaded_quant_ok': loaded_ok, 'ok': ok,
                        'engine': 'headless-node', 'elapsed_at': time.strftime('%Y-%m-%d %H:%M:%S')}
        print(qid, 'passed', passed, '/', len(subset), 'missing', missing, 'failed', len(fails), 'loaded', meta.get('loadedQuant'), 'OK' if ok else 'FAIL', flush=True)
    gate = None; gp = os.path.join(ROOT, 'reports/mandatory_benchmark_result.json')
    if os.path.exists(gp):
        try:
            g = json.load(open(gp, encoding='utf-8'))
            gate = {'passed': bool(g.get('passed')), 'total': g.get('total'), 'completed': g.get('completed'),
                    'universal_ok': (g.get('universal') or {}).get('ok'), 'universal_total': (g.get('universal') or {}).get('total'),
                    'pitfall_ok': (g.get('pitfall') or {}).get('ok'), 'pitfall_total': (g.get('pitfall') or {}).get('total'), 'time': g.get('time')}
        except Exception: pass
    overall = all((results.get(x) or {}).get('ok') for x in all_ids) and bool(gate and gate.get('passed'))
    out = {'format': 'shuangji-all-quant-benchmark', 'version': '1.1', 'engine': 'headless-node', 'time': time.strftime('%Y-%m-%d %H:%M:%S'),
           'subset': {'total': len(subset), 'composition': '全部易错/踩坑 25 + 最后 4 条单字 + 均匀抽样通用 100（按 id 去重）', 'n_univ': 100},
           'raw_full_mandatory_gate': gate, 'variants': results, 'all_passed': bool(overall)}
    json.dump(out, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ALL_QUANT_BENCHMARK', 'PASS' if overall else 'FAIL', {k: (v['passed'], v['total'], v['ok']) for k, v in results.items()}, flush=True)
    sys.exit(0 if overall else 1)

if __name__ == '__main__': main()
