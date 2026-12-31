import { createRequire } from 'module'; const require=createRequire(import.meta.url); import fs from 'fs';
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const [,, startArg='0', endArg='', outArg='', portArg='8795', manifestArg='reports/bench_manifest/manifest_v25_final.json']=process.argv;
const manifest=JSON.parse(fs.readFileSync(manifestArg,'utf8'));
const start=parseInt(startArg,10), end=endArg?parseInt(endArg,10):manifest.length, port=portArg;
const outFile=outArg||'reports/honest_v22_shard.json'; let done={};
if(fs.existsSync(outFile)){try{const p=JSON.parse(fs.readFileSync(outFile,'utf8'));(p.records||[]).forEach(r=>done[r.dataset+'|'+r.id]=r);console.log('resume',Object.keys(done).length);}catch(e){}}
const browser=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const page=await browser.newPage(); const pageErrors=[]; page.on('pageerror',e=>pageErrors.push(String(e)));
await page.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await page.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await page.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}).catch(()=>{});
await page.waitForTimeout(600);
await page.evaluate(()=>{window.__SJ_BENCH_DEBUG_FAST__=true; try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
const records=[]; let n=0; const t0=Date.now();
for(let i=start;i<end;i++){
 const item=manifest[i], key=item.dataset+'|'+item.id; if(done[key]){records.push(done[key]); continue;}
 const prevId=await page.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return x&&x.id||'';}catch(e){return '';}});
 await page.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o){o.innerHTML='';}});
 await page.setInputFiles('#fileInput',item.image);
 for(let k=0;k<200;k++){ const d=await page.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id && d.id!==prevId && d.pid===d.id) break; await page.waitForTimeout(15); }
 // 图片确实切换并处理完成后清掉加载窗口里旧任务可能回写的输出，避免把上一张图结果算到当前图
 await page.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o){o.innerHTML='';}});
 const s=Date.now(); let txt='', last='', stable=0, timedOut=false, finalEmpty=false;
 while(Date.now()-s<6000){
  let res={t:'',typ:'empty'};
  try{res=await page.evaluate(()=>{const o=document.getElementById('matchOutput'); if(!o)return {t:'',typ:'empty'}; const rt=o.querySelector('.result-text'); if(rt){const v=(rt.textContent||'').trim(); return v?{t:v,typ:'text'}:{t:'',typ:'nomatch'};} const t=(o.innerText||o.textContent||'').trim(); if(!t)return {t:'',typ:'empty'}; if(t.startsWith('识别中')||t.startsWith('识别结果会显示'))return {t:'',typ:'busy'}; if(t.startsWith('没有检测到')||t.startsWith('没有匹配到')||t.startsWith('未检测到')||t.startsWith('当前图片没有'))return {t:'',typ:'nomatch'}; return {t:t.split('\n')[0].trim(),typ:'text'};});}catch(e){}
  if(res.typ==='nomatch'){txt='';finalEmpty=true;break;}
  if(res.typ==='text'&&res.t){ if(res.t===last){stable++; if(stable>=2){txt=res.t;break;}} else {stable=0;last=res.t;} }
  await page.waitForTimeout(20);
 }
 if(!txt&&!finalEmpty)timedOut=false; // empty result can be genuine; mark only if never saw nomatch and timeout? keep false to avoid noise
 let conf={min:null,avg:null,count:0,decisions:[]};
 try{ conf=await page.evaluate(()=>{const lr=window.__SJ_LAST_RECOGNITION_DATA__; if(!lr||!lr.results||!lr.results.length)return {min:null,avg:null,count:0,decisions:[]}; const sc=lr.results.map(r=>Number(r.score)||0); return {min:Math.min(...sc),avg:sc.reduce((a,b)=>a+b,0)/sc.length,count:sc.length,decisions:lr.results.map(r=>r.decisionRule||'')};});}catch(e){}
 const rec={...item,got:txt,ms:Date.now()-s,timeout:timedOut,conf}; records.push(rec); done[key]=rec; n++;
 if(n%50===0){fs.writeFileSync(outFile,JSON.stringify({start,end,updated:new Date().toISOString(),records,pageErrors},null,1)); console.log(`[${start}-${end}] ${n}/${end-start} ${((Date.now()-t0)/1000).toFixed(0)}s`);}
}
fs.writeFileSync(outFile,JSON.stringify({start,end,updated:new Date().toISOString(),records,pageErrors},null,1));
console.log(`DONE [${start}-${end}] n=${records.length} ${((Date.now()-t0)/1000).toFixed(0)}s`); await browser.close();
