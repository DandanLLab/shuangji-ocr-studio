const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 const reqs=[]; p.on('request',r=>{ if(/big_model_data/.test(r.url())) reqs.push(r.url().split('/').pop()); });
 await p.route('**/big_model_data.bin.gz', r=>r.abort());
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(9000);
 console.log('requests', reqs.join(','));
 console.log('status', (await p.locator('#modelStatus').innerText()).slice(0,100));
 console.log('errs', errs.length); await b.close();
})();
