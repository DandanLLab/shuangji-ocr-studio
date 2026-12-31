import { createRequire } from 'module'; const require=createRequire(import.meta.url); import fs from 'fs';
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const [,, limitArg='120', outArg='reports/fullchain_quick_v21.json', portArg='8795']=process.argv;
const all=JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8'));
function len(s){return Array.from(s||'').length;}
const by={}; for(const x of all){const k=x.dataset+'|'+(x.kind||''); (by[k]||(by[k]=[])).push(x);}
const ds=Object.keys(by); const picked=[]; let k=0; const per=Math.max(1,parseInt(limitArg,10));
while(true){ let added=false; for(const d of ds){ if(k<by[d].length && picked.filter(x=>((x.dataset+'|'+(x.kind||''))===d)).length<per){ picked.push(by[d][k]); added=true; } } if(!added) break; k++; }
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await p.goto(`http://127.0.0.1:${portArg}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}); await p.waitForTimeout(800);
await p.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
const rec=[]; const t0=Date.now();
for(let i=0;i<picked.length;i++){
 const it=picked[i]; const prev=await p.evaluate(()=>{try{return window.__SJ_BENCH_DEBUG__().id||'';}catch(e){return '';}});
 await p.setInputFiles('#fileInput',it.image);
 for(let k=0;k<80;k++){ const d=await p.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id&&d.id!==prev&&d.pid===d.id)break; await p.waitForTimeout(25); }
 await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o)o.innerHTML='';});
 let txt='', empty=false; const s=Date.now();
 while(Date.now()-s<2500){ const r=await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(!o)return {t:'',typ:'empty'}; const rt=o.querySelector('.result-text'); if(rt){const v=(rt.textContent||'').trim(); return v?{t:v,typ:'text'}:{t:'',typ:'nomatch'};} const t=(o.innerText||o.textContent||'').trim(); if(!t)return {t:'',typ:'empty'}; if(t.startsWith('识别中')||t.startsWith('没有检测到')||t.startsWith('未检测到'))return {t:'',typ:'empty'}; return {t:t.split('\n')[0].trim(),typ:'text'};}); if(r.typ==='text'&&r.t){txt=r.t;break;} if(r.typ==='nomatch'){empty=true;break;} await p.waitForTimeout(30); }
 rec.push({...it,got:txt,ok:txt===it.label,ms:Date.now()-s});
 if((i+1)%20===0) fs.writeFileSync(outArg,JSON.stringify({partial:true,done:rec.length,total:picked.length,records:rec},null,1));
}
const sum={}; let ok=0;
for(const r of rec){const d=r.dataset||'unknown'; sum[d]||=( {n:0,ok:0}); sum[d].n++; if(r.ok){sum[d].ok++;ok++;}}
const out={updated:new Date().toISOString(),total:rec.length,exact:ok,acc:+(ok/rec.length).toFixed(4),by_dataset:sum,records:rec,elapsed_ms:Date.now()-t0};
fs.writeFileSync(outArg,JSON.stringify(out,null,1)); console.log('DONE',rec.length,'exact',ok,(ok/rec.length*100).toFixed(1)+'%',JSON.stringify(sum)); await b.close();
