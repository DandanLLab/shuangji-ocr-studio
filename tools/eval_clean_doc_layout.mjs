#!/usr/bin/env node
// 干净文档模式 v001 评测集「拆行 + 行内逐字切片」基线（不跑模型）：
// 用与浏览器同一套 web/app.js computeSlices（无头布局钩子 __SJ_HEADLESS_LAYOUT__），
// 对比 dataset/clean_doc_corpus/v001/eval/labels 的真值行框/字框，输出行检测、行序、逐字切片对齐指标。
// 用法：NODE_PATH=... node --max-old-space-size=1200 tools/eval_clean_doc_layout.mjs [--out reports/clean_doc/eval_v001_layout_baseline.json]
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { initHeadless, decodePng, getSandbox } from './headless_app.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
function arg(name, def = null){ const i = process.argv.indexOf(name); return i >= 0 && process.argv[i + 1] && !String(process.argv[i + 1]).startsWith('--') ? process.argv[i + 1] : (i >= 0 ? true : def); }
const evalDir = path.join(ROOT, 'dataset/clean_doc_corpus/v001/eval');
const outPath = path.join(ROOT, String(arg('--out', 'reports/clean_doc/eval_v001_layout_baseline.json')));
const batch = Number(arg('--batch', 0)) || 0; const resume = !!arg('--resume', false);
const labelFiles = fs.readdirSync(path.join(evalDir, 'labels')).filter(f => f.endsWith('.json')).sort();

const t0 = Date.now();
const st = await initHeadless({ loadModel: false });
console.error('[layout-eval] init', Date.now() - t0, 'ms big=', st.big, 'models=', st.models);
const sandbox = getSandbox();
const layoutFn = sandbox.__SJ_HEADLESS_LAYOUT__;
if (typeof layoutFn !== 'function') { console.error('缺少 __SJ_HEADLESS_LAYOUT__ 钩子'); process.exit(2); }

function iou(a, b){
  const ix0 = Math.max(a[0], b[0]), iy0 = Math.max(a[1], b[1]), ix1 = Math.min(a[2], b[2]), iy1 = Math.min(a[3], b[3]);
  const iw = Math.max(0, ix1 - ix0), ih = Math.max(0, iy1 - iy0);
  const inter = iw * ih;
  const ua = Math.max(0, a[2] - a[0]) * Math.max(0, a[3] - a[1]);
  const ub = Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);
  return inter / Math.max(1, ua + ub - inter);
}
const agg = () => ({ pages: 0, gtLines: 0, detLines: 0, lineTp: 0, lineFp: 0, lineFn: 0, orderOkPages: 0,
  gtChars: 0, charAssigned: 0, charSliceOk: 0, charMerged: 0, charNoCell: 0, extraSlices: 0, missingSlices: 0 });
const all = agg(); const byFont = {}; const bySize = {}; const byGroup = {};
const records = [];
const doneIds = new Set();
if (resume && fs.existsSync(outPath)){ try { const prev = JSON.parse(fs.readFileSync(outPath, 'utf8')); for (const r of (prev.records || [])){ if (r && r.page_id && !r.error){ records.push(r); doneIds.add(r.page_id); } } } catch (e) {} }
console.error('[layout-eval] resume loaded', records.length);
let ran = 0;
function writeOut(){ const T = finalize(all); const rep = { format: 'shuangji-clean-doc-layout-eval', version: 'v001', time: new Date().toISOString(),
  source: path.relative(ROOT, evalDir), note: '仅拆行/逐字切片布局指标，不跑模型识别；墨迹紧致行框 IoU>=0.5 计命中；字切片对齐=按真值字格中心落入唯一预测切片',
  total: T, byFont: Object.fromEntries(Object.entries(byFont).map(([k, v]) => [k, finalize(v)])),
  bySize: Object.fromEntries(Object.entries(bySize).map(([k, v]) => [k, finalize(v)])),
  byGroup: Object.fromEntries(Object.entries(byGroup).map(([k, v]) => [k, finalize(v)])), records };
  fs.mkdirSync(path.dirname(outPath), { recursive: true }); fs.writeFileSync(outPath, JSON.stringify(rep, null, 1)); return rep; }
