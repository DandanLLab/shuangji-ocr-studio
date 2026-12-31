#!/usr/bin/env node
// 演示用 mask32 相似度（bit IoU）识别文字 / 噪点样板
// 用法：
//   node tools/similarity_match.mjs dataset/text_samples.jsonl
//   node tools/similarity_match.mjs dataset/text_samples.jsonl --mask <base64_128bytes>
import fs from 'node:fs';

const file = process.argv[2] || 'dataset/text_samples.jsonl';
const args = process.argv.slice(3);
const maskIdx = args.indexOf('--mask');
const queryB64 = maskIdx >= 0 ? args[maskIdx + 1] : '';
const records = fs.readFileSync(file, 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
function bits(b64) {
  const buf = Buffer.from(b64 || '', 'base64');
  const out = new Uint8Array(buf.length * 8);
  for (let i = 0; i < buf.length; i++) for (let k = 0; k < 8; k++) out[i * 8 + k] = (buf[i] >> (7 - k)) & 1;
  return out;
}
function iou(a, b) {
  let inter = 0, uni = 0;
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) {
    if (a[i] && b[i]) inter++;
    if (a[i] || b[i]) uni++;
  }
  return uni ? inter / uni : 0;
}
const masks = records.map(r => bits(r.mask32_b64));
if (queryB64) {
  const q = bits(queryB64);
  const ranked = records.map((r, i) => ({ label: r.label, score: iou(q, masks[i]), dataset: r.dataset }))
    .sort((a, b) => b.score - a.score).slice(0, 5);
  console.log('查询 mask 最相似的样本：');
  ranked.forEach(x => console.log(`  ${x.label}  IoU=${(x.score * 100).toFixed(1)}%  ${x.dataset || ''}`));
  process.exit(0);
}
let correct = 0, total = 0;
console.log(`相似度留一验证：${file}（${records.length} 条文字样本）`);
records.forEach((r, i) => {
  let best = { score: -1, label: '' };
  records.forEach((o, j) => {
    if (i === j) return;
    const s = iou(masks[i], masks[j]);
    if (s > best.score) best = { score: s, label: o.label };
  });
  total++;
  if (best.label === r.label) correct++;
  console.log(`  ${r.label} → 最相似 ${best.label || '-'} (${best.score >= 0 ? (best.score * 100).toFixed(0) + '%' : '无同图其他样本'})`);
  if (r.label !== best.label && best.score >= 0) console.log(`    ⚠ 留一交叉验证未命中（当前只有示例级 6 条文字样本，增加同类样本可提升）`);
});
console.log(`Top-1：${correct}/${total}`);
