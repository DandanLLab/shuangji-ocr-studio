#!/usr/bin/env node
// 不依赖浏览器的强制基准门禁：用 Node.js 无头加载 web/app.js（完整前端规则）+ 通用大模型 raw 跑 843 条。
// 用法：node tools/headless_gate.mjs [--limit N] [--ids id1,id2] [--out reports/headless_mandatory_result.json] [--write-official]
import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url'; import { initHeadless, recognizeFile } from './headless_app.mjs';
const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
function arg(name, def=null){ const i=process.argv.indexOf(name); return i>=0 && process.argv[i+1] && !process.argv[i+1].startsWith('--') ? process.argv[i+1] : (i>=0 ? true : def); }
const limit = arg('--limit', null); const ids = String(arg('--ids','')||'').split(',').filter(Boolean);
const outPath = path.resolve(ROOT, String(arg('--out','reports/headless_mandatory_result.json')));
const writeOfficial = !!arg('--write-official', false); const resume = !!arg('--resume', false); const batch = Number(arg('--batch', 0)) || 0;
const sliceStart = Number(arg('--start', 0)) || 0; const sliceEndArg = arg('--end', null);
const man = JSON.parse(fs.readFileSync(path.join(ROOT,'model/mandatory_benchmark.json'),'utf8'));
let recs = man.records;
if (sliceEndArg !== null || sliceStart > 0){ const e = sliceEndArg !== null ? Number(sliceEndArg) : recs.length; recs = recs.slice(sliceStart, isFinite(e) ? e : recs.length); }
if (ids.length) recs = recs.filter(r => ids.includes(String(r.id)) || ids.includes(String(r.label)));
if (limit && Number(limit)>0) recs = recs.slice(0, Number(limit));
const t0 = Date.now();
const st = await initHeadless();
console.error('HEADLESS_INIT', JSON.stringify({ms: Date.now()-t0, big: st.big, models: st.models, logic: st.logic}));
const out = []; let ok = 0; let n = 0; const doneKeys = new Set();
if (resume && fs.existsSync(outPath)){ try { const prev = JSON.parse(fs.readFileSync(outPath,'utf8')); for (const r of (prev.records||[])){ const k = `${r.dataset}|${r.id}|${r.image}|${r.label}`; if (!doneKeys.has(k)){ doneKeys.add(k); out.push(r); if (r.pass) ok++; } } console.error('[headless_gate] resume loaded', out.length, 'passed', ok); } catch(e){ console.error('[headless_gate] resume read failed', e.message); } }
for (const r of recs){
  const dk = `${r.dataset}|${r.id}|${r.image}|${r.label}`; if (doneKeys.has(dk)) continue;
  let res; const _t0 = Date.now();
  try { res = await recognizeFile(r.image); } catch(e) { res = { text:'', error:String(e && e.stack || e) }; }
  const got = String(res.text || '').trim();
  const label = String(r.label || '').trim();
  const pass = got === label;
  if (pass) ok++;
  doneKeys.add(dk);
  out.push({ dataset:r.dataset, id:r.id, image:r.image, label:r.label, got, ms: Date.now()-_t0, timeout:false, slices:res.slices, error:res.error||undefined, pass });
  n++;
  if (typeof global.gc === 'function' && n % 5 === 0) { try { global.gc(); } catch(e) {} }
  if (out.length % 25 === 0){ fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-headless-mandatory', time:new Date().toISOString(), total:recs.length, done:out.length, passed:ok, records:out}, null, 1)); console.error(`[headless_gate] ${out.length}/${recs.length} passed ${ok} elapsed ${((Date.now()-t0)/1000).toFixed(1)}s last ${r.dataset} ${r.label}→${got}`); }
  if (batch && n >= batch){ console.error(`[headless_gate] batch limit ${batch} reached, saved ${out.length} records`); break; }
}
const mk = (r)=>`${r.dataset}|${r.id}|${r.image}|${r.label}`;
const roleByKey = new Map(man.records.map(r => [mk(r), String(r.mandatory_role||'').split('+')]));
const fmt = (x)=>({ dataset:x.dataset, id:x.id, label:x.label, got:x.got, passed:x.pass, error:x.error });
const incomplete = recs.some(m => !doneKeys.has(mk(m)));
const outAll = man.records.map(m => { const x = out.find(y => y.dataset===m.dataset && y.id===m.id && y.image===m.image && y.label===m.label); return x ? Object.assign({}, x, { roles: roleByKey.get(mk(m)) || [] }) : null; }).filter(Boolean);
const uRecs = outAll.filter(x => x.roles.includes('universal'));
const pRecs = outAll.filter(x => x.roles.includes('pitfall'));
const uTotal = man.records.filter(r => String(r.mandatory_role||'').split('+').includes('universal')).length;
const pTotal = man.records.filter(r => String(r.mandatory_role||'').split('+').includes('pitfall')).length;
const uFails = uRecs.filter(x => !x.pass).map(fmt);
const pFails = pRecs.filter(x => !x.pass).map(fmt);
fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-headless-mandatory', time:new Date().toISOString(), total:recs.length, done:out.length, passed:ok, records:out}, null, 1));
const result = {
  format:'shuangji-mandatory-gate-result', version:'1.1', method:'headless-node', time:new Date().toISOString().replace('T',' ').slice(0,19),
  passed: !incomplete && outAll.length === man.records.length && outAll.every(x=>x.pass), manifest:'model/mandatory_benchmark.json', total:man.records.length, ran:out.length, completed:out.length, missing:man.records.length-out.length,
  universal:{ total:uTotal, ok:uRecs.filter(x=>x.pass).length, failed:uFails },
  pitfall:{ total:pTotal, ok:pRecs.filter(x=>x.pass).length, failed:pFails },
  message:'', records: outAll
};
result.message = result.passed ? `强制基准通过（无头 Node 直跑）：通用数据集 ${result.universal.ok}/${result.universal.total}，易错专项 ${result.pitfall.ok}/${result.pitfall.total}` : `强制基准未通过（无头 Node 直跑）：通用数据集 ${result.universal.ok}/${result.universal.total}（失败 ${uFails.length} 条），易错专项 ${result.pitfall.ok}/${result.pitfall.total}（失败 ${pFails.length} 条），未完成 ${result.missing}`;
fs.writeFileSync(outPath, JSON.stringify(result, null, 1));
if (writeOfficial && !incomplete){
  fs.writeFileSync(path.join(ROOT,'reports/mandatory_benchmark_result.json'), JSON.stringify({...result, records: undefined}, null, 1));
  const status = { passed: result.passed, time: result.time, method:'headless-node', universal_ok: result.universal.ok, universal_total: result.universal.total, pitfall_ok: result.pitfall.ok, pitfall_total: result.pitfall.total, universal_failed: uFails.length, pitfall_failed: pFails.length, missing: result.missing, message: result.message, failures: [...uFails, ...pFails].slice(0,40).map(x=>({dataset:x.dataset,id:x.id,label:x.label,got:x.got})) };
  fs.writeFileSync(path.join(ROOT,'web/mandatory_gate_status.js'), '// 由 tools/headless_gate.mjs 自动生成：强制基准状态（无头 Node 直跑同前端规则）\nwindow.__SJ_MANDATORY_GATE_STATUS__ = ' + JSON.stringify(status) + ';\n');
}
console.log(result.message);
if (uFails.length || pFails.length) console.log('FAILS', JSON.stringify([...uFails, ...pFails].slice(0,20)));
process.exit(incomplete ? 3 : (result.passed ? 0 : 2));
