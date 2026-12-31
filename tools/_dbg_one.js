const { chromium } = require('playwright');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(2800);
 await p.setInputFiles('#fileInput', process.cwd()+'/reports/tmpfonts/harm_'+(0x672b)+'.png'); await p.waitForTimeout(1800);
 console.log((await p.locator('#matchOutput').innerText()).split('\n').slice(0,10).join(' | '));
 await b.close();
})();
