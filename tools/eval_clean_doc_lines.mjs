#!/usr/bin/env node
// 干净小说 v001 评测集「行级 OCR」基线：按真值行框从整页裁出干净单行（含首行缩进/全角标点），
// 走完整前端识别链（诚实模式/raw/无查表），统计逐行严格准确率、LCS 与完全匹配率。
// 用途：整页逐片识别在无头 Node 中耗时较长，先以每页固定抽一行覆盖全部 40 页（4 字体×2 字号×5 部公版小说）建立行级基线；
// 整页 OCR 基线由 tools/eval_clean_doc_ocr.mjs 单独跑，两者口径分开写。
// 用法：NODE_PATH=... node --max-old-space-size=1500 --expose-gc tools/eval_clean_doc_lines.mjs [--per-page 1] [--resume] [--batch N]
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { initHeadless, decodePng, getSandbox } from './headless_app.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
function arg(name, def = null){ const i = process.argv.indexOf(name); return i >= 0 && process.argv[i + 1] && !String(process.argv[i + 1]).startsWith('--') ? process.argv[i + 1] : (i >= 0 ? true : def); }
const evalDir = path.join(ROOT, 'dataset/clean_doc_corpus/v001/eval');
const outPath = path.join(ROOT, String(arg('--out', 'reports/clean_doc/eval_v001_line_ocr_baseline.json')));
const perPage = Math.max(1, Number(arg('--per-page', 1)) || 1);
const batch = Number(arg('--batch', 0)) || 0; const resume = !!arg('--resume', false);
const labelFiles = fs.readdirSync(path.join(evalDir, 'labels')).filter(f => f.endsWith('.json')).sort();

function stripWs(s){ return String(s || '').replace(/\s+/g, ''); }
function lcsLen(a, b){ const n = a.length, m = b.length; if (!n || !m) return 0; let prev = new Uint16Array(m + 1), cur = new Uint16Array(m + 1);
  for (let i = 1; i <= n; i++){ const ca = a.charCodeAt(i - 1); for (let j = 1; j <= m; j++) cur[j] = ca === b.charCodeAt(j - 1) ? prev[j - 1] + 1 : Math.max(prev[j], cur[j - 1]); const t = prev; prev = cur; cur = t; } return prev[m]; }
function lev(a, b){ const n = a.length, m = b.length; if (a === b) return 0; if (!n) return m; if (!m) return n; let prev = new Uint16Array(m + 1), cur = new Uint16Array(m + 1);
  for (let j = 0; j <= m; j++) prev[j] = j;
  for (let i = 1; i <= n; i++){ cur[0] = i; const ca = a.charCodeAt(i - 1); for (let j = 1; j <= m; j++){ cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca === b.charCodeAt(j - 1) ? 0 : 1)); } const t = prev; prev = cur; cur = t; } return prev[m]; }

// 固定抽行：每页从正文行里取均匀分布的 perPage 行（默认只取第 2 行：常规满行，避开首行缩进特例）
const tasks = [];
for (const lf of labelFiles){
  const gt = JSON.parse(fs.readFileSync(path.join(evalDir, 'labels', lf), 'utf8'));
  const lines = gt.lines || []; if (!lines.length) continue;
  for (let k = 0; k < perPage; k++){
    const idx = lines.length >= 3 ? Math.min(lines.length - 1, Math.round((k + 1) * lines.length / (perPage + 1))) : k % lines.length;
    tasks.push({ page_id: gt.page_id, line_idx: idx, labelFile: lf, gt, line: lines[idx] });
  }
}
const mkAgg = () => ({ lines: 0, gtChars: 0, gotChars: 0, editDistance: 0, lcs: 0, exact: 0, ms: 0 });
const all = mkAgg(); const byFont = {}; const bySize = {}; const byGroup = {};
const records = []; const done = new Set();
if (resume && fs.existsSync(outPath)){ try { const prev = JSON.parse(fs.readFileSync(outPath, 'utf8')); for (const r of (prev.records || [])){ if (r && r.id && !r.error){ records.push(r); done.add(r.id); } } } catch (e) {} }
function addRec(o, r){ o.lines++; o.gtChars += r.gtChars; o.gotChars += r.gotChars; o.editDistance += r.editDistance; o.lcs += r.lcs; if (r.exact) o.exact++; o.ms += r.ms || 0; }
function rebuild(){ Object.assign(all, mkAgg()); for (const k of Object.keys(byFont)) delete byFont[k]; for (const k of Object.keys(bySize)) delete bySize[k]; for (const k of Object.keys(byGroup)) delete byGroup[k];
  for (const r of records){ addRec(all, r); (byFont[r.font] ||= mkAgg()); addRec(byFont[r.font], r); (bySize[String(r.font_size)] ||= mkAgg()); addRec(bySize[String(r.font_size)], r); const gk = r.font + ' @' + r.font_size; (byGroup[gk] ||= mkAgg()); addRec(byGroup[gk], r); } }
