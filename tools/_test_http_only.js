const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); const reqs=[]; p.on('request',r=>{ if(/big_model_data/.test(r.url())) reqs.push(r.url().split('/').pop()); });
 await p.goto('http://127.0.0.1:8788/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(8000);
 console.log('reqs:', [...new Set(reqs)].join(','));
 console.log('status:', (await p.locator('#modelStatus').innerText()).slice(0,90));
 await b.close();
})();
