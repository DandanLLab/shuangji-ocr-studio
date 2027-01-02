#!/usr/bin/env node
// 霜迹 OCR 工坊 · 统一入口（npm 包默认入口）
// 一条 import 同时拿到轻量/全量 SDK、原生后端启动器与运行时定位工具。
//
// ESM:  import { createOCR, createFull, startNativeBackend } from 'shuangji-ocr-studio';
// CJS:  const { createOCR } = await import('shuangji-ocr-studio');
// 已有仓库源码：import { createOCR } from './shuangji-ocr-studio/api/shuangji_index.mjs';
export { createOCR, nativeBackendInfo } from './shuangji_ocr.mjs';
export { createFull, createFullApi, createOCRFull } from './shuangji_full.mjs';
export { runtimeInfo, dataPaths, ensureDataDirs, findRuntimeRoot, registerRuntimeRoot } from './shuangji_runtime.mjs';
export { startNativeBackend } from './shuangji_native.mjs';