function fin(o){ const cer = o.gtChars ? o.editDistance / o.gtChars : 0; return { ...o, strictCharAccuracy: Math.round((1 - cer) * 10000) / 100, cer: Math.round(cer * 10000) / 100, lcsRate: Math.round((o.gtChars ? o.lcs / o.gtChars : 0) * 10000) / 100, exactRate: Math.round((o.lines ? o.exact / o.lines : 0) * 10000) / 100 }; }
rebuild();
function writeOut(){ const rep = { format: 'shuangji-clean-doc-line-ocr-eval', version: 'v001', perPage, time: new Date().toISOString(), source: path.relative(ROOT, evalDir),
  note: '按真值行框裁剪干净单行后走完整前端识别（诚实模式/raw/无查表）；比较前去除空白字符；strictCharAccuracy=1-编辑距离/真值字数',
  total: fin(all), byFont: Object.fromEntries(Object.entries(byFont).map(([k, v]) => [k, fin(v)])), bySize: Object.fromEntries(Object.entries(bySize).map(([k, v]) => [k, fin(v)])), byGroup: Object.fromEntries(Object.entries(byGroup).map(([k, v]) => [k, fin(v)])), records };
  fs.mkdirSync(path.dirname(outPath), { recursive: true }); fs.writeFileSync(outPath, JSON.stringify(rep, null, 1)); return rep; }

const st = await initHeadless();
const sandbox = getSandbox(); const fn = sandbox.__SJ_HEADLESS_RECOGNIZE__;
console.error('[line-eval] init big=', st.big, 'models=', st.models, 'tasks=', tasks.length);
const imgCache = new Map(); let ran = 0;
for (const task of tasks){
  const id = task.page_id + '#' + task.line_idx + '@' + perPage;
  if (done.has(id)) continue;
  if (batch && ran >= batch) break;
  const lf = task.labelFile; const imgPath = path.join(evalDir, 'images', lf.replace(/\.json$/, '.png'));
  let img = imgCache.get(lf); if (!img){ img = decodePng(imgPath); imgCache.clear(); imgCache.set(lf, img); }
  const ln = task.line; const bb = ln.bbox || ln.line_box; const pad = 8;
  const x0 = Math.max(0, Math.floor(bb[0] - pad)), y0 = Math.max(0, Math.floor(bb[1] - pad));
  const x1 = Math.min(img.width, Math.ceil(bb[2] + pad)), y1 = Math.min(img.height, Math.ceil(bb[3] + pad));
  const cw = x1 - x0, ch = y1 - y0; const crop = new Uint8ClampedArray(cw * ch * 4);
  for (let y = 0; y < ch; y++){ const src = ((y0 + y) * img.width + x0) * 4; crop.set(img.data.subarray(src, src + cw * 4), y * cw * 4); }
  const t = Date.now(); let res = null, err = '';
  try { res = await fn(cw, ch, crop, undefined); if (res && res.error) err = String(res.error); } catch (e) { err = String(e && e.stack || e); }
  const got = stripWs(res && res.text || ''); const exp = stripWs(ln.text || '');
  const ed = lev(got, exp), lc = lcsLen(got, exp);
  const rec = { id, page_id: task.page_id, line_idx: task.line_idx, font: task.gt.font, font_style: task.gt.font_style, font_size: task.gt.font_size, source: task.gt.source_id,
    crop: [x0, y0, cw, ch], slices: res && res.slices || 0, gtChars: exp.length, gotChars: got.length, editDistance: ed, lcs: lc,
    lcsRate: Math.round(lc / Math.max(1, exp.length) * 10000) / 100, strictCharAccuracy: Math.round((1 - ed / Math.max(1, exp.length)) * 10000) / 100,
    exact: got === exp, exp, got, ms: Date.now() - t, error: err || undefined };
  records.push(rec); done.add(id); rebuild(); writeOut(); ran++;
  console.error(`[line-eval] ${id} ${task.gt.font}@${task.gt.font_size} acc=${rec.strictCharAccuracy}% lcs=${rec.lcsRate}% exact=${rec.exact} ${rec.ms}ms exp=${exp.slice(0, 18)} got=${got.slice(0, 18)}`);
  if (typeof global.gc === 'function' && ran % 3 === 0) try { global.gc(); } catch (e) {}
}
const report = writeOut(); const T = report.total;
console.log(JSON.stringify({ out: path.relative(ROOT, outPath), lines: T.lines, strictCharAccuracy: T.strictCharAccuracy, lcsRate: T.lcsRate, exact: `${T.exact}/${T.lines}`, avgMs: T.lines ? Math.round(T.ms / T.lines) : 0 }, null, 1));
console.log('BY FONT', JSON.stringify(report.byFont, null, 1));
console.log('BY SIZE', JSON.stringify(report.bySize, null, 1));
if (records.length < tasks.length){ console.error('INCOMPLETE', records.length, '/', tasks.length); process.exit(3); }
