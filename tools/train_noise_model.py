#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从噪点样本数据集训练噪点原型模型（32×32 掩码余弦相似度，纯本地）。
输入：dataset/noise.jsonl（mask32_b64 为 1024 bit = 128 字节打包掩码）
输出：model/noise_model.json（format: snow-noise-prototype-model，网页「加载模型文件」与 CLI 均可加载）
用法：python3 tools/train_noise_model.py --input dataset/noise.jsonl --out model/noise_model.json
"""
import os, sys, json, base64, time, argparse
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)

def mask32_to_vec(b64):
    raw = base64.b64decode(b64)
    bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8))[:1024].astype(np.float32)
    n = float(np.linalg.norm(bits))
    return bits / n if n > 0 else bits

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default=os.path.join(ROOT, 'dataset', 'noise.jsonl'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'noise_model.json'))
    a = ap.parse_args()
    recs = [json.loads(l) for l in open(a.input, encoding='utf-8') if l.strip()]
    recs = [r for r in recs if r.get('type') == 'noise' and r.get('mask32_b64')]
    if not recs: sys.exit('没有噪点样本')
    vecs = [mask32_to_vec(r['mask32_b64']) for r in recs]
    groups = {}
    for r, v in zip(recs, vecs):
        key = '长图雪花轨迹' if (r.get('image_width') or 0) > (r.get('image_height') or 0) * 2 else '方形单字雪花'
        groups.setdefault(key, []).append(v)
    prototypes = []
    for label, vs in groups.items():
        m = np.mean(vs, axis=0); n = float(np.linalg.norm(m))
        if n > 0: m = m / n
        prototypes.append({'label': label, 'count': len(vs), 'b64': base64.b64encode(np.clip(np.round(m * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii')})
    model = {
        'format': 'snow-noise-prototype-model', 'version': '1.0', 'name': '通用雪花噪点原型模型（32×32 掩码）',
        'mask_size': 32, 'labels': [p['label'] for p in prototypes],
        'prototypes': prototypes,
        'metrics': {'samples': len(recs), 'classes': len(prototypes), 'feature': '32x32 binary mask, L2 cosine'},
        'samples': [{'id': r.get('id'), 'label': r.get('label'), 'image_id': r.get('image_id'), 'mask32_b64': r.get('mask32_b64')} for r in recs],
        'created_at': time.strftime('%Y-%m-%d')
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(model, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'噪点模型训练完成：{len(recs)} 条 / {len(prototypes)} 类 → {a.out}')

if __name__ == '__main__': main()
