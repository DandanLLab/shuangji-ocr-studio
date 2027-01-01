#!/usr/bin/env node
// 快速训练 Node.js 工具：从已有 JSONL 字形特征样本训练原型模型（纯 JS，无需 Python）
// 用法：
//   node tools/quick_train.mjs dataset/glyph_sets/sans_train.jsonl --out model/glyph_model_sans_quick.json [--limit 20000]
//   node tools/quick_train.mjs dataset/glyph_sets/sans_train.jsonl dataset/glyph_sets/serif_train.jsonl --val dataset/glyph_sets/val.jsonl --out model/glyph_model_quick.json
import fs from 'node:fs';
import path from 'node:path';
import { trainPrototypes, featureB64ToVec } from './glyph_lib.mjs';
const args = process.argv.slice(2);
const getArg = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const valPath = getArg('--val', '');
const DATA_ROOT = process.env.SHUANGJI_DATA_DIR || process.env.SHUANGJI_HOME || '';
const DEFAULT_OUT = DATA_ROOT ? path.join(path.resolve(DATA_ROOT), 'models', 'glyph_model_quick.json') : 'model/glyph_model_quick.json';
const outPath = getArg('--out', DEFAULT_OUT);
const limit = Number(getArg('--limit', '0')) || 0;
const featureSize = Number(getArg('--feature-size', '20')) || 20;
const usedVals = new Set([valPath, outPath, getArg('--limit', ''), getArg('--feature-size', '')].filter(Boolean));
const trainPaths = args.filter(a => !a.startsWith('--') && !usedVals.has(a) && !/^-?\d+(\.\d+)?$/.test(a));
if (!trainPaths.length) { console.error('用法: node tools/quick_train.mjs 训练1.jsonl [训练2.jsonl ...] [--val 验证.jsonl] [--out 模型.json] [--limit N]'); process.exit(1); }
const trainPath = trainPaths.join(',');
const readJsonl = (p) => fs.readFileSync(p, 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
let train = trainPaths.flatMap(readJsonl);
train = train.filter(r => r && typeof r.label === 'string' && r.label.length === 1);
if (limit) train = train.slice(0, limit);
const t0 = Date.now();
const { chars, protos } = trainPrototypes(train, featureSize);
const model = {
  format: 'snow-glyph-prototype-model', version: '1.0',
  name: '快速训练字形模型（Node.js）',
  charset: chars.join(''), charset_size: chars.length, charset_source: trainPath,
  feature: { type: 'gray', width: featureSize, height: featureSize, normalize: 'l2', aspect: 'preserve', order: 'row-major' },
  fonts: [], groups: ['centroid'],
  prototypes: { centroid: protos, by_group: {} },
  metrics: { charset_size: chars.length, train_samples: train.length, val_top1_centroid: null, val_top1_group: null },
  created_at: new Date().toISOString()
};
// 验证
let acc = 0, total = 0;
if (valPath && fs.existsSync(valPath)) {
  const val = readJsonl(valPath).filter(r => chars.includes(r.label));
  const protoVecs = protos.map(s => featureB64ToVec(s, featureSize * featureSize));
  for (const r of val) {
    const q = featureB64ToVec(r.feature_b64, featureSize * featureSize);
    let best = -1, bi = 0;
    for (let c = 0; c < chars.length; c++) {
      const v = protoVecs[c]; let s = 0;
      for (let i = 0; i < q.length; i++) s += v[i] * q[i];
      if (s > best) { best = s; bi = c; }
    }
    total++; if (chars[bi] === r.label) acc++;
  }
  model.metrics.val_top1_centroid = total ? +(acc / total).toFixed(4) : null;
  model.metrics.val_samples = total;
}
fs.mkdirSync(outPath.replace(/\/[^/]+$/, '') || '.', { recursive: true });
fs.writeFileSync(outPath, JSON.stringify(model), 'utf8');
console.log(`训练完成：${chars.length} 类 / ${train.length} 样本 → ${outPath}（${((Date.now() - t0) / 1000).toFixed(1)}s）` + (total ? `，验证 Top-1=${(acc / total * 100).toFixed(2)}%（${total} 条）` : ''));
