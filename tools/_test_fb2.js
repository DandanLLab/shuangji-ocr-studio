const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); p.on('console',m=>{ if(m.type()==='error') console.log('console:',m.text().slice(0,140)); });
 await p.route('**/big_model_data.bin.gz', r=>r.abort());
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(6000);
 const v=await p.evaluate(()=>({res:window.__SHUANGJI_BIG_MODEL_RESOURCE__,fb:window.__SHUANGJI_BIG_MODEL_FALLBACK__,b64:(window.__SHUANGJI_BIG_MODEL_GZ_B64__||'').length,proto:location.protocol}));
 console.log(v); await b.close();
})();
