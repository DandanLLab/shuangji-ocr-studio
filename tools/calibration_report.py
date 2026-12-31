#!/usr/bin/env python3
"""从带置信度的去重全量结果生成校准、覆盖率和拒识分析。"""
import json,glob,math,os,collections,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pat=sys.argv[1] if len(sys.argv)>1 else 'reports/honest_v25h/dedup_shard_*.json'
recs=[]
for f in sorted(glob.glob(os.path.join(ROOT,pat))):
    d=json.load(open(f)); recs+=d.get('records',[])
# dedup by dataset|id just in case
seen={}; 
for r in recs: seen[r['dataset']+'|'+r['id']]=r
recs=list(seen.values())
def ok(r): return r.get('got')==r.get('label')
def conf(r):
    c=r.get('conf') or {}
    v=c.get('min')
    if v is None: return 1.0 if ok(r) else 0.0
    try: return float(v)
    except: return 0.0
n=len(recs); exact=sum(1 for r in recs if ok(r))
bins=[0,0.2,0.4,0.6,0.8,0.9,0.95,0.99,1.0001]
tab=[]
for i in range(len(bins)-1):
    sub=[r for r in recs if bins[i]<=conf(r)<bins[i+1]]
    if sub: tab.append({'lo':bins[i],'hi':bins[i+1],'n':len(sub),'ok':sum(1 for r in sub if ok(r)),'acc':sum(1 for r in sub if ok(r))/len(sub),'conf':sum(conf(r) for r in sub)/len(sub)})
ece=sum(b['n']/n*abs(b['acc']-b['conf']) for b in tab) if n else 0
coverage=[]
for th in [0.0,0.4,0.5,0.6,0.7,0.8,0.9,0.95]:
    sel=[r for r in recs if conf(r)>=th]
    coverage.append({'threshold':th,'covered':len(sel),'coverage':len(sel)/n if n else 0,'acc':(sum(1 for r in sel if ok(r))/len(sel)) if sel else None,'errors':sum(1 for r in sel if not ok(r))})
errs=[{'dataset':r['dataset'],'label':r['label'],'got':r['got'],'min_conf':conf(r),'ms':r.get('ms')} for r in recs if not ok(r)]
out={'total':n,'exact':exact,'acc':exact/n if n else 0,'ece':ece,'bins':tab,'coverage':coverage,
     'low_conf_errors':[e for e in errs if e['min_conf']<0.6][:60],'high_conf_errors':[e for e in errs if e['min_conf']>=0.9][:60],
     'mean_ms':sum(r.get('ms',0) for r in recs)/max(1,n),'max_ms':max([r.get('ms',0) for r in recs] or [0])}
json.dump(out,open(os.path.join(ROOT,'reports/CALIBRATION_V25.json'),'w'),ensure_ascii=False,indent=1)
print('n',n,'acc',round(exact/n*100,2) if n else 0,'ece',round(ece,4))
for b in tab: print(f"{b['lo']:.2f}-{b['hi']:.2f} n={b['n']} acc={b['acc']:.3f} conf={b['conf']:.3f}")
for c in coverage: print('thr',c['threshold'],'cov',round(c['coverage']*100,1),'acc',None if c['acc'] is None else round(c['acc']*100,1),'err',c['errors'])
