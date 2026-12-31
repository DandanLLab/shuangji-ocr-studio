const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p=await b.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://'+process.cwd()+'/霜迹.html'); await p.waitForTimeout(2800);
 const exp='好己已未末日人入干千于';
 const files=fs.readdirSync(process.cwd()+'/reports/font_samples').filter(f=>f.endsWith('.png')).sort();
 let pass=0; const rows=[];
 for(const f of files){
  await p.setInputFiles('#fileInput', process.cwd()+'/reports/font_samples/'+f); await p.waitForTimeout(2300);
  const t=(await p.locator('#matchOutput').innerText()).split('\n')[0].trim();
  const got=t.split(/\s+/)[0]; const ok=got===exp; if(ok) pass++;
  rows.push({font:f.replace(/\.png$/,''), expected:exp, got, pass:ok});
  console.log(f, ok?'PASS':('FAIL got='+got));
 }
 fs.writeFileSync(process.cwd()+'/reports/font_lines_browser.json', JSON.stringify({total:files.length,pass,errs:errs.length,rows},null,1));
 console.log('TOTAL',pass+'/'+files.length,'errs',errs.length); await b.close();
})();
