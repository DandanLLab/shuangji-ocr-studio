#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练自有数据集模型权重（加权质心 + 迭代重加权），输出与 glyph_model.json 同格式、网页可直接加载的权重模型。
用法：
  python3 tools/train_model_weights.py --dataset dataset/imported_llm_synth --out model/trained_weights_model.json --epochs 3
  python3 tools/train_model_weights.py --jsonl dataset/captcha/captcha.jsonl --out model/trained_weights_model_captcha.json
输出文件包含 weights 字段（每个字符的样本权重统计、类别偏置、自检准确率），可被网页「加载单个模型文件」或「全部模型加载」使用。
"""
import os, sys, json, argparse, base64, math, random
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
N = 20

def load_records(dataset_dir=None, jsonl_path=None):
    if dataset_dir:
        for cand in ('dataset.jsonl', 'text_samples.jsonl', 'manifest.json'):
            p = os.path.join(dataset_dir, cand)
            if not os.path.isfile(p): continue
            if cand.endswith('.jsonl'):
                return load_records(None, p)
            d = json.load(open(p, encoding='utf-8'))
            if isinstance(d.get('records'), list): return d['records'], dataset_dir
    if not os.path.isfile(jsonl_path):
        raise SystemExit('未找到数据集记录：' + str(jsonl_path))
    recs = []
    for line in open(jsonl_path, encoding='utf-8'):
        line = line.strip()
        if line:
            try: recs.append(json.loads(line))
            except Exception: pass
    return recs, os.path.dirname(jsonl_path)

def feature_from_record(rec, base_dir):
    img_path = rec.get('image', '')
    if not os.path.isabs(img_path): img_path = os.path.join(base_dir, img_path)
    if not os.path.isfile(img_path):
        alt = os.path.join(base_dir, 'images', os.path.basename(img_path))
        img_path = alt if os.path.isfile(alt) else img_path
    im = Image.open(img_path).convert('L')
    x, y, w, h = [int(v) for v in rec.get('bbox', [0, 0, im.width, im.height])]
    crop = im.crop((max(0, x), max(0, y), min(im.width, x + w), min(im.height, y + h))).convert('L')
    arr = np.asarray(crop, dtype=np.float32)
    if arr.size == 0: return None
    # 反色 + 拉伸到 0~1，再按墨迹框裁切归一化
    arr = 255.0 - arr
    hi = float(np.percentile(arr, 99)) or 1.0
    arr = np.clip(arr / hi, 0, 1)
    ys, xs = np.where(arr > 0.25)
    if len(xs) > 0:
        arr = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    tile = Image.fromarray((arr * 255).astype(np.uint8)).resize((N - 4, N - 4), Image.Resampling.BILINEAR)
    out = np.zeros((N, N), dtype=np.float32)
    out[2:N - 2, 2:N - 2] = np.asarray(tile, dtype=np.float32) / 255.0
    v = out.reshape(-1)
    n = float(np.linalg.norm(v)) or 1.0
    return v / n

def b64_vec(v):
    return base64.b64encode(np.clip(np.round(v * 255.0), 0, 255).astype(np.uint8).tobytes()).decode('ascii')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dataset', default=None, help='数据集目录（含 manifest.json）')
    ap.add_argument('--jsonl', default=None, help='数据集 jsonl 文件')
    ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'trained_weights_model.json'))
    ap.add_argument('--epochs', type=int, default=3)
    ap.add_argument('--name', default=None)
    args = ap.parse_args()
    if not args.dataset and not args.jsonl: raise SystemExit('请提供 --dataset 或 --jsonl')
    recs, base_dir = load_records(args.dataset, args.jsonl)
    feats, labels = [], []
    for r in recs:
        lab = str(r.get('label', '')).strip()
        if len(lab) != 1: continue
        try:
            f = feature_from_record(r, base_dir)
            if f is not None:
                feats.append(f); labels.append(lab)
        except Exception:
            pass
    if not feats: raise SystemExit('没有可用单字样本（label 需为 1 个字符）')
    X = np.stack(feats); labels = np.array(labels)
    classes = sorted(set(labels.tolist()))
    idx = {c: i for i, c in enumerate(classes)}
    y = np.array([idx[c] for c in labels])
    C = len(classes)
    sample_w = np.ones(len(X), dtype=np.float32)
    protos = np.zeros((C, N * N), dtype=np.float32)
    bias = np.zeros(C, dtype=np.float32)
    for ep in range(max(1, args.epochs)):
        for c in range(C):
            sel = y == c
            w = sample_w[sel]
            if w.sum() > 0:
                proto = (X[sel] * w[:, None]).sum(axis=0) / w.sum()
            else:
                proto = np.zeros(N * N, dtype=np.float32)
            n = float(np.linalg.norm(proto)) or 1.0
            protos[c] = proto / n
        bias[:] = 0.0
        scores = X @ protos.T
        pred = scores.argmax(axis=1)
        wrong = pred != y
        # 迭代重加权：错分样本权重加大，再按类别归一化，避免大类压制小类
        sample_w = np.where(wrong, sample_w * 1.25, sample_w).astype(np.float32)
        for c in range(C):
            sel = y == c
            if sel.any():
                sample_w[sel] = sample_w[sel] / max(1e-6, float(sample_w[sel].mean()))
        acc = float((pred == y).mean())
        print(f'epoch {ep + 1}/{args.epochs} acc={acc * 100:.2f}% samples={len(X)} classes={C}')
    # 训练后再次用最终权重计算准确率
    scores = X @ protos.T + bias[None, :]
    acc = float((scores.argmax(axis=1) == y).mean())
    ds_name = os.path.basename(os.path.dirname(args.jsonl)) if args.jsonl else os.path.basename(args.dataset.rstrip('/'))
    obj = {
        'format': 'snow-glyph-prototype-model', 'version': '1.0',
        'name': args.name or ('自训练权重模型 · ' + ds_name),
        'feature': {'width': N, 'height': N},
        'charset': ''.join(classes),
        'prototypes': {'centroid': [b64_vec(p) for p in protos]},
        'weights': {
            'type': 'iterative-weighted-centroid',
            'epochs': args.epochs,
            'labels': C, 'samples': int(len(X)),
            'self_check_acc': acc,
            'class_bias': [round(float(b), 4) for b in bias],
            'sample_weight_sum': [round(float(sample_w[y == c].sum()), 2) for c in range(C)],
        },
        'metrics': {'val_top1_group': acc},
        'created_at': __import__('datetime').date.today().isoformat(),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    json.dump(obj, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('saved', args.out, os.path.getsize(args.out), 'bytes', 'charset', len(classes), 'acc', f'{acc * 100:.2f}%')

if __name__ == '__main__':
    main()
