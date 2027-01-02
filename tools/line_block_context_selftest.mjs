#!/usr/bin/env node
// 整行/整块上下文编码与候选重排自测（离线；不依赖浏览器）
// 用法：node tools/line_block_context_selftest.mjs
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(path.join(ROOT, 'web/line_block_context_data.js'), 'utf8'));
vm.runInThisContext(fs.readFileSync(path.join(ROOT, 'web/line_block_context.js'), 'utf8'));
const api = globalThis.ShuangjiLineBlockContext;
let pass = 0, total = 0;
function chk(name, ok, detail) {
  total++;
  if (ok) pass++;
  console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : ''));
  if (!ok) process.exitCode = 1;
}

const info = api.modelInfo();
chk('模型加载', !!info && info.charset >= 100, 'charset=' + (info && info.charset));
chk('bigram 解码完整', info.decoded_bigram_count === info.bigram_count, info.decoded_bigram_count + '/' + info.bigram_count);
chk('压缩编码体积', info.bigrams_bytes < info.bigram_count * 8, info.bigrams_bytes + 'B / ' + info.bigram_count + ' 对');

const sample = '霜迹文字识别工坊，第一行 hello 123！\n\n第二段：整行整块编码测试🙂';
const enc = api.encodeBlock(sample);
chk('整行整块编码', enc.lineCount === 3 && enc.tokenCount > 0, 'lines=' + enc.lineCount + ' tokens=' + enc.tokenCount);
chk('编码往返', api.decodeBlock(enc) === sample);
const b64 = api.serializeBlock(enc);
chk('序列化往返', api.decodeBlock(api.deserializeBlock(b64)) === sample, 'b64=' + b64.length + ' chars');

let testPair = null;
for (const [a, b] of [['识', '别'], ['模', '型'], ['一', '个'], ['我', '们'], ['文', '字']]) {
  if (api.bigramCount(a, b) >= 2) { testPair = { a, b }; break; }
}
chk('bigram 统计可查', !!testPair, testPair ? testPair.a + '→' + testPair.b + '=' + api.bigramCount(testPair.a, testPair.b) : 'no supported pair');

if (testPair) {
  const gm = { char: '错', score: 0.91, candidates: [{ char: '错', score: 0.91 }, { char: testPair.b, score: 0.90 }] };
  const opts = { enabled: true, minSupport: 1, minDelta: 0.1, scoreGapMax: 0.05, trustTop1Min: 0.995 };
  const res = api.rescore(gm, { prevText: testPair.a }, opts);
  chk('开启后在候选内重排', res.char === testPair.b && res.lineBlockContextApplied === true, res.char);
  const off = api.rescore(gm, { prevText: testPair.a }, { enabled: false });
  chk('默认关闭不改结果', off.char === '错');
  const diag = api.analyze(gm, { prevText: testPair.a }, opts);
  chk('影子诊断可见', diag.applied && diag.from === '错' && diag.to === testPair.b, diag.reason);
}

// 几何分行：同一行 y 抖动聚合，第二行另起 line
const geo = api.groupSlicesIntoLines([
  { cell: { x: 0, y: 10, w: 20, h: 20, lineH: 20 } },
  { cell: { x: 22, y: 12, w: 20, h: 20, lineH: 20 } },
  { cell: { x: 0, y: 44, w: 20, h: 20, lineH: 20 } }
], { tolerance: 10 });
chk('几何分行聚合', geo.lineCount === 2 && geo.lineOf.join(',') === '0,0,1', 'lineOf=' + geo.lineOf.join(','));

// 双向上下文序列重排：没有前一字时，用后一字 bigram 判断首字
if (testPair) {
  const seq = api.rescoreSequence([
    { line: 0, gm: { char: '错', score: 0.91, candidates: [{ char: '错', score: 0.91 }, { char: testPair.a, score: 0.90 }] } },
    { line: 0, gm: { char: testPair.b, score: 0.99, candidates: [{ char: testPair.b, score: 0.99 }] } }
  ], { enabled: true, minSupport: 1, minDelta: 0.1, scoreGapMax: 0.05, trustTop1Min: 0.995 });
  chk('后一字上下文重排首字', seq.applied >= 1 && seq.items[0].gm.char === testPair.a, 'applied=' + seq.applied + ' char=' + seq.items[0].gm.char);
  const seqOff = api.rescoreSequence([
    { line: 0, gm: { char: '错', score: 0.91, candidates: [{ char: '错', score: 0.91 }, { char: testPair.a, score: 0.90 }] } },
    { line: 0, gm: { char: testPair.b, score: 0.99, candidates: [{ char: testPair.b, score: 0.99 }] } }
  ], { enabled: false, minSupport: 1, minDelta: 0.1, scoreGapMax: 0.05, trustTop1Min: 0.995 });
  chk('序列影子模式不改字', seqOff.applied === 0 && seqOff.items[0].gm.char === '错' && seqOff.shadow >= 1, 'shadow=' + seqOff.shadow);
}
console.log('整行整块上下文编码自测：' + pass + '/' + total + ' 通过');
if (pass !== total) process.exit(1);
