#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全部量化档位基准回归：raw 走强制门禁全量 843 条；8 档 PQ 量化各跑统一代表基准子集。

子集 = 全部易错/踩坑专项 25 条 + 最后 4 条单字回归 + 均匀抽样 100 条通用（共 129 条，按 id 去重）。
每档独立浏览器进程（URL ?quant=<id>），严格核对实际加载档位 == 目标档位；任一失败该项即不通过。
输出 reports/all_quant_benchmark_result.json。
用法：python3 tools/benchmark_quant_variants.py [--batch 4] [--port 8797] [--ids pq8-40,pq6-40,...]
"""
import argparse, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, 'reports', 'quant_bench_work')
LAST4 = {'imp-ddddocr_teacher-00010-2', 'imp-ddddocr_teacher-00011-3', 'imp-ddddocr_teacher-00012-2', 'imp-ddddocr_teacher-00057-2'}


def build_subset(n_univ=100):
    man = json.load(open(os.path.join(ROOT, 'model/mandatory_benchmark.json'), encoding='utf-8'))
    recs = man['records']
    pit = [r for r in recs if 'pitfall' in (r.get('mandatory_role') or '').split('+')]
    uni = [r for r in recs if 'universal' in (r.get('mandatory_role') or '').split('+')]
    last = [r for r in recs if r.get('id') in LAST4]
    if len(uni) > n_univ:
        step = len(uni) / float(n_univ)
        uni = [uni[int(i * step)] for i in range(n_univ)]
    seen = set(); out = []
    for r in pit + last + uni:
        k = r.get('id') or r.get('image')
        if k in seen: continue
        seen.add(k); out.append(r)
    return out


def ensure_server(port):
    import urllib.request
    try:
        urllib.request.urlopen('http://127.0.0.1:%d/' % port, timeout=2).read(); return None
    except Exception:
        pass
    log = open(os.path.join(WORK, 'serve.log'), 'wb')
    p = subprocess.Popen(['node', 'tools/serve_node.mjs', str(port)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(50):
        time.sleep(0.2)
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/' % port, timeout=2).read(); return p
        except Exception:
            continue
    raise RuntimeError('静态服务启动失败')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', type=int, default=4)
    ap.add_argument('--port', type=int, default=8797)
    ap.add_argument('--ids', default='')
    ap.add_argument('--n-univ', type=int, default=100)
    ap.add_argument('--workers-per', type=int, default=1, help='每个档位拆几个 runner（大档可设 2）')
    ap.add_argument('--merge', action='store_true', help='合并已有 reports/all_quant_benchmark_result.json 中的其它档位结果（允许分批跑完 8 档）')
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    qm = json.load(open(os.path.join(ROOT, 'model/quant_variants_manifest.json'), encoding='utf-8'))
    all_ids = [v['id'] for v in qm.get('variants', [])]
    ids = [x.strip() for x in a.ids.split(',') if x.strip()] or all_ids
    for x in ids:
        if x not in all_ids: raise SystemExit('未知量化档位：' + x)
    subset = build_subset(a.n_univ)
    mp = os.path.join(WORK, 'manifest.json')
    json.dump(subset, open(mp, 'w', encoding='utf-8'), ensure_ascii=False)
    print('subset records', len(subset), 'variants', ids, flush=True)
    srv = ensure_server(a.port)
    env0 = dict(os.environ, PLAYWRIGHT_MODULE='/opt/vm/preinstall/npm-global/lib/node_modules', NODE_PATH='/opt/vm/preinstall/npm-global/lib/node_modules')
    results = {}
    out_path = os.path.join(ROOT, 'reports/all_quant_benchmark_result.json')
    if a.merge and os.path.exists(out_path):
        try:
            prev = json.load(open(out_path, encoding='utf-8'))
            for k, v in (prev.get('variants') or {}).items():
                if k in all_ids and k not in ids: results[k] = v
        except Exception:
            pass
    try:
        for bi in range(0, len(ids), max(1, a.batch)):
            batch = ids[bi:bi + max(1, a.batch)]
            procs = []
            outs = {}
            for qid in batch:
                w = max(1, a.workers_per)
                chunk = (len(subset) + w - 1) // w
                plist = []
                for wi in range(w):
                    s = wi * chunk; e = min(len(subset), (wi + 1) * chunk)
                    if s >= e: continue
                    out = os.path.join(WORK, '%s_%d.json' % (qid, wi))
                    try: os.remove(out)
                    except Exception: pass
                    log = open(os.path.join(WORK, '%s_%d.log' % (qid, wi)), 'wb')
                    env = dict(env0, SJ_QUANT_ID=qid)
                    cmd = ['node', 'tools/run_honest_benchmark.mjs', str(s), str(e), out, str(a.port), mp]
                    procs.append((qid, wi, out, log, subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)))
                outs[qid] = w
            print('batch started', batch, flush=True)
            for qid, wi, out, log, p in procs:
                rc = p.wait(); log.close()
            # 汇总本批
            for qid in batch:
                recs = []; perrs = []; qseen = []
                for wi in range(outs.get(qid, 1)):
                    out = os.path.join(WORK, '%s_%d.json' % (qid, wi))
                    if not os.path.exists(out):
                        perrs.append('shard %d 无输出' % wi); continue
                    try:
                        d = json.load(open(out, encoding='utf-8'))
                    except Exception as e:
                        perrs.append('shard %d JSON 解析失败: %s' % (wi, e)); continue
                    recs.extend(d.get('records') or [])
                    perrs.extend(d.get('pageErrors') or [])
                    if d.get('quant'): qseen.append(d.get('quant'))
                got_map = {(r.get('dataset'), r.get('id'), r.get('image')): r for r in recs}
                passed = 0; fails = []; missing = 0
                for r in subset:
                    k = (r.get('dataset'), r.get('id'), r.get('image'))
                    rr = got_map.get(k)
                    if not rr:
                        missing += 1; fails.append({'id': r.get('id'), 'label': r.get('label'), 'got': None, 'reason': 'missing'}); continue
                    if rr.get('got') == r.get('label'):
                        passed += 1
                    else:
                        fails.append({'id': r.get('id'), 'label': r.get('label'), 'got': rr.get('got'), 'ms': rr.get('ms'), 'timeout': rr.get('timeout')})
                loaded_ok = (not qseen) or all(x == qid for x in qseen)
                ok = (passed == len(subset)) and not fails and not perrs and loaded_ok and missing == 0
                results[qid] = {'id': qid, 'total': len(subset), 'passed': passed, 'missing': missing,
                                'failed': len(fails), 'failures': fails[:20], 'page_errors': perrs[:10],
                                'meta_quant': sorted(set(qseen)), 'loaded_quant_ok': loaded_ok, 'ok': ok,
                                'elapsed_at': time.strftime('%Y-%m-%d %H:%M:%S')}
                print(qid, 'passed', passed, '/', len(subset), 'failed', len(fails), 'perr', len(perrs), 'loaded', sorted(set(qseen)), 'OK' if ok else 'FAIL', flush=True)
    finally:
        if srv is not None:
            try: srv.terminate()
            except Exception: pass
    gate = None
    gp = os.path.join(ROOT, 'reports/mandatory_benchmark_result.json')
    if os.path.exists(gp):
        try:
            g = json.load(open(gp, encoding='utf-8'))
            gate = {'passed': bool(g.get('passed')), 'total': g.get('total'), 'completed': g.get('completed'),
                    'universal_ok': (g.get('universal') or {}).get('ok'), 'universal_total': (g.get('universal') or {}).get('total'),
                    'pitfall_ok': (g.get('pitfall') or {}).get('ok'), 'pitfall_total': (g.get('pitfall') or {}).get('total'),
                    'time': g.get('time')}
        except Exception:
            pass
    overall = all((results.get(x) or {}).get('ok') for x in all_ids) and bool(gate and gate.get('passed'))
    out = {'format': 'shuangji-all-quant-benchmark', 'version': '1.0', 'time': time.strftime('%Y-%m-%d %H:%M:%S'),
           'subset': {'total': len(subset), 'composition': '全部易错/踩坑 25 + 最后 4 条单字 + 均匀抽样通用 100（按 id 去重）',
                      'n_univ': a.n_univ},
           'raw_full_mandatory_gate': gate, 'variants': results, 'all_passed': bool(overall)}
    json.dump(out, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ALL_QUANT_BENCHMARK', 'PASS' if overall else 'FAIL', 'variants', {k: (v['passed'], v['total']) for k, v in results.items()}, flush=True)
    sys.exit(0 if overall else 1)

if __name__ == '__main__':
    main()
