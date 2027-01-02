#!/usr/bin/env node
// 干净文档 v001 评测：行检测 / 行序 / 逐字严格准确率 / LCS 相似度 / CER / 页级完全匹配
// 用法：
//   node tools/eval_clean_doc.mjs --pages v001_eval_0001,v001_eval_0002 --out reports/clean_doc/v001_baseline_pilot.json --md reports/clean_doc/v001_baseline_pilot.md
//   node tools/eval_clean_doc.mjs --all --resume --out reports/clean_doc/v001_baseline.json --md reports/clean_doc/v001_baseline_report.md
// 默认纯前端识别（不启用后端原生加速，结果与浏览器纯前端模式一致）；加 --native 可启用后端原生加速（速度更快，结果可能与纯前端有细微差异）。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';
import { createOCR } from '../api/shuangji_ocr.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
function arg(name, def = ''){ const i = args.indexOf('--' + name); return i >= 0 && i + 1 < args.length ? args[i + 1] : def; }
function has(name){ return args.includes('--' + name); }
const corpusDir = path.join(ROOT, 'dataset/clean_doc_corpus/v001');
const manifest = JSON.parse(fs.readFileSync(path.join(corpusDir, 'manifest.json'), 'utf8'));
let evalPages = (manifest.pages || []).filter(p => p.split === 'eval');
if (!evalPages.length) throw new Error('v001 manifest 中没有 eval 页面');
const pagesArg = arg('pages', '');
if (pagesArg) {
  const ids = new Set(pagesArg.split(',').map(s => s.trim()).filter(Boolean));
  evalPages = evalPages.filter(p => ids.has(p.page_id));
}
if (has('sample')) {
  const n = Math.max(1, parseInt(arg('sample', '4'), 10));
  const out = []; for (let k = 0; k < n; k++){ const idx = Math.round(k * (evalPages.length - 1) / Math.max(1, n - 1)); if (!out.includes(evalPages[idx])) out.push(evalPages[idx]); }
  evalPages = out;
}
if (has('limit')) evalPages = evalPages.slice(0, Math.max(1, parseInt(arg('limit', '1'), 10)));
const outFile = path.resolve(ROOT, arg('out', 'reports/clean_doc/v001_baseline.json'));
const mdFile = path.resolve(ROOT, arg('md', outFile.replace(/\.json$/i, '.md')));
const useNative = has('native');
const quant = arg('quant', 'raw');
fs.mkdirSync(path.dirname(outFile), { recursive: true });
fs.mkdirSync(path.dirname(mdFile), { recursive: true });

let appSha = ''; try { appSha = crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'web/app.js'))).digest('hex'); } catch (e) {}
let report = { format: 'shuangji-clean-doc-eval-v1', version: 'v001', created: new Date().toISOString(), mode: useNative ? 'node-api+native-accel' : 'node-api-pure-frontend', quant, app_sha256: appSha, engine: null, records: [], errors: [] };
if (has('resume') && fs.existsSync(outFile)) {
  try { const old = JSON.parse(fs.readFileSync(outFile, 'utf8')); if (old && old.format === report.format && Array.isArray(old.records)){ report = Object.assign(old, { mode: report.mode, quant }); } } catch (e) {}
}
if (has('merge')) {
  const files = arg('merge', '').split(',').map(s => s.trim()).filter(Boolean);
  const byId = new Map();
  for (const f of files){ try { const d = JSON.parse(fs.readFileSync(path.resolve(ROOT, f), 'utf8')); for (const r of (d.records || [])) byId.set(r.page_id, r); for (const e of (d.errors || [])) if (!report.errors.some(x => x.page_id === e.page_id)) report.errors.push(e); } catch (e) { console.error('[eval_clean_doc] merge skip', f, e.message); } }
  report.records = Array.from(byId.values());
}
const doneIds = new Set(report.records.map(r => r.page_id));
const todo = has('merge') ? [] : evalPages.filter(p => !doneIds.has(p.page_id));
console.log(`[eval_clean_doc] pages total=${evalPages.length} todo=${todo.length} mode=${report.mode} quant=${quant}`);
if (todo.length) {
  const ocr = await createOCR({ quant, silent: true, nativeBackend: useNative });
  try { report.engine = ocr.status ? ocr.status() : null; } catch (e) {}
  for (const pg of todo) {
    const t0 = Date.now();
    const imgPath = path.join(corpusDir, pg.image);
    const label = JSON.parse(fs.readFileSync(path.join(corpusDir, pg.label), 'utf8'));
    let r;
    try {
      r = await ocr.recognizeFile(imgPath, {});
    } catch (e) {
      report.errors.push({ page_id: pg.page_id, error: String(e && e.stack || e) });
      console.error(`[eval_clean_doc] ERROR ${pg.page_id}: ${e && e.message || e}`);
      continue;
    }
    const rec = evaluatePage(pg, label, r, Date.now() - t0);
    report.records.push(rec);
    fs.writeFileSync(outFile, JSON.stringify(report, null, 2));
    console.log(`[eval_clean_doc] ${pg.page_id} ${pg.font} ${pg.font_size}px ${pg.source_id}: lines ${rec.line_matched}/${rec.gt_lines} (pred ${rec.pred_lines}) strict=${(rec.strict_char_acc*100).toFixed(2)}% cer=${(rec.cer*100).toFixed(2)}% pageExact=${rec.page_exact} ms=${rec.ms}`);
  }
}
report.summary = summarize(report.records);
report.updated = new Date().toISOString();
fs.writeFileSync(outFile, JSON.stringify(report, null, 2));
fs.writeFileSync(mdFile, renderMarkdown(report));
console.log(`[eval_clean_doc] wrote ${path.relative(ROOT, outFile)} and ${path.relative(ROOT, mdFile)}`);
process.exit(0);

