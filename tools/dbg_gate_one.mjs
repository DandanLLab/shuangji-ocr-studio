import fs from 'fs'; import { createRequire } from 'module'; const require = createRequire(import.meta.url);
const { chromium } = require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const img = process.argv[2]; const port = process.argv[3] || '8796';
const b = await chromium.launch({ headless:true, executablePath: fs.existsSync('/usr/local/bin/chromium') ? '/usr/local/bin/chromium' : undefined, args:['--no-sandbox','--disable-gpu'] });
const p = await b.newPage();
await p.addInitScript(()=>{ window.__SHUANGJI_BENCH_HONEST__ = true; });
await p.goto(`http://127.0.0.1:${port}/%E9%9C%9C%E8%BF%B9.html`, { waitUntil:'load' });
await p.waitForFunction(()=>((document.getElementById('modelStatus')||{}).textContent||'').includes('专家模型'), null, {timeout:30000}).catch(()=>{});
await p.waitForTimeout(1200);
await p.setInputFiles('#fileInput', img);
await p.waitForTimeout(1800);
const info = await p.evaluate(()=>{
  const o=document.getElementById('matchOutput');
  let data=window.__SJ_LAST_RECOGNITION_DATA__ || null;
  let dbg=null; try{ dbg = window.__SJ_BENCH_DEBUG__ ? window.__SJ_BENCH_DEBUG__() : null; }catch(e){ dbg={err:String(e)}; }
  let keys=data?Object.keys(data):[];
  let slim=null;
  if(data){ try{ slim={ keys, text:data.text, slices:(data.slices||[]).map(s=>({index:s.index, w:s.w, h:s.h, densityState:s.densityState, cleanInk:(s.cleanInk&&s.cleanInk.length)||0, rawInk:(s.rawInk&&s.rawInk.length)||0, best:s.best, decisionRule:s.decisionRule, box:s.box||s.bbox, inkPx:s.inkPx})) }; }catch(e){ slim={err:String(e)}; } }
  return { out:(o&&(o.innerText||o.textContent)||'').slice(0,500), outHTML:(o&&o.innerHTML||'').slice(0,600), dataKeys:keys, slim, dbg };
});
console.log(JSON.stringify(info,null,1).slice(0,6000));
await b.close();
