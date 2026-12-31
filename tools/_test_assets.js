const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(2600);
 const files=[['pThqKPRUqV.png','你'],['BmGu6R6R8A.png','好'],['c3JH80Tnx0.png','大家好，这是一个测试'],['jzAhq74SsE.png','这是一个测试']];
 for(const [fn,exp] of files){
  await p.setInputFiles('#fileInput', process.cwd()+'/reports/user_assets/'+fn); await p.waitForTimeout(2500);
  const out=(await p.locator('#matchOutput').innerText()).replace(/\n+/g,' | ').slice(0,300);
  console.log(fn, '期望:', exp, '→', out);
 }
 console.log('errs', errs.length, errs.slice(0,3)); await b.close();
})();
