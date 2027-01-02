#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用三元对比校对后的教师切片数据集训练长文本专项专家（同源 20×20 特征）。
读取 dataset/teacher_long_text_slices/dataset.jsonl，按 bbox 从原图裁真实切片，
提取与前端一致的 20×20 质心对齐特征，输出独立专家 JSON（可 register_expert add 并入大模型）。"""
import os, json, base64, time, argparse
import numpy as np
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
DIM, INNER = 20, 16

def feat_from_crop(im_gray, bbox):
    x, y, w, h = [int(round(v)) for v in bbox]
    im = im_gray.crop((max(0,x), max(0,y), min(im_gray.width, x+w), min(im_gray.height, y+h)))
    a = 255.0 - np.asarray(im, dtype=np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    sc = min(INNER / bw, INNER / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (DIM - nw) // 2, (DIM - nh) // 2
    def ink(xi, yi):
        if xi < 0 or xi >= a.shape[1] or yi < 0 or yi >= a.shape[0]: return 0.0
        v = float(a[yi, xi]); return v if v > 20 else 0.0
    grid = np.zeros((DIM, DIM), np.float32)
    for ty in range(nh):
        fy = y0 + ((ty + 0.5) * bh / nh) - 0.5; yy0 = int(np.floor(fy)); yy1 = min(y1, yy0 + 1); wy = fy - yy0
        for tx in range(nw):
            fx = x0 + ((tx + 0.5) * bw / nw) - 0.5; xx0 = int(np.floor(fx)); xx1 = min(x1, xx0 + 1); wx = fx - xx0
            v00 = ink(xx0, yy0); v01 = ink(xx1, yy0); v10 = ink(xx0, yy1); v11 = ink(xx1, yy1)
            top = v00 * (1 - wx) + v01 * wx; bot = v10 * (1 - wx) + v11 * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.mgrid[0:DIM, 0:DIM]
        cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((DIM - 1) / 2 - cy)), int(round((DIM - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0, ys1 = max(0, dy), min(DIM, DIM + dy); xs0, xs1 = max(0, dx), min(DIM, DIM + dx)
            g2[ys0:ys1, xs0:xs1] = grid[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; grid = g2
    nm = float(np.linalg.norm(grid))
    return (grid / nm).ravel() if nm > 0 else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dataset', default='dataset/teacher_long_text_slices/dataset.jsonl')
    ap.add_argument('--out', default='model/experts/teacher_long_text_slices_expert.json')
    ap.add_argument('--report', default='reports/teacher_long_text_expert_report.json')
    ap.add_argument('--max-per-char', type=int, default=12)
    args = ap.parse_args()
    recs = [json.loads(l) for l in open(args.dataset, encoding='utf-8') if l.strip()]
    imgs = {}
    per_char = {}; chars = []; cents = []; skipped = 0; src_counts = {}
    for r in recs:
        ch = r.get('text') or r.get('label') or ''
        if len(ch) != 1: skipped += 1; continue
        p = os.path.join(os.path.dirname(args.dataset), r['image'])
        if p not in imgs:
            imgs[p] = Image.open(p).convert('L')
        v = feat_from_crop(imgs[p], r['bbox'])
        if v is None: skipped += 1; continue
        if per_char.get(ch, 0) >= args.max_per_char: continue
        nm = float(np.max(np.abs(v))) + 1e-9
        q = np.clip(np.round(v / nm * 255.0), 0, 255).astype(np.uint8)
        if int(q.max()) == 0: skipped += 1; continue
        chars.append(ch); cents.append(base64.b64encode(q.tobytes()).decode('ascii'))
        per_char[ch] = per_char.get(ch, 0) + 1
        src = ((r.get('three_way') or {}).get('source') or 'unknown')
        src_counts[src] = src_counts.get(src, 0) + 1
    out = {
        'name': '长文本教师切片反哺专家 · 三元校对切片（同源特征）',
        'expert_type': 'teacher_long_text', 'expert_id': 'teacher-long-text-v1', 'priority': 59,
        'charset': ''.join(chars), 'centroid': cents,
        'same_source_feature': True,
        'feature': {'width': 20, 'height': 20, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True},
        'metrics': {'prototypes': len(chars), 'chars': len(per_char), 'skipped': skipped, 'by_source': src_counts},
        'note': 'Tesseract教师符号切片/本地切片经 本地/教师/正确答案 三元对比校对后训练；作为独立专家并入大模型，不改其它专家权重',
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    rep = {'format': 'shuangji-teacher-long-text-expert', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'out': args.out, 'samples_in': len(recs), 'prototypes': len(chars), 'chars': len(per_char),
           'skipped': skipped, 'by_source': src_counts, 'max_per_char': args.max_per_char}
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('saved', args.out, 'prototypes', len(chars), 'chars', len(per_char), 'skipped', skipped, 'by_source', src_counts)

if __name__ == '__main__': main()
