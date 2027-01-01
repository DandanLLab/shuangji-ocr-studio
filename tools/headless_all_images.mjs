#!/usr/bin/env node
// 全项目图片数据集单字/整图识别实测：Node 无头复用 web/app.js 同一套规则 + 通用大模型 raw，逐张喂入并记录结果。
// 支持 --start/--end 分片、--batch/--resume 分批控制内存；输出 reports/all_images_test_*.json。
import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url'; import { initHeadless, recognizeFile } from './headless_app.mjs';
const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
function arg(name, def=null){ const i = process.argv.indexOf(name); return i>=0 && process.argv[i+1] && !String(process.argv[i+1]).startsWith('--') ? process.argv[i+1] : (i>=0 ? true : def); }
const manifestPath = path.resolve(ROOT, String(arg('--manifest','reports/all_images_manifest.json')));
const outPath = path.resolve(ROOT, String(arg('--out','reports/all_images_test_work.json')));
const start = Number(arg('--start', 0)) || 0; let end = arg('--end', null); const batch = Number(arg('--batch', 0)) || 0; const resume = !!arg('--resume', false);
const manifest = JSON.parse(fs.readFileSync(manifestPath,'utf8')); if (end === null) end = manifest.length; end = Number(end);
const slice = manifest.slice(start, end);
const out = []; const done = new Set();
if (resume && fs.existsSync(outPath)){ try { const prev = JSON.parse(fs.readFileSync(outPath,'utf8')); for (const r of (prev.records||[])){ if (!done.has(r.image)){ done.add(r.image); out.push(r); } } } catch(e){} }
const t0 = Date.now(); const st = await initHeadless();
console.error('[allimg] INIT', JSON.stringify({ ms: Date.now()-t0, big: st.big, models: st.models, quant: st.quant, logic: st.logic, status: String(st.status||'').slice(0,180), slice:[start,end], resumed: out.length }));
let n = 0;
for (const item of slice){
  if (done.has(item.image)) continue;
  let res; const _t = Date.now();
  try { res = await recognizeFile(item.image); } catch(e){ res = { text:'', error:String(e && e.stack || e) }; }
  const got = String(res.text || '').trim();
  const label = item.label == null ? null : String(item.label).trim();
  const pass = label === null ? null : (got === label);
  done.add(item.image);
  out.push({ dataset:item.dataset, id:item.id, image:item.image, label:item.label, got, pass, ms: Date.now()-_t, slices:res.slices, error:res.error||undefined });
  n++;
  if (out.length % 1 === 0){ fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-all-images-test', time:new Date().toISOString(), start, end, total:slice.length, done:out.length, records:out}, null, 1)); console.error(`[allimg] ${out.length}/${slice.length} elapsed ${((Date.now()-t0)/1000).toFixed(0)}s last ${item.dataset} ${label}→${got}`); }
  if (batch && n >= batch){ console.error('[allimg] batch limit', batch, 'reached'); break; }
  if (typeof global.gc === 'function' && n % 5 === 0) try { global.gc(); } catch(e){}
}
fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-all-images-test', time:new Date().toISOString(), start, end, total:slice.length, done:out.length, records:out}, null, 1));
const incomplete = slice.some(it => !done.has(it.image));
const doneRecs = out.filter(r => slice.some(it => it.image === r.image));
const labeled = doneRecs.filter(r => r.pass !== null); const passed = labeled.filter(r => r.pass).length;
console.log('[allimg] DONE', out.length, '/', slice.length, 'labeled', labeled.length, 'passed', passed, incomplete ? 'INCOMPLETE' : 'COMPLETE');
process.exit(incomplete ? 3 : 0);
