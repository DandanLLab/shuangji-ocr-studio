const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const ds=process.argv[2]; const off=parseInt(process.argv[3]||'0'); const lim=parseInt(process.argv[4]||'30');
 const recs=fs.readFileSync(`dataset/${ds}/dataset.jsonl`,'utf8').trim().split('\n').map(JSON.parse).slice(off,off+lim);
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); await p.goto('http://127.0.0.1:8784/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(7000);
 await p.evaluate(()=>{ try{ window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=1; }catch(e){} });
 let ok=0, n=0; const fails=[]; const t0=Date.now();
 for(const r of recs){
  const exp=(r.label||r.text||'').trim(); if(!exp) continue;
  const f=`dataset/${ds}/${r.crop||r.image}`;
  await p.setInputFiles('#fileInput', process.cwd()+'/'+f);
  await p.waitForTimeout(450);
  let txt=''; try{ txt=(await p.locator('#matchOutput .result-text').innerText()).trim(); }catch(e){}
  n++; if(txt===exp) ok++; else if(fails.length<15) fails.push(exp+'→'+txt);
 }
 console.log(ds, `n=${n} top1=${ok}/${n} (${(ok/n*100).toFixed(1)}%)`, 'sec', ((Date.now()-t0)/1000).toFixed(1), 'fails:', fails.join(' '));
 await b.close();
})();
