const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
 await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(6500);
 await p.evaluate(()=>{try{window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0;}catch(e){}});
 for(const f of ['dataset/provided_materials/images/icon_ni.png','dataset/provided_materials/images/icon_hao.png','reports/user_assets/pThqKPRUqV.png','reports/user_assets/BmGu6R6R8A.png']){
  await p.evaluate(()=>{document.getElementById('matchOutput').textContent='';});
  await p.setInputFiles('#fileInput',process.cwd()+'/'+f);
  let txt=''; for(let i=0;i<40;i++){ await p.waitForTimeout(100); try{txt=(await p.locator('#matchOutput .result-text').innerText()).trim();}catch(e){} if(txt) break; }
  let meta=''; try{meta=(await p.locator('#matchOutput .result-meta').innerText()).trim();}catch(e){}
  console.log(f.split('/').pop(),'→',txt,'|',meta.slice(0,90));
 }
 await b.close();
})();
