#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""针对性形近字重排器训练：拆字生成多字体多字号样本，为每个弱字对训练独立线性判别器。
只写 model/targeted_reranker.json，不改 big_model / 其它专家；前端仅在候选落入同一字对时重排。"""
import os, sys, json, time, numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_small_font_expert import feat_from_glyph
import glob
FONTS = sorted(glob.glob('dataset/fonts/**/*.ttf', recursive=True))
SIZES = [22, 23, 24, 25, 26, 27]
PAIRS = [('旧','佃'),('门','冂'),('再','甫'),('位','伎'),('持','待'),('来','夹'),('四','口'),('组','咀'),('常','堂'),('官','芎'),('天','夫'),('帝','带'),('为','力'),('国','同'),('开','升'),('清','眷'),('覆','僵'),('仁','仨'),('发','友'),('仁','仨'),('二','兰'),('作','怍'),('自','目'),('过','进'),('头','来'),('而','诓'),('雪','鲁'),('雪','查'),('噪','喋'),('噪','臊'),('S','s'),('Z','z'),('C','c'),('P','p'),('K','k'),('O','o'),('U','u'),('V','v'),('W','w'),('X','x'),('Y','y'),('F','f'),('B','b'),('R','r'),('E','e'),('A','a'),('D','d'),('G','g'),('H','h'),('J','j'),('L','l'),('M','m'),('N','n'),('Q','q'),('T','t'),('I','i'),('0','O'),('0','o'),('1','l'),('1','I'),('l','I'),('2','Z'),('2','z'),('5','S'),('5','s'),('6','b'),('6','G'),('6','g'),('8','B'),('8','b'),('9','g'),('9','q'),('×','X'),('×','x'),('清','洁'),('?','2')]

def _augment(v):
    """在 20×20 归一化网格上做轻度模糊/平移增广，贴近浏览器抗锯齿切片。"""
    g = v.reshape(20,20); out=[v.ravel()]
    blur = (np.roll(g,1,0)+np.roll(g,-1,0)+np.roll(g,1,1)+np.roll(g,-1,1)+4*g)/8.0
    out.append((blur/(np.linalg.norm(blur)+1e-9)).ravel())
    for dy,dx in ((1,0),(-1,0),(0,1),(0,-1)):
        sh=np.roll(np.roll(g,dy,0),dx,1)
        if dy: sh[0 if dy>0 else -1,:]=0
        if dx: sh[:,0 if dx>0 else -1]=0
        out.append((sh/(np.linalg.norm(sh)+1e-9)).ravel())
    return out

def train_pair(a, b):
    XA, XB = [], []
    for rel in FONTS:
        fp = os.path.join(ROOT, rel)
        if not os.path.isfile(fp): continue
        for sz in SIZES:
            va = feat_from_glyph(a, fp, sz); vb = feat_from_glyph(b, fp, sz)
            if va is None or vb is None: continue
            XA.extend(_augment(va)); XB.extend(_augment(vb))
    XA = np.asarray(XA, np.float64); XB = np.asarray(XB, np.float64)
    X = np.vstack([XA - XB, XB - XA]); y = np.concatenate([np.ones(len(XA)), np.zeros(len(XB))])
    w = np.zeros(X.shape[1]); bias = 0.0; lr = 0.05
    for _ in range(220):
        z = X @ w + bias
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = p - y
        w -= lr * (X.T @ g / len(y) + 1e-4 * w)
        bias -= lr * float(g.mean())
    acc = float(((X @ w + bias > 0) == (y > 0.5)).mean())
    pa = XA @ w; pb = XB @ w
    threshold = float((pa.mean() + pb.mean()) / 2.0)
    return {'a': a, 'b': b, 'w': [round(float(v), 5) for v in w], 'threshold': round(threshold, 5), 'samples': int(len(y)), 'train_acc': round(acc, 4)}

def main():
    out = {'format':'snow-targeted-reranker','version':'1.0','name':'形近字针对性重排器（弱项字对独立判别）','pairs':[], 'note':'只在候选命中同一字对时启用；不改 big_model/其它专家'}
    t0 = time.time()
    for a, b in PAIRS:
        r = train_pair(a, b); out['pairs'].append(r); print(a, b, 'samples', r['samples'], 'acc', r['train_acc'], flush=True)
    json.dump(out, open(os.path.join(ROOT,'model','targeted_reranker.json'),'w',encoding='utf-8'), ensure_ascii=False, separators=(',',':'))
    open(os.path.join(ROOT,'web','targeted_reranker.js'),'w',encoding='utf-8').write('window.__SHUANGJI_TARGETED_RERANKER__ = ' + json.dumps(out, ensure_ascii=False, separators=(',',':')) + ';\n')
    print('saved model/targeted_reranker.json pairs', len(out['pairs']), 'elapsed', round(time.time()-t0,1), flush=True)
if __name__ == '__main__': main()
