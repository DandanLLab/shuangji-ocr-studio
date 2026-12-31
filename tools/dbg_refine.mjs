import { createRequire } from 'module'; const require=createRequire(import.meta.url);
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const imgs=process.argv.slice(2);
const port=8795;
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); p.on('pageerror',e=>console.log('PAGEERR',String(e)));
await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await p.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:60000}).catch(()=>{});
await p.waitForTimeout(800);
const cfgOverride=process.env.REFINE_CFG?JSON.parse(process.env.REFINE_CFG):null;
await p.evaluate((ov)=>{window.__SJ_BENCH_DEBUG_FAST__=true; try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0; if(ov){ for(const k of Object.keys(ov)){ if(k==='feature') Object.assign(window.__SHUANGJI_CONFIG__.frontend.feature,ov[k]); else window.__SHUANGJI_CONFIG__.frontend[k]=ov[k]; } }}catch(e){}}, cfgOverride);
if(cfgOverride) console.log('cfg now', await p.evaluate(()=>({n:window.__SHUANGJI_CONFIG__&&window.__SHUANGJI_CONFIG__.frontend.refineCandidateCount,feat:window.__SHUANGJI_CONFIG__&&window.__SHUANGJI_CONFIG__.frontend.feature})));
for(const img of imgs){
  const prev=await p.evaluate(()=>{try{return window.__SJ_BENCH_DEBUG__().id||'';}catch(e){return '';}});
  await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o)o.innerHTML='';});
  await p.setInputFiles('#fileInput',img);
  for(let k=0;k<300;k++){const d=await p.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id&&d.id!==prev&&d.pid===d.id) break; await p.waitForTimeout(15);}
  for(let k=0;k<200;k++){ const t=await p.evaluate(()=>{const o=document.getElementById('matchOutput'); const rt=o&&o.querySelector('.result-text'); return rt?(rt.textContent||'').trim():'';}); if(t) break; await p.waitForTimeout(25); }
  await p.waitForTimeout(100);
  const info=await p.evaluate(()=>{
    const last=window.__SJ_LAST_RECOGNITION_DATA__; const r=(last.results||[])[0]||{}; const dbg=window.__SJ_BENCH_DEBUG__();
    return {text:(last.results||[]).map(x=>x.best&&x.best.item&&x.best.item.s&&x.best.item.s.label).join(''), chars:last.slices&&last.slices.length,
      top:r.best&&r.best.candidates?r.best.candidates.map(c=>({c:c.char,s:+c.score.toFixed(4)})):null,
      resultScore:r.score&&+r.score.toFixed(4), refine:window.__SJ_LAST_REFINE_DEBUG__, grid:dbg.feat?Array.from(dbg.feat):null, debugFeatSum:dbg.feat?dbg.feat.reduce((a,v)=>a+Math.abs(v),0).toFixed(2):null, cell:dbg.cell, slicesN:dbg.slices, dbgBest:dbg.best, model:window.__SHUANGJI_ONE_BIG_MODEL__&&window.__SHUANGJI_ONE_BIG_MODEL__.name};
  });
  console.log(img.split('/').pop(), JSON.stringify(info));
}
await b.close();
