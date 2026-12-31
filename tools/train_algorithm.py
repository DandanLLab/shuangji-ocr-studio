#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多算法训练后端：支持 numpy 传统/神经网络算法与可选开源框架（PyTorch / TensorFlow / scikit-learn）。
算法（--algorithm）：
  centroid        加权质心（传统 numpy）
  softmax         Softmax 线性分类器（numpy 梯度下降，权重即原型方向）
  mlp             2 层神经网络（numpy ReLU + Softmax，导出等效原型）
  ensemble        集成：centroid + softmax + mlp 原型归一化平均
  torch_mlp       PyTorch 2 层 MLP（未安装 torch 时给出提示）
  tensorflow_mlp  TensorFlow/Keras 2 层 MLP（未安装 tensorflow 时给出提示）
  sklearn_logistic scikit-learn 逻辑回归（未安装 sklearn 时给出提示）
用法：python3 tools/train_algorithm.py --dataset dataset/imported_llm_synth --algorithm ensemble --out model/trained_ensemble_model.json --epochs 80
输出 snow-glyph-prototype-model 格式，可直接网页加载，并自动调用 auto_merge_models.py 并入大模型。
"""
import os, sys, json, argparse, base64, subprocess, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from train_model_weights import load_records, feature_from_record

N = 20
ALGORITHMS = ['centroid', 'softmax', 'mlp', 'ensemble', 'torch_mlp', 'tensorflow_mlp', 'sklearn_logistic']

def norm_rows(P):
    P = np.asarray(P, dtype=np.float32).copy()
    n = np.linalg.norm(P, axis=1, keepdims=True); n[n == 0] = 1.0
    return P / n

def alg_centroid(X, y, C, epochs=3):
    w = np.ones(len(X), dtype=np.float32); P = np.zeros((C, X.shape[1]), dtype=np.float32)
    for ep in range(max(1, epochs)):
        for c in range(C):
            sel = y == c; ww = w[sel]
            if ww.sum() > 0: P[c] = (X[sel] * ww[:, None]).sum(axis=0) / ww.sum()
        Pn = norm_rows(P); pred = (X @ Pn.T).argmax(axis=1); wrong = pred != y
        w = np.where(wrong, w * 1.2, w).astype(np.float32)
        for c in range(C):
            sel = y == c
            if sel.any(): w[sel] /= max(1e-6, float(w[sel].mean()))
    return P

def alg_softmax(X, y, C, epochs=120, lr=0.5):
    D = X.shape[1]; W = np.zeros((C, D), dtype=np.float32); b = np.zeros(C, dtype=np.float32)
    n = len(X); idx = np.arange(n)
    for ep in range(epochs):
        logits = X @ W.T + b
        logits -= logits.max(axis=1, keepdims=True)
        ex = np.exp(logits); p = ex / ex.sum(axis=1, keepdims=True)
        p[idx, y] -= 1.0
        W -= lr * (p.T @ X) / n + 1e-4 * W
        b -= lr * p.mean(axis=0)
    return W

def alg_mlp(X, y, C, epochs=100, hidden=96, lr=0.3, seed=7):
    rng = np.random.default_rng(seed); D = X.shape[1]; n = len(X)
    W1 = (rng.standard_normal((D, hidden)) * np.sqrt(2.0 / D)).astype(np.float32); b1 = np.zeros(hidden, dtype=np.float32)
    W2 = (rng.standard_normal((hidden, C)) * np.sqrt(1.0 / hidden)).astype(np.float32); b2 = np.zeros(C, dtype=np.float32)
    idx = np.arange(n)
    for ep in range(epochs):
        H = np.maximum(0, X @ W1 + b1); logits = H @ W2 + b2
        logits -= logits.max(axis=1, keepdims=True); ex = np.exp(logits); p = ex / ex.sum(axis=1, keepdims=True)
        p[idx, y] -= 1.0; p /= n
        gW2 = H.T @ p; gb2 = p.sum(axis=0)
        dH = (p @ W2.T) * (H > 0)
        gW1 = X.T @ dH; gb1 = dH.sum(axis=0)
        W2 -= lr * gW2 + 1e-4 * W2; b2 -= lr * gb2
        W1 -= lr * gW1 + 1e-4 * W1; b1 -= lr * gb1
    # 等效原型：把隐层权重按输出层权重回投到输入空间
    P = W1 @ W2  # [D, C]
    return P.T

def alg_torch_mlp(X, y, C, epochs=80, hidden=128):
    try:
        import torch, torch.nn as nn
    except Exception as e:
        raise RuntimeError('未安装 PyTorch（pip install torch），可用 mlp/ensemble 替代：' + str(e))
    torch.manual_seed(7)
    Xt = torch.tensor(X, dtype=torch.float32); yt = torch.tensor(y, dtype=torch.long)
    net = nn.Sequential(nn.Linear(X.shape[1], hidden), nn.ReLU(), nn.Linear(hidden, C))
    opt = torch.optim.Adam(net.parameters(), lr=2e-3, weight_decay=1e-4); lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        opt.zero_grad(); loss = lossf(net(Xt), yt); loss.backward(); opt.step()
    W1 = net[0].weight.detach().numpy().T  # [D,H]
    W2 = net[2].weight.detach().numpy().T  # [H,C]
    return (W1 @ W2).T

def alg_tensorflow_mlp(X, y, C, epochs=60, hidden=128):
    try:
        os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '2')
        import tensorflow as tf
    except Exception as e:
        raise RuntimeError('未安装 TensorFlow（pip install tensorflow），可用 mlp/ensemble 替代：' + str(e))
    tf.random.set_seed(7)
    model = tf.keras.Sequential([tf.keras.Input(shape=(X.shape[1],)), tf.keras.layers.Dense(hidden, activation='relu'), tf.keras.layers.Dense(C)])
    model.compile(optimizer='adam', loss=tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True))
    model.fit(X, y, epochs=epochs, batch_size=64, verbose=0)
    W1 = model.layers[0].get_weights()[0]; W2 = model.layers[1].get_weights()[0]
    return (W1 @ W2).T

def alg_sklearn(X, y, C, epochs=300):
    try:
        from sklearn.linear_model import LogisticRegression
    except Exception as e:
        raise RuntimeError('未安装 scikit-learn（pip install scikit-learn），可用 softmax 替代：' + str(e))
    clf = LogisticRegression(max_iter=epochs, C=4.0)
    clf.fit(X, y)
    W = np.zeros((C, X.shape[1]), dtype=np.float32)
    for cls, coef in zip(clf.classes_, clf.coef_):
        W[int(cls)] = coef
    return W

def b64_bytes(v):
    v = norm_rows(np.asarray(v, dtype=np.float32).reshape(1, -1))[0]
    lo, hi = float(v.min()), float(v.max())
    if hi > lo: v = (v - lo) / (hi - lo) * 255.0
    return base64.b64encode(np.clip(np.round(v), 0, 255).astype(np.uint8).tobytes()).decode('ascii')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dataset', default=''); ap.add_argument('--jsonl', default='')
    ap.add_argument('--algorithm', default='ensemble', choices=ALGORITHMS)
    ap.add_argument('--out', default=''); ap.add_argument('--name', default='')
    ap.add_argument('--epochs', type=int, default=0); ap.add_argument('--no-merge', action='store_true')
    a = ap.parse_args()
    if not a.dataset and not a.jsonl: raise SystemExit('请提供 --dataset 或 --jsonl')
    recs, base = load_records(a.dataset or None, a.jsonl or None)
    feats, labels = [], []
    for r in recs:
        lab = str(r.get('label', '')).strip()
        if len(lab) != 1: continue
        try:
            f = feature_from_record(r, base)
            if f is not None: feats.append(f); labels.append(lab)
        except Exception: pass
    if not feats: raise SystemExit('没有可用单字样本')
    X = np.stack(feats).astype(np.float32); labels = np.array(labels)
    classes = sorted(set(labels.tolist())); idx = {c: i for i, c in enumerate(classes)}
    y = np.array([idx[c] for c in labels]); C = len(classes)
    t0 = time.time()
    if a.algorithm == 'centroid': P = alg_centroid(X, y, C, a.epochs or 3)
    elif a.algorithm == 'softmax': P = alg_softmax(X, y, C, a.epochs or 120)
    elif a.algorithm == 'mlp': P = alg_mlp(X, y, C, a.epochs or 100)
    elif a.algorithm == 'ensemble':
        P1 = alg_centroid(X, y, C, 3); P2 = alg_softmax(X, y, C, 100); P3 = alg_mlp(X, y, C, 90)
        P = norm_rows(P1) + norm_rows(P2) + norm_rows(P3)
    elif a.algorithm == 'torch_mlp': P = alg_torch_mlp(X, y, C, a.epochs or 80)
    elif a.algorithm == 'tensorflow_mlp': P = alg_tensorflow_mlp(X, y, C, a.epochs or 60)
    else: P = alg_sklearn(X, y, C, a.epochs or 300)
    Pn = norm_rows(P)
    acc = float(((X @ Pn.T).argmax(axis=1) == y).mean())
    ds_name = a.dataset.strip('/').split('/')[-1] if a.dataset else 'jsonl'
    name = a.name or ('算法模型 · ' + a.algorithm + ' · ' + ds_name)
    out = a.out or os.path.join(ROOT, 'model', 'trained_' + a.algorithm + '_model.json')
    obj = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': name, 'feature': {'width': N, 'height': N},
           'charset': ''.join(classes), 'prototypes': {'centroid': [b64_bytes(Pn[i]) for i in range(C)]},
           'weights': {'type': 'algorithm-' + a.algorithm, 'algorithm': a.algorithm, 'labels': C, 'samples': int(len(X)), 'train_acc': round(acc * 100, 2), 'seconds': round(time.time() - t0, 2)},
           'metrics': {'val_top1_group': acc}, 'created_at': time.strftime('%Y-%m-%d')}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(obj, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'算法 {a.algorithm} 训练完成：{C} 类 / {len(X)} 样本 / 训练集准确率 {acc * 100:.2f}% / 用时 {time.time() - t0:.2f}s → {out}')
    if not a.no_merge and os.path.abspath(out).startswith(os.path.join(ROOT, 'model')):
        subprocess.run([sys.executable, os.path.join(HERE, 'auto_merge_models.py')], cwd=ROOT, check=False, stdout=subprocess.DEVNULL)
        print('已自动并入大模型 big_model.json / big_model_data.js / 霜迹.html')
if __name__ == '__main__':
    main()
