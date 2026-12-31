const { chromium } = require('playwright');
const fs=require('fs');
(async()=>{
 const dir=process.argv[2]||'dataset/captcha_bench_random';
 const limit=parseInt(process.argv[3]||'0');
 let recs=fs.readFileSync(process.cwd()+'/'+dir+'/captcha.jsonl','utf8').trim().split('\n').map(JSON.parse);
 if(limit) recs=recs.slice(0,limit);
 if(process.argv[3]==='onepertype'){ const seen=new Set(); recs=recs.filter(r=>{ if(seen.has(r.type)) return false; seen.add(r.type); return true; }); }
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('http://127.0.0.1:8790/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(7000);
 const by={}; let total=0,exact=0,chars=0,ok=0,stringTotal=0;
 for(const r of recs){
  const exp=r.label;
  await p.setInputFiles('#fileInput', process.cwd()+'/'+r.image); await p.waitForTimeout(900);
  let txt=''; try{ txt=(await p.locator('#matchOutput .result-text').innerText()).trim(); }catch(e){ txt=''; }
  if(!txt){ try{ txt=(await p.locator('#matchOutput').innerText()).trim().split('\n')[0].trim(); }catch(e){} }
  const t=by[r.type]||(by[r.type]={n:0,exact:0,chars:0,ok:0});
  t.n++; chars+=exp.length; t.chars+=exp.length;
  if(txt===exp){ exact++; t.exact++; }
  // char-level if lengths match
  if(txt.length===exp.length){ stringTotal++; let c=0; for(let i=0;i<exp.length;i++) if(txt[i]===exp[i]) c++; ok+=c; t.ok+=c; }
  if(total<6) console.log(r.type,'期望',exp,'得到',txt);
  total++;
 }
 console.log('TOTAL', total, '整串', exact+'/'+total, (exact/total*100).toFixed(1)+'%');
 for(const [k,v] of Object.entries(by)) console.log(k, '整串', v.exact+'/'+v.n, (v.exact/v.n*100).toFixed(1)+'%', '字级(等长)', v.ok+'/'+v.chars);
 fs.writeFileSync('reports/captcha_random_browser.json', JSON.stringify({total,exact,by,errs},null,1));
 console.log('errs',errs.length); await b.close();
})();
