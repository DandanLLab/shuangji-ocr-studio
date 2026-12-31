import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
import fs from 'fs';
const [,, startArg='0', endArg='', outArg='', portArg='8795'] = process.argv;
const manifest = JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8')).filter(x=>x.dataset==='imported_ddddocr_teacher'||x.dataset==='imported_llm_synth');
const start=parseInt(startArg,10), end=endArg?parseInt(endArg,10):manifest.length;
const outFile=outArg||'reports/same_source/part.json'; fs.mkdirSync('reports/same_source',{recursive:true});
let records=[]; if(fs.existsSync(outFile)){ try{ records=JSON.parse(fs.readFileSync(outFile,'utf8')).records||[]; }catch(e){} }
const done=new Set(records.map(r=>r.dataset+'|'+r.id));
const browser=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const page=await browser.newPage(); await page.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true; window.__SJ_BENCH_DEBUG_FAST__=true;});
await page.goto(`http://127.0.0.1:${portArg}/%E9%9C%9C%E8%BF%B9.html`,{waitUntil:'load',timeout:60000});
await page.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:30000});
await page.waitForTimeout(300);
await page.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
let n=0; const t0=Date.now();
for(let i=start;i<end;i++){
  const it=manifest[i]; const key=it.dataset+'|'+it.id; if(done.has(key)) continue;
  const prev=await page.evaluate(()=>{try{return window.__SJ_BENCH_DEBUG__().id;}catch(e){return '';}});
  await page.setInputFiles('#fileInput',it.image);
  let feat=null, err='';
  for(let k=0;k<50;k++){
    const r=await page.evaluate(()=>{try{const d=window.__SJ_BENCH_DEBUG__(); return {id:d.id,pid:d.pid,feat:d.feat};}catch(e){return {id:'',feat:null,err:String(e)};}});
    if(r.id && r.id!==prev && r.pid===r.id){ feat=r.feat; break; }
    await page.waitForTimeout(20);
  }
  records.push({dataset:it.dataset,id:it.id,label:it.label,feat:feat,image:it.image});
  done.add(key); n++;
  if(n%10===0){ fs.writeFileSync(outFile,JSON.stringify({updated:new Date().toISOString(),records})); console.log('progress',start,end,records.length,'last',it.label,feat?'ok':'null',((Date.now()-t0)/1000).toFixed(0)+'s'); }
}
fs.writeFileSync(outFile,JSON.stringify({updated:new Date().toISOString(),records}));
console.log('DONE',start,end,'new',n,'total',records.length,'null',records.filter(r=>!r.feat).length);
await browser.close();
