#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹强制基准门禁：每次训练/模型或识别逻辑改动后必须运行。

包含：
  1. 通用数据集（universal）全部 820 条有标注样本；
  2. 易错/踩坑专项 25 条（21 条弱项 + 最后 4 条验证码，去重后与通用合集共 843 条）。

规则：
  - 通用数据集任意一条识别失败 => 强制基准不通过（弹出失败提示，退出码 1）；
  - 易错专项任意一条识别失败 => 强制基准不通过；
  - 其他追加数据集不作为强制门禁（仅作为可选基准）。

用法：
  python3 tools/mandatory_gate.py                  # 全量 fresh 跑（默认 8795 端口，自动起静态服务）
  python3 tools/mandatory_gate.py --resume         # 断点续跑上一次未完成的分片
  python3 tools/mandatory_gate.py --port 8795 --workers 2

输出：
  reports/mandatory_benchmark_result.json  完整结果与失败项
  web/mandatory_gate_status.js             前端读取的状态（失败时页面弹出提示）
"""
import argparse, json, os, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_PATH = os.environ.get('NODE_PATH') or '/opt/vm/preinstall/npm-global/lib/node_modules'
MANIFEST = os.path.join(ROOT, 'model/mandatory_benchmark.json')
WORK_DIR = os.path.join(ROOT, 'reports/mandatory_work')


def key(x):
    return (x.get('dataset', ''), str(x.get('id', '')), x.get('image', ''))


def page_url(port):
    return 'http://127.0.0.1:%d/%%E9%%9C%%9C%%E8%%BF%%B9.html' % port


def server_ok(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/' % port, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_server(port):
    if server_ok(port):
        return None
    log = open(os.path.join(ROOT, 'reports/mandatory_server_%d.log' % port), 'w')
    p = subprocess.Popen(['node', 'tools/serve_node.mjs', str(port)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        time.sleep(0.5)
        if server_ok(port):
            return p
    try:
        p.terminate()
    except Exception:
        pass
    raise RuntimeError('静态服务启动失败，端口 %d' % port)


def run_round(workers, port):
    procs = []
    env = dict(os.environ, NODE_PATH=NODE_PATH)
    for wi, w in enumerate(workers):
        logp = os.path.join(WORK_DIR, 'worker_%d.log' % wi)
        log = open(logp, 'a')
        cmd = ['node', 'tools/run_honest_benchmark.mjs', '0', str(len(w['records'])), w['out'], str(port), w['manifest']]
        procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL))
    codes = [p.wait() for p in procs]
    time.sleep(0.5)
    return codes


def load_shard_records(path):
    out = {}
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            for r in data.get('records', []):
                out[key(r)] = r
        except Exception:
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8795)
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--out', default='reports/mandatory_benchmark_result.json')
    ap.add_argument('--resume', action='store_true', help='保留并续跑 reports/mandatory_work 中已有分片')
    ap.add_argument('--rounds', type=int, default=3, help='分片未跑完时最多自动续跑轮数')
    a = ap.parse_args()

    with open(MANIFEST, encoding='utf-8') as f:
        man = json.load(f)
    records = man['records']
    labels_by_key = {key(r): r for r in records}
    pitfall_keys = [key(x) for x in man.get('pitfall_keys', [])]
    universal_keys = [key(r) for r in records if 'universal' in r.get('mandatory_role', '').split('+')]

    os.makedirs(WORK_DIR, exist_ok=True)
    os.makedirs(os.path.join(ROOT, 'reports'), exist_ok=True)

    workers_n = max(1, min(a.workers, len(records)))
    chunk = (len(records) + workers_n - 1) // workers_n
    workers = []
    for wi in range(workers_n):
        part = records[wi * chunk:(wi + 1) * chunk]
        if not part:
            continue
        mp = os.path.join(WORK_DIR, 'manifest_%d.json' % wi)
        op = os.path.join(WORK_DIR, 'shard_%d.json' % wi)
        with open(mp, 'w', encoding='utf-8') as f:
            json.dump(part, f, ensure_ascii=False)
        if not a.resume and os.path.exists(op):
            try:
                os.remove(op)
            except Exception:
                pass
        workers.append({'manifest': mp, 'out': op, 'records': part})
    if not a.resume:
        for fn in ('worker_0.log', 'worker_1.log', 'worker_2.log', 'worker_3.log'):
            p = os.path.join(WORK_DIR, fn)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    server = ensure_server(a.port)
    try:
        for rd in range(max(1, a.rounds)):
            # 每轮都启动：runner 会按 outFile 中已有记录自动跳过已完成项
            codes = run_round(workers, a.port)
            merged = {}
            for w in workers:
                merged.update(load_shard_records(w['out']))
            missing = [k for k in labels_by_key if k not in merged]
            sys.stderr.write('round %d codes=%s have=%d/%d missing=%d\n' % (rd + 1, codes, len(merged), len(labels_by_key), len(missing)))
            if not missing:
                break
    finally:
        if server is not None:
            try:
                server.terminate()
            except Exception:
                pass

    merged = {}
    for w in workers:
        merged.update(load_shard_records(w['out']))
    missing = [k for k in labels_by_key if k not in merged]

    def check(keys):
        ok, fails = 0, []
        for k in keys:
            ref = labels_by_key[k]
            rec = merged.get(k)
            got = (rec or {}).get('got', '') or ''
            label = str(ref.get('label', ''))
            if rec is not None and got.strip() == label.strip():
                ok += 1
            else:
                fails.append({
                    'dataset': ref.get('dataset'), 'id': ref.get('id'), 'label': label,
                    'got': got if rec is not None else None,
                    'image': ref.get('image'), 'missing': rec is None,
                    'role': ref.get('mandatory_role'),
                })
        return ok, fails

    u_ok, u_fails = check(universal_keys)
    p_ok, p_fails = check(pitfall_keys)
    passed = (not missing) and (not u_fails) and (not p_fails)
    message = (
        '强制基准不通过：通用数据集 %d/%d（失败 %d 条），易错专项 %d/%d（失败 %d 条）%s' % (
            u_ok, len(universal_keys), len(u_fails), p_ok, len(pitfall_keys), len(p_fails),
            ('，未完成 %d 条' % len(missing)) if missing else '')
        if not passed else
        '强制基准通过：通用数据集 %d/%d，易错专项 %d/%d' % (u_ok, len(universal_keys), p_ok, len(pitfall_keys))
    )
    result = {
        'format': 'shuangji-mandatory-gate-result',
        'version': '1.0',
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'passed': passed,
        'manifest': 'model/mandatory_benchmark.json',
        'port': a.port,
        'total': len(records),
        'completed': len(merged),
        'missing': len(missing),
        'universal': {'total': len(universal_keys), 'ok': u_ok, 'failed': u_fails},
        'pitfall': {'total': len(pitfall_keys), 'ok': p_ok, 'failed': p_fails},
        'message': message,
        'universal_failures': u_fails,
        'pitfall_failures': p_fails,
    }
    outp = os.path.join(ROOT, a.out)
    with open(outp, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    # 前端状态：失败时页面加载后弹出一次提示
    status = {
        'passed': passed,
        'time': result['time'],
        'universal_ok': u_ok, 'universal_total': len(universal_keys),
        'pitfall_ok': p_ok, 'pitfall_total': len(pitfall_keys),
        'universal_failed': len(u_fails), 'pitfall_failed': len(p_fails), 'missing': len(missing),
        'message': message,
        'failures': [
            {'dataset': x.get('dataset'), 'id': x.get('id'), 'label': x.get('label'), 'got': x.get('got')}
            for x in (u_fails + p_fails)[:40]
        ],
    }
    status_path = os.path.join(ROOT, 'web/mandatory_gate_status.js')
    tmp = status_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('// 由 tools/mandatory_gate.py 自动生成：强制基准状态（通用数据集 + 易错专项）\n')
        f.write('window.__SJ_MANDATORY_GATE_STATUS__ = ' + json.dumps(status, ensure_ascii=False) + ';\n')
    os.replace(tmp, status_path)

    print(message)
    print('MANDATORY_GATE %s universal=%d/%d pitfall=%d/%d missing=%d report=%s' % (
        'PASS' if passed else 'FAIL', u_ok, len(universal_keys), p_ok, len(pitfall_keys), len(missing), a.out))
    if u_fails or p_fails:
        for x in (u_fails + p_fails)[:15]:
            print('  ✗ %s | %s | 期望 %r | 实际 %r' % (x['dataset'], x['id'], x['label'], x['got']))
    sys.exit(0 if passed else 1)


if __name__ == '__main__':
    main()
