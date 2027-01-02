import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
(async()=>{
 const b = await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p = await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://' + process.cwd() + '/霜迹.html');
 try { await p.waitForFunction(() => !!window.__SHUANGJI_ONE_BIG_MODEL__ || (window.__SHUANGJI_HEADLESS_STATUS__ && window.__SHUANGJI_HEADLESS_STATUS__().models > 0), null, { timeout: 120000 }); } catch(e) { await p.waitForTimeout(2500); }
 await p.waitForTimeout(800);
 const imgs=[['/tmp/icon_ni_72.png','你'],['/tmp/icon_ni_128.png','你'],['/tmp/icon_hao_72.png','好'],['/tmp/icon_hao_128.png','好']];
 let pass=0;
 for(const [f,exp] of imgs){ const prev=await p.locator('#matchOutput').innerText().catch(()=> ''); await p.setInputFiles('#fileInput', f); try { await p.waitForFunction((prevTxt) => { const t=(document.querySelector('#matchOutput') && document.querySelector('#matchOutput').innerText) || ''; return !!t && !t.includes('识别中') && t!==prevTxt; }, prev, { timeout: 60000 }); } catch(e) { await p.waitForTimeout(3500); } await p.waitForTimeout(500); const t=await p.locator('#matchOutput').innerText().catch(()=> ''); const ok=t.includes(exp); if(ok)pass++; console.log(ok?'PASS':'FAIL', f.split('/').pop(), '期望:'+exp, '输出:', t.slice(0,60).replace(/\n/g,' / ')); }
 console.log('缩放素材基准', pass+'/4', 'errors', errs.length); await b.close();
})();
