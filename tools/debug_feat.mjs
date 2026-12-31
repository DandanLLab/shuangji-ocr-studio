import { createRequire } from 'module'; const require=createRequire(import.meta.url); import fs from 'fs';
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html',{waitUntil:'load',timeout:60000});
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}); await p.waitForTimeout(600);
await p.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
await p.setInputFiles('#fileInput','reports/long_text_bench2/images/santi_0.png'); await p.waitForTimeout(9000);
const out=await p.evaluate(()=>{const r={}; for(const i of [10,19,45,54]){const d=window.__SJ_BENCH_DEBUG__(i); r[i]={ch:d.best&&d.best.char,feat:d.feat,cell:d.cell};} return r;});
fs.writeFileSync('/tmp/feat.json',JSON.stringify(out)); await b.close();
