import { createRequire } from 'module'; const require=createRequire(import.meta.url); const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright'); const fs=require('fs');
const [,, outArg='reports/captcha_full_v25.json', typeArg='all', portArg='8795']=process.argv;
let recs=fs.readFileSync('dataset/captcha/captcha.jsonl','utf8').trim().split('\n').map(JSON.parse);
if(typeArg!=='all') recs=recs.filter(r=>r.type===typeArg);
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await p.goto(`http://127.0.0.1:${portArg}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}).catch(()=>{}); await p.waitForTimeout(600);
await p.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
const out=[]; const t0=Date.now();
for(const it of recs){
 await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o)o.innerHTML='';});
 await p.setInputFiles('#fileInput',it.image);
 const s=Date.now(); let txt='', finalEmpty=false;
 while(Date.now()-s<5000){
  let r={t:'',typ:'empty'}; try{r=await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(!o)return {t:'',typ:'empty'}; const rt=o.querySelector('.result-text'); if(rt){const v=(rt.textContent||'').trim(); return v?{t:v,typ:'text'}:{t:'',typ:'nomatch'};} const t=(o.innerText||o.textContent||'').trim(); if(!t)return {t:'',typ:'empty'}; if(t.startsWith('识别中'))return {t:'',typ:'busy'}; if(t.startsWith('没有检测到')||t.startsWith('未检测到')||t.startsWith('没有匹配到'))return {t:'',typ:'nomatch'}; return {t:t.split('\n')[0].trim(),typ:'text'};});}catch(e){}
  if(r.typ==='nomatch'){finalEmpty=true;break;}
  if(r.typ==='text'&&r.t){txt=r.t;break;}
  await p.waitForTimeout(20);
 }
 const dbg=await p.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {slices:x&&x.slices,cells:x&&x.cells&&x.cells.map(c=>[c.x,c.w])};}catch(e){return {};}});
 const ok=Array.from(txt).join('')===Array.from(it.label).join('');
 out.push({id:it.id,type:it.type,label:it.label,got:txt,ok,slices:dbg.slices,ms:Date.now()-s});
}
const types={}; let exact=0; for(const r of out){const t=types[r.type]||(types[r.type]={n:0,exact:0}); t.n++; if(r.ok){t.exact++;exact++;}}
fs.writeFileSync(outArg,JSON.stringify({updated:new Date().toISOString(),total:out.length,exact,acc:exact/out.length,types,records:out,errs},null,1));
console.log('DONE',out.length,exact,(exact/out.length*100).toFixed(1)+'%',JSON.stringify(types)); await b.close();
