#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用训练好的常见字形原型模型识别图片文字（纯本地，余弦相似度）。
用法：
  python3 tools/predict_glyph.py model/glyph_model.json 图片.png
  python3 tools/predict_glyph.py model/glyph_model.json 图片.png --box x,y,w,h
  python3 tools/predict_glyph.py model/glyph_model.json 图片.png --topk 5
"""
import os, sys, json, base64, argparse
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def decode_protos(lst, n):
    out = np.zeros((len(lst), n), dtype=np.float32)
    for i, s in enumerate(lst):
        a = np.frombuffer(base64.b64decode(s), dtype=np.uint8).astype(np.float32)
        nm = np.linalg.norm(a) + 1e-9
        out[i] = a / nm
    return out

def load_model(path):
    m = json.load(open(path, encoding='utf-8'))
    n = m['feature']['width'] * m['feature']['height']
    cent = decode_protos(m['prototypes']['centroid'], n)
    groups = {g: decode_protos(lst, n) for g, lst in m['prototypes'].get('by_group', {}).items()}
    # 稀疏小模型原型：只在各自字符范围内参与取最大分
    chars = list(m.get('charset', '')); idx_map = {ch: i for i, ch in enumerate(chars)}
    for ex in (m['prototypes'].get('extra') or []):
        ex_chars = list(ex.get('charset', '')); cents = ex.get('centroid') or []
        if not ex_chars or not cents: continue
        dec = decode_protos(cents[:len(ex_chars)], n)
        full = np.full((len(chars), n), -1.0, dtype=np.float32)
        any_ok = False
        for i, ch in enumerate(ex_chars):
            gi = idx_map.get(ch)
            if gi is not None and i < len(dec): full[gi] = dec[i]; any_ok = True
        if any_ok: groups['extra_' + str(ex.get('name', 'small'))] = full
    return m, cent, groups

def otsu_threshold(gray):
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = gray.size
    sum_all = np.dot(np.arange(256), hist)
    wB = sumB = 0.0; best = -1.0; th = 128
    for t in range(256):
        wB += hist[t]
        if wB == 0: continue
        wF = total - wB
        if wF == 0: break
        sumB += t * hist[t]
        mB = sumB / wB; mF = (sum_all - sumB) / wF
        between = wB * wF * (mB - mF) ** 2
        if between > best: best = between; th = t
    return th

def feature_from_image(img, n=20):
    gray = img.convert('L')
    arr = np.asarray(gray)
    th = otsu_threshold(arr)
    # 认为比阈值暗的是墨迹
    mask = arr <= th
    ys, xs = np.where(mask)
    if len(xs) == 0: return np.zeros(n * n, dtype=np.float32)
    # 过滤极小噪点：简单取最大连通区域并集较多，这里用行列投影找主要内容框，忽略最外孤立点
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    crop = np.asarray(gray.crop((int(x0), int(y0), int(x1) + 1, int(y1) + 1))).astype(np.float32)
    # 反相成墨迹强度 0..255
    ink = 255.0 - crop
    ink = np.where(ink > 20, ink, 0)
    if ink.max() <= 0: return np.zeros(n * n, dtype=np.float32)
    # 保持长宽比缩放到 (n-4)×(n-4)，居中贴到 n×n 白底（与训练一致）
    from PIL import ImageFilter
    im = Image.fromarray(np.clip(ink, 0, 255).astype(np.uint8))
    im = im.filter(ImageFilter.GaussianBlur(0.4))
    inner = n - 4
    w, h = im.size
    sc = min(inner / w, inner / h)
    nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = np.zeros((n, n), dtype=np.float32)
    px = max(0, min(n - nw, (n - nw) // 2)); py = max(0, min(n - nh, (n - nh) // 2))
    small = np.asarray(im, dtype=np.float32)
    # LANCZOS 后可能轻微为负/溢出，裁剪
    small = np.clip(small, 0, 255)
    canvas[py:py + nh, px:px + nw] = small
    # 按墨迹质心居中，与训练特征对齐
    total = float(canvas.sum())
    if total > 0:
        yy, xx = np.indices((n, n), dtype=np.float32)
        cy = float((canvas * yy).sum() / total); cx = float((canvas * xx).sum() / total)
        sy = int(round((n - 1) / 2.0 - cy)); sx = int(round((n - 1) / 2.0 - cx))
        if sx or sy:
            aligned = np.zeros_like(canvas)
            ys0, ys1 = max(0, sy), min(n, n + sy); xs0, xs1 = max(0, sx), min(n, n + sx)
            aligned[ys0:ys1, xs0:xs1] = canvas[ys0 - sy:ys1 - sy, xs0 - sx:xs1 - sx]
            canvas = aligned
    v = canvas.ravel()
    nm = float(np.linalg.norm(v)) + 1e-9
    return v / nm

def predict(model, cent, groups, img, topk=5):
    n = model['feature']['width']
    v = feature_from_image(img, n)
    chars = model['charset']
    # 全局质心 + 各风格分组取最大
    score = cent @ v
    for g, prot in groups.items():
        score = np.maximum(score, prot @ v)
    idx = np.argsort(-score)[:topk]
    return [(chars[i], float(score[i])) for i in idx]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('model', nargs='?', default=os.path.join(ROOT, 'model', 'glyph_model.json'))
    ap.add_argument('image')
    ap.add_argument('--box', default='', help='x,y,w,h（像素），不填为整图')
    ap.add_argument('--topk', type=int, default=5)
    a = ap.parse_args()
    model, cent, groups = load_model(a.model)
    img = Image.open(a.image)
    if a.box:
        x, y, w, h = [int(v) for v in a.box.split(',')]
        img = img.crop((x, y, x + w, y + h))
    res = predict(model, cent, groups, img, a.topk)
    print('识别结果：' + '  '.join(f'{ch} {sc:.1%}' for ch, sc in res))

if __name__ == '__main__':
    main()
