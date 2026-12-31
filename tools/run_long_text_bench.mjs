import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
import fs from 'fs';
const [,, manifestArg='reports/long_text_bench/manifest.json', outArg='reports/long_text_bench/results.json', portArg='8795'] = process.argv;
const manifest = JSON.parse(fs.readFileSync(manifestArg,'utf8'));
const browser = await chromium.launch({ headless:true, executablePath:'/usr/local/bin/chromium', args:['--no-sandbox','--disable-gpu'] });
const page = await browser.newPage();
await page.goto(`http://127.0.0.1:${portArg}/%E9%9C%9C%E8%BF%B9.html`, { waitUntil:'load', timeout:60000 });
await page.waitForFunction(()=>{ const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型'); }, null, { timeout:30000 });
await page.waitForTimeout(800);
await page.evaluate(()=>{ try{ window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs=0; }catch(e){} });
const records=[];
for (const item of manifest){
  const prev=await page.evaluate(()=>{ try{ return window.__SJ_BENCH_DEBUG__().id || ''; }catch(e){ return ''; } });
  await page.setInputFiles('#fileInput', item.image);
  for(let k=0;k<80;k++){ const d=await page.evaluate(()=>{ try{ const x=window.__SJ_BENCH_DEBUG__(); return {id:x&&x.id,pid:x&&x.pid}; }catch(e){ return {}; } }); if(d.id && d.id!==prev && d.pid===d.id) break; await page.waitForTimeout(30); }
  await page.evaluate(()=>{ const o=document.getElementById('matchOutput'); if(o){ o.innerHTML=''; } });
  let txt='', finalEmpty=false; const s=Date.now();
  while(Date.now()-s<15000){
    const res=await page.evaluate(()=>{ const o=document.getElementById('matchOutput'); if(!o) return {t:'',typ:'empty'}; const rt=o.querySelector('.result-text'); if(rt){ const v=(rt.textContent||'').trim(); return v?{t:v,typ:'text'}:{t:'',typ:'nomatch'}; } const t=(o.innerText||o.textContent||'').trim(); if(!t) return {t:'',typ:'empty'}; if(t.startsWith('识别中')||t.startsWith('没有检测到')) return {t:'',typ:'busy'}; if(t.startsWith('未检测到码点')||t.startsWith('当前图片没有')) return {t:'',typ:'nomatch'}; return {t:t.split('\n')[0].trim(),typ:'text'}; });
    if(res.typ==='nomatch'){ txt=''; finalEmpty=true; break; }
    if(res.typ==='text' && res.t){ txt=res.t; break; }
    await page.waitForTimeout(40);
  }
  records.push({...item, got:txt, ms:Date.now()-s});
  console.log(`${records.length}/${manifest.length} ${item.id} ${item.label.slice(0,8)}→${txt.slice(0,8)}`);
  if(records.length%4===0) fs.writeFileSync(outArg, JSON.stringify({updated:new Date().toISOString(), partial:true, records}, null, 1));
}
fs.writeFileSync(outArg, JSON.stringify({updated:new Date().toISOString(), honest_default: await page.evaluate(()=>window.__SHUANGJI_CONFIG__?.frontend?.honestMode), records}, null, 1));
console.log('DONE', records.length);
await browser.close();
