#!/usr/bin/env node
// 无头量化档位基准：Node 无头加载 web/app.js + 指定 PQ 量化档位，跑统一代表子集（129 条）。
// 同一套前端切片/去噪/轨迹/后处理规则，不依赖浏览器；支持 --batch / --resume 分批控制内存。
import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url'; import { initHeadless, recognizeFile } from './headless_app.mjs';
const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const LAST4 = new Set(['imp-ddddocr_teacher-00010-2','imp-ddddocr_teacher-00011-3','imp-ddddocr_teacher-00012-2','imp-ddddocr_teacher-00057-2']);
function arg(name, def=null){ const i = process.argv.indexOf(name); return i>=0 && process.argv[i+1] && !String(process.argv[i+1]).startsWith('--') ? process.argv[i+1] : (i>=0 ? true : def); }
const quant = String(arg('--quant','raw')); const batch = Number(arg('--batch', 0)) || 0; const resume = !!arg('--resume', false); const writeOfficial = !!arg('--write-official', false);
const outPath = path.resolve(ROOT, String(arg('--out', 'reports/quant_bench_work/' + quant + '.json')));
fs.mkdirSync(path.dirname(outPath), { recursive: true });
function buildSubset(nUniv = 100){
  const man = JSON.parse(fs.readFileSync(path.join(ROOT, 'model/mandatory_benchmark.json'), 'utf8'));
  const recs = man.records; const hasRole = (r, k) => String(r.mandatory_role||'').split('+').includes(k);
  const pit = recs.filter(r => hasRole(r,'pitfall'));
  let uni = recs.filter(r => hasRole(r,'universal'));
  const last = recs.filter(r => LAST4.has(r.id));
  if (uni.length > nUniv){ const step = uni.length / nUniv; uni = Array.from({length:nUniv}, (_, i) => uni[Math.floor(i * step)]); }
  const seen = new Set(); const out = [];
  for (const r of [...pit, ...last, ...uni]){ const k = r.id || r.image; if (seen.has(k)) continue; seen.add(k); out.push(r); }
  return out;
}
const subset = buildSubset(100);
const out = []; const doneKeys = new Set();
if (resume && fs.existsSync(outPath)){ try { const prev = JSON.parse(fs.readFileSync(outPath,'utf8')); for (const r of (prev.records||[])){ const k = r.dataset+'|'+r.id+'|'+r.image; if (!doneKeys.has(k)){ doneKeys.add(k); out.push(r); } } } catch(e){ console.error('[hq] resume failed', e.message); } }
const t0 = Date.now();
const st = await initHeadless({ quant });
console.error('[hq] INIT', JSON.stringify({ quant, ms: Date.now()-t0, big: st.big, models: st.models, logic: st.logic, activeQuant: st.quant, status: String(st.status||'').slice(0,240) }));
const loadedOk = quant === 'raw' ? st.quant === 'raw' : st.quant === quant;
if (!loadedOk){ console.error('[hq] QUANT_MISMATCH expected', quant, 'got', st.quant, 'status', st.status); }
let n = 0;
for (const r of subset){
  const key = r.dataset+'|'+r.id+'|'+r.image; if (doneKeys.has(key)) continue;
  let res; const _t = Date.now();
  try { res = await recognizeFile(r.image); } catch(e){ res = { text:'', error:String(e && e.stack || e) }; }
  const got = String(res.text || '').trim(); const label = String(r.label || '').trim(); const pass = got === label;
  doneKeys.add(key);
  out.push({ dataset:r.dataset, id:r.id, image:r.image, label:r.label, got, ms: Date.now()-_t, timeout:false, slices:res.slices, error:res.error||undefined, pass });
  n++;
  if (out.length % 25 === 0){ fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-headless-quant-bench', quant, loadedQuant:st.quant||'', loadedOk, updated:new Date().toISOString(), total:subset.length, done:out.length, passed:out.filter(x=>x.pass).length, records:out}, null, 1)); console.error('[hq]', quant, out.length+'/'+subset.length, 'pass', out.filter(x=>x.pass).length, 'last', r.label+'→'+got); }
  if (batch && n >= batch){ console.error('[hq] batch limit', batch, 'reached'); break; }
}
fs.writeFileSync(outPath, JSON.stringify({format:'shuangji-headless-quant-bench', quant, loadedQuant:st.quant||'', loadedOk, updated:new Date().toISOString(), total:subset.length, done:out.length, passed:out.filter(x=>x.pass).length, records:out}, null, 1));
const incomplete = subset.some(r => !doneKeys.has(r.dataset+'|'+r.id+'|'+r.image));
const passed = out.filter(x=>x.pass).length; const failed = out.length - passed;
console.log('[hq] DONE', quant, 'loaded', st.quant, 'done', out.length, '/', subset.length, 'passed', passed, incomplete ? 'INCOMPLETE' : (failed===0 && loadedOk ? 'PASS' : 'FAIL'));
process.exit(incomplete ? 3 : ((failed===0 && loadedOk) ? 0 : 2));
