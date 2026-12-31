const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage();
 await p.route('**/big_model_data.bin.gz', r=>r.abort());
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(10000);
 console.log('status:', (await p.locator('#modelStatus').innerText()).slice(0,120));
 await b.close();
})();
