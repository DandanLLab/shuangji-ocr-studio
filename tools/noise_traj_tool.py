#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去噪轨迹数据集 / 轨迹模型工具（纯本地，独立模块）。
支持：
  1) --build-sample：从示例噪点数据集 dataset/noise.jsonl 生成去噪轨迹数据集样例（noise_trajectories.jsonl）；
  2) --input noise_trajectories.jsonl --out model/noise_trajectory_model.json：训练去噪轨迹模型；
  3) --input ... --check：自检轨迹块匹配率。
网页端「导出轨迹数据集 JSONL」导出的文件可直接喂给本工具；模型格式与网页端「训练轨迹模型 / 导出轨迹模型」一致。

用法：
  python3 tools/noise_traj_tool.py --build-sample dataset/noise.jsonl -o dataset/noise_trajectories.jsonl
  python3 tools/noise_traj_tool.py --input dataset/noise_trajectories.jsonl --out model/noise_trajectory_model.json --check
"""
import os, sys, json, argparse, time

def read_records(path):
    txt = open(path, encoding='utf-8').read().strip()
    if not txt: return []
    if txt.startswith('['): return json.loads(txt)
    out = []
    for ln in txt.splitlines():
        if ln.strip():
            try: out.append(json.loads(ln))
            except Exception: pass
    return out

def build_sample(noise_path, out_path):
    recs = read_records(noise_path)
    groups = {}
    for r in recs:
        if r.get('type') != 'noise': continue
        img = r.get('image') or r.get('image_id') or 'unknown'
        groups.setdefault(img, {'w': r.get('image_width') or 1, 'h': r.get('image_height') or 1, 'items': []})['items'].append(r)
    lines = []
    for img, g in groups.items():
        w, h = max(1, g['w']), max(1, g['h'])
        blocks, pixels = [], []
        for r in g['items']:
            x, y, bw, bh = r.get('bbox', [0, 0, 0, 0])
            blocks.append({'x': x / w, 'y': y / h, 'w': bw / w, 'h': bh / h})
            for yy in range(y, min(h, y + max(1, bh))):
                for xx in range(x, min(w, x + max(1, bw))):
                    if (xx - x) % 2 == 0 and (yy - y) % 2 == 0:
                        pixels.extend([xx, yy])
        fp = f'{w}x{h}-{abs(hash(img)) & 0xffffffff:08x}'
        lines.append(json.dumps({
            'format': 'snow-noise-trajectory-dataset', 'version': '1.0', 'type': 'noise_trajectory',
            'id': 'traj-' + fp, 'fp': fp, 'w': w, 'h': h,
            'trajectory_count': len(blocks), 'pixel_count': len(pixels) // 2,
            'pixels': pixels, 'blocks': blocks, 'image': img, 'updated': int(time.time() * 1000)
        }, ensure_ascii=False, separators=(',', ':')))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    open(out_path, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print(f'已生成去噪轨迹数据集样例：{len(lines)} 张图 → {out_path}')

def match_block(blocks, x, y, bw, bh):
    cx, cy = x + bw / 2, y + bh / 2
    for b in blocks:
        bcx, bcy = b['x'] + b['w'] / 2, b['y'] + b['h'] / 2
        pos = ((cx - bcx) ** 2 + (cy - bcy) ** 2) ** 0.5
        wr = bw / max(1e-4, b['w']); hr = bh / max(1e-4, b['h'])
        if pos < 0.09 and 0.45 < wr < 2.2 and 0.45 < hr < 2.2: return True
    return False

def main():
    ap = argparse.ArgumentParser(description='去噪轨迹数据集/模型工具')
    ap.add_argument('--build-sample', default='', help='从噪点数据集 JSONL 生成去噪轨迹数据集样例')
    ap.add_argument('-o', '--out', default='dataset/noise_trajectories.jsonl')
    ap.add_argument('--input', default='', help='去噪轨迹数据集 JSONL/JSON')
    ap.add_argument('--model-out', default='model/noise_trajectory_model.json')
    ap.add_argument('--check', action='store_true', help='自检轨迹块匹配率')
    a = ap.parse_args()
    if a.build_sample:
        build_sample(a.build_sample, a.out); return
    if not a.input:
        ap.error('请指定 --build-sample 或 --input')
    recs = [r for r in read_records(a.input) if isinstance(r, dict) and r.get('fp')]
    if not recs: sys.exit('没有可用去噪轨迹记录')
    patterns = [{
        'fp': r['fp'], 'w': r.get('w', 0), 'h': r.get('h', 0),
        'blocks': (r.get('blocks') or []) + (r.get('manual_blocks') or []),
        'manualBlocks': r.get('manual_blocks') or [],
        'pixelCount': r.get('pixel_count', len(r.get('pixels', [])) // 2) + len(r.get('manual_erase_pixels', [])) // 2 + len(r.get('manual_keep_pixels', [])) // 2,
        'trackCount': r.get('trajectory_count', r.get('trackCount', 0))
    } for r in recs]
    model = {
        'format': 'snow-noise-trajectory-model', 'version': '1.0', 'name': '去噪轨迹模型（noise_traj_tool 训练）',
        'patterns': patterns,
        'metrics': {'images': len(patterns), 'blocks': sum(len(p['blocks']) for p in patterns), 'train_samples': sum(p['pixelCount'] for p in patterns)},
        'created': int(time.time() * 1000)
    }
    if a.check:
        tot = hit = 0
        for p in patterns:
            for b in p['blocks']:
                tot += 1; hit += int(match_block(p['blocks'], b['x'], b['y'], b['w'], b['h']))
        model['metrics']['self_match_blocks'] = round(hit / max(1, tot), 4)
    os.makedirs(os.path.dirname(os.path.abspath(a.model_out)), exist_ok=True)
    json.dump(model, open(a.model_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f'轨迹模型训练完成：{model["metrics"]["images"]} 张图 / {model["metrics"]["blocks"]} 个轨迹块 / {model["metrics"]["train_samples"]} 像素 → {a.model_out}'
          + (f' · 自检匹配 {model["metrics"]["self_match_blocks"]:.1%}' if a.check else ''))

if __name__ == '__main__':
    main()
