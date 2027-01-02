#!/usr/bin/env node
// 干净文档模式 v001 评测集「整页 OCR」基线：每页跑完整前端识别链路（无头 web/app.js + 通用大模型 raw，诚实模式），
// 统计严格逐字准确率（1-CER）、LCS 相似度、整页文本完全匹配率；支持 --batch/--resume 分批续跑与逐页落盘。
// 用法：NODE_PATH=... node --max-old-space-size=1500 --expose-gc tools/eval_clean_doc_ocr.mjs [--out reports/clean_doc/eval_v001_ocr_baseline.json] [--batch 1] [--resume] [--only id1,id2]
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { initHeadless, recognizeFile } from './headless_app.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
function arg(name, def = null){ const i = process.argv.indexOf(name); return i >= 0 && process.argv[i + 1] && !String(process.argv[i + 1]).startsWith('--') ? process.argv[i + 1] : (i >= 0 ? true : def); }
const evalDir = path.join(ROOT, 'dataset/clean_doc_corpus/v001/eval');
const outPath = path.join(ROOT, String(arg('--out', 'reports/clean_doc/eval_v001_ocr_baseline.json')));
const batch = Number(arg('--batch', 0)) || 0; const resume = !!arg('--resume', false);
const only = String(arg('--only', '') || '').split(',').map(s => s.trim()).filter(Boolean);
const labelFiles = fs.readdirSync(path.join(evalDir, 'labels')).filter(f => f.endsWith('.json')).sort();
const gtByFile = labelFiles.map(f => ({ file: f, gt: JSON.parse(fs.readFileSync(path.join(evalDir, 'labels', f), 'utf8')) }));
const order = gtByFile.filter(x => !only.length || only.includes(x.gt.page_id));

function stripWs(s){ return String(s || '').replace(/\s+/g, ''); }
function lev(a, b){
  if (a === b) return 0; const n = a.length, m = b.length; if (!n) return m; if (!m) return n;
  let prev = new Uint16Array(m + 1), cur = new Uint16Array(m + 1);
  for (let j = 0; j <= m; j++) prev[j] = j;
  for (let i = 1; i <= n; i++){
    cur[0] = i; const ca = a.charCodeAt(i - 1);
    for (let j = 1; j <= m; j++){
      const cost = ca === b.charCodeAt(j - 1) ? 0 : 1;
      const v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      cur[j] = v;
    }
    const t = prev; prev = cur; cur = t;
  }
  return prev[m];
}
function lcsLen(a, b){
  const n = a.length, m = b.length; if (!n || !m) return 0;
  let prev = new Uint16Array(m + 1), cur = new Uint16Array(m + 1);
  for (let i = 1; i <= n; i++){
    const ca = a.charCodeAt(i - 1);
    for (let j = 1; j <= m; j++) cur[j] = ca === b.charCodeAt(j - 1) ? prev[j - 1] + 1 : Math.max(prev[j], cur[j - 1]);
    const t = prev; prev = cur; cur = t;
  }
  return prev[m];
}
function opDiff(a, b){
  // 统计替换/漏字/多字（基于编辑距离回溯，字符级）
  const n = a.length, m = b.length;
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = 0; i <= n; i++) dp[i][0] = i; for (let j = 0; j <= m; j++) dp[0][j] = j;
  for (let i = 1; i <= n; i++) for (let j = 1; j <= m; j++) dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
  let i = n, j = m, sub = 0, del = 0, ins = 0;
  while (i > 0 || j > 0){
    if (i > 0 && j > 0 && a[i - 1] === b[j - 1]){ i--; j--; }
    else if (i > 0 && j > 0 && dp[i][j] === dp[i - 1][j - 1] + 1){ sub++; i--; j--; }
    else if (i > 0 && dp[i][j] === dp[i - 1][j] + 1){ del++; i--; }
    else { ins++; j--; }
  }
  return { sub, del, ins };
}
const mkAgg = () => ({ pages: 0, gtChars: 0, gotChars: 0, editDistance: 0, lcs: 0, pageExact: 0, ms: 0, failed: 0 });
const all = mkAgg(); const byFont = {}; const bySize = {}; const byGroup = {};
const records = []; const done = new Set();
if (resume && fs.existsSync(outPath)){
  try { const prev = JSON.parse(fs.readFileSync(outPath, 'utf8')); for (const r of (prev.records || [])){ if (r && r.page_id && !r.error){ records.push(r); done.add(r.page_id); } } } catch (e) {}
}
function addRec(o, r){
  o.pages++; o.gtChars += r.gtChars; o.gotChars += r.gotChars; o.editDistance += r.editDistance; o.lcs += r.lcs; o.ms += r.ms || 0;
  if (r.pageExact) o.pageExact++; if (r.error) o.failed++;
}
function rebuildAgg(){ Object.assign(all, mkAgg()); for (const k of Object.keys(byFont)) delete byFont[k]; for (const k of Object.keys(bySize)) delete bySize[k]; for (const k of Object.keys(byGroup)) delete byGroup[k];
  for (const r of records){ addRec(all, r); (byFont[r.font] ||= mkAgg()); addRec(byFont[r.font], r); (bySize[String(r.font_size)] ||= mkAgg()); addRec(bySize[String(r.font_size)], r); const gk = r.font + ' @' + r.font_size; (byGroup[gk] ||= mkAgg()); addRec(byGroup[gk], r); } }
