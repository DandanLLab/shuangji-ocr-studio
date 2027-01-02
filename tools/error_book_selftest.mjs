import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const cwd = process.cwd();
const b = await chromium.launch({ headless: true, executablePath: '/usr/local/bin/chromium', args: ['--no-sandbox','--disable-gpu','--allow-file-access-from-files'] });
const p = await b.newPage();
const errs = []; p.on('pageerror', e => errs.push(String(e)));
await p.goto('file://' + cwd + '/霜迹.html');
try { await p.waitForFunction(() => !!window.__SHUANGJI_ONE_BIG_MODEL__ || (window.__SHUANGJI_HEADLESS_STATUS__ && window.__SHUANGJI_HEADLESS_STATUS__().models > 0), null, { timeout: 120000 }); } catch(e) { await p.waitForTimeout(2500); }
await p.waitForTimeout(800);
let pass = 0, total = 0;
function check(name, ok, extra){ total++; if (ok) pass++; console.log((ok ? 'PASS' : 'FAIL'), name, extra || ''); }
const api = await p.evaluate(() => !!window.__SHUANGJI_ERROR_BOOK__);
check('错题本 API 已注册', api);
const hasUi = await p.evaluate(() => ['errorBookCard','errorBookSummary','errorBookList','errorBookFilter','errorBookCaptureBtn','errorBookImportInput'].every(id => !!document.getElementById(id)));
check('错题本 UI 面板存在', hasUi);
// 1) 队列添加/去重
const r1 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__; eb.clear();
  const c = document.createElement('canvas'); c.width = 120; c.height = 90; const cx = c.getContext('2d'); cx.fillStyle = '#fff'; cx.fillRect(0,0,120,90); cx.fillStyle = '#000'; cx.font = '42px sans-serif'; cx.fillText('甲', 42, 58); const thumb = c.toDataURL('image/png');
  const base = { source: 'low-confidence', imageName: 'selftest.png', sliceIndex: 0, localChar: '甲', localScore: 0.5, gap: 0.01, candidates: [{char:'甲',score:0.5},{char:'乙',score:0.49}], suggestedChar: '乙', note: '低置信测试', thumb };
  const n1 = eb.add(base);
  const n2 = eb.add(base);
  return { n1, n2, sum: eb.summary(), html: document.getElementById('errorBookList').innerText };
});
check('错题入队并去重', r1.n1 === 1 && r1.n2 === 0 && r1.sum.pending === 1, JSON.stringify(r1.sum));
check('待确认队列渲染', /甲/.test(r1.html) && /待确认/.test(await p.locator('#errorBookSummary').innerText()));
// 2) 确认入库并复用训练入口（数据集样本增加，原识别不受影响）
const before = await p.evaluate(() => {
  const sel = document.getElementById('datasetSelect');
  const ds = Array.from(sel.options).find(o => o.selected);
  return { dsName: ds ? ds.textContent : '', sampleCount: document.querySelectorAll('#sampleList .sample-card').length };
});
const r2 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__; const it = eb.read()[0];
  const c = eb.confirm(it.id, '乙');
  const list = eb.read(); const s = eb.summary();
  return { c, status: list[0].status, label: list[0].label, confirmedIn: list[0].confirmedIn, summary: s, sampleCount: document.querySelectorAll('#sampleList .sample-card').length, statusTxt: document.getElementById('errorBookStatus').textContent };
});
check('确认写入当前数据集', r2.c.ok && r2.status === 'confirmed' && r2.label === '乙' && r2.sampleCount > before.sampleCount, JSON.stringify({ before: before.sampleCount, after: r2.sampleCount, ds: r2.confirmedIn }));
// 3) 导出队列 / 导出已确认训练集
const r3 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__;
  const q = eb.exportQueueText().trim().split('\n').filter(Boolean).map(JSON.parse);
  const ds = eb.confirmedDataset();
  return { qLen: q.length, qLabel: q[0] && q[0].label, dsFormat: ds.format, dsItems: ds.itemCount, dsSamples: ds.datasets[0].samples.length, dsLabel: ds.datasets[0].samples[0] && ds.datasets[0].samples[0].label };
});
check('导出队列 JSONL', r3.qLen === 1 && r3.qLabel === '乙');
check('导出已确认训练集 snow-glyph-dataset', r3.dsFormat === 'snow-glyph-dataset' && r3.dsItems === 1 && r3.dsSamples === 1 && r3.dsLabel === '乙');
// 4) 导入队列（合并去重）
const r4 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__;
  const txt = JSON.stringify({ items: [
    { source: 'teacher-label-fail', imageName: 'selftest2.png', sliceIndex: 2, localChar: '丙', teacherChar: '丁', suggestedChar: '丁', note: '教师失败测试', status: 'pending' },
    { source: 'low-confidence', imageName: 'selftest.png', sliceIndex: 0, localChar: '甲', localScore: 0.5, gap: 0.01, candidates: [{char:'甲',score:0.5},{char:'乙',score:0.49}], suggestedChar: '乙', note: '低置信测试', status: 'pending' }
  ]});
  const n = eb.importText(txt, 'import.json');
  return { n, sum: eb.summary() };
});
check('导入错题队列并去重', r4.n === 1 && r4.sum.total === 2 && r4.sum.pending === 1 && r4.sum.confirmed === 1, JSON.stringify(r4.sum));
// 5) 真实识别 -> 采集当前识别结果；确认不改写识别原文
const prevTxt = await p.locator('#matchOutput').innerText().catch(()=> '');
await p.setInputFiles('#fileInput', 'dataset/provided_materials/images/icon_ni.png');
try { await p.waitForFunction((prev) => { const t = (document.querySelector('#matchOutput') && document.querySelector('#matchOutput').innerText) || ''; return !!t && !t.includes('识别中') && t !== prev; }, prevTxt, { timeout: 60000 }); } catch(e) { await p.waitForTimeout(3500); }
await p.waitForTimeout(500);
const r5 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__; const before = eb.summary();
  const added = eb.captureCurrent();
  const after = eb.summary();
  const pending = eb.read().find(x => x.status === 'pending' && x.source === 'user-flag');
  const outBefore = document.querySelector('#matchOutput').innerText;
  const c = pending ? eb.confirm(pending.id, pending.localChar || pending.suggestedChar || '你') : null;
  const outAfter = document.querySelector('#matchOutput').innerText;
  return { before, added, after, hasPending: !!pending, c, outBefore, outAfter };
});
check('真实识别采集到错题本', r5.added >= 1 && r5.after.total >= r5.before.total + 1, JSON.stringify({ added: r5.added, after: r5.after }));
check('确认错题不改写识别原文', r5.c && r5.c.ok && r5.outAfter === r5.outBefore, JSON.stringify({ ok: r5.c && r5.c.ok, before: r5.outBefore && r5.outBefore.slice(0,80), after: r5.outAfter && r5.outAfter.slice(0,80) }));
// 6) 教师失败/分歧记录 API 可写入
const r6 = await p.evaluate(() => {
  const eb = window.__SHUANGJI_ERROR_BOOK__;
  const n = eb.addTeacherLabelFailure('自测教师失败', { localText: '测试', tessText: '错', conf: 30 });
  return { n, sum: eb.summary() };
});
check('教师失败可进入错题本', r6.n === 1, JSON.stringify(r6.sum));
console.log('错题本自检', pass + '/' + total, 'pageErrors', errs.length, errs.slice(0,2));
await b.close();
process.exit(pass === total && errs.length === 0 ? 0 : 1);
