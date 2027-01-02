#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原生后端批量基准：直接经 C ABI / native_runtime 调用 Rust 内核，逐批推理并统计 Top1 逐字准确率与耗时。

用法：
  python3 tools/bench_native_batch.py --manifest reports/bench_manifest/manifest_v25_final.json \
      --batch 100 --out reports/native_cpu_bench_942.json
"""
from __future__ import annotations
import argparse, base64, json, pathlib, sys, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend'))
from native_runtime import create_native_runtime  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', default=str(ROOT / 'reports/bench_manifest/manifest_v25_final.json'))
    ap.add_argument('--batch', type=int, default=100)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--topk', type=int, default=3)
    ap.add_argument('--provider', default='cpu')
    ap.add_argument('--plugin', default='')
    ap.add_argument('--out', default=str(ROOT / 'reports/native_cpu_bench.json'))
    args = ap.parse_args()
    manifest = json.loads(pathlib.Path(args.manifest).read_text(encoding='utf-8'))
    if args.limit:
        manifest = manifest[: args.limit]
    rt = create_native_runtime(root=ROOT, provider=args.provider, plugin=args.plugin or None)
    health = rt.get('/api/health')
    t0 = time.time()
    rows = []
    for i in range(0, len(manifest), max(1, args.batch)):
        chunk = manifest[i:i + args.batch]
        b64s = []
        for item in chunk:
            p = pathlib.Path(item['image'])
            if not p.is_file():
                cand = ROOT / 'reports/bench_manifest/crops' / p.name
                if cand.is_file(): p = cand
            b64s.append(base64.b64encode(p.read_bytes()).decode())
        res = rt.post('/api/predict_batch', {'images': b64s, 'topk': args.topk})
        for item, r in zip(chunk, res.get('results') or []):
            label = str(item.get('label') or '')
            text = str(r.get('text') or '')
            rows.append({
                'dataset': item.get('dataset'), 'id': item.get('id'), 'kind': item.get('kind'),
                'label': label, 'text': text, 'correct': bool(r.get('ok') and text == label),
                'ok': bool(r.get('ok')), 'score': r.get('score'), 'error': r.get('error', ''),
                'image': item.get('image'),
            })
        done = min(i + len(chunk), len(manifest))
        print(f'[{done}/{len(manifest)}] chunk_ms={res.get("elapsed_ms", 0):.1f}', flush=True)
    total_s = time.time() - t0
    n = len(rows)
    correct = sum(1 for r in rows if r['correct'])
    by_kind = {}
    for r in rows:
        k = r['kind'] or 'unknown'
        d = by_kind.setdefault(k, {'total': 0, 'correct': 0})
        d['total'] += 1
        d['correct'] += int(r['correct'])
    for d in by_kind.values():
        d['accuracy'] = round(d['correct'] / d['total'], 4) if d['total'] else 0.0
    out = {
        'engine': 'native-rust-sjrp-v1',
        'provider': health.get('device_caps', {}).get('active_provider'),
        'manifest': pathlib.Path(args.manifest).name,
        'total': n,
        'correct': correct,
        'accuracy': round(correct / n, 4) if n else 0.0,
        'wall_s': round(total_s, 2),
        'avg_item_ms': round(total_s * 1000 / n, 2) if n else 0.0,
        'by_kind': by_kind,
        'mismatches': [r for r in rows if not r['correct']][:200],
    }
    pathlib.Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('engine', 'provider', 'total', 'correct', 'accuracy', 'wall_s', 'avg_item_ms', 'by_kind')}, ensure_ascii=False))
    print('report:', args.out)
    rt.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
