#!/usr/bin/env python3
"""基准审计：按图片 MD5 去重、检测标签冲突、输出混淆矩阵。"""
import json, hashlib, collections, os, sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
man=json.load(open(os.path.join(ROOT,'reports/bench_manifest/manifest_v25_dedup.json')))
print('dedup manifest', len(man), collections.Counter(x['dataset'] for x in man))
res=sys.argv[1] if len(sys.argv)>1 else os.path.join(ROOT,'reports/honest_v22_full.json')
if os.path.exists(res):
    d=json.load(open(res)); recs=d.get('records') or d.get('results') or []
    # aggregate by image md5; choose most frequent got
    by=collections.defaultdict(list)
    for r in recs: by[hashlib.md5(open(r['image'],'rb').read()).hexdigest()].append(r['got'])
    errs=[]; ok=0
    for x in man:
        gots=by.get(x['image_md5']) or []
        got=collections.Counter(gots).most_common(1)[0][0] if gots else ''
        if got==x['label']: ok+=1
        else: errs.append({'dataset':x['dataset'],'id':x.get('id'),'label':x['label'],'got':got,'image':x['image'],'source':x.get('source')})
    c=collections.Counter((e['dataset'],e['label'],e['got']) for e in errs)
    out={'total_unique':len(man),'exact':ok,'acc':round(ok/len(man),4),'errors':len(errs),
         'by_dataset':{k:{'n':sum(1 for x in man if x['dataset']==k),'ok':sum(1 for x in man if x['dataset']==k and not any(e['image']==x['image'] for e in errs))} for k in sorted(set(x['dataset'] for x in man))},
         'top_confusions':[[n,ds,a,b] for (ds,a,b),n in c.most_common(80)],'error_records':errs}
    json.dump(out,open(os.path.join(ROOT,'reports/BENCHMARK_V25_AUDIT.json'),'w'),ensure_ascii=False,indent=1)
    print('unique',len(man),'exact',ok,round(ok/len(man)*100,2),'%')
    for n,ds,a,b in out['top_confusions'][:25]: print(n,ds,repr(a),'->',repr(b))
