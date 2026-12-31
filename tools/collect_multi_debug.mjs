// 用 __SJ_BENCH_DEBUG__ 逐切片读取当前样本的真实 400 维特征与逐切片 top 候选（不依赖可能过期的 __SJ_LAST_RECOGNITION_DATA__）
import { createRequire } from 'module'; const require=createRequire(import.meta.url); import fs from 'fs';
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const manifest=JSON.parse(fs.readFileSync('reports/bench_manifest/manifest_v25_final.json','utf8'));
const outArg='reports/dataset_bank_features/multi_debug.json'; const port=8795;
const browser=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const page=await browser.newPage();
await page.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await page.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await page.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:60000}).catch(()=>{});
await page.waitForTimeout(600);
await page.evaluate(()=>{window.__SJ_BENCH_DEBUG_FAST__=true; try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
const records=[]; const t0=Date.now();
for(let i=0;i<manifest.length;i++){
  const item=manifest[i]; const chars=Array.from(String(item.label||'')); if(chars.length<2) continue;
  const prev=await page.evaluate(()=>{try{return window.__SJ_BENCH_DEBUG__().id||'';}catch(e){return '';}});
  await page.setInputFiles('#fileInput',item.image);
  let ok=false;
  for(let k=0;k<300;k++){ const d=await page.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id&&d.id!==prev&&d.pid===d.id){ok=true;break;} await page.waitForTimeout(15); }
  if(!ok) await page.waitForTimeout(120);
  const got=await page.evaluate(()=>{
    try{
      const dbg=window.__SJ_BENCH_DEBUG__; const head=dbg(); const n=head.slices||0; const slices=[];
      for(let j=0;j<n;j++){ const d=dbg(j); let feat=null; if(d&&d.feat&&d.feat.length>=400){ feat=Array.from(d.feat,v=>Math.max(0,Math.min(255,Math.round(v*2048)))); }
        slices.push({feat, cell:d&&d.cell}); }
      return {slices, w:head.w, h:head.h};
    }catch(e){return {err:String(e)};}
  });
  records.push({dataset:item.dataset,id:item.id,label:item.label,kind:item.kind,nSlices:got.slices?got.slices.length:0,slices:got.slices||[],err:got.err});
  if(records.length%25===0){ fs.writeFileSync(outArg,JSON.stringify({updated:new Date().toISOString(),records})); console.log('multi',records.length,((Date.now()-t0)/1000).toFixed(0)+'s'); }
}
fs.writeFileSync(outArg,JSON.stringify({updated:new Date().toISOString(),records}));
console.log('DONE multi',records.length,((Date.now()-t0)/1000).toFixed(0)+'s'); await browser.close();
