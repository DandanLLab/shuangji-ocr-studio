// Tesseract.js 教师模型（web/tesseract_aux.js v2.0）纯算法自测：
//   node tools/tesseract_teacher_selftest.mjs
// 覆盖：默认关闭开关、教师先验重排、教师打分判定、行框校验、逐片教师打标、blocks 提取。
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
const require = createRequire(import.meta.url);
const aux = require('../web/tesseract_aux.js');

let pass = 0;
function ok(name, fn) { fn(); pass++; console.log('PASS', name); }

ok('版本与角色', () => {
  assert.equal(aux.version, '2.0');
  assert.equal(aux.role, 'teacher-training-only');
});

ok('教师模型默认关闭（无 localStorage / 无配置）', () => {
  delete globalThis.__SHUANGJI_CONFIG__;
  delete globalThis.localStorage;
  assert.equal(aux.enabled(), false);
});

ok('开关：localStorage 1 开 / 0 关；配置 enabled=true 才默认开', () => {
  const store = {};
  globalThis.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } };
  delete globalThis.__SHUANGJI_CONFIG__;
  assert.equal(aux.enabled(), false);
  store['shuangji_tesseract_aux'] = '1';           // 旧 V38.2 键不再生效
  assert.equal(aux.enabled(), false);
  store['shuangji_tesseract_teacher'] = '1';
  assert.equal(aux.enabled(), true);
  store['shuangji_tesseract_teacher'] = '0';
  assert.equal(aux.enabled(), false);
  delete store['shuangji_tesseract_teacher'];
  globalThis.__SHUANGJI_CONFIG__ = { frontend: { tesseractAux: { enabled: true } } };
  assert.equal(aux.enabled(), true);
  globalThis.__SHUANGJI_CONFIG__ = { frontend: { tesseractAux: { enabled: false } } };
  assert.equal(aux.enabled(), false);
  delete globalThis.__SHUANGJI_CONFIG__;
  delete globalThis.localStorage;
});

ok('rerankByTeacher：只给候选表内教师字加先验分，不引入新字', () => {
  const r = aux.rerankByTeacher([{ char: '述', score: 0.62 }, { char: '迹', score: 0.60 }], '迹', 0.9, 0.12);
  assert.equal(r.length, 2);
  assert.equal(r[0].char, '迹');
  assert.equal(r[0].teacherMatch, true);
  assert.equal(r[0].teacherPriorBoost, 0.108);
  assert.equal(r[0].priorScore, 0.708);
  assert.equal(r[1].char, '述');
  assert.equal(r[1].priorScore, 0.62);
  const r2 = aux.rerankByTeacher([{ char: '述', score: 0.9 }], '迹', 0.9, 0.12);
  assert.equal(r2.length, 1);
  assert.equal(r2[0].char, '述');
});

ok('teacherScore：一致 / 可纠正 / 候选内保留本地 / 候选表外 / 教师少字 / 教师噪声', () => {
  const r = aux.teacherScore({
    localText: '霜述7A好', labels: ['霜', '述', '7', 'A', '好'],
    slices: [
      { score: 0.99, candidates: [{ char: '霜', score: 0.99 }] },
      { score: 0.62, candidates: [{ char: '迹', score: 0.60 }, { char: '述', score: 0.62 }] },
      { score: 0.95, candidates: [{ char: '7', score: 0.95 }] },
      { score: 0.97, candidates: [{ char: 'A', score: 0.97 }, { char: '4', score: 0.50 }] },
      { score: 0.90, candidates: [{ char: '好', score: 0.90 }] }
    ],
    tessText: '霜迹7X好', teacherConfidence: 88, teacherCharConfs: [0.95, 0.7, 0.9, 0.6, 0.8],
    cfg: {}
  });
  const v = r.scores.map(s => s.verdict);
  assert.deepEqual(v, ['agree', 'teacher-corrected', 'agree', 'teacher-out-of-candidates', 'agree']);
  assert.equal(r.summary.total, 5);
  assert.equal(r.summary.agree, 3);
  assert.equal(r.summary.corrected, 1);
  assert.equal(r.summary.outOfCandidates, 1);
  assert.equal(r.summary.differ, 2);
  assert.equal(r.scores[1].inCand, true);
  assert.equal(r.scores[1].candScore, 0.6);
  assert.equal(r.scores[1].teacherConf, 0.7);
  assert.equal(r.scores[1].priorRank, 1);
  assert.equal(r.scores[1].priorTop, '迹');
  assert.equal(r.scores[1].why, 'low-score');
  assert.equal(r.scores[3].inCand, false);
  // 教师少字 → teacher-missing
  const rm = aux.teacherScore({ localText: '霜迹', labels: ['霜', '迹'], slices: [{ score: 0.9, candidates: [{ char: '霜', score: 0.9 }] }, { score: 0.6, candidates: [{ char: '迹', score: 0.6 }] }], tessText: '霜', teacherConfidence: 80, cfg: {} });
  assert.equal(rm.scores[1].verdict, 'teacher-missing');
  assert.equal(rm.summary.teacherMissing, 1);
  // 候选表内但本地高置信 → 保留本地
  const r2 = aux.teacherScore({
    localText: '述', labels: ['述'],
    slices: [{ score: 0.95, candidates: [{ char: '述', score: 0.95 }, { char: '迹', score: 0.6 }] }],
    tessText: '迹', teacherConfidence: 60, cfg: {}
  });
  assert.equal(r2.scores[0].verdict, 'teacher-candidate-kept');
  assert.equal(r2.summary.keptLocal, 1);
  // 教师噪声符号 → teacher-noise
  const r3 = aux.teacherScore({
    localText: '霜', labels: ['霜'], slices: [{ score: 0.6, candidates: [{ char: '霜', score: 0.6 }, { char: '|', score: 0.4 }] }],
    tessText: '|', teacherConfidence: 50, cfg: {}
  });
  assert.equal(r3.scores[0].verdict, 'teacher-noise');
  // 超长跳过
  const r4 = aux.teacherScore({ localText: '字'.repeat(60), labels: '字'.repeat(60).split(''), slices: [], tessText: '字'.repeat(60), cfg: {} });
  assert.equal(r4.summary.skipped, 'too-long');
});