function finalize(o){
  const cer = o.gtChars ? o.editDistance / o.gtChars : 0;
  return { ...o, strictCharAccuracy: Math.round((1 - cer) * 10000) / 100, cer: Math.round(cer * 10000) / 100,
    lcsRate: Math.round((o.gtChars ? o.lcs / o.gtChars : 0) * 10000) / 100, pageExactRate: Math.round((o.pages ? o.pageExact / o.pages : 0) * 10000) / 100 };
}
rebuildAgg();
function writeOut(){
  const rep = { format: 'shuangji-clean-doc-ocr-eval', version: 'v001', time: new Date().toISOString(), source: path.relative(ROOT, evalDir),
    note: '整页完整前端识别（诚实模式、raw、无查表）；比较前去除所有空白字符；strictCharAccuracy=1-编辑距离/真值字数，lcsRate=LCS/真值字数',
    total: finalize(all), byFont: Object.fromEntries(Object.entries(byFont).map(([k, v]) => [k, finalize(v)])),
    bySize: Object.fromEntries(Object.entries(bySize).map(([k, v]) => [k, finalize(v)])),
    byGroup: Object.fromEntries(Object.entries(byGroup).map(([k, v]) => [k, finalize(v)])), records };
  fs.mkdirSync(path.dirname(outPath), { recursive: true }); fs.writeFileSync(outPath, JSON.stringify(rep, null, 1)); return rep;
}
const st = await initHeadless();
console.error('[ocr-eval] init big=', st.big, 'models=', st.models, 'status=', String(st.status || '').slice(0, 100));
let ran = 0;
for (const { file, gt } of order){
  if (done.has(gt.page_id)) continue;
  if (batch && ran >= batch) break;
  const imgPath = path.join(evalDir, 'images', file.replace(/\.json$/, '.png'));
  const t = Date.now(); let res = null, err = '';
  try { res = await recognizeFile(imgPath); if (res && res.error) err = String(res.error); } catch (e) { err = String(e && e.stack || e); }
  const got = stripWs(res && res.text || ''); const exp = stripWs(gt.text || '');
  const ed = lev(got, exp); const lc = lcsLen(got, exp); const od = opDiff(got, exp);
  const rec = { page_id: gt.page_id, font: gt.font, font_style: gt.font_style, font_size: gt.font_size, source: gt.source_id, image: path.relative(ROOT, imgPath),
    gtChars: exp.length, gotChars: got.length, editDistance: ed, lcs: lc, lcsRate: Math.round(lc / Math.max(1, exp.length) * 10000) / 100,
    strictCharAccuracy: Math.round((1 - ed / Math.max(1, exp.length)) * 10000) / 100, pageExact: got === exp,
    sub: od.sub, del: od.del, ins: od.ins, slices: res && res.slices || 0, ms: Date.now() - t, error: err || undefined,
    gotHead: got.slice(0, 120), expHead: exp.slice(0, 60) };
  records.push(rec); done.add(gt.page_id); rebuildAgg(); writeOut(); ran++;
  console.error(`[ocr-eval] ${gt.page_id} ${gt.font}@${gt.font_size} len ${got.length}/${exp.length} acc=${rec.strictCharAccuracy}% lcs=${rec.lcsRate}% exact=${rec.pageExact} slices=${rec.slices} ${rec.ms}ms ${err ? 'ERR ' + err.slice(0, 80) : ''}`);
}
const report = writeOut(); const T = report.total;
console.log(JSON.stringify({ out: path.relative(ROOT, outPath), pages: T.pages, strictCharAccuracy: T.strictCharAccuracy, lcsRate: T.lcsRate, pageExact: `${T.pageExact}/${T.pages}`, failed: T.failed, avgMs: T.pages ? Math.round(T.ms / T.pages) : 0 }, null, 1));
console.log('BY FONT', JSON.stringify(report.byFont, null, 1));
console.log('BY SIZE', JSON.stringify(report.bySize, null, 1));
if (records.length < order.length){ console.error('INCOMPLETE', records.length, '/', order.length); process.exit(3); }
