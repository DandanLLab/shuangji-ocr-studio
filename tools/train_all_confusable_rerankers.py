#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全部相似字形近字针对性重排器：自动发现小字专家余弦相似度高的字对，全部按字形特征训练独立线性判别器。
输出 model/targeted_reranker_all.json、web/targeted_reranker_all.js；不修改 big_model / 其它专家。"""
import os, sys, json, base64, time, numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_targeted_reranker import train_pair
def main():
    big = json.load(open(os.path.join(ROOT,'model','big_model.json'), encoding='utf-8'))
    ex = [e for e in big['prototypes']['extra'] if str(e.get('name','')).startswith('长文本小字专家')][0]
    n = len(big['charset']); cs = ex['charset'][:n]; ct = ex['centroid'][:n]
    X = np.zeros((n,400), np.float32)
    for i,b in enumerate(ct): X[i] = np.frombuffer(base64.b64decode(b),dtype=np.uint8).astype(np.float32)
    Xn = X / (np.linalg.norm(X,axis=1)[:,None]+1e-9)
    sim = Xn @ Xn.T; np.fill_diagonal(sim,-1)
    nn = sim.argmax(axis=1); nv = sim.max(axis=1)
    pairs = set(); scores = {}
    for i in range(n):
        s = float(nv[i])
        if s < 0.88: continue
        j = int(nn[i]); a,b = cs[i],cs[j]
        if a == b or ord(a) > 0x9fff or ord(b) > 0x9fff: continue
        key = tuple(sorted((a,b)))
        if key not in pairs: pairs.add(key); scores[key] = s
    order = sorted(pairs, key=lambda k: -scores[k])[:600]
    print('discovered confusable pairs', len(pairs), 'selected', len(order), flush=True)
    out = {'format':'snow-targeted-reranker-all','version':'1.0','name':'全部相似字形近字针对性重排器（自动发现字对）','pairs':[], 'note':'默认关闭待真实切片特征标定；不改 big_model/其它专家'}
    t0=time.time()
    for k,(a,b) in enumerate(order):
        r = train_pair(a,b); r['discovery_sim'] = round(scores[(a,b)],4); out['pairs'].append(r)
        if (k+1) % 50 == 0: print('trained', k+1, 'elapsed', round(time.time()-t0,1), flush=True)
    json.dump(out, open(os.path.join(ROOT,'model','targeted_reranker_all.json'),'w',encoding='utf-8'), ensure_ascii=False, separators=(',',':'))
    open(os.path.join(ROOT,'web','targeted_reranker_all.js'),'w',encoding='utf-8').write('window.__SHUANGJI_TARGETED_RERANKER_ALL__ = ' + json.dumps(out, ensure_ascii=False, separators=(',',':')) + ';\n')
    print('saved pairs', len(out['pairs']), 'elapsed', round(time.time()-t0,1), flush=True)
if __name__=='__main__': main()
