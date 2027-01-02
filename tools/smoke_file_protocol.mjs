// 纯 file:// 离线冒烟：不启动本地服务器、不加 file-access 特权，直接双击入口 HTML。
import { createRequire } from 'module'; const require=createRequire(import.meta.url); const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright'); const fs=require('fs'); const path=require('path');
const root=process.cwd(); const url='file://'+path.join(root,'霜迹.html');
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); const errors=[]; const remote=[]; p.on('pageerror',e=>errors.push(String(e))); p.on('request',r=>{const u=r.url(); if(!u.startsWith('file:')&&!u.startsWith('data:')&&!u.startsWith('blob:')) remote.push(u);});
await p.goto(url,{waitUntil:'load',timeout:60000}); try { await p.waitForFunction(()=>{const t=(document.getElementById('modelStatus')||{}).textContent||''; return t.includes('已就绪')||!!window.__SHUANGJI_ONE_BIG_MODEL__;},null,{timeout:90000}); } catch(e){} await p.waitForTimeout(3500);
const status=await p.evaluate(()=>document.getElementById('modelStatus')?.textContent||'');
const tests=[];
for(const [img,exp] of [['reports/bench_manifest/crops/builtin_seed_00000.png','雪'],['dataset/captcha/images/general_mixed-001.png','y7S5e'],['dataset/provided_materials/images/chat_test.png','这是一个测试']]){
 await p.evaluate(()=>{const o=document.getElementById('matchOutput'); if(o)o.innerHTML='';}); await p.setInputFiles('#fileInput',path.join(root,img));
 const s=Date.now(); let got=''; while(Date.now()-s<8000){const t=await p.evaluate(()=>{const rt=document.querySelector('#matchOutput .result-text'); if(rt&&rt.textContent.trim())return rt.textContent.trim(); const o=document.getElementById('matchOutput'); const tx=(o?.innerText||'').trim(); return (tx&&!tx.startsWith('识别中'))?tx.split('\n')[0]:'';}); if(t){got=t;break;} await p.waitForTimeout(50);}
 tests.push({img,exp,got,ok:got===exp,gate:!img.includes('/captcha/')});
}
const api=await p.evaluate(async()=>{
 const C=window.__SJ_FONT_CODEX_COUPLING__; if(!C) return {error:'no coupling api'};
 await C.decode(); const al=await window.__SJ_FONT_ALIGN_HD__.decode();
 const cod=window.__SJ_STROKE_CODEX__.decode(window.__SHUANGJI_STROKE_CODEX_B64__);
 const st=C.stats(); const m=await C.chooseMask('雪', al, cod);
 return {couplingVersion:C.version, strokeVersion:window.__SJ_STROKE_CODEX__.version, fontAlignVersion:window.__SJ_FONT_ALIGN_HD__.version, couplingStats:st, sampleMask:m?m.source:null};
});
const core=tests.filter(t=>t.gate); const out={url,modelStatus:status,offlineRemoteRequests:remote,pageErrors:errors,tests,api,ok:core.every(t=>t.ok)&&errors.length===0&&remote.length===0&&!api.error&&String(api.strokeVersion||'').startsWith('3.')&&api.sampleMask==='codex'};
fs.writeFileSync('reports/FILE_PROTOCOL_SMOKE_V35.json',JSON.stringify(out,null,1)); console.log(JSON.stringify(out,null,1)); await b.close();
