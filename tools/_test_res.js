const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('http://127.0.0.1:8792/%E9%9C%9C%E8%BF%B9.html'); await p.waitForTimeout(7000);
 const st=await p.locator('#modelStatus').innerText().catch(()=>''); console.log('status:',st.slice(0,120));
 for(const [fn,exp] of [['foo_ni.png','你'],['foo_hao.png','好'],['c3JH80Tnx0.png','大家好，这是一个测试'],['jzAhq74SsE.png','这是一个测试']]){
  await p.setInputFiles('#fileInput', process.cwd()+'/reports/user_assets/'+fn); await p.waitForTimeout(2400);
  const out=(await p.locator('#matchOutput').innerText()).replace(/\n+/g,' | ').slice(0,160);
  console.log(fn, '期望', exp, '→', out);
 }
 console.log('errs', errs.length, errs.slice(0,2)); await b.close();
})();
