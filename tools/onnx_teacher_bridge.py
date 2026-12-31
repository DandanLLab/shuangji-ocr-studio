#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开源 ONNX OCR/分类模型桥接：用 ONNX 模型当教师给图片打标签 → 转成本包数据集和 20×20 字形模型（可选自动并入大模型）。
适用：GitHub 上常见的 ONNX 验证码/字符分类模型（如 ddddocr common.onnx、crnn/ctc 分类头、单一字符分类模型）。
用法：
  python3 tools/onnx_teacher_bridge.py --onnx model.onnx --charset charset.txt --images dataset/xxx/images --name my_onnx --resize 64 --layout nchw --rgb --scale 0.5 --bias 0.5
  python3 tools/onnx_teacher_bridge.py --onnx model.onnx --charset-string 0123... --jsonl dataset/xxx/dataset.jsonl --name my_onnx
输出：dataset/imported_<name>/（dataset.jsonl + web_import.json + manifest.json）+ model/imported_<name>_model.json，并自动调用 auto_merge_models.py 并入大模型。
"""
import os, sys, json, argparse, glob, base64, time
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

def load_charset(args):
    if args.charset_string: return list(args.charset_string)
    if args.charset:
        txt = open(args.charset, encoding='utf-8').read()
        try:
            j = json.loads(txt)
            if isinstance(j, dict): txt = j.get('charset') or j.get('chars') or txt
            if isinstance(j, list): return [str(x) for x in j]
        except Exception: pass
        return [c for c in txt if c not in '\r\n']
    raise SystemExit('请提供 --charset 文件或 --charset-string')

def preprocess(img, args):
    if args.grayscale: img = img.convert('L')
    else: img = img.convert('RGB')
    img = img.resize((args.resize, args.resize), Image.Resampling.BILINEAR)
    a = np.asarray(img, dtype=np.float32) / 255.0
    a = (a - args.bias) / args.scale
    if a.ndim == 2: a = a[:, :, None]
    if args.layout == 'nhwc':
        x = a[None, ...]
    else:
        x = np.transpose(a, (2, 0, 1))[None, ...]
    return x.astype(np.float32)

def decode_output(out, charset, seq):
    arr = np.asarray(out)
    if arr.ndim == 1: arr = arr[None, :]
    if arr.ndim == 2:
        idx = int(arr[0].argmax()); return [charset[idx] if idx < len(charset) else '?']
    # [N, T, C] CTC 解码（无 blank 时按时间取 argmax 去重）
    if arr.ndim == 3:
        seq2 = arr[0]; idxs = seq2.argmax(axis=1)
        chars = []; prev = None
        for k in idxs:
            k = int(k)
            if k != prev and k < len(charset): chars.append(charset[k])
            prev = k
        return chars or ['?']
    return ['?']

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--onnx', required=True); ap.add_argument('--charset', default=''); ap.add_argument('--charset-string', default='')
    ap.add_argument('--images', default=''); ap.add_argument('--jsonl', default=''); ap.add_argument('--name', default='onnx_teacher')
    ap.add_argument('--resize', type=int, default=64); ap.add_argument('--layout', choices=['nchw', 'nhwc'], default='nchw')
    ap.add_argument('--rgb', dest='rgb', action='store_true', default=False); ap.add_argument('--grayscale', dest='rgb', action='store_true', help='取消并切灰度')
    ap.add_argument('--scale', type=float, default=0.5); ap.add_argument('--bias', type=float, default=0.5)
    ap.add_argument('--limit', type=int, default=0); ap.add_argument('--split-multichar', action='store_true')
    a = ap.parse_args()
    a.grayscale = not a.rgb
    charset = load_charset(a)
    try: import onnxruntime as ort
    except Exception as e: raise SystemExit('缺少 onnxruntime：pip install onnxruntime（' + str(e) + '）')
    sess = ort.InferenceSession(a.onnx, providers=['CPUExecutionProvider'])
    in_name = sess.get_inputs()[0].name
    items = []
    if a.jsonl and os.path.isfile(a.jsonl):
        base = os.path.dirname(a.jsonl)
        for line in open(a.jsonl, encoding='utf-8'):
            line = line.strip()
            if not line: continue
            try: r = json.loads(line)
            except Exception: continue
            ip = r.get('image', '')
            if not os.path.isabs(ip): ip = os.path.join(base, ip)
            bb = r.get('bbox') or [0, 0, Image.open(ip).width, Image.open(ip).height]
            items.append((ip, bb))
            if a.limit and len(items) >= a.limit: break
    else:
        imgdir = a.images or ''
        if not os.path.isdir(imgdir): raise SystemExit('请提供 --images 目录或 --jsonl')
        for f in sorted(glob.glob(os.path.join(imgdir, '*'))):
            if f.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.webp')):
                im = Image.open(f); items.append((f, [0, 0, im.width, im.height]))
                if a.limit and len(items) >= a.limit: break
    if not items: raise SystemExit('没有可用图片')
    out_dir = os.path.join(ROOT, 'dataset', 'imported_' + a.name)
    os.makedirs(out_dir, exist_ok=True)
    recs = []; ok = 0
    for i, (ip, bb) in enumerate(items):
        try:
            im = Image.open(ip).convert('RGB')
            x0, y0, w, h = [int(v) for v in bb]
            crop = im.crop((x0, y0, x0 + w, y0 + h))
            x = preprocess(crop, a)
            out = sess.run(None, {in_name: x})[0]
            pred = ''.join(decode_output(out, charset, i))
            if not pred: continue
            rec = {'id': f'imp-{a.name}-{i+1:05d}', 'dataset': '导入 · ' + a.name, 'image': os.path.relpath(ip, out_dir) if False else os.path.abspath(ip),
                   'image_width': im.width, 'image_height': im.height, 'bbox': [x0, y0, w, h], 'bbox_format': 'xywh',
                   'text': pred, 'label': pred, 'type': 'text', 'category': 'text_sample', 'tags': ['导入', 'onnx教师'], 'note': 'onnx_teacher'}
            recs.append(rec); ok += 1
        except Exception as e:
            continue
    if not recs: raise SystemExit('ONNX 推理没有得到结果')
    jsonl_out = os.path.join(out_dir, 'dataset.jsonl')
    with open(jsonl_out, 'w', encoding='utf-8') as w:
        for r in recs: w.write(json.dumps(r, ensure_ascii=False) + '\n')
    # 转成本包数据集 + 模型（复用 convert_opensource，多字可选切单字）
    cmd = [sys.executable, os.path.join(HERE, 'convert_opensource.py'), '--src', jsonl_out, '--name', a.name, '--format', 'jsonl', '--mode', 'both']
    if a.split_multichar: cmd += ['--split-multichar']
    import subprocess
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    print(r.stdout[-1500:]); print(r.stderr[-800:])
    if r.returncode != 0: raise SystemExit('转换失败')
    subprocess.run([sys.executable, os.path.join(HERE, 'auto_merge_models.py'), '--out'] if False else [sys.executable, os.path.join(HERE, 'auto_merge_models.py')], cwd=ROOT, check=False)
    print('ONNX 教师桥接完成：', len(recs), '条样本 → dataset/imported_' + a.name + ' 与 model/imported_' + a.name + '_model.json（已并入大模型）')
if __name__ == '__main__':
    main()
