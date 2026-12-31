import { createRequire } from 'module'; const require=createRequire(import.meta.url);
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const img=process.argv[2]; const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html',{waitUntil:'load',timeout:60000});
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'),null,{timeout:30000}); await p.waitForTimeout(600);
await p.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
await p.setInputFiles('#fileInput',img); await p.waitForFunction(()=>{try{const d=window.__SJ_BENCH_DEBUG__();return !!(d&&d.slices&&d.slices>10);}catch(e){return false;}},null,{timeout:25000}); await p.waitForTimeout(200);;
const out=await p.evaluate(()=>{const r=[]; for(let i=0;i<70;i++){const d=window.__SJ_BENCH_DEBUG__(i); if(!d||!d.slices||i>=d.slices) break; r.push({i,ch:d.best&&d.best.char,cands:d.best&&(d.best.cands||[]).slice(0,6).map(c=>c.char+':'+c.score)});} return r;});
for(const x of out) console.log(JSON.stringify(x)); await b.close();
