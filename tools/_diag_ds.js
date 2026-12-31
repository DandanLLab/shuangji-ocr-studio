const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const M=JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8')).filter(x=>x.dataset==='imported_ddddocr_teacher').slice(0,8);
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8799/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:20000}); await p.waitForTimeout(300);
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 for(const it of M){
  const prev=await p.evaluate(()=>window.__SJ_BENCH_DEBUG__().id);
  await p.setInputFiles('#fileInput',it.image);
  for(let i=0;i<50;i++){ const id=await p.evaluate(()=>window.__SJ_BENCH_DEBUG__().id); if(id!==prev) break; await p.waitForTimeout(25); }
  await p.evaluate(()=>document.getElementById('matchOutput').textContent=''); await p.waitForTimeout(500);
  const d=await p.evaluate(()=>{const z=window.__SJ_BENCH_DEBUG__(); const o=document.getElementById('matchOutput'); const rt=o.querySelector('.result-text'); return {dbg:z,out:rt?rt.textContent.trim():o.innerText.slice(0,40)};});
  console.log(it.label,JSON.stringify({out:d.out,stat:d.dbg&&d.dbg.stat,best:d.dbg&&d.dbg.best&&d.dbg.best.char,score:d.dbg&&d.dbg.best&&d.dbg.best.score,slices:d.dbg&&d.dbg.slices,cell:d.dbg&&d.dbg.cell,w:d.dbg&&d.dbg.w}));
 }
 await b.close();
})();
