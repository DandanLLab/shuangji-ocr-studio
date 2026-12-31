#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把外部教师模型（PP-OCRv5/CnOCR 等）的输出蒸馏为纯前端离线可加载的候选先验。
输入 JSONL（每行）：{"char":"雪","topk":[{"char":"雪","score":0.98},{"char":"渍","score":0.01}], "features":[...可选 400 维]}
输出：model/teacher_model.json 与 web/teacher_model.js（window.__SHUANGJI_TEACHER_PRIOR__）。
运行时不需要后端/ONNX；外部教师只在构建阶段运行。"""
import os, sys, json, collections, math, base64
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def main(inp, out_json=None, out_js=None):
    pair_votes = collections.defaultdict(lambda: [0.0, 0.0])  # (a,b) -> [a_score,b_score]
    protos = {}
    n = 0
    for line in open(inp, encoding='utf-8'):
        line = line.strip()
        if not line: continue
        r = json.loads(line); truth = r.get('char'); topk = r.get('topk') or []
        if not truth or not topk: continue
        n += 1
        rank = {str(x.get('char')): float(x.get('score', 0) or 0) for x in topk}
        if truth in rank:
            for c, sc in rank.items():
                if c == truth: continue
                if rank.get(truth) >= sc:
                    key = tuple(sorted((truth, c)))
                    if key[0] == truth: pair_votes[key][0] += rank[truth] - sc
                    else: pair_votes[key][1] += rank[truth] - sc
        fs = r.get('features')
        if truth not in protos and isinstance(fs, list) and len(fs) == 400:
            arr = bytes(max(0, min(255, int(round(float(v)*255)))) for v in fs)
            protos[truth] = base64.b64encode(arr).decode('ascii')
    pairs = []
    for (a, b), (va, vb) in sorted(pair_votes.items(), key=lambda kv: -(kv[1][0]+kv[1][1])):
        if va + vb <= 0: continue
        # 教师倾向：正分表示 a 优于 b；归一化到 [-1,1]
        pairs.append({'a': a, 'b': b, 'bias': round((va - vb) / (va + vb + 1e-9), 4), 'weight': round(math.log1p(va + vb), 4)})
    out = {'format':'snow-teacher-offline','version':'1.0','source':os.path.basename(inp),'samples':n,'pairs':pairs[:2000],'prototypes':protos,
           'note':'仅构建期由外部教师蒸馏生成；浏览器 file:// 直接加载 web/teacher_model.js，无后端依赖'}
    oj = out_json or os.path.join(ROOT,'model','teacher_model.json'); oj2 = out_js or os.path.join(ROOT,'web','teacher_model.js')
    json.dump(out, open(oj,'w',encoding='utf-8'), ensure_ascii=False, separators=(',',':'))
    open(oj2,'w',encoding='utf-8').write('window.__SHUANGJI_TEACHER_PRIOR__ = ' + json.dumps(out, ensure_ascii=False, separators=(',',':')) + ';\n')
    print('merged samples', n, 'pairs', len(out['pairs']), 'protos', len(protos), '->', oj, oj2)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('用法：python3 tools/merge_teacher_to_offline.py teacher_outputs.jsonl [out.json] [out.js]'); sys.exit(2)
    main(sys.argv[1], sys.argv[2] if len(sys.argv)>2 else None, sys.argv[3] if len(sys.argv)>3 else None)
