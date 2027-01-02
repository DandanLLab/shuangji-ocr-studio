#!/usr/bin/env node
// 干净 PDF 图片页（纯图片 / 无可见文本层）拆行与逐字切片：
// 读取 tools/extract_clean_pdf.py 生成的输出目录 manifest.json，对 mode=image 的页图
// 调用前端同一套无头布局钩子 __SJ_HEADLESS_LAYOUT__，输出 pages/<page_id>.layout.json
// 与逐行框/字切片框（坐标已按原图像素还原）；不跑模型。
// 用法：node tools/pdf_clean_images_layout.mjs --dir reports/clean_pdf_extract/<name> [--resume] [--batch N]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { initHeadless, decodePng, getSandbox } from './headless_app.mjs';

function arg(name, def = null){ const i = process.argv.indexOf(name); return i >= 0 && process.argv[i + 1] && !String(process.argv[i + 1]).startsWith('--') ? process.argv[i + 1] : (i >= 0 ? true : def); }
const dirArg = arg('--dir', null);
if (!dirArg || dirArg === true) { console.error('用法：node tools/pdf_clean_images_layout.mjs --dir <提取输出目录> [--resume] [--batch N]'); process.exit(2); }
const outDir = path.resolve(String(dirArg));
const manPath = path.join(outDir, 'manifest.json');
if (!fs.existsSync(manPath)) { console.error('找不到 manifest.json：' + manPath); process.exit(2); }
const resume = !!arg('--resume', false);
const batch = Number(arg('--batch', 0)) || 0;
const r2 = v => Math.round(Number(v) * 100) / 100;
const man = JSON.parse(fs.readFileSync(manPath, 'utf8'));
const pages = Array.isArray(man.pages) ? man.pages : [];
const imagePages = pages.filter(p => p && p.mode === 'image' && p.image);
if (!imagePages.length) {
  console.log(JSON.stringify({ dir: outDir, imagePages: 0, message: '没有 mode=image 的页面，无需拆行' }));
  process.exit(0);
}
const t0 = Date.now();
const st = await initHeadless({ loadModel: false });
const sb = getSandbox();
const layoutFn = sb.__SJ_HEADLESS_LAYOUT__;
if (typeof layoutFn !== 'function') { console.error('缺少 __SJ_HEADLESS_LAYOUT__ 钩子'); process.exit(2); }
console.error('[pdf-images-layout] init', Date.now() - t0, 'ms big=', st.big);
let ran = 0, done = 0, failed = 0;
let stats = { pages: 0, rows: 0, slices: 0 };
for (const rec of imagePages) {
  const pageId = rec.page_id;
  const layoutRel = `pages/${pageId}.layout.json`;
  const layoutAbs = path.join(outDir, layoutRel);
  if (resume && fs.existsSync(layoutAbs)) {
    try {
      const old = JSON.parse(fs.readFileSync(layoutAbs, 'utf8'));
      if (old && old.page_id === pageId && Array.isArray(old.rows)) {
        done++;
        stats.pages++; stats.rows += old.rows.length; stats.slices += (old.slices || 0);
        continue;
      }
    } catch (e) {}
  }
  if (batch && ran >= batch) break;
  const imgPath = path.join(outDir, rec.image);
  if (!fs.existsSync(imgPath)) { console.error(`[pdf-images-layout] 缺图片 ${imgPath}`); failed++; continue; }
  const t = Date.now();
  try {
    const img = decodePng(imgPath);
    const lay = layoutFn(img.width, img.height, new Uint8ClampedArray(img.data));
    if (!lay || lay.error) throw new Error((lay && lay.error) || 'layout returned empty');
    const sx = img.width / lay.w, sy = img.height / lay.h;
    const rowMap = new Map();
    for (const c of lay.cells || []) {
      const key = Number(c.y) | 0;
      if (!rowMap.has(key)) rowMap.set(key, []);
      rowMap.get(key).push({ x: r2(c.x * sx), y: r2(c.y * sy), w: r2(c.w * sx), h: r2(c.h * sy) });
    }
    const rbMap = new Map((lay.rowBoxes || []).map(r => [Number(r.y) | 0, r.bbox]));
    const rows = Array.from(rowMap.entries()).sort((a, b) => a[0] - b[0]).map(([yKey, cells]) => {
      const bb = rbMap.get(yKey) || [0, yKey, lay.w, yKey + Math.max(...cells.map(c => c.h))];
      cells.sort((a, b) => a.x - b.x);
      return {
        y: r2(bb[1] * sy),
        bbox: [r2(bb[0] * sx), r2(bb[1] * sy), r2(bb[2] * sx), r2(bb[3] * sy)],
        cells,
      };
    });
    const out = {
      format: 'shuangji-clean-pdf-layout',
      version: 1,
      page_id: pageId,
      image: rec.image,
      image_size: [img.width, img.height],
      resized: [lay.w, lay.h],
      scale: [r2(sx), r2(sy)],
      layout_type: lay.layoutType || '',
      layout_label: lay.layoutLabel || '',
      rows,
      slices: (lay.cells || []).length,
      cells: lay.cells || [],
      ms: Date.now() - t,
    };
    fs.writeFileSync(layoutAbs, JSON.stringify(out, null, 2));
    // 更新页面 JSON 的布局摘要
    const pgPath = path.join(outDir, rec.json || `pages/${pageId}.json`);
    if (fs.existsSync(pgPath)) {
      const pg = JSON.parse(fs.readFileSync(pgPath, 'utf8'));
      pg.layout = { file: layoutRel, layout_type: out.layout_type, layout_label: out.layout_label, rows: rows.length, slices: out.slices, split_lines: false };
      fs.writeFileSync(pgPath, JSON.stringify(pg, null, 2));
    }
    rec.layout = { file: layoutRel, rows: rows.length, slices: out.slices, layout_label: out.layout_label };
    rec.lines = rows.length;
    if (rec.stats && typeof rec.stats === 'object') { rec.stats.lines = rows.length; rec.stats.slices = out.slices; }
    man.layout_stats = { pages: stats.pages + 1, rows: stats.rows + rows.length, slices: stats.slices + out.slices };
    fs.writeFileSync(manPath, JSON.stringify(man, null, 2));
    done++; ran++; stats.pages++; stats.rows += rows.length; stats.slices += out.slices;
    console.error(`[pdf-images-layout] ${pageId} rows=${rows.length} slices=${out.slices} ${Date.now() - t}ms`);
  } catch (e) {
    failed++;
    console.error(`[pdf-images-layout] ERROR ${pageId}: ${e && e.message || e}`);
  }
}
man.layout_stats = { pages: stats.pages, rows: stats.rows, slices: stats.slices };
fs.writeFileSync(manPath, JSON.stringify(man, null, 2));
const total = imagePages.length;
const incomplete = done < total;
console.log(JSON.stringify({ dir: outDir, imagePages: total, done, rows: stats.rows, slices: stats.slices, failed, incomplete }, null, 1));
if (incomplete) process.exit(3);
process.exit(0);
