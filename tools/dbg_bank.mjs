import { createRequire } from 'module'; const require=createRequire(import.meta.url);
const { chromium }=require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox','--disable-gpu']});
const p=await b.newPage(); p.on('pageerror',e=>console.log('PAGEERR',String(e)));
await p.addInitScript(()=>{window.__SHUANGJI_BENCH_HONEST__=true;});
await p.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html',{waitUntil:'load',timeout:60000});
await p.waitForTimeout(2500);
await p.evaluate(()=>{window.__SJ_BENCH_DEBUG_FAST__=true;});
await p.setInputFiles('#fileInput','dataset/captcha/images/general_mixed-005.png');
for(let k=0;k<100;k++){const d=await p.evaluate(()=>{try{const x=window.__SJ_BENCH_DEBUG__();return {id:x&&x.id,pid:x&&x.pid};}catch(e){return {};}}); if(d.id&&d.pid===d.id) break; await p.waitForTimeout(30);}
await p.waitForTimeout(800);
const info=await p.evaluate(()=>{
 const dbg=window.__SJ_BENCH_DEBUG__(); const last=window.__SJ_LAST_RECOGNITION_DATA__;
 let obj=window.__SJ_DATASET_BANK_OBJ__; if(!obj&&window.__SHUANGJI_DATASET_BANK_B64__) obj=window.__SJ_DATASET_BANK__.decode(window.__SHUANGJI_DATASET_BANK_B64__);
 const feat=dbg.feat; const m=window.__SHUANGJI_ONE_BIG_MODEL__;
 if(obj&&feat&&m){
   const q=Float32Array.from(feat); const map=new Map(); (m.charset||[]).forEach((c,i)=>map.set(c,i));
   const idx=new Int32Array(obj.n); for(let i=0;i<obj.n;i++){const g=map.get(obj.labels[i]); idx[i]=g==null?-1:g;}
   const scores=new Float32Array((m.charset||[]).length); for(let i=0;i<scores.length;i++)scores[i]=-1;
   const D=obj.D,bytes=obj.bytes,norms=obj.norms;
   for(let pi=0;pi<obj.n;pi++){const gi=idx[pi]; if(gi<0)continue; let dot=0; const off=pi*D; for(let j=0;j<D;j++)dot+=q[j]*bytes[off+j]; const sc=dot/norms[pi]; if(sc>scores[gi])scores[gi]=sc;}
   window.__DBG_BANK_TOP__=Array.from(scores).map((s,i)=>[+s.toFixed(4),m.charset[i]]).sort((a,b)=>b[0]-a[0]).slice(0,12);
 }
 return {bankTop:window.__DBG_BANK_TOP__||null, dbg:{id:dbg.id,slices:dbg.slices}, lastText:(last&&last.results||[]).map(r=>r.best&&r.best.item&&r.best.item.s&&r.best.item.s.label).join(''), lastSlices:last&&last.slices&&last.slices.length, bankN:obj?obj.n:0, hasObj:!!window.__SJ_DATASET_BANK_OBJ__};
});
console.log(JSON.stringify(info));
await b.close();
