const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(2600);
 await p.setInputFiles('#fileInput', process.cwd()+'/reports/tmpfonts/n_24050.png'); await p.waitForTimeout(2200);
 const q=await p.evaluate(()=>window.__DBGQ); fs.writeFileSync(process.cwd()+'/reports/tmpfonts/q.json',JSON.stringify(q)); console.log(q.map(x=>x.binaryMode)); await b.close();
})();
