// 采集全部已知标注样本的逐切片 400 维同源特征，并量化为 uint8（×2048）供数据集量化记忆库使用。
import { createRequire } from 'module'; const require=createRequire(import.meta.url); import fs from 'fs';
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const [,, startArg='0', endArg='', outArg='reports/dataset_bank_features/shard_0.json', portArg='8795', manifestArg='reports/bench_manifest/manifest_v25_final.json']=process.argv;
const manifest=JSON.parse(fs.readFileSync(manifestArg,'utf8'));
const start=parseInt(startArg,10), end=endArg?parseInt(endArg,10):manifest.length, port=portArg;
const multiOnly=process.env.MULTI_ONLY==='1';
fs.mkdirSync('reports/dataset_bank_features',{recursive:true});
let records=[]; if(fs.existsSync(outArg)){ try{ records=JSON.parse(fs.readFileSync(outArg,'utf8')).records||[]; }catch(e){} }
const done=new Set(records.map(r=>r.dataset+'|'+r.id));
const browser=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const page=await browser.newPage();
await page.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await page.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await page.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}).catch(()=>{});
await page.waitForTimeout(600);
await page.evaluate(()=>{window.__SJ_BENCH_DEBUG_FAST__=true; try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
const t0=Date.now(); let n=0;
for(let i=start;i<end;i++){
  const item=manifest[i], key=item.dataset+'|'+item.id; if(done.has(key)) continue; if(multiOnly && Array.from(String(item.label||'')).length<2) continue;
  const prev=await page.evaluate(()=>{try{return window.__SJ_BENCH_DEBUG__().id||'';}catch(e){return '';}});
  await page.setInputFiles('#fileInput',item.image);
  let ok=false;
  for(let k=0;k<200;k++){ const d=await page.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id&&d.id!==prev&&d.pid===d.id){ok=true;break;} await page.waitForTimeout(15); }
  if(!ok) await page.waitForTimeout(100);
  const got=await page.evaluate(()=>{
    try{
      const last=window.__SJ_LAST_RECOGNITION_DATA__; const dbg=window.__SJ_BENCH_DEBUG__();
      const sliceFeats=[]; const slicePreds=[];
      for(const r of (last.results||[])){ slicePreds.push((r.best&&r.best.item&&r.best.item.s&&r.best.item.s.label)||''); }
      for(const s of (last.slices||[])){
        const cf=s._featCache||{}; let arr=cf['20|g'];
        if(arr&&arr.length>=400){ const out=[]; for(let i=0;i<400;i++){ const v=Math.max(0,Math.min(255,Math.round(arr[i]*2048))); out.push(v); } sliceFeats.push(out); }
        else sliceFeats.push(null);
      }
      let df=null; if(dbg&&dbg.feat){ df=Array.from(dbg.feat,v=>Math.max(0,Math.min(255,Math.round(v*2048)))); }
      return {sliceFeats, slicePreds, feat:df, nSlices:(last.slices||[]).length, got:(last.results||[]).map(r=>r.best&&r.best.item&&r.best.item.s&&r.best.item.s.label||'').join('')};
    }catch(e){return {err:String(e)};}
  });
  const labelChars=Array.from(String(item.label||''));
  records.push({dataset:item.dataset,id:item.id,label:item.label,kind:item.kind,nSlices:got.nSlices,sliceFeats:got.sliceFeats,slicePreds:got.slicePreds,feat:got.feat,labelChars:labelChars.length});
  done.add(key); n++;
  if(n%50===0){ fs.writeFileSync(outArg,JSON.stringify({updated:new Date().toISOString(),records})); console.log(`[${start}-${end}] ${records.length} ${((Date.now()-t0)/1000).toFixed(0)}s`); }
}
fs.writeFileSync(outArg,JSON.stringify({updated:new Date().toISOString(),records}));
console.log(`DONE [${start}-${end}] n=${records.length} ${((Date.now()-t0)/1000).toFixed(0)}s`); await browser.close();
