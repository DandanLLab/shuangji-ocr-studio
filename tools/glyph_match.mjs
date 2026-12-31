#!/usr/bin/env node
// 用 model/glyph_model.json 对 20×20 特征（base64）做原型匹配
import { loadModel, matchFeature } from './glyph_lib.mjs';
const [modelPath, featB64, topkArg] = process.argv.slice(2);
if (!modelPath || !featB64) { console.error('用法: node tools/glyph_match.mjs model/glyph_model.json <feature20_b64> [topk]'); process.exit(1); }
const m = loadModel(modelPath);
console.log(matchFeature(m, featB64, Number(topkArg || 5)).map(x => `${x.char} ${(x.score * 100).toFixed(1)}%`).join('  '));
