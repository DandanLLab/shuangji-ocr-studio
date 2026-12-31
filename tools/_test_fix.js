const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const m=JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8')).slice(0,6);
 m.push(...JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8')).filter(x=>x.id==='provided_icon_ni'||x.id==='provided_icon_hao.png'));
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8796/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:20000}); await p.waitForTimeout(300);
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 for(const it of m){
  const prev=await p.evaluate(()=>window.__SJ_BENCH_DEBUG__().id);
  await p.setInputFiles('#fileInput',it.image);
  for(let i=0;i<40;i++){ const id=await p.evaluate(()=>window.__SJ_BENCH_DEBUG__().id); if(id!==prev) break; await p.waitForTimeout(25); }
  await p.evaluate(()=>document.getElementById('matchOutput').textContent=''); await p.waitForTimeout(450);
  const out=await p.evaluate(()=>{const o=document.getElementById('matchOutput'); const rt=o.querySelector('.result-text'); return rt?rt.textContent.trim():o.innerText.split('\n')[0];});
  console.log(it.label,'→',JSON.stringify(out));
 }
 await b.close();
})();
