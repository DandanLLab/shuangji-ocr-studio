const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const m=JSON.parse(fs.readFileSync('reports/bench_manifest/manifest.json','utf8'))[0]; console.log(m);
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); p.on('pageerror',e=>console.log('ERR',String(e).slice(0,150)));
 await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:15000});
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 console.log('upload', m.image);
 await p.setInputFiles('#fileInput',m.image); await p.waitForTimeout(1500);
 console.log(JSON.stringify(await p.evaluate(()=>({d:window.__SJ_BENCH_DEBUG__(), o:document.getElementById('matchOutput').innerText.slice(0,80), s:document.getElementById('matchStatus').innerText.slice(0,60)}))).slice(0,600));
 await b.close();
})();
