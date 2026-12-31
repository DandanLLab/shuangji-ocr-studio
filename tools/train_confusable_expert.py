#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""形近字强化专家：自动找当前小字专家里最相近的形近字，对它们做多字号(22/23/25/26px)抗锯齿同源特征重训。
只增/替换同名专家，不动其它专家；不含测试句硬编码，不查表。"""
import os, sys, json, base64, time
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_small_font_expert import feat_from_glyph, SIZE
NAME = '形近字强化专家 · 多字号抗锯齿（同源特征）'
FONTS = ['dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf','dataset/fonts/public_extra/MiSans-Regular.ttf']
SIZES = [22, 23, 25, 26]

def main():
    bigp = os.path.join(ROOT, 'model', 'big_model.json'); big = json.load(open(bigp, encoding='utf-8'))
    ex = [e for e in big['prototypes']['extra'] if str(e.get('name','')).startswith('长文本小字专家')][0]
    n = len(big['charset']); cs = ex['charset'][:n]; ct = ex['centroid'][:n]
    X = np.zeros((n, 400), np.float32)
    for i, b in enumerate(ct):
        a = np.frombuffer(base64.b64decode(b), dtype=np.uint8).astype(np.float32); X[i] = a
    norms = np.linalg.norm(X, axis=1) + 1e-9; Xn = X / norms[:, None]
    # 逐块算最近邻，挑形近字（余弦相似度高）
    sim = Xn @ Xn.T; np.fill_diagonal(sim, -1)
    nn = sim.max(axis=1); order = np.argsort(-nn)
    thr = 0.78; selected = [int(i) for i in order if nn[i] >= thr]
    print('NN>=%.2f chars=' % thr, len(selected), 'top examples', [(big['charset'][int(i)], big['charset'][int(np.argmax(sim[i]))], round(float(nn[i]),3)) for i in order[:5]], flush=True)
    # 限制最多 2500 字，避免模型膨胀
    selected = selected[:2500]
    chars, cents = [], []; t0 = time.time()
    for fidx, rel in enumerate(FONTS):
        fp = os.path.join(ROOT, rel)
        for ci in selected:
            ch = big['charset'][ci]
            for sz in SIZES:
                v = feat_from_glyph(ch, fp, sz)
                if v is None: continue
                nm = float(np.max(np.abs(v))) + 1e-9
                chars.append(ch); cents.append(base64.b64encode(np.clip(np.round(v / nm * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii'))
        print('font', fidx, 'rows', len(chars), 'elapsed', round(time.time()-t0,1), flush=True)
    extra = {'name': NAME, 'charset': ''.join(chars), 'centroid': cents, 'size': '22/23/25/26', 'same_source_feature': True, 'selected_chars': len(selected), 'selection': 'auto_nearest_neighbor_cos>=%.2f' % thr}
    extras = [e for e in big['prototypes']['extra'] if e.get('name') != NAME]; extras.append(extra); big['prototypes']['extra'] = extras
    json.dump(big, open(bigp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('TOTAL', len(chars), 'saved elapsed', round(time.time()-t0,1), flush=True)
if __name__ == '__main__': main()
