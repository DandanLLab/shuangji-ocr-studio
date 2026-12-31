#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""直接用 ONNX 教师模型识别图片（不转换、不蒸馏、不训练学生模型）。
用法：python3 tools/onnx_predict.py --onnx model/opensource/ddddocr/common.onnx --image x.png --charset-string "0123..."
需要安装 onnxruntime；字符集可与 ddddocr 的 charset 文件一致。
"""
import os, sys, json, argparse
import numpy as np
from PIL import Image

def softmax(x):
    e = np.exp(x - np.max(x, axis=-1, keepdims=True)); return e / e.sum(axis=-1, keepdims=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--onnx', required=True)
    ap.add_argument('--image', required=True)
    ap.add_argument('--charset', default='')
    ap.add_argument('--charset-string', default='')
    ap.add_argument('--height', type=int, default=64)
    ap.add_argument('--max-width', type=int, default=0)
    a = ap.parse_args()
    try:
        import onnxruntime as ort
    except Exception as e:
        print('需要安装 onnxruntime：' + str(e)); sys.exit(2)
    charset = a.charset_string
    if not charset and a.charset and os.path.isfile(a.charset):
        charset = ''.join(json.load(open(a.charset, encoding='utf-8')))
    if not charset:
        print('缺少字符集：请提供 --charset-string 或 --charset'); sys.exit(3)
    arr = np.asarray(Image.open(a.image).convert('L'), dtype=np.float32)
    h, w = arr.shape
    nh = a.height
    nw = max(8, int(round(w * nh / max(1, h))))
    if a.max_width: nw = min(nw, a.max_width)
    im = Image.fromarray(arr.astype(np.uint8)).resize((nw, nh), Image.Resampling.BILINEAR)
    x = np.asarray(im, dtype=np.float32) / 255.0
    x = (x - 0.5) / 0.5
    x = x[None, None, :, :].astype(np.float32)
    sess = ort.InferenceSession(a.onnx, providers=['CPUExecutionProvider'])
    inp = sess.get_inputs()[0]
    if len(inp.shape) == 4 and inp.shape[1] == 3:
        x = np.repeat(x, 3, axis=1)
    out = sess.run(None, {inp.name: x})[0]
    o = np.asarray(out)
    if o.ndim == 3:
        # [T,1,C]（如 ddddocr）或 [1,T,C]
        if o.shape[1] == 1 and o.shape[0] != 1: o = o[:, 0, :]
        else: o = o[0]
    if o.ndim == 2:
        idx = o.argmax(axis=-1)
        blank = 0 if charset.startswith('') else len(charset) - 1
        chars = []; prev = -1
        for i in idx.tolist():
            if i != prev and i != blank and 0 <= i < len(charset): chars.append(charset[i])
            prev = i
        text = ''.join(chars)
    else:
        text = ''.join(charset[min(len(charset) - 1, int(i))] for i in np.argsort(-o)[:5])
    print(text)

if __name__ == '__main__':
    main()
