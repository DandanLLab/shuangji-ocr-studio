#!/usr/bin/env node
// 霜迹 OCR 工坊 · Node.js 全量 API（v1.1.0，引擎 V38.3）
// 全量 API = 与完整前端界面同能力：识别（全部参数/批量）+ 模型/量化档位 + 参数/去噪模板 + 数据集（导入/导出/样本）
//           + 训练（当前数据集快速训练/小模型/导出权重）+ 教师模型（仅浏览器 Worker/WASM 可用，Node 返回明确错误）+ 后端联动。
// 轻量 API（只有推理）：api/shuangji_ocr.mjs / web/shuangji_ocr_api.js。
//
// 用法（后端/脚本直接 import，无需写前端、无需启动浏览器）：
//   import { createFull } from './api/shuangji_full.mjs';
//   const full = await createFull();                       // 默认 raw 通用大模型
//   const caps = await full.capabilities();                // 全部方法/参数规格
//   const r = await full.recognizeFile('测试.png', { threshold: 128, simThreshold: 0.62 });
//   const r2 = await full.recognize({ dataUrl: 'data:image/png;base64,...' });
//   await full.loadImageFile('测试.png', { name: '测试图' });
//   const ds = await full.listDatasets();
//   await full.saveSample({ label: '雪', x: 0, y: 0, w: 64, h: 64 });
//   await full.importDatasetText(jsonlText, 'x.jsonl');
//   const out = await full.exportDatasets(0);
//
// 说明：Node 侧通过 tools/headless_app.mjs 在内存沙箱运行同一份 web/app.js（与前端同引擎、同规则、同参数）；
//       数据集存于本次 Node 进程内存（localStorage 桩），需要持久化请用 exportDatasets() 导出；
//       Canvas 像素特征相关的浏览器专属功能（Tesseract 教师、依赖 Canvas 的样本训练/缩略图）在 Node 下会返回明确错误或降级。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { initHeadless, decodeImageBuffer, getSandbox, configureBackend, getHeadlessBackendStatus } from '../tools/headless_app.mjs';
import { findRuntimeRoot, runtimeInfo, dataPaths, ensureDataDirs } from './shuangji_runtime.mjs';
import { nativeBackendInfo, startNativeBackend } from './shuangji_native.mjs';
export { nativeBackendInfo, startNativeBackend } from './shuangji_native.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const _ROOT_HIT = findRuntimeRoot();
export const ROOT = (_ROOT_HIT && _ROOT_HIT.root) || path.resolve(HERE, '..');
export { runtimeInfo, findRuntimeRoot, dataPaths, ensureDataDirs };
export const API_VERSION = '1.1.0';
export const ENGINE_VERSION = '38.3';

function backendConfigFrom(options = {}) {
  const o = options || {};
  const b = (o.backend && typeof o.backend === 'object') ? o.backend : {};
  const url = String(o.backendUrl ?? b.url ?? '').trim().replace(/\/+$/, '');
  const key = String(o.backendKey ?? o.apiKey ?? b.key ?? '').trim();
  const accelRaw = (o.backendAccel !== undefined) ? o.backendAccel : (b.accel !== undefined ? b.accel : b.enabled);
  const accel = (accelRaw === undefined || accelRaw === null) ? !!url : !!accelRaw;
  const ctxRaw = (o.lineBlockContext !== undefined) ? o.lineBlockContext : b.context;
  const context = (ctxRaw === undefined || ctxRaw === null) ? false : !!ctxRaw;
  return { backendUrl: url, backendKey: key, backendAccel: accel, lineBlockContext: context };
}

