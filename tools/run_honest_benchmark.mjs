import { createRequire } from 'module';
const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require(process.env.PLAYWRIGHT_MODULE || '/opt/vm/preinstall/npm-global/lib/node_modules/playwright')); }
catch (e) { ({ chromium } = require('playwright')); }
import fs from 'fs';
const [,, startArg='0', endArg='', outArg='', portArg='8795', manifestArg='reports/bench_manifest/manifest.json'] = process.argv;
const manifest = JSON.parse(fs.readFileSync(manifestArg,'utf8'));
const start = parseInt(startArg,10); const end = endArg ? parseInt(endArg,10) : manifest.length;
const outFile = outArg || 'reports/honest/shard.json';
const port = portArg;
let done = {}; let prevRecords = [];
const recKey = r => r.dataset+'|'+(r.id||'')+'|'+(r.image||'');
if (fs.existsSync(outFile)) { try { const prev = JSON.parse(fs.readFileSync(outFile,'utf8')); prevRecords = prev.records||[]; prevRecords.forEach(r=>done[recKey(r)]=r); console.log('resume', Object.keys(done).length); } catch(e){} }
const launchOpts = { headless:true, args:['--no-sandbox','--disable-gpu'] };
if (fs.existsSync('/usr/local/bin/chromium')) launchOpts.executablePath = '/usr/local/bin/chromium';
const browser = await chromium.launch(launchOpts);
const page = await browser.newPage();
const pageErrors=[]; page.on('pageerror',e=>pageErrors.push(String(e)));
await page.addInitScript(()=>{ window.__SHUANGJI_BENCH_HONEST__ = true; });
const __quantId = process.env.SJ_QUANT_ID || '';
await page.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html` + (__quantId ? `?quant=${encodeURIComponent(__quantId)}` : ''), { waitUntil:'load', timeout:60000 });
await page.waitForFunction(()=>{ const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('专家模型'); }, null, { timeout:30000 }).catch(()=>{});
await page.waitForTimeout(1500);
await page.evaluate(()=>{ try{ window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs = 0; }catch(e){} });
const modelInfo = await page.evaluate(()=>({ status:(document.getElementById('modelStatus')||{}).textContent||'', configDelay:window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs, honest:window.__SHUANGJI_BENCH_HONEST__, quant:(window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || 'raw' }));
console.log('modelInfo', JSON.stringify(modelInfo).slice(0,260));
const records = [];
const mergeRecords = (cur, prev) => { const map = new Map(); for (const r of prev) map.set(recKey(r), r); for (const r of cur) map.set(recKey(r), r); return Array.from(map.values()); };
let n=0; const t0=Date.now();
for (let i=start;i<end;i++){
  const item = manifest[i]; const key = recKey(item);
  if (done[key]) { records.push(done[key]); continue; }
  let prevId = await page.evaluate(()=>{ try{ const d=window.__SJ_BENCH_DEBUG__&&window.__SJ_BENCH_DEBUG__(); return d ? d.id : ''; }catch(e){ return ''; } });
  await page.setInputFiles('#fileInput', item.image);
  let s0=Date.now();
  while (Date.now()-s0 < 2000){
    const nid = await page.evaluate(()=>{ try{ const d=window.__SJ_BENCH_DEBUG__&&window.__SJ_BENCH_DEBUG__(); return d ? d.id : ''; }catch(e){ return ''; } });
    if (nid && nid !== prevId) break;
    await page.waitForTimeout(15);
  }
  await page.evaluate(()=>{ const o=document.getElementById('matchOutput'); if(o){ o.textContent=''; } });
  const s=Date.now(); let txt='', last='', stable=0, timedOut=false, finalEmpty=false;
  while (Date.now()-s < 5000){
    let res={t:'',typ:'empty'};
    try { res = await page.evaluate(()=>{ const o=document.getElementById('matchOutput'); if(!o) return {t:'',typ:'empty'}; const rt=o.querySelector('.result-text'); if(rt){ const rtTxt=(rt.textContent||'').trim(); return rtTxt ? {t:rtTxt,typ:'text'} : {t:'',typ:'nomatch'}; } const t=(o.innerText||o.textContent||'').trim(); if(!t) return {t:'',typ:'empty'}; if(t.startsWith('识别结果会显示')||t.startsWith('识别中')) return {t:'',typ:'busy'}; if(t.startsWith('没有匹配到')||t.startsWith('当前图片没有')) return {t:'',typ:'nomatch'}; return {t:t.split('\n')[0].trim(),typ:'text'}; }); } catch(e) { res={t:'',typ:'empty'}; }
    if (res.typ==='nomatch'){ txt=''; finalEmpty=true; break; }
    if (res.typ==='busy' || res.typ==='empty'){ await page.waitForTimeout(30); continue; }
    txt = res.t;
    if (txt && txt === last) { stable++; if (stable>=2) break; } else { stable=0; last=txt; }
    await page.waitForTimeout(25);
  }
  if (!txt && !finalEmpty) timedOut = true;
  const rec = { ...item, got: txt, ms: Date.now()-s, timeout: timedOut };
  records.push(rec); done[key]=rec; n++;
  if (n%25===0){ fs.writeFileSync(outFile, JSON.stringify({ start, end, updated:new Date().toISOString(), records: mergeRecords(records, prevRecords), pageErrors, quant: modelInfo.quant || __quantId || 'raw' }, null, 1)); console.log(`[${start}-${end}] ${n}/${end-start} elapsed ${((Date.now()-t0)/1000).toFixed(0)}s last ${item.dataset} ${item.label}→${txt}`); }
}
fs.writeFileSync(outFile, JSON.stringify({ start, end, updated:new Date().toISOString(), records: mergeRecords(records, prevRecords), pageErrors, quant: modelInfo.quant || __quantId || 'raw' }, null, 1));
console.log(`DONE [${start}-${end}] n=${records.length} elapsed ${((Date.now()-t0)/1000).toFixed(0)}s errors=${pageErrors.length}`);
await browser.close();
