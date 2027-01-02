// 霜迹 OCR 工坊 · 已有 Node.js 项目中的引入示例
// 1) 已安装为依赖：npm install shuangji-ocr-studio（或 github:DandanLLab/shuangji-ocr-studio / 本地 tgz / 本地目录）
// 2) 已在仓库源码中：npm install ./shuangji-ocr-studio，或直接相对路径
//    import { createOCR } from './shuangji-ocr-studio/api/shuangji_index.mjs';
//
// 安装包里自带原生库 backend_native/bin/ 与 backend/；
// nativeBackend: true 会自动启动本机回环后端并经原生库加速，不传则保持纯本地离线推理。
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createOCR, createFull, nativeBackendInfo } from 'shuangji-ocr-studio';

console.log('native:', nativeBackendInfo());

let image = process.argv[2];
if (!image) {
  const sample = new URL('../reports/bench_manifest/crops/builtin_seed_00000.png', import.meta.url);
  if (existsSync(sample)) {
    image = fileURLToPath(sample);
  } else {
    console.log('用法：node import_in_existing_project.mjs 图片.png');
    process.exit(0);
  }
}

// 轻量推理（只有识别）
const ocr = await createOCR({ quant: 'raw', silent: true, nativeBackend: true });
try {
  const r = await ocr.recognizeFile(image);
  console.log('轻量结果:', r.text, r.summary?.avgScore);
  console.log('原生加速:', JSON.stringify(ocr.backendStatus().accelStats));
} finally {
  ocr.close();
}

// 全量 API（与浏览器前端同能力）
const full = await createFull({ quant: 'raw', silent: true, nativeBackend: true });
try {
  const caps = await full.capabilities();
  const methods = caps && caps.methods;
  console.log('全量方法数:', Array.isArray(methods) ? methods.length : Object.keys(methods || {}).length);
} finally {
  full.close();
}
process.exit(0);