let core = null; // { quant, sb, st }
async function ensureCore(quant = 'raw', silent = true) {
  if (core && core.quant === quant) return core;
  const origErr = console.error;
  if (silent) console.error = () => {};
  let st;
  try { st = await initHeadless({ loadModel: true, quant }); }
  finally { console.error = origErr; }
  core = { quant, sb: getSandbox(), st };
  return core;
}
function clone(v) { try { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); } catch (e) { return v; } }
function decodeDataUrl(str) {
  const m = /^data:([^;,]+)?(;base64)?,(.*)$/is.exec(String(str));
  if (!m) return null;
  return m[2] ? Buffer.from(m[3], 'base64') : Buffer.from(decodeURIComponent(m[3]), 'utf8');
}
function decodeInputToPixels(input) {
  if (typeof input === 'string') {
    if (/^data:image\//i.test(input)) { const buf = decodeDataUrl(input); if (!buf) throw new Error('dataURL 解析失败'); return decodeImageBuffer(buf, 'image.png'); }
    return decodeImageBuffer(fs.readFileSync(path.resolve(input)), input);
  }
  if (!input || typeof input !== 'object') throw new Error('图片输入支持：文件路径字符串、dataURL、{filePath}、{dataUrl}、{base64}、{buffer,filename}、{width,height,data: RGBA}');
  if (input.filePath) return decodeImageBuffer(fs.readFileSync(path.resolve(String(input.filePath))), String(input.filePath));
  if (input.width && input.height && input.data) {
    const d = input.data instanceof Uint8ClampedArray ? input.data : new Uint8ClampedArray(input.data);
    return { width: input.width | 0, height: input.height | 0, data: d };
  }
  let buf = null;
  if (input.dataUrl) buf = decodeDataUrl(input.dataUrl);
  else if (input.base64) buf = Buffer.from(String(input.base64).replace(/^data:[^,]*,/, ''), 'base64');
  else if (input.buffer) buf = Buffer.isBuffer(input.buffer) ? input.buffer : Buffer.from(input.buffer);
  if (buf) return decodeImageBuffer(buf, input.filename || input.name || 'image.png');
  throw new Error('无法识别的图片输入对象：需要 {filePath} / {dataUrl} / {base64} / {buffer,filename} / {width,height,data}');
}
function finish(r, t0, opts) {
  if (r && typeof r === 'object') { try { if (r.ms == null) r.ms = Date.now() - t0; r.apiMs = Date.now() - t0; if (r.options == null && opts) r.options = opts; } catch (e) {} }
  return r;
}

export async function createFull(options = {}) {
  const quant = options.quant || 'raw';
  const silent = options.silent !== false;
  let backendCfg = backendConfigFrom(options);
  let nativeHandle = null;
  if (options.nativeBackend === true && !backendCfg.backendUrl) {
    nativeHandle = await startNativeBackend(Object.assign({ engine: options.nativeEngine || 'auto', provider: options.nativeProvider, python: options.python }, options.nativeBackendOptions || {}));
    backendCfg = Object.assign({}, backendCfg, { backendUrl: nativeHandle.url, backendKey: nativeHandle.key, backendAccel: true });
  }
  const c = await ensureCore(quant, silent);
  configureBackend(backendCfg);
  const sb = c.sb;
  const full = sb.ShuangjiFull;
  if (!full) throw new Error('全量 API 不可用：web/app.js 未暴露 window.ShuangjiFull（请确认使用 V38.3 源码）');
  const defaultOptions = Object.assign({}, options.defaultOptions || options.recognizeDefaults || {});
  if (Object.keys(defaultOptions).length) {
    const setRes = full.setParams(defaultOptions);
    if (setRes && setRes.ok === false) throw new Error('defaultOptions 无效：' + setRes.error);
  }

  async function callFull(name, args) {
    if (typeof full[name] !== 'function') throw new Error('全量 API 不存在方法：' + name);
    const r = await full[name].apply(full, args || []);
    return clone(r);
  }
  async function recognize(input, recOptions) {
    const img = decodeInputToPixels(input);
    const t0 = Date.now();
    const r = await full.recognizePixels(img.width, img.height, new Uint8ClampedArray(img.data), recOptions || undefined);
    return finish(clone(r), t0, recOptions);
  }

  const api = {
    version: ENGINE_VERSION, apiVersion: API_VERSION, tier: 'full', runtime: 'node', root: ROOT, quant,
    runtimeInfo() { return runtimeInfo(); },
    dataPaths() { return dataPaths(); },
    ensureDataDirs() { return ensureDataDirs(); },
    async status() { return clone(full.status()); },
    async capabilities() { const x = clone(full.capabilities()); if (x) { x.runtime = 'node-full-api'; x.apiVersion = API_VERSION; } return x; },
    // 参数 / 模板 / 模型
    getParams: async function () { return callFull('getParams', []); },
    setParams: async function (partial) { return callFull('setParams', [partial || {}]); },
    resetParams: async function () { return callFull('resetParams', []); },
    listDenoiseTemplates: async function () { return callFull('listDenoiseTemplates', []); },
    applyDenoiseTemplate: async function (id) { return callFull('applyDenoiseTemplate', [id]); },
    getQuantConfig: async function () { return callFull('getQuantConfig', []); },
    switchQuant: async function (id) { return callFull('switchQuant', [id]); },
    listModels: async function () { return callFull('listModels', []); },
    reloadModels: async function () { return callFull('reloadModels', []); },
    loadAllGlyphModels: async function () { return callFull('loadAllGlyphModels', []); },
    // 识别
    async recognize(input, recOptions) { return recognize(input, recOptions); },
    async recognizeFile(file, recOptions) { return recognize(path.resolve(String(file)), recOptions); },
    async recognizePixels(width, height, rgba, recOptions) {
      const t0 = Date.now();
      const data = rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba);
      const r = await full.recognizePixels(width | 0, height | 0, new Uint8ClampedArray(data), recOptions || undefined);
      return finish(clone(r), t0, recOptions);
    },
    async recognizeImageData(img, recOptions) {
      if (!img || !img.width || !img.height || !img.data) return { error: 'invalid ImageData（需要 {width,height,data} RGBA）', text: '', slices: 0, detail: [] };
      return api.recognizePixels(img.width, img.height, img.data, recOptions);
    },
    async recognizeInput(input, recOptions) { return recognize(input, recOptions); },
    async recognizeBatch(inputs, recOptions) {
      if (!Array.isArray(inputs)) throw new Error('recognizeBatch(inputs) 需要数组');
      const out = [];
      for (let i = 0; i < inputs.length; i++) {
        try { out.push(await recognize(inputs[i], recOptions)); }
        catch (e) { out.push({ error: String((e && e.message) || e), text: '', slices: 0, detail: [], inputIndex: i }); }
      }
      return out;
    },
    getLastRecognition: async function () { return callFull('getLastRecognition', []); },
    getCurrentImage: async function () { return callFull('getCurrentImage', []); },
    // 载入图片到引擎当前图（后续可 saveSample / saveRecognitionAsSamples）
    async loadImageFile(file, opts) { const o = Object.assign({ name: path.basename(String(file)) }, opts || {}); const img = decodeInputToPixels(path.resolve(String(file))); return clone(full.loadImagePixels(img.width, img.height, new Uint8ClampedArray(img.data), o)); },
    async loadImage(input, opts) { const img = decodeInputToPixels(input); return clone(full.loadImagePixels(img.width, img.height, new Uint8ClampedArray(img.data), opts || {})); },
    async loadImagePixels(width, height, rgba, opts) {
      const data = rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba);
      return clone(full.loadImagePixels(width | 0, height | 0, new Uint8ClampedArray(data), opts || {}));
    },
    // 数据集
    listDatasets: async function () { return callFull('listDatasets', []); },
    getActiveDataset: async function () { return callFull('getActiveDataset', []); },
    setActiveDataset: async function (id) { return callFull('setActiveDataset', [id]); },
    listSamples: async function (opts) { return callFull('listSamples', [opts || {}]); },
    importDatasetText: async function (text, fileName) { return callFull('importDatasetText', [text, fileName]); },
    async importDatasetFile(file, fileName) { const p = path.resolve(String(file)); const text = fs.readFileSync(p, 'utf8'); return callFull('importDatasetText', [text, fileName || path.basename(p)]); },
    exportDatasets: async function (level) { return callFull('exportDatasets', [level]); },
    async exportDatasetsToFile(level, outPath) {
      const r = await callFull('exportDatasets', [level]);
      if (!r || r.ok === false) return r || { ok: false, error: 'exportDatasets 失败' };
      let out = outPath ? path.resolve(String(outPath)) : path.join(ensureDataDirs().exports, 'datasets_export_level' + (r.level || 0) + '.json');
      fs.mkdirSync(path.dirname(out), { recursive: true });
      fs.writeFileSync(out, JSON.stringify(r.data, null, 2), 'utf8');
      return { ok: true, level: r.level, file: out, bytes: fs.statSync(out).size };
    },
    datasetCounts: async function () { return callFull('datasetCounts', []); },
    saveSample: async function (spec) { return callFull('saveSample', [spec || {}]); },
    saveRecognitionAsSamples: async function (text, opts) { return callFull('saveRecognitionAsSamples', [text, opts || {}]); },
    removeSample: async function (id, opts) { return callFull('removeSample', [id, opts || {}]); },
    // 训练（Node 沙箱 Canvas 为桩，像素特征训练结果不可靠；仅接口透传，正式训练请在浏览器前端或服务端脚本进行）
    trainActiveDataset: async function () { return callFull('trainActiveDataset', []); },
    trainAndExportModel: async function () { return callFull('trainAndExportModel', []); },
    trainSmallModel: async function (opts) { return callFull('trainSmallModel', [opts || {}]); },
    // 教师（Node 无 Worker/WASM，明确返回不可用；教师只在浏览器前端使用）
    getTeacherConfig: async function () { return callFull('getTeacherConfig', []); },
    setTeacherEnabled: async function (on) { return callFull('setTeacherEnabled', [!!on]); },
    teacherScore: async function () { return { ok: false, error: 'Tesseract 教师模型仅在浏览器前端可用（需要 Worker/WebAssembly）；Node 全量 API 不加载教师' }; },
    teacherLabel: async function () { return { ok: false, error: 'Tesseract 教师模型仅在浏览器前端可用（需要 Worker/WebAssembly）；Node 全量 API 不加载教师' }; },
    getTeacherHardCases: async function () { return callFull('getTeacherHardCases', []); },
    getTeacherHardCasesJsonl: async function () { return callFull('getTeacherHardCasesJsonl', []); },
    clearTeacherHardCases: async function () { return callFull('clearTeacherHardCases', []); },
    // 后端联动（可选；默认不连接。传 backendUrl 或调用 setBackend() 后启用原生特征加速，失败自动回退纯本地）
    getBackendUrl: async function () { return callFull('getBackendUrl', []); },
    setBackendUrl: async function (url) { return callFull('setBackendUrl', [url]); },
    backendStatus: function () { return getHeadlessBackendStatus(); },
    nativeBackendStatus: function () { return nativeHandle ? { active: true, engine: nativeHandle.engine, url: nativeHandle.url, root: nativeHandle.root, library: nativeHandle.library, binary: nativeHandle.binary, pid: nativeHandle.pid } : { active: false, info: nativeBackendInfo() }; },
    setBackend: function (opts) { return configureBackend(backendConfigFrom(opts || {})); },
    backendCall: async function (p, body) { return callFull('backendCall', [p, body]); },
    close() { if (nativeHandle) { try { nativeHandle.stop(); } catch (e) {} nativeHandle = null; } /* 共用引擎单例；接口对齐用 */ }
  };
  return api;
}
export const createFullApi = createFull;
export const createOCRFull = createFull;

