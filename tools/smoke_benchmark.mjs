import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
(async()=>{
 const b = await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu','--allow-file-access-from-files']});
 const p = await b.newPage();
 const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto('file://' + process.cwd() + '/霜迹.html');
 await p.waitForTimeout(2500);
 const imgs = [
  ['dataset/provided_materials/images/icon_ni.png','你'],
  ['dataset/provided_materials/images/icon_hao.png','好'],
  ['dataset/provided_materials/images/chat_greeting.png','大家好，这个是一个测试'],
  ['dataset/provided_materials/images/chat_test.png','这是一个测试'],
 ];
 let pass=0;
 for (const [f,exp] of imgs){
  await p.setInputFiles('#fileInput', f);
  await p.waitForTimeout(3500);
  const txt = await p.locator('#matchOutput').innerText().catch(()=> '');
  const mt = await p.locator('#matchOutput').getAttribute('data-text').catch(()=>null);
  const ok = txt.includes(exp) || (txt.replace(/\s/g,'')===exp);
  if(ok) pass++;
  console.log((ok?'PASS':'FAIL'), f.split('/').pop(), '期望:', exp, '| 输出:', txt.slice(0,120).replace(/\n/g,' / '));
 }
 console.log('基准', pass+'/'+imgs.length, 'errors', errs.length, errs.slice(0,2));
 await b.close();
})();
