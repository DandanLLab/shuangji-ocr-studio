import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
(async()=>{
 const b = await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p = await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://' + process.cwd() + '/霜迹.html'); await p.waitForTimeout(2500);
 const imgs=[['/tmp/icon_ni_72.png','你'],['/tmp/icon_ni_128.png','你'],['/tmp/icon_hao_72.png','好'],['/tmp/icon_hao_128.png','好']];
 let pass=0;
 for(const [f,exp] of imgs){ await p.setInputFiles('#fileInput', f); await p.waitForTimeout(3000); const t=await p.locator('#matchOutput').innerText().catch(()=> ''); const ok=t.includes(exp); if(ok)pass++; console.log(ok?'PASS':'FAIL', f.split('/').pop(), '期望:'+exp, '输出:', t.slice(0,60).replace(/\n/g,' / ')); }
 console.log('缩放素材基准', pass+'/4', 'errors', errs.length); await b.close();
})();