function isCliEntry() {
  try {
    return !!process.argv[1] && fs.realpathSync(path.resolve(process.argv[1])) === fs.realpathSync(fileURLToPath(import.meta.url));
  } catch (e) { return false; }
}

if (isCliEntry()) {
  if (process.argv.includes('--help') || process.argv.includes('-h')) {
    console.log('霜迹 OCR 工坊 · Node 全量 API v' + API_VERSION + '（引擎 V' + ENGINE_VERSION + '）\n\n作为代码包引入：\n  import { createFull } from \'./api/shuangji_full.mjs\';\n  const full = await createFull({ quant: \'raw\', silent: true, defaultOptions: { threshold: 128 } });\n  console.log(await full.capabilities());      // 全部方法与参数\n  console.log((await full.recognizeFile(\'图片.png\')).text);\n\n轻量推理（只有推理）请用 api/shuangji_ocr.mjs 或 web/shuangji_ocr_api.js。\n');
  } else if (process.argv.includes('--version') || process.argv.includes('-v')) { console.log('v' + API_VERSION + ' / engine ' + ENGINE_VERSION); }
  else if (process.argv.includes('--runtime-info')) { const info = runtimeInfo(); console.log(JSON.stringify(info, null, 2)); process.exitCode = info.ok ? 0 : 2; }
  else {
    console.error('这是 Node 全量 API 代码包（import { createFull } from "./api/shuangji_full.mjs"）；命令行单图推理请用 api/shuangji_ocr.mjs，查看帮助加 --help');
    process.exitCode = 1;
  }
}
