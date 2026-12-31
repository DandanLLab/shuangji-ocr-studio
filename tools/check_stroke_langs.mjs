// 在 Node 沙盒里实测 11 种书写系统的笔画码表解码、取字条、渲染与自相似度
import fs from 'fs'; import vm from 'vm';
const ctx={window:{},atob:(s)=>Buffer.from(s,'base64').toString('binary'),TextDecoder,Uint8Array,Int32Array,Float32Array,Math,JSON,console}; ctx.window.window=ctx.window; ctx.window.atob=ctx.atob; ctx.window.TextDecoder=TextDecoder; ctx.window.Uint8Array=Uint8Array; ctx.window.Int32Array=Int32Array; ctx.window.Float32Array=Float32Array;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/stroke_codex_data.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('web/stroke_codex.js','utf8'),ctx);
const S=ctx.window.__SJ_STROKE_CODEX__; const model=S.decode(ctx.window.__SHUANGJI_STROKE_CODEX_B64__);
const langs=S.languages(model);
const sample={ 'zh-Hans':'雪','zh-Hant':'雪','ja':'雪','ja-Kana':'あ','ko':'漢','ko-Jamo':'ᄀ','zh-Bopomofo':'ㄅ','latin':'A','greek':'Ω','cyrillic':'Я','symbols':'+' };
const out=[];
for(const L of langs){ const id=L.id; let ch=sample[id]||''; if(id==='zh-Hant') ch='雪'; let info={id,name:L.name,n:L.n,char:ch};
  try{ const st=S.get(model,ch,id); const pts=S.render(model,ch,20,id); info.entry=!!st; info.strokes=st?st.length:0; info.gridPoints=pts?Array.from(pts).reduce((a,b)=>a+b,0):0; info.selfSim=pts? +S.similarity(model,ch,pts,20,id).toFixed(3):null; }catch(e){ info.err=String(e); }
  out.push(info); }
const ok=out.filter(x=>x.entry&&x.strokes>0&&x.gridPoints>0);
console.log(JSON.stringify({version:S.version,langCount:langs.length,tested:out.length,ok:ok.length,out},null,1));
