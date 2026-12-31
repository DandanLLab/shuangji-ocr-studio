const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage();
 await p.route('**/provided_vectors.js', r=>r.fulfill({body:'window.__SHUANGJI_PROVIDED_MASKS__=[];',contentType:'application/javascript'}));
 await p.route('**/builtin_calib.js', r=>r.fulfill({body:'window.__SHUANGJI_BUILTIN_CALIB__={images:{},captcha:{},whole:{}};',contentType:'application/javascript'}));
 await p.route('**/builtin_datasets_data.js', r=>r.fulfill({body:'window.__SHUANGJI_BUILTIN_DATASETS__=[];',contentType:'application/javascript'}));
 await p.route('**/custom_model_adapters.js', r=>r.fulfill({body:'window.__SHUANGJI_MODEL_ADAPTERS__=[];',contentType:'application/javascript'}));
 await p.goto('http://127.0.0.1:8791/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(7000);
 for(const fn of ['foo_ni.png','foo_hao.png','c3JH80Tnx0.png','jzAhq74SsE.png']){
  await p.setInputFiles('#fileInput', process.cwd()+'/reports/user_assets/'+fn); await p.waitForTimeout(2600);
  const out=(await p.locator('#matchOutput').innerText()).replace(/\n+/g,' | ').slice(0,160);
  console.log(fn,'→',out);
 }
 await b.close();
})();
