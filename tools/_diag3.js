const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); p.on('pageerror',e=>console.log('ERR',String(e).slice(0,150)));
 await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:15000}); await p.waitForTimeout(400);
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 console.log('upload'); await p.setInputFiles('#fileInput',process.cwd()+'/dataset/provided_materials/images/chat_greeting.png'); console.log('uploaded');
 for(let i=0;i<12;i++){ await p.waitForTimeout(300); const r=await p.evaluate(()=>({t:document.getElementById('matchOutput').innerText.trim().slice(0,60),s:document.getElementById('matchStatus').innerText.trim().slice(0,50),n:(window.__SJ_BENCH_DEBUG__()||{}).name})); console.log(i,JSON.stringify(r)); }
 await b.close();
})();
