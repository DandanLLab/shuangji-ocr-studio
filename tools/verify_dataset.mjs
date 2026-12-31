#!/usr/bin/env node
// 校验 JSONL 数据集：字段完整、图片/裁剪图存在、bbox 在图片范围内、mask32 长度正确
import fs from 'node:fs';
import path from 'node:path';

const dir = process.argv[2] || 'dataset';
const file = path.join(dir, 'dataset.jsonl');
if (!fs.existsSync(file)) { console.error('找不到', file); process.exit(1); }
const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/).filter(Boolean);
let ok = 0, textCount = 0, noiseCount = 0;
const errors = [];
const required = ['id', 'image', 'image_width', 'image_height', 'bbox', 'label', 'type', 'category', 'mask32_b64'];
const seen = new Set();
for (let i = 0; i < lines.length; i++) {
  let r;
  try { r = JSON.parse(lines[i]); } catch (e) { errors.push(`第 ${i + 1} 行不是合法 JSON：${e.message}`); continue; }
  for (const k of required) if (r[k] === undefined || r[k] === null || r[k] === '') errors.push(`第 ${i + 1} 行缺少 ${k}`);
  if (seen.has(r.id)) errors.push(`第 ${i + 1} 行 id 重复：${r.id}`);
  seen.add(r.id);
  if (!Array.isArray(r.bbox) || r.bbox.length !== 4) errors.push(`第 ${i + 1} 行 bbox 格式错误`);
  else {
    const [x, y, w, h] = r.bbox;
    if (![x, y, w, h].every(Number.isInteger) || w <= 0 || h <= 0) errors.push(`第 ${i + 1} 行 bbox 非正整数`);
    if (x < 0 || y < 0 || x + w > r.image_width || y + h > r.image_height) errors.push(`第 ${i + 1} 行 bbox 超出图片范围`);
  }
  if (r.type === 'text') textCount++; else if (r.type === 'noise') noiseCount++; else errors.push(`第 ${i + 1} 行 type 非法：${r.type}`);
  if (r.type === 'text' && (!r.text || r.text !== r.label)) errors.push(`第 ${i + 1} 行文字样本 text 与 label 不一致`);
  if (r.type === 'noise' && r.text !== '') errors.push(`第 ${i + 1} 行噪点样本 text 应为空`);
  const imgPath = path.join(dir, r.image || '');
  if (!fs.existsSync(imgPath)) errors.push(`第 ${i + 1} 行图片不存在：${r.image}`);
  if (r.crop && !fs.existsSync(path.join(dir, r.crop))) errors.push(`第 ${i + 1} 行裁剪图不存在：${r.crop}`);
  try {
    const buf = Buffer.from(r.mask32_b64 || '', 'base64');
    if (buf.length !== 128) errors.push(`第 ${i + 1} 行 mask32 应为 128 字节，实际 ${buf.length}`);
    else {
      let nz = 0;
      for (const b of buf) for (let k = 0; k < 8; k++) if (b & (1 << k)) nz++;
      if (r.mask32_nonzero !== undefined && r.mask32_nonzero !== nz) errors.push(`第 ${i + 1} 行 mask32_nonzero 不一致`);
    }
  } catch (e) { errors.push(`第 ${i + 1} 行 mask32 解码失败`); }
  ok++;
}
console.log(`检查文件：${file}`);
console.log(`记录总数：${ok}（文字 ${textCount} / 噪点 ${noiseCount}）`);
if (errors.length) {
  console.error(`发现 ${errors.length} 个问题：`);
  errors.slice(0, 20).forEach(e => console.error(' - ' + e));
  process.exit(1);
}
console.log('校验通过：字段、图片、裁剪图、bbox、mask32 全部正常。');
