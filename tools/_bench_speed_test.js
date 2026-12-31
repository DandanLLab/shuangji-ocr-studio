const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const recs=fs.readFileSync('dataset/provided_materials/dataset.jsonl','utf8').trim().split('\n').map(JSON.parse);
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); await p.goto('http://127.0.0.1:8782/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(6500);
 const info=await p.evaluate(()=>({status:document.getElementById('modelStatus').innerText.slice(0,150), ds:(window.__SHUANGJI_BUILTIN_DATASETS__||[]).length})); console.log(info);
 await p.evaluate(()=>{ try{ window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0; }catch(e){} });
 let t0=Date.now();
 for(const r of recs){
  const f=r.image;
  let old=''; try{ old=(await p.locator('#matchOutput .result-text').innerText()).trim(); }catch(e){}
  await p.setInputFiles('#fileInput', process.cwd()+'/'+f);
  const start=Date.now(); let last='', stable=0, txt='';
  while(Date.now()-start<2500){
   try{ txt=(await p.locator('#matchOutput .result-text').innerText()).trim(); }catch(e){ txt=''; }
   if(txt && txt===last) stable++; else { stable=0; last=txt; }
   if(stable>=2 && txt && txt!==old) break;
   await p.waitForTimeout(40);
  }
  console.log(r.label, '→', txt, (Date.now()-start)+'ms');
 }
 console.log('total', Date.now()-t0);
 await b.close();
})();
