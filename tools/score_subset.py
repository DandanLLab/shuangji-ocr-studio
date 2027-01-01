#!/usr/bin/env python3
import json,sys,importlib.util,os
spec=importlib.util.spec_from_file_location('s','tools/summarize_honest_benchmark.py'); S=importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
files=sys.argv[1:-1]; out=sys.argv[-1] if sys.argv[-1].endswith('.json') else None
sub=json.load(open('reports/bench_subset192.json')); by={}
for f in files:
    d=json.load(open(f)); 
    for r in d.get('records',[]): by[r['dataset']+'|'+(r.get('id') or '')+'|'+(r.get('image') or '')]=r
tot={'n':0,'exact':0,'norm':0,'char_ok':0,'char_n':0,'single_n':0,'single_exact':0}; ds={}; fails=[]
for it in sub:
    r=by.get(it['dataset']+'|'+(it.get('id') or '')+'|'+(it.get('image') or ''))
    if not r: continue
    exp=(it.get('label') or '').strip()
    if not exp: continue
    got=(r.get('got') or '').strip()
    s=ds.setdefault(it['dataset'],{'n':0,'exact':0,'norm':0,'char_ok':0,'char_n':0,'single_n':0,'single_exact':0})
    strict=exp==got; nrm=S.norm(exp)==S.norm(got); co,cn=S.char_level(exp,got)
    for d in (tot,s):
        d['n']+=1; d['exact']+=int(strict); d['norm']+=int(nrm); d['char_ok']+=co; d['char_n']+=cn
        if len(exp)==1: d['single_n']+=1; d['single_exact']+=int(strict)
    if not nrm: fails.append({'ds':it['dataset'],'id':it['id'],'exp':exp,'got':got})
res={'total':tot,'rates':{'exact':round(100*tot['exact']/max(1,tot['n']),2),'norm':round(100*tot['norm']/max(1,tot['n']),2),'char':round(100*tot['char_ok']/max(1,tot['char_n']),2),'single':round(100*tot['single_exact']/max(1,tot['single_n']),2)},'datasets':{k:{**v,'exact_rate':round(100*v['exact']/max(1,v['n']),2),'norm_rate':round(100*v['norm']/max(1,v['n']),2)} for k,v in ds.items()},'fails':fails}
if out: json.dump(res,open(out,'w'),ensure_ascii=False,indent=1)
print(json.dumps({'rates':res['rates'],'n':tot['n'],'datasets':{k:(v['exact'],v['norm'],v['n']) for k,v in res['datasets'].items()},'fails':len(fails)},ensure_ascii=False))