ok('bboxVerify：通过 / 漏切 / 教师未覆盖切片 / 无词框跳过', () => {
  const slices = [
    { index: 0, cell: { x: 0, y: 0, w: 20, h: 20 } },
    { index: 1, cell: { x: 22, y: 0, w: 20, h: 20 } },
    { index: 2, cell: { x: 44, y: 0, w: 20, h: 20 } }
  ];
  const okB = aux.bboxVerify({ slices, words: [{ text: '霜迹7', bbox: { x0: 0, y0: 0, x1: 64, y1: 20 } }] });
  assert.equal(okB.ok, true);
  assert.equal(okB.coveredSlices, 3);
  // 词框说要 3 个字但只覆盖 2 片 → 疑似漏切
  const mis = aux.bboxVerify({ slices, words: [{ text: '霜迹7', bbox: { x0: 0, y0: 0, x1: 42, y1: 20 } }] });
  assert.equal(mis.ok, false);
  assert.equal(mis.missing.length, 1);
  assert.equal(mis.missing[0].expected, 3);
  assert.equal(mis.missing[0].matched, 2);
  assert.equal(mis.missing[0].short, 1);
  // 教师词框只覆盖前两片，第三片未覆盖
  const unc = aux.bboxVerify({ slices, words: [{ text: '霜迹', bbox: { x0: 0, y0: 0, x1: 42, y1: 20 } }] });
  assert.equal(unc.ok, false);
  assert.deepEqual(unc.uncovered, [2]);
  // 无词框 → 跳过但不误报
  const skip = aux.bboxVerify({ slices, words: [] });
  assert.equal(skip.skipped, 'no-teacher-boxes');
  assert.equal(skip.ok, true);
  // CJK 词框失真（重叠/膨胀）→ 自动回退行框校验
  const badWords = [
    { text: '霜', bbox: { x0: 0, y0: 0, x1: 64, y1: 20 } },
    { text: '迹', bbox: { x0: 10, y0: 0, x1: 50, y1: 20 } },
    { text: '7', bbox: { x0: 44, y0: 0, x1: 64, y1: 20 } }
  ];
  const fb = aux.bboxVerify({ slices, words: badWords, lines: [{ text: '霜迹7', bbox: { x0: 0, y0: 0, x1: 64, y1: 20 } }] });
  assert.equal(fb.level, 'line');
  assert.equal(fb.ok, true);
  // 行框只覆盖 2 片但整行 3 字 → 疑似漏切 1 字
  const fl = aux.bboxVerify({ slices, words: badWords, lines: [{ text: '霜迹7', bbox: { x0: 0, y0: 0, x1: 42, y1: 20 } }] });
  assert.equal(fl.level, 'line');
  assert.equal(fl.ok, false);
  assert.equal(fl.missing[0].short, 1);
});

ok('teacherLabelPerSlice：对齐 / 对齐不完整 / 按位次 / 数量不一致 / 无切片整行', () => {
  const sl = [{}, {}, {}];
  const a = aux.teacherLabelPerSlice({ localText: '霜述7', slices: sl, tessText: '霜迹7' });
  assert.equal(a.ok, true);
  assert.equal(a.mode, 'align');
  assert.deepEqual(a.chars, ['霜', '迹', '7']);
  const b = aux.teacherLabelPerSlice({ localText: '霜述7', slices: sl, tessText: '霜7' }); // 教师少字
  assert.equal(b.ok, false);
  assert.equal(b.skipped, 'align-incomplete');
  const c = aux.teacherLabelPerSlice({ localText: '', slices: sl, tessText: '霜迹7' });
  assert.equal(c.ok, true);
  assert.equal(c.mode, 'positional');
  const d = aux.teacherLabelPerSlice({ localText: '', slices: sl, tessText: '霜迹' });
  assert.equal(d.ok, false);
  assert.equal(d.skipped, 'count-mismatch');
  const e = aux.teacherLabelPerSlice({ localText: '', slices: [], tessText: '霜迹7' });
  assert.equal(e.ok, true);
  assert.equal(e.mode, 'whole-line');
  const f = aux.teacherLabelPerSlice({ localText: '霜述7', slices: sl, tessText: '霜迹变化7' }); // 教师多字
  assert.equal(f.ok, false);
});

ok('extractTeacherData：blocks → words/lines/symbols/逐字置信', () => {
  const data = {
    text: '霜迹7', confidence: 88,
    blocks: [{ paragraphs: [{ lines: [{ text: '霜迹7', confidence: 88, bbox: { x0: 0, y0: 0, x1: 60, y1: 20 }, words: [
      { text: '霜迹7', confidence: 88, bbox: { x0: 0, y0: 0, x1: 60, y1: 20 }, symbols: [
        { text: '霜', confidence: 95, bbox: {} }, { text: '迹', confidence: 70, bbox: {} }, { text: '7', confidence: 90, bbox: {} }
      ] }
    ] }] }] }]
  };
  const out = aux.extractTeacherData(data);
  assert.equal(out.words.length, 1);
  assert.equal(out.lines.length, 1);
  assert.equal(out.symbols.length, 3);
  assert.equal(out.normText, '霜迹7');
  assert.deepEqual(out.charConfs, [0.95, 0.7, 0.9]);
});

console.log('ALL PASS (' + pass + ' cases)');