// 续跑时把已完成的记录重新计入聚合
for (const r0 of records){ const rec=r0; const add0=(o)=>{ o.pages++; o.gtLines += rec.gtLines; o.detLines += rec.detLines; o.lineTp += rec.lineTp; o.lineFp += rec.lineFp; o.lineFn += rec.lineFn; if (rec.lineOrderOk) o.orderOkPages++; o.gtChars += rec.gtChars; o.charSliceOk += rec.charSliceOk; o.charMerged += rec.charMerged; o.charNoCell += rec.charNoCell; o.extraSlices += rec.extraSlices; o.missingSlices += (rec.missingSlices || 0); }; add0(all); (byFont[rec.font] ||= agg()); add0(byFont[rec.font]); (bySize[String(rec.font_size)] ||= agg()); add0(bySize[String(rec.font_size)]); const gk0=rec.font+' @'+rec.font_size; (byGroup[gk0] ||= agg()); add0(byGroup[gk0]); }

for (const lf of labelFiles){
  const gt0 = JSON.parse(fs.readFileSync(path.join(evalDir, 'labels', lf), 'utf8'));
  if (doneIds.has(gt0.page_id)) continue;
  if (batch && ran >= batch) break;
  const gt = JSON.parse(fs.readFileSync(path.join(evalDir, 'labels', lf), 'utf8'));
  const imgPath = path.join(evalDir, 'images', lf.replace(/\.json$/, '.png'));
  const img = decodePng(imgPath);
  const t = Date.now();
  const lay = layoutFn(img.width, img.height, new Uint8ClampedArray(img.data));
  if (lay.error){ console.error('[layout-eval] ERROR', gt.page_id, lay.error); records.push({ page_id: gt.page_id, error: lay.error }); continue; }
  const sx = img.width / lay.w, sy = img.height / lay.h;
  // 按 cell.y 分组为检测行（同一行 cell 的 y 均为行带 y0）
  const rowMap = new Map();
  for (const c of lay.cells || []){
    const key = Number(c.y) | 0;
    if (!rowMap.has(key)) rowMap.set(key, []);
    rowMap.get(key).push(c);
  }
  const rbMap = new Map((lay.rowBoxes || []).map(r => [Number(r.y) | 0, r.bbox]));
  const predRows = Array.from(rowMap.entries()).sort((a, b) => a[0] - b[0]).map(([y, cells]) => {
    const bb = rbMap.get(y) || [0, y, lay.w, y + Math.max(...cells.map(c => c.h))];
    return { y, bbox: [bb[0] * sx, bb[1] * sy, bb[2] * sx, bb[3] * sy], cells: cells.slice().sort((a, b) => a.x - b.x) };
  });
  // 行匹配：按 IoU 贪心一对一（阈值 0.5），并检查行序是否严格递增
  const gtLines = gt.lines.map((ln, idx) => ({ idx, bbox: ln.bbox, line: ln }));
  const pairs = [];
  for (let gi = 0; gi < gtLines.length; gi++) for (let pi = 0; pi < predRows.length; pi++){
    const v = iou(gtLines[gi].bbox, predRows[pi].bbox);
    if (v >= 0.5) pairs.push([v, gi, pi]);
  }
  pairs.sort((a, b) => b[0] - a[0]);
  const g2p = new Map(), p2g = new Map();
  for (const [, gi, pi] of pairs){ if (!g2p.has(gi) && !p2g.has(pi)){ g2p.set(gi, pi); p2g.set(pi, gi); } }
  const matchedSeq = gtLines.filter((_, gi) => g2p.has(gi)).map(g => g2p.get(g.idx));
  const orderOk = matchedSeq.length >= 2 && matchedSeq.every((v, i) => i === 0 || v > matchedSeq[i - 1]);
  const lineTp = g2p.size, lineFn = gtLines.length - lineTp, lineFp = predRows.length - lineTp;
  const rec = { page_id: gt.page_id, font: gt.font, font_style: gt.font_style, font_size: gt.font_size, source: gt.source_id,
    image: path.relative(ROOT, imgPath), resized: [lay.w, lay.h], layout_label: lay.layoutLabel,
    gtLines: gtLines.length, detLines: predRows.length, lineTp, lineFp, lineFn, lineOrderOk: orderOk,
    gtChars: 0, charSliceOk: 0, charMerged: 0, charNoCell: 0, extraSlices: 0, ms: Date.now() - t };
  for (const g of gtLines){
    for (const ch of g.line.chars || []) rec.gtChars++;
    const pi = g2p.get(g.idx);
    if (pi == null) continue;
    const cells = predRows[pi].cells.map(c => ({ x0: c.x * sx, x1: (c.x + c.w) * sx }));
    const centers = (g.line.chars || []).map(ch => doCenter(ch));
    function doCenter(ch){ const b = ch.cell || ch.bbox; return (b[0] + b[2]) / 2; }
    const countByCell = new Array(cells.length).fill(0);
    for (const cx of centers){
      let hit = -1;
      for (let ci = 0; ci < cells.length; ci++){ if (cx >= cells[ci].x0 && cx <= cells[ci].x1){ hit = ci; break; } }
      if (hit < 0) rec.charNoCell++;
      else countByCell[hit]++;
    }
    for (const cnt of countByCell){
      if (cnt === 1) rec.charSliceOk++;
      else if (cnt >= 2) rec.charMerged += cnt;
    }
    const emptyCells = countByCell.filter(v => v === 0).length;
    rec.extraSlices += emptyCells;
    rec.missingSlices = (rec.missingSlices || 0) + (centers.length - countByCell.reduce((a, b) => a + (b > 0 ? b : 0), 0) - rec.charNoCell);
  }
  records.push(rec);
  const add = (o) => { o.pages++; o.gtLines += rec.gtLines; o.detLines += rec.detLines; o.lineTp += rec.lineTp; o.lineFp += rec.lineFp; o.lineFn += rec.lineFn; if (rec.lineOrderOk) o.orderOkPages++;
    o.gtChars += rec.gtChars; o.charSliceOk += rec.charSliceOk; o.charMerged += rec.charMerged; o.charNoCell += rec.charNoCell; o.extraSlices += rec.extraSlices; o.missingSlices += (rec.missingSlices || 0); };
  add(all);
  (byFont[gt.font] ||= agg()); add(byFont[gt.font]);
  (bySize[String(gt.font_size)] ||= agg()); add(bySize[String(gt.font_size)]);
  const gk = gt.font + ' @' + gt.font_size; (byGroup[gk] ||= agg()); add(byGroup[gk]);
  console.error(`[layout-eval] ${gt.page_id} ${gt.font}@${gt.font_size} lines ${rec.lineTp}/${rec.gtLines} det ${rec.detLines} charsOk ${rec.charSliceOk}/${rec.gtChars} merged ${rec.charMerged} extraCell ${rec.extraSlices} ${rec.ms}ms`);
  writeOut(); ran++;
}
function ratio(n, d){ return d ? Math.round(n / d * 10000) / 100 : 0; }
function finalize(o){
  return { ...o,
    lineRecall: ratio(o.lineTp, o.gtLines), linePrecision: ratio(o.lineTp, o.detLines), lineF1: ratio(2 * o.lineTp, o.gtLines + o.detLines),
    orderOkRate: ratio(o.orderOkPages, o.pages), charSliceAlign: ratio(o.charSliceOk, o.gtChars), charMergeRate: ratio(o.charMerged, o.gtChars) };
}
const report = writeOut();
const T = report.total;
console.log(JSON.stringify({ out: path.relative(ROOT, outPath), pages: T.pages, lines: `${T.lineTp}/${T.gtLines} recall=${T.lineRecall}% precision=${T.linePrecision}%`, orderOk: `${T.orderOkPages}/${T.pages}`, charSliceAlign: `${T.charSliceOk}/${T.gtChars} = ${T.charSliceAlign}%`, merged: `${T.charMerged} (${T.charMergeRate}%)`, extraSlices: T.extraSlices }, null, 1));
console.log('BY FONT', JSON.stringify(report.byFont, null, 1));
console.log('BY SIZE', JSON.stringify(report.bySize, null, 1));
if (records.length < labelFiles.length){ console.log('INCOMPLETE', records.length, '/', labelFiles.length); process.exit(3); }
