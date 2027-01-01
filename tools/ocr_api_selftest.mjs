// 轻量推理接口自测（Node 模块 + CLI 底层）：
//   node tools/ocr_api_selftest.mjs
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createOCR } from '../api/shuangji_ocr.mjs';
import { decodePng } from './headless_app.mjs';
const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const imgPath = path.join(ROOT, 'reports/bench_manifest/crops/builtin_seed_00000.png');
const engine = await createOCR();
assert.equal(engine.version, '38.3');
const st = engine.status();
assert.ok(st && st.big, 'big model should be ready');
const r1 = await engine.recognizeFile(imgPath);
assert.equal(r1.text, '雪');
assert.equal(r1.slices, 1);
const img = decodePng(imgPath);
const r2 = await engine.recognize({ width: img.width, height: img.height, data: new Uint8ClampedArray(img.data) });
assert.equal(r2.text, '雪');
console.log('OCR API SELFTEST PASS', JSON.stringify({ file: r1.text, slices: r1.slices, ms: r1.ms, pixels: r2.text }));
process.exit(0);
