#!/usr/bin/env python3
"""真实截图/用户素材 hold-out 与长文本回归汇总。"""
import json,glob,os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
recs=[]
for f in sorted(glob.glob(os.path.join(ROOT,'reports/honest_v25h/dedup_shard_*.json'))):
    recs+=json.load(open(f)).get('records',[])
seen={r['dataset']+'|'+r['id']:r for r in recs}; recs=list(seen.values())
def sub(ds): return [r for r in recs if r['dataset']==ds]
out={}
for ds in ['user_uploaded','provided_materials','builtin_seed','captcha_eval']:
    a=sub(ds); out[ds]={'n':len(a),'ok':sum(1 for r in a if r.get('got')==r.get('label')),'acc':(sum(1 for r in a if r.get('got')==r.get('label'))/len(a)) if a else None,'items':[{'label':r['label'],'got':r['got'],'ok':r.get('got')==r.get('label')} for r in a]}
# 长文本回归结果（若已生成）
for p in ['reports/long_text_bench2/results_v25.json','reports/long_text_bench2/results_all_v25.json']:
    fp=os.path.join(ROOT,p)
    if os.path.exists(fp):
        d=json.load(open(fp)); rs=d.get('records',[]); out[os.path.basename(p)]={'n':len(rs),'ok':sum(1 for r in rs if r.get('got')==r.get('label')),'items':[{'id':r.get('id'),'label':r.get('label'),'got':r.get('got'),'ms':r.get('ms'),'ok':r.get('got')==r.get('label')} for r in rs]}
out['note']='真实用户上传/提供素材共 10 张作为真实截图 hold-out；长文本图为字体渲染基准，不等同于拍照/手写真实场景；未伪造外部样本。'
json.dump(out,open(os.path.join(ROOT,'reports/HOLDOUT_V25.json'),'w'),ensure_ascii=False,indent=1)
print(json.dumps({k:(v if k=='note' else {'n':v.get('n'),'ok':v.get('ok'),'acc':v.get('acc')}) for k,v in out.items()},ensure_ascii=False,indent=1))
