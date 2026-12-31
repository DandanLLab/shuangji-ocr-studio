import { createRequire } from 'module'; const require = createRequire(import.meta.url); import fs from 'fs';
const { chromium } = require('/opt/vm/preinstall/npm-global/lib/node_modules/playwright');
const [,, manifestArg, startArg='0', endArg='', outArg='reports/align_hd_dbg.jsonl'] = process.argv;
const manifest = JSON.parse(fs.readFileSync(manifestArg, 'utf8'));
const start = parseInt(startArg, 10), end = endArg ? parseInt(endArg, 10) : manifest.length;
const browser = await chromium.launch({ headless: true, executablePath: '/usr/local/bin/chromium', args: ['--no-sandbox', '--disable-gpu'] });
const page = await browser.newPage(); const errs = []; page.on('pageerror', e => errs.push(String(e)));
await page.addInitScript(() => { window.__SHUANGJI_BENCH_HONEST__ = true; window.__SJ_BENCH_DEBUG_FAST__ = true; });
await page.goto('http://127.0.0.1:8795/%E9%9C%9C%E8%BF%B9.html', { waitUntil: 'load', timeout: 60000 });
await page.addScriptTag({ path: 'web/font_align_hd.js' });
await page.addScriptTag({ path: 'web/font_align_hd_data.js' });
await page.evaluate(async () => { window.__SJ_HD_MODEL__ = await window.__SJ_FONT_ALIGN_HD__.decode(); try { window.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs = 0; window.__SHUANGJI_CONFIG__.frontend.refineCandidateCount = 8; } catch (e) {} });
await page.waitForFunction(() => ((document.getElementById('modelStatus') || {}).textContent || '').includes('专家模型'), null, { timeout: 30000 }).catch(() => {});
const out = fs.createWriteStream(outArg, { flags: 'w' });
for (let i = start; i < end; i++){
  const item = manifest[i];
  const prevId = await page.evaluate(() => { try { const x = window.__SJ_BENCH_DEBUG__(); return x && x.id || ''; } catch (e) { return ''; } });
  await page.evaluate(() => { const o = document.getElementById('matchOutput'); if (o) o.innerHTML = ''; });
  await page.setInputFiles('#fileInput', item.image);
  for (let k = 0; k < 200; k++){ const d = await page.evaluate(() => { try { const x = window.__SJ_BENCH_DEBUG__(); return { id: x && x.id, pid: x && x.pid }; } catch (e) { return {}; } }); if (d.id && d.id !== prevId && d.pid === d.id) break; await page.waitForTimeout(15); }
  await page.evaluate(() => { const o = document.getElementById('matchOutput'); if (o) o.innerHTML = ''; });
  const s = Date.now(); let txt = '', last = '', stable = 0;
  while (Date.now() - s < 5000){
    const res = await page.evaluate(() => { const o = document.getElementById('matchOutput'); if (!o) return { t: '', typ: 'empty' }; const rt = o.querySelector('.result-text'); if (rt) { const v = (rt.textContent || '').trim(); return v ? { t: v, typ: 'text' } : { t: '', typ: 'nomatch' }; } const t = (o.innerText || o.textContent || '').trim(); if (!t) return { t: '', typ: 'empty' }; if (t.startsWith('识别中') || t.startsWith('识别结果会显示')) return { t: '', typ: 'busy' }; return { t: t.split('\n')[0].trim(), typ: 'text' }; });
    if (res.typ === 'text' && res.t){ if (res.t === last){ stable++; if (stable >= 2){ txt = res.t; break; } } else { stable = 0; last = res.t; } }
    await page.waitForTimeout(20);
  }
  const hd = await page.evaluate(() => {
    try {
      const sk = window.__SJ_DEBUG_LAST_SKEL_HD__(); if (!sk) return null;
      const r = window.__SJ_LAST_REFINE_DEBUG__ || {}; const cands = Object.keys(r.cands || {});
      const rawTop = (r.rawTop || []).map(x => x[0]);
      const list = Array.from(new Set([...cands, ...rawTop.slice(0, 12)]));
      const scores = {};
      for (const ch of list){ const d = window.__SJ_FONT_ALIGN_HD__.detail(window.__SJ_HD_MODEL__, ch, sk); scores[ch] = { s: +d.score.toFixed(4), cham: +d.cham.toFixed(4), iou: +d.iou.toFixed(4), fam: d.fam }; }
      return { scores, cands: r.cands || {}, triggered: !!r.triggered };
    } catch (e) { return { err: String(e) }; }
  });
  out.write(JSON.stringify({ id: item.id, label: item.label, source: item.source || '', got: txt, hd }) + '\n');
  if ((i - start + 1) % 20 === 0) console.error('done', i - start + 1, 'errs', errs.length);
}
out.end(); await browser.close(); console.error('DONE errs', errs.length);
