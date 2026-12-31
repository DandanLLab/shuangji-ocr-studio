#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用权重/原型矩阵转换工具：把外部模型的字符表 + 原型/嵌入矩阵转成本包 snow-glyph-prototype-model。
支持输入：
  - .npy 矩阵 [C, D]（D=400 按 20×20 使用；D=其他时若为 400 或 1024/784/256 自动缩放/裁剪到 20×20）
  - .npz（键名 prototypes/embeddings/weights + 可选 charset/chars）
  - .json：{"charset":"...", "prototypes":[[...],...] 或 base64 数组} 或列表 [{"label":"字","vector":[...]}]
  - --charset / --charset-string 指定字符表
用法：python3 tools/convert_weights_matrix.py --input weights.npy --charset chars.txt --out model/imported_my_weights_model.json --name my_weights
输出模型可直接放 model/，运行 auto_merge_models.py 并入大模型，网页默认加载。
"""
import os, sys, json, argparse, base64, subprocess
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
N = 20

def resize_vec(v):
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    if v.size == N * N: return v
    side = int(round(v.size ** 0.5))
    if side * side == v.size:
        a = np.asarray(v, dtype=np.float32).reshape(side, side)
        # 池化/双线性缩放到 20×20
        from PIL import Image
        lo, hi = float(a.min()), float(a.max())
        if hi > lo: a = (a - lo) / (hi - lo) * 255.0
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).resize((N, N), Image.Resampling.BILINEAR)
        return np.asarray(im, dtype=np.float32).reshape(-1)
    out = np.zeros(N * N, dtype=np.float32)
    m = min(v.size, N * N); out[:m] = v[:m]
    return out

def b64_bytes(v):
    v = resize_vec(v)
    lo, hi = float(v.min()), float(v.max())
    if hi > lo: v = (v - lo) / (hi - lo) * 255.0
    elif hi <= 1e-6: v = np.zeros_like(v)
    n = float(np.linalg.norm(v)) or 1.0
    return base64.b64encode(np.clip(np.round(v / n * 255.0), 0, 255).astype(np.uint8).tobytes()).decode('ascii')

def load_charset(args):
    if args.charset_string: return list(args.charset_string)
    if args.charset:
        txt = open(args.charset, encoding='utf-8').read()
        try:
            j = json.loads(txt)
            if isinstance(j, list): return [str(x) for x in j]
            if isinstance(j, dict): txt = j.get('charset') or j.get('chars') or txt
        except Exception: pass
        return [c for c in txt if c not in '\r\n']
    return []

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True); ap.add_argument('--out', default='')
    ap.add_argument('--charset', default=''); ap.add_argument('--charset-string', default=''); ap.add_argument('--name', default='')
    a = ap.parse_args()
    charset = load_charset(a); mat = None; labels = []
    ext = os.path.splitext(a.input)[1].lower()
    if ext == '.npy': mat = np.load(a.input)
    elif ext == '.npz':
        z = np.load(a.input, allow_pickle=True)
        for k in ('prototypes', 'embeddings', 'weights', 'centroids'):
            if k in z: mat = z[k]; break
        if not charset:
            for k in ('charset', 'chars'):
                if k in z: charset = list(str(z[k]))
    elif ext == '.json':
        j = json.load(open(a.input, encoding='utf-8'))
        if isinstance(j, dict) and isinstance(j.get('prototypes'), list) and j['prototypes'] and isinstance(j['prototypes'][0], str):
            base64.b64decode(j['prototypes'][0])
        if isinstance(j, dict) and isinstance(j.get('prototypes'), dict) and 'centroid' in j['prototypes']:
            # 已是本包格式，直接规整输出
            out = j; out.setdefault('format', 'snow-glyph-prototype-model'); out.setdefault('version', '1.0')
            out['name'] = a.name or j.get('name', os.path.basename(a.input)); out.setdefault('feature', {'width': 20, 'height': 20})
            os.makedirs(os.path.dirname(os.path.abspath(a.out or os.path.join(ROOT, 'model', 'imported_' + a.name + '_model.json'))), exist_ok=True)
            p = a.out or os.path.join(ROOT, 'model', 'imported_' + a.name + '_model.json')
            json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
            print('已是标准原型模型，已复制到', p); return
        if isinstance(j, dict):
            charset = charset or list(j.get('charset') or j.get('chars') or '')
            protos = j.get('prototypes') or j.get('vectors') or j.get('embeddings') or []
            if isinstance(protos, list) and protos and isinstance(protos[0], str):
                centroid = protos  # base64 数组
                obj = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': a.name or j.get('name', '导入权重模型 ' + os.path.basename(a.input)), 'feature': {'width': 20, 'height': 20}, 'charset': ''.join(charset), 'prototypes': {'centroid': centroid}, 'weights': {'type': 'converted-weights', 'source': os.path.basename(a.input), 'labels': len(charset)}}
                p = a.out or os.path.join(ROOT, 'model', 'imported_' + (a.name or 'weights') + '_model.json')
                json.dump(obj, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
                print('已转换 base64 原型模型 →', p, len(charset), '字'); subprocess.run([sys.executable, os.path.join(HERE, 'auto_merge_models.py')], cwd=ROOT, check=False); return
            if isinstance(protos, list) and protos:
                mat = np.asarray(protos, dtype=np.float32)
        elif isinstance(j, list) and j and isinstance(j[0], dict):
            labels = [str(x.get('label', x.get('char', ''))) for x in j]
            mat = np.asarray([x.get('vector', x.get('prototype', x.get('embedding', []))) for x in j], dtype=np.float32)
    if mat is None: raise SystemExit('无法解析输入权重：支持 .npy/.npz/.json 形态')
    if mat.ndim != 2: raise SystemExit('权重矩阵需为 [类别数, 特征维度]，当前 shape=' + str(mat.shape))
    if not charset and not labels: raise SystemExit('请提供 --charset 或 --charset-string（与第一维类别数对应）')
    if not charset: charset = labels
    C = mat.shape[0]
    if len(charset) < C: raise SystemExit(f'字符表长度 {len(charset)} 小于类别数 {C}')
    charset = charset[:C]
    centroid = [b64_bytes(mat[i]) for i in range(C)]
    name = a.name or 'converted_weights'
    out = a.out or os.path.join(ROOT, 'model', 'imported_' + name + '_model.json')
    obj = {'format': 'snow-glyph-prototype-model', 'version': '1.0', 'name': '转换权重模型 · ' + name, 'feature': {'width': 20, 'height': 20}, 'charset': ''.join(charset), 'prototypes': {'centroid': centroid}, 'weights': {'type': 'converted-weights-matrix', 'source': os.path.basename(a.input), 'labels': C}, 'metrics': {'val_top1_group': None}}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(obj, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('已转换权重矩阵 →', out, C, '类', round(os.path.getsize(out) / 1024, 1), 'KB')
    subprocess.run([sys.executable, os.path.join(HERE, 'auto_merge_models.py')], cwd=ROOT, check=False)
if __name__ == '__main__':
    main()
