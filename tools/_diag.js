const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); p.on('pageerror',e=>console.log('ERR',String(e).slice(0,150)));
 await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html'); await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型');},null,{timeout:15000}); await p.waitForTimeout(500);
 await p.evaluate(()=>{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;});
 for(const f of ['dataset/provided_materials/images/icon_ni.png','dataset/provided_materials/images/icon_hao.png','reports/user_assets/pThqKPRUqV.png','reports/user_assets/BmGu6R6R8A.png']){
  await p.evaluate(()=>{document.getElementById('matchOutput').textContent='';});
  await p.setInputFiles('#fileInput',process.cwd()+'/'+f); await p.waitForTimeout(900);
  let txt='',st=''; for(let i=0;i<25;i++){ await p.waitForTimeout(120); const r=await p.evaluate(()=>({t:document.getElementById('matchOutput').innerText.trim(),s:document.getElementById('matchStatus').innerText.trim(),w:document.getElementById('sourceCanvas').width,h:document.getElementById('sourceCanvas').height})); if(r.t && !r.t.startsWith('识别结果会显示') && !r.t.startsWith('识别中')){txt=r.t+' '+r.w+'x'+r.h;st=r.s;break;} }
  console.log(f.split('/').pop(),'→',JSON.stringify(txt.slice(0,50)),'|',st.slice(0,50));
 }
 await b.close();
})();
