const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); p.on('pageerror',e=>console.log('ERR',String(e).slice(0,200)));
 await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:15000}); await p.waitForTimeout(500);
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 for(const f of ['dataset/provided_materials/images/icon_ni.png','dataset/provided_materials/images/icon_hao.png']){
  await p.evaluate(()=>{document.getElementById('matchOutput').textContent='';});
  await p.setInputFiles('#fileInput',process.cwd()+'/'+f); await p.waitForTimeout(1200);
  const dbg=await p.evaluate(()=>window.__SJ_BENCH_DEBUG__());
  console.log(f.split('/').pop(),JSON.stringify(dbg));
 }
 await b.close();
})();