function unionBox(cells){
  let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
  for (const c of cells){ if (!c) continue; x0 = Math.min(x0, c.x); y0 = Math.min(y0, c.y); x1 = Math.max(x1, c.x + c.w); y1 = Math.max(y1, c.y + c.h); }
  return { x0, y0, x1, y1, empty: x1 < 0 };
}
function iou(a, b){
  if (!a || !b || a.empty || b.empty) return 0;
  const ix0 = Math.max(a.x0, b.x0), iy0 = Math.max(a.y0, b.y0), ix1 = Math.min(a.x1, b.x1), iy1 = Math.min(a.y1, b.y1);
  const iw = Math.max(0, ix1 - ix0), ih = Math.max(0, iy1 - iy0), inter = iw * ih;
  const ua = (a.x1 - a.x0) * (a.y1 - a.y0) + (b.x1 - b.x0) * (b.y1 - b.y0) - inter;
  return ua > 0 ? inter / ua : 0;
}
function lcsAndLev(a, b){
  const n = a.length, m = b.length;
  if (!n || !m) return { lcs: 0, lev: Math.max(n, m) };
  let prevL = new Uint16Array(m + 1), curL = new Uint16Array(m + 1);
  let prevD = new Uint16Array(m + 1), curD = new Uint16Array(m + 1);
  for (let j = 0; j <= m; j++){ prevL[j] = 0; prevD[j] = j; }
  for (let i = 1; i <= n; i++){
    curL[0] = 0; curD[0] = i; const ca = a.charCodeAt(i - 1);
    for (let j = 1; j <= m; j++){
      const cb = b.charCodeAt(j - 1);
      curL[j] = ca === cb ? (prevL[j - 1] + 1) : Math.max(prevL[j], curL[j - 1]);
      const sub = prevD[j - 1] + (ca === cb ? 0 : 1);
      const del = prevD[j] + 1, ins = curD[j - 1] + 1;
      let v = sub < del ? sub : del; if (ins < v) v = ins;
      curD[j] = v;
    }
    const tL = prevL; prevL = curL; curL = tL;
    const tD = prevD; prevD = curD; curD = tD;
  }
  return { lcs: prevL[m], lev: prevD[m] };
}
function lisLength(arr){
  if (!arr.length) return 0;
  const d = [];
  for (const x of arr){ let lo = 0, hi = d.length; while (lo < hi){ const mid = (lo + hi) >> 1; if (d[mid] < x) lo = mid + 1; else hi = mid; } d[lo] = x; }
  return d.length;
}
function evaluatePage(pg, label, r, wallMs){
  const detail = Array.isArray(r.detail) ? r.detail : [];
  const slices = detail.filter(d => d && d.cell && isFinite(d.cell.x) && isFinite(d.cell.y) && isFinite(d.cell.w) && isFinite(d.cell.h) && (d.cell.w > 0) && (d.cell.h > 0));
  // 预测行：按字符切片竖直中心聚类，行内按 x 排序
  const items = slices.map(d => ({ label: d.label || '', cell: d.cell, cx: d.cell.x + d.cell.w / 2, cy: d.cell.y + d.cell.h / 2, h: d.cell.h, x: d.cell.x }));
  const hs = items.map(it => it.h).sort((a, b) => a - b); const medH = hs.length ? hs[Math.floor(hs.length / 2)] : 20;
  const gapThr = Math.max(4, medH * 0.60);
  items.sort((a, b) => a.cy - b.cy || a.x - b.x);
  const groups = [];
  for (const it of items){
    let g = groups[groups.length - 1];
    if (!g || Math.abs(it.cy - g.meanCy) > gapThr){ g = { items: [], sumCy: 0, meanCy: it.cy }; groups.push(g); }
    g.items.push(it); g.sumCy += it.cy; g.meanCy = g.sumCy / g.items.length;
  }
  const predLines = groups.map((g, idx) => {
    const rows = g.items.slice().sort((a, b) => a.x - b.x);
    const b = unionBox(rows.map(x => x.cell));
    return { idx, text: rows.map(x => x.label).join(''), cells: rows.length, bbox: b, cy: g.meanCy };
  }).sort((a, b) => a.cy - b.cy);
  predLines.forEach((l, i) => l.idx = i);
  const gtLines = (label.lines || []).map((l, idx) => ({ idx, text: l.text || '', bbox: { x0: l.bbox[0], y0: l.bbox[1], x1: l.bbox[2], y1: l.bbox[3], empty: false } }));
  // 行框 IoU≥0.5 贪心一对一匹配
  const pairs = [];
  for (const g of gtLines) for (const p of predLines){ const v = iou(g.bbox, p.bbox); if (v >= 0.5) pairs.push({ gi: g.idx, pi: p.idx, iou: v }); }
  pairs.sort((a, b) => b.iou - a.iou);
  const usedG = new Set(), usedP = new Set(), matched = [];
  for (const pr of pairs){ if (usedG.has(pr.gi) || usedP.has(pr.pi)) continue; usedG.add(pr.gi); usedP.add(pr.pi); matched.push(pr); }
  matched.sort((a, b) => a.gi - b.gi);
  const orderAcc = matched.length ? lisLength(matched.map(m => m.pi)) / matched.length : 0;
  const gtFlat = gtLines.map(l => l.text).join('');
  const predFlat = predLines.map(l => l.text).join('');
  const { lcs, lev } = lcsAndLev(gtFlat, predFlat);
  const gtChars = gtFlat.length, predChars = predFlat.length;
  let posMatch = 0; for (let i = 0; i < Math.min(gtChars, predChars); i++) if (gtFlat.charCodeAt(i) === predFlat.charCodeAt(i)) posMatch++;
  let lineExact = 0, matchedPredChars = 0, matchedGtChars = 0, matchedEdits = 0;
  const mMap = new Map(matched.map(m => [m.gi, m.pi]));
  for (const g of gtLines){
    if (mMap.has(g.idx)){
      const p = predLines[mMap.get(g.idx)];
      matchedGtChars += g.text.length; matchedPredChars += p.text.length;
      if (p.text === g.text) lineExact++;
      matchedEdits += lcsAndLev(g.text, p.text).lev;
    }
  }
  return {
    page_id: pg.page_id, font: pg.font, font_size: pg.font_size, line_height: pg.line_height, source_id: pg.source_id, source_title: pg.source_title,
    image: pg.image, label: pg.label,
    gt_lines: gtLines.length, pred_lines: predLines.length, line_matched: matched.length,
    line_recall: gtLines.length ? matched.length / gtLines.length : 0,
    line_precision: predLines.length ? matched.length / predLines.length : 0,
    line_order_acc: orderAcc,
    line_exact: lineExact, line_exact_rate: gtLines.length ? lineExact / gtLines.length : 0,
    line_char_acc: gtChars ? Math.max(0, 1 - (matchedEdits + (gtChars - matchedGtChars)) / gtChars) : 0,
    matched_gt_chars: matchedGtChars, matched_line_edits: matchedEdits,
    gt_chars: gtChars, pred_chars: predChars, slices: r.slices || slices.length, recognized: detail.filter(d => d.label).length,
    lcs, lev, strict_char_acc: gtChars ? lcs / gtChars : 0, strict_precision: predChars ? lcs / predChars : 0,
    strict_f1: (gtChars + predChars) ? (2 * lcs) / (gtChars + predChars) : 0,
    cer: gtChars ? lev / gtChars : 1, positional_acc: gtChars ? posMatch / gtChars : 0,
    page_exact: gtFlat === predFlat,
    ms: r.ms != null ? r.ms : wallMs, wall_ms: wallMs,
    extra_pages_ms: 0,
    text_gt: gtFlat, text_pred: predLines.map(l => l.text).join('\n'),
    pred_line_boxes: predLines.map(l => ({ text: l.text, cells: l.cells, bbox: [l.bbox.x0, l.bbox.y0, l.bbox.x1, l.bbox.y1] })),
    matched_pairs: matched.map(m => ({ gt: m.gi, pred: m.pi, iou: +m.iou.toFixed(3) }))
  };
}
function avg(a){ return a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0; }
function summarize(records){
  const valid = records || [];
  const T = { pages: valid.length, gt_lines: 0, pred_lines: 0, line_matched: 0, gt_chars: 0, pred_chars: 0, lcs: 0, lev: 0,
    line_exact: 0, line_order_acc: avg(valid.map(r => r.line_order_acc)), line_recall: avg(valid.map(r => r.line_recall)), line_precision: avg(valid.map(r => r.line_precision)),
    strict_char_acc: avg(valid.map(r => r.strict_char_acc)), strict_precision: avg(valid.map(r => r.strict_precision)), strict_f1: avg(valid.map(r => r.strict_f1)),
    cer: avg(valid.map(r => r.cer)), positional_acc: avg(valid.map(r => r.positional_acc)), line_exact_rate: avg(valid.map(r => r.line_exact_rate)), line_char_acc: avg(valid.map(r => r.line_char_acc)), page_exact: valid.filter(r => r.page_exact).length };
  for (const r of valid){ for (const k of ['gt_lines','pred_lines','line_matched','gt_chars','pred_chars','lcs','lev','line_exact']) T[k] += r[k]; }
  T.weighted_strict_char_acc = T.gt_chars ? T.lcs / T.gt_chars : 0;
  T.weighted_cer = T.gt_chars ? T.lev / T.gt_chars : 0;
  T.weighted_line_recall = T.gt_lines ? T.line_matched / T.gt_lines : 0;
  T.weighted_line_precision = T.pred_lines ? T.line_matched / T.pred_lines : 0;
  const group = (keyFn) => {
    const m = new Map(); for (const r of valid){ const k = keyFn(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); }
    const out = {}; for (const [k, arr] of m) out[k] = { pages: arr.length, gt_chars: arr.reduce((s,r)=>s+r.gt_chars,0), strict_char_acc: avg(arr.map(r=>r.strict_char_acc)), weighted_strict_char_acc: (() => { const g=arr.reduce((s,r)=>s+r.gt_chars,0), l=arr.reduce((s,r)=>s+r.lcs,0); return g?l/g:0; })(), cer: avg(arr.map(r=>r.cer)), line_recall: avg(arr.map(r=>r.line_recall)), line_order_acc: avg(arr.map(r=>r.line_order_acc)), line_exact_rate: avg(arr.map(r=>r.line_exact_rate)), line_char_acc: avg(arr.map(r=>r.line_char_acc)), page_exact: arr.filter(r=>r.page_exact).length };
    return out;
  };
  return { total: T, by_font: group(r => r.font), by_font_size: group(r => String(r.font_size)), by_source: group(r => r.source_title || r.source_id) };
}
function pct(v){ return (100 * (Number(v) || 0)).toFixed(2) + '%'; }
function renderMarkdown(rep){
  const s = rep.summary || summarize(rep.records || []);
  const T = s.total; const L = [];
  L.push('# 干净文档 v001 基线评测报告（自动生成）');
  L.push('');
  L.push(`- 生成时间：${rep.updated || rep.created}`);
  L.push(`- 模式：${rep.mode}；量化档：${rep.quant}；引擎：${(rep.engine && (rep.engine.status || rep.engine.lastError)) || '自研统一大模型（纯前端无头）'}`);
  L.push(`- 评测页数：${T.pages}（v001 eval 锁定集；样本不足时只统计已跑页，不虚报全量）`);
  L.push(`- 口径：逐字严格准确率 = LCS 精确匹配字数 / GT 字数；CER = Levenshtein 编辑距离 / GT 字数；行匹配 = 预测字切片按 y 聚类行框与 GT 行框 IoU≥0.5 一对一贪心匹配；行序正确率 = 匹配行按 GT 顺序的 LIS 占比；页级完全匹配 = 整页去换行文本完全相等。`);
  L.push('');
  L.push('## 总体');
  L.push('');
  L.push('| 指标 | 数值 |');
  L.push('|---|---:|');
  L.push(`| 评测页数 | ${T.pages} |`);
  L.push(`| GT 行数 / 预测行数 / 匹配行数 | ${T.gt_lines} / ${T.pred_lines} / ${T.line_matched} |`);
  L.push(`| 行检测召回（加权） | ${pct(T.weighted_line_recall)} |`);
  L.push(`| 行检测精确（加权） | ${pct(T.weighted_line_precision)} |`);
  L.push(`| 行序正确率（页均） | ${pct(T.line_order_acc)} |`);
  L.push(`| 行文本完全匹配 | ${T.line_exact} / ${T.gt_lines} = ${pct(T.gt_lines ? T.line_exact / T.gt_lines : 0)} |`);
  L.push(`| 行级逐字准确率（页均 / 加权） | ${pct(T.line_char_acc)} |`);
  L.push(`| 逐字严格准确率（LCS/GT，加权） | ${pct(T.weighted_strict_char_acc)}（页均 ${pct(T.strict_char_acc)}） |`);
  L.push(`| 逐字严格精确率 / F1 | ${pct(T.strict_precision)} / ${pct(T.strict_f1)} |`);
  L.push(`| 序列相似度（2×LCS/(GT+预测)，页均） | ${pct(T.pages ? (2 * T.lcs) / Math.max(1, T.gt_chars + T.pred_chars) : 0)} |`);
  L.push(`| CER（编辑距离/GT，加权） | ${pct(T.weighted_cer)}（页均 ${pct(T.cer)}） |`);
  L.push(`| 逐位置严格准确率（不做对齐） | ${pct(T.positional_acc)} |`);
  L.push(`| 页级完全匹配 | ${T.page_exact} / ${T.pages} = ${pct(T.pages ? T.page_exact / T.pages : 0)} |`);
  L.push(`| GT 字数 / 预测字数 / LCS | ${T.gt_chars} / ${T.pred_chars} / ${T.lcs} |`);
  L.push('');
  L.push('## 分页明细');
  L.push('');
  L.push('| 页面 | 来源 | 字体 | 字号 | GT行/预测行/匹配 | 行召回 | 行序 | 行完全匹配 | 逐字严格 | CER | 页完全 | 耗时s |');
  L.push('|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|');
  for (const r of (rep.records || [])){
    L.push(`| ${r.page_id} | ${r.source_title || r.source_id} | ${r.font} | ${r.font_size} | ${r.gt_lines}/${r.pred_lines}/${r.line_matched} | ${pct(r.line_recall)} | ${pct(r.line_order_acc)} | ${r.line_exact}/${r.gt_lines} | ${pct(r.strict_char_acc)} | ${pct(r.cer)} | ${r.page_exact ? '是' : '否'} | ${((r.ms || 0) / 1000).toFixed(1)} |`);
  }
  L.push('');
  const table = (title, obj) => {
    L.push(`## ${title}`); L.push('');
    L.push('| 分组 | 页数 | 字数 | 逐字严格（页均） | 逐字严格（加权） | CER（页均） | 行召回 | 行序 | 行完全匹配率 | 行级逐字 | 页完全匹配 |');
    L.push('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|');
    for (const [k, v] of Object.entries(obj || {})){
      L.push(`| ${k} | ${v.pages} | ${v.gt_chars} | ${pct(v.strict_char_acc)} | ${pct(v.weighted_strict_char_acc)} | ${pct(v.cer)} | ${pct(v.line_recall)} | ${pct(v.line_order_acc)} | ${pct(v.line_exact_rate)} | ${pct(v.line_char_acc)} | ${v.page_exact}/${v.pages} |`);
    }
    L.push('');
  };
  table('按字体', s.by_font); table('按字号', s.by_font_size); table('按来源', s.by_source);
  if (rep.errors && rep.errors.length){ L.push('## 错误'); L.push(''); for (const e of rep.errors) L.push(`- ${e.page_id}: ${e.error}`); L.push(''); }
  L.push('## 备注'); L.push('');
  L.push('- 页图 1240×1754 进入前端后按最长边 1500 等比缩小为 1060×1500（与浏览器 canvas 行为一致）；无头模式已补齐 canvas 缩放下采样。');
  L.push('- v001 eval 为锁定评测集，本源报告只评测不回流训练。');
  L.push('');
  return L.join('\n');
}
