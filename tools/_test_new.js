const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(2600);
 const fonts=['notob','harm','kai'], chars='好己已巳未末日曰人入干千于';
 let pass=0,total=0;
 for(const fn of fonts){
  let line='';
  for(const ch of chars){
   await p.setInputFiles('#fileInput', process.cwd()+`/reports/tmpfonts/${fn}_${ch.codePointAt(0)}.png`); await p.waitForTimeout(1700);
   const t=(await p.locator('#matchOutput').innerText()).split('\n')[0].trim().split(/\s/)[0];
   total++; if(t===ch) pass++; else line+=`${ch}->${t} `;
  }
  console.log(fn, line||'ALL PASS');
 }
 console.log('TOTAL', pass+'/'+total, 'errs', errs.length); await b.close();
})();
