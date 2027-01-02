#!/usr/bin/env node
// 霜迹 OCR 工坊 · Node.js 轻量推理接口 / CLI（v1.1.0，引擎 V38.3）
//
// 作为代码包引入（无需浏览器、无需启动后端）：
//   import { createOCR } from './api/shuangji_ocr.mjs';
//   const ocr = await createOCR({ quant: 'raw' });
//   const caps = ocr.capabilities();                     // 全部识别参数/默认值/范围
//   const r = await ocr.recognizeFile('测试.png', { threshold: 128 });
//   const r2 = await ocr.recognize({ width, height, data: rgba }); // 或 { dataUrl }, { base64 }, { buffer, filename }
//   const list = await ocr.recognizeBatch(['a.png', 'b.png']);
//   console.log(r.text, r.slices, r.summary, r.detail, r.ms);
//
// 命令行直接推理：
//   node api/shuangji_ocr.mjs 图片1.png
//   node api/shuangji_ocr.mjs 图片1.png --json
//   node api/shuangji_ocr.mjs a.png b.png --json --threshold 140 --sim-threshold 0.6
//   node api/shuangji_ocr.mjs --help
//
// 说明：与前端共用同一套 web/app.js 引擎（切片/去噪/通用大模型/专家/规则），依赖仓库内 web/ 与 model/ 数据；
//       图片解码优先 pngjs，没有时自动回退 python3+PIL；不加载在线服务、不加载 Tesseract 教师模型。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { initHeadless, recognizeFile, decodeImageBuffer, getSandbox, configureBackend, getHeadlessBackendStatus } from '../tools/headless_app.mjs';
import { findRuntimeRoot, runtimeInfo, dataPaths, ensureDataDirs } from './shuangji_runtime.mjs';
import { nativeBackendInfo, startNativeBackend } from './shuangji_native.mjs';
export { nativeBackendInfo, startNativeBackend } from './shuangji_native.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const _ROOT_HIT = findRuntimeRoot();
const ROOT = (_ROOT_HIT && _ROOT_HIT.root) || path.resolve(HERE, '..');
export { runtimeInfo, findRuntimeRoot, dataPaths, ensureDataDirs };
export const API_VERSION = '1.1.0';
export const ENGINE_VERSION = '38.3';

export const RECOGNIZE_OPTION_SPECS = [
  { key: 'threshold', flags: ['--threshold'], type: 'int', min: 0, max: 255, default: 128, label: '二值化阈值' },
  { key: 'denoise', flags: ['--denoise'], type: 'int', min: 0, max: 8, default: 0, label: '邻域去噪强度' },
  { key: 'sliceCount', flags: ['--slice-count'], type: 'int', min: 0, max: 12, default: 0, label: '切片数量（0=自动）' },
  { key: 'simThreshold', flags: ['--sim-threshold'], type: 'float', min: 0.35, max: 0.9, default: 0.62, label: '相似度阈值' },
  { key: 'maxArea', flags: ['--max-area'], type: 'int', min: 4, max: 200, default: 70, label: '最大噪点面积' },
  { key: 'cleanTraj', flags: ['--clean-traj'], type: 'bool', default: true, label: '清理轨迹噪点' },
  { key: 'cleanIsolated', flags: ['--clean-isolated'], type: 'bool', default: true, label: '清理孤立噪点' },
  { key: 'skipClean', flags: ['--skip-clean'], type: 'bool', default: true, label: '干净切片跳过' },
  { key: 'keepGlyph', flags: ['--keep-glyph'], type: 'bool', default: true, label: '保护笔画' }
];

function mergeOptions(base, extra) {
  const out = Object.assign({}, base || {});
  if (extra && typeof extra === 'object') Object.assign(out, extra);
  return out;
}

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

function normT0() { return Date.now(); }
function finishResult(r, t0, recOptions) {
  if (r && typeof r === 'object') {
    try {
      if (r.ms == null) r.ms = Date.now() - t0;
      r.apiMs = Date.now() - t0;
      if (r.options == null && recOptions) r.options = recOptions;
    } catch (e) {}
  }
  return r;
}

function decodeDataUrl(str) {
  const m = /^data:([^;,]+)?(;base64)?,(.*)$/is.exec(String(str));
  if (!m) return null;
  const isB64 = !!m[2];
  const buf = isB64 ? Buffer.from(m[3], 'base64') : Buffer.from(decodeURIComponent(m[3]), 'utf8');
  return buf;
}

async function recognizeFromInput(sb, input, recOptions) {
  // 1) 文件路径字符串 / {filePath}
  if (typeof input === 'string') {
    if (/^data:image\//i.test(input)) {
      const buf = decodeDataUrl(input);
      if (!buf) throw new Error('dataURL 解析失败');
      const img = decodeImageBuffer(buf, 'image.png');
      const fn = sb.__SJ_HEADLESS_RECOGNIZE__;
      if (!fn) throw new Error('霜迹无头引擎尚未就绪');
      return await fn(img.width, img.height, new Uint8ClampedArray(img.data), recOptions || undefined);
    }
    return await recognizeFile(path.resolve(input), recOptions);
  }
  if (!input || typeof input !== 'object') throw new Error('recognize(input) 支持：图片文件路径、dataURL、{filePath}、{dataUrl}、{base64}、{buffer,filename}、{width,height,data: RGBA}');
  if (input.filePath) return await recognizeFile(path.resolve(String(input.filePath)), recOptions);
  const fn = sb.__SJ_HEADLESS_RECOGNIZE__;
  if (!fn) throw new Error('霜迹无头引擎尚未就绪');
  // 2) 原始像素 {width,height,data}
  if (input.width && input.height && input.data) {
    const data = input.data instanceof Uint8ClampedArray ? input.data : new Uint8ClampedArray(input.data);
    return await fn(input.width | 0, input.height | 0, new Uint8ClampedArray(data), recOptions || undefined);
  }
  // 3) 编码图片 {dataUrl} / {base64} / {buffer, filename}
  let buf = null, hint = input.filename || input.name || 'image.png';
  if (input.dataUrl) buf = decodeDataUrl(input.dataUrl);
  else if (input.base64) buf = Buffer.from(String(input.base64).replace(/^data:[^,]*,/, ''), 'base64');
  else if (input.buffer) buf = Buffer.isBuffer(input.buffer) ? input.buffer : Buffer.from(input.buffer);
  if (buf) {
    const img = decodeImageBuffer(buf, hint);
    return await fn(img.width, img.height, new Uint8ClampedArray(img.data), recOptions || undefined);
  }
  throw new Error('recognize(input) 无法识别的输入对象：需要 {filePath} / {dataUrl} / {base64} / {buffer,filename} / {width,height,data}');
}

export async function createOCR(options = {}) {
  const quant = options.quant || 'raw';
  const silent = options.silent !== false;
  const defaultOptions = mergeOptions(options.defaultOptions || options.recognizeDefaults || {}, {});
  let backendCfg = backendConfigFrom(options);
  let nativeHandle = null;
  if (options.nativeBackend === true && !backendCfg.backendUrl) {
    nativeHandle = await startNativeBackend(Object.assign({ engine: options.nativeEngine || 'auto', provider: options.nativeProvider, python: options.python }, options.nativeBackendOptions || {}));
    backendCfg = Object.assign({}, backendCfg, { backendUrl: nativeHandle.url, backendKey: nativeHandle.key, backendAccel: true });
  }
  const c = await ensureCore(quant, silent);
  configureBackend(backendCfg);
  const sb = c.sb;
  const engine = {
    version: ENGINE_VERSION,
    apiVersion: API_VERSION,
    runtime: 'node',
    root: ROOT,
    quant,
    runtime() { return runtimeInfo(); },
    runtimeInfo() { return runtimeInfo(); },
    dataPaths() { return dataPaths(); },
    ensureDataDirs() { return ensureDataDirs(); },
    status() {
      try { return sb.__SJ_HEADLESS_STATUS__ ? JSON.parse(JSON.stringify(sb.__SJ_HEADLESS_STATUS__())) : c.st; } catch (e) { return c.st; }
    },
    backendStatus() { return getHeadlessBackendStatus(); },
    nativeBackendStatus() { return nativeHandle ? { active: true, engine: nativeHandle.engine, url: nativeHandle.url, root: nativeHandle.root, library: nativeHandle.library, binary: nativeHandle.binary, pid: nativeHandle.pid } : { active: false, info: nativeBackendInfo() }; },
    setBackend(options = {}) { return configureBackend(backendConfigFrom(options)); },
    capabilities() {
      try {
        const base = sb.__SJ_HEADLESS_CAPABILITIES__ ? sb.__SJ_HEADLESS_CAPABILITIES__() : {};
        return JSON.parse(JSON.stringify(Object.assign({}, base, { runtime: 'node-api', apiVersion: API_VERSION })));
      } catch (e) { return { error: String((e && e.message) || e), apiVersion: API_VERSION }; }
    },
    async recognizeFile(file, recOptions) {
      const opts = mergeOptions(defaultOptions, recOptions);
      const t0 = normT0();
      const r = await recognizeFile(path.resolve(String(file)), opts);
      return finishResult(r, t0, opts);
    },
    async recognizePixels(width, height, rgba, recOptions) {
      const opts = mergeOptions(defaultOptions, recOptions);
      const t0 = normT0();
      const fn = sb.__SJ_HEADLESS_RECOGNIZE__;
      if (!fn) throw new Error('霜迹无头引擎尚未就绪');
      const data = rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba);
      const r = await fn(width | 0, height | 0, new Uint8ClampedArray(data), opts);
      return finishResult(r, t0, opts);
    },
    async recognize(input, recOptions) {
      const opts = mergeOptions(defaultOptions, recOptions);
      const t0 = normT0();
      const r = await recognizeFromInput(sb, input, opts);
      return finishResult(r, t0, opts);
    },
    async recognizeBatch(inputs, recOptions) {
      if (!Array.isArray(inputs)) throw new Error('recognizeBatch(inputs) 需要数组');
      const out = [];
      for (let i = 0; i < inputs.length; i++) {
        try { out.push(await engine.recognize(inputs[i], recOptions)); }
        catch (e) { out.push({ error: String((e && e.message) || e), text: '', slices: 0, detail: [], inputIndex: i }); }
      }
      return out;
    },
    close() {
      if (nativeHandle) { try { nativeHandle.stop(); } catch (e) {} nativeHandle = null; }
      /* 共用引擎单例；如需彻底退出进程请直接 process.exit */
    }
  };
  return engine;
}

// 单例快捷方法（第二个参数同时接受推理参数与 createOCR 选项，例如 { quant:'raw', threshold:140 }）
function splitConvenienceOptions(options = {}) {
  const o = Object.assign({}, options || {});
  const createOpts = { quant: o.quant, silent: o.silent, defaultOptions: o.defaultOptions,
    backendUrl: o.backendUrl, backendKey: o.backendKey, apiKey: o.apiKey, backendAccel: o.backendAccel,
    lineBlockContext: o.lineBlockContext, backend: o.backend,
    nativeBackend: o.nativeBackend, nativeBackendOptions: o.nativeBackendOptions, nativeEngine: o.nativeEngine, nativeProvider: o.nativeProvider };
  delete o.quant; delete o.silent; delete o.defaultOptions;
  delete o.backendUrl; delete o.backendKey; delete o.apiKey; delete o.backendAccel; delete o.lineBlockContext; delete o.backend;
  delete o.nativeBackend; delete o.nativeBackendOptions; delete o.nativeEngine; delete o.nativeProvider;
  return { createOpts, recOpts: o };
}
export async function recognizeFileApi(file, options = {}) { const s = splitConvenienceOptions(options); const e = await createOCR(s.createOpts); return e.recognizeFile(file, s.recOpts); }
export async function recognizeApi(input, options = {}) { const s = splitConvenienceOptions(options); const e = await createOCR(s.createOpts); return e.recognize(input, s.recOpts); }
export async function recognizePixelsApi(width, height, rgba, options = {}) { const s = splitConvenienceOptions(options); const e = await createOCR(s.createOpts); return e.recognizePixels(width, height, rgba, s.recOpts); }
export async function capabilitiesApi(options = {}) { const e = await createOCR({ quant: options.quant, silent: options.silent !== false }); return e.capabilities(); }

// ===== CLI =====
function usageText() {
  return `霜迹 OCR 工坊 · 轻量推理 CLI v${API_VERSION}（引擎 V${ENGINE_VERSION}）
与前端界面共用同一套引擎（切片/去噪/大模型/专家/规则）；纯本地离线推理，不调用在线 OCR，不加载 Tesseract 教师。

用法：
  node api/shuangji_ocr.mjs <图片文件...> [识别参数] [输出参数]
  node api/shuangji_ocr.mjs --help | --version
  node api/shuangji_ocr.mjs --capabilities          # 输出全部能力与参数说明（JSON）
  node api/shuangji_ocr.mjs --runtime-info          # 输出运行时定位与已安装检测信息（JSON，不加载模型）

识别参数（未指定时用默认值）：
  --threshold <0-255>          二值化阈值（默认 128）
  --denoise <0-8>              邻域去噪强度（默认 0）
  --slice-count <0-12>         强制切片数，0=自动布局切分（默认 0）
  --sim-threshold <0.35-0.90>  相似度/去噪阈值（默认 0.62）
  --max-area <4-200>           最大噪点面积阈值（默认 70）
  --clean-traj <0|1>           清理轨迹噪点（默认 1；也可写 --no-clean-traj）
  --clean-isolated <0|1>       清理孤立噪点（默认 1；也可写 --no-clean-isolated）
  --skip-clean <0|1>           干净切片跳过去噪（默认 1；也可写 --no-skip-clean）
  --keep-glyph <0|1>           去噪保护笔画（默认 1；也可写 --no-keep-glyph）
  --quant <id>                 量化档位：raw（默认，绝对保真）或 pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20

可选后端加速（默认关闭，纯前端本地推理；开启失败自动回退本地）：
  --backend <url>              后端地址（如 http://127.0.0.1:8787）；设置后默认开启后端原生加速
  --api-key <key>              后端 API Key（也可用环境变量 SHUANGJI_BACKEND_KEY，避免出现在命令行历史）
  --no-backend-accel           只连接后端但不启用原生特征加速
  --line-block-context <0|1>   启用后端整行/整块上下文重排（默认 0；也可写 --no-line-block-context）
  --native-backend             自动启动本机原生后端并启用原生加速（安装包内直接可用）

输出参数：
  --json, -j                   输出完整 JSON（单图对象 / 多图数组；含 text/slices/detail/summary/ms/apiMs/options）
  --quiet, -q                  静默模式（不打印初始化日志；stdout 始终只放结果）
  --help, -h                   显示本帮助
  --version, -v                显示版本
  --capabilities               输出引擎能力（全部参数规格、输入/输出字段）并退出

退出码：0 全部成功；1 参数错误/无输入；2 存在识别失败。

示例：
  node api/shuangji_ocr.mjs 图片.png
  node api/shuangji_ocr.mjs 图片.png --json
  node api/shuangji_ocr.mjs a.png b.png --json --threshold 140 --sim-threshold 0.60
  node api/shuangji_ocr.mjs 图片.png --no-clean-traj --max-area 55 --quant pq8-40
  node api/shuangji_ocr.mjs 图片.png --backend http://127.0.0.1:8787 --api-key <key> --line-block-context 1
`;
}

function parseCliArgs(argv) {
  const out = { files: [], json: false, quiet: false, help: false, version: false, capabilities: false, runtimeInfo: false, quant: 'raw', recognize: {}, backendUrl: '', backendKey: '', backendAccel: undefined, lineBlockContext: undefined, nativeBackend: false, errors: [] };
  const boolFlags = { '--clean-traj': 'cleanTraj', '--clean-isolated': 'cleanIsolated', '--skip-clean': 'skipClean', '--keep-glyph': 'keepGlyph' };
  const noBoolFlags = { '--no-clean-traj': 'cleanTraj', '--no-clean-isolated': 'cleanIsolated', '--no-skip-clean': 'skipClean', '--no-keep-glyph': 'keepGlyph' };
  const valFlags = { '--threshold': 'threshold', '--denoise': 'denoise', '--slice-count': 'sliceCount', '--sim-threshold': 'simThreshold', '--max-area': 'maxArea' };
  const backendValFlags = { '--backend': 'url', '--backend-url': 'url', '--api-key': 'key', '--backend-key': 'key', '--backend-accel': 'accel', '--line-block-context': 'context' };
  function parseBool(v) { const s = String(v).toLowerCase(); return (s === '1' || s === 'true' || s === 'yes' || s === 'on'); }
  for (let i = 0; i < argv.length; i++) {
    let a = argv[i];
    if (a === '--json' || a === '-j') { out.json = true; continue; }
    if (a === '--quiet' || a === '-q') { out.quiet = true; continue; }
    if (a === '--help' || a === '-h') { out.help = true; continue; }
    if (a === '--version' || a === '-v') { out.version = true; continue; }
    if (a === '--capabilities') { out.capabilities = true; continue; }
    if (a === '--runtime-info') { out.runtimeInfo = true; continue; }
    let key = a, val = null;
    const eq = a.indexOf('=');
    if (eq > 0 && a.startsWith('--')) { key = a.slice(0, eq); val = a.slice(eq + 1); }
    if (valFlags[key]) {
      if (val == null) { if (i + 1 >= argv.length) { out.errors.push('参数 ' + key + ' 缺少值'); continue; } val = argv[++i]; }
      out.recognize[valFlags[key]] = val;
      continue;
    }
    if (boolFlags[key]) {
      if (val == null) {
        if (i + 1 < argv.length && /^(0|1|true|false|yes|no|on|off)$/i.test(argv[i + 1])) val = argv[++i];
        else val = '1';
      }
      out.recognize[boolFlags[key]] = parseBool(val);
      continue;
    }
    if (noBoolFlags[key]) { out.recognize[noBoolFlags[key]] = false; continue; }
    if (backendValFlags[key]) {
      if (val == null) {
        if (key === '--backend-accel' || key === '--line-block-context') {
          if (i + 1 < argv.length && /^(0|1|true|false|yes|no|on|off)$/i.test(argv[i + 1])) val = argv[++i];
          else val = '1';
        } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) val = argv[++i];
        else { out.errors.push('参数 ' + key + ' 缺少值'); continue; }
      }
      const bk = backendValFlags[key];
      if (bk === 'url') out.backendUrl = String(val).trim();
      else if (bk === 'key') out.backendKey = String(val).trim();
      else if (bk === 'accel') out.backendAccel = /^(1|true|yes|on)$/i.test(String(val));
      else if (bk === 'context') out.lineBlockContext = /^(1|true|yes|on)$/i.test(String(val));
      continue;
    }
    if (key === '--native-backend') { out.nativeBackend = true; continue; }
    if (key === '--no-backend-accel') { out.backendAccel = false; continue; }
    if (key === '--no-line-block-context') { out.lineBlockContext = false; continue; }
    if (key === '--quant') {
      if (val == null) { if (i + 1 >= argv.length) { out.errors.push('参数 --quant 缺少值'); continue; } val = argv[++i]; }
      out.quant = val;
      continue;
    }
    if (a.startsWith('-')) { out.errors.push('未知参数：' + a); continue; }
    out.files.push(a);
  }
  return out;
}

function isCliEntry() {
  try {
    return !!process.argv[1] && fs.realpathSync(path.resolve(process.argv[1])) === fs.realpathSync(fileURLToPath(import.meta.url));
  } catch (e) { return false; }
}

if (isCliEntry()) {
  const argv = process.argv.slice(2);
  const cli = parseCliArgs(argv);
  if (cli.help) { console.log(usageText()); }
  else if (cli.version) { console.log('霜迹轻量推理接口 v' + API_VERSION + '（引擎 V' + ENGINE_VERSION + '）'); }
  else if (cli.runtimeInfo) { const info = runtimeInfo(); console.log(JSON.stringify(info, null, 2)); process.exitCode = info.ok ? 0 : 2; }
  else if (cli.capabilities) {
    const caps = await capabilitiesApi({ quant: cli.quant });
    console.log(JSON.stringify(caps, null, 2));
  }
  else if (cli.errors.length) { console.error('参数错误：' + cli.errors.join('；') + '\n\n' + usageText()); process.exitCode = 1; }
  else if (!cli.files.length) { console.error(usageText()); process.exitCode = 1; }
  else {
    const backendKey = cli.backendKey || process.env.SHUANGJI_BACKEND_KEY || '';
    const engine = await createOCR({ quant: cli.quant, silent: true, defaultOptions: cli.recognize,
      backendUrl: cli.backendUrl, backendKey, backendAccel: cli.backendAccel, lineBlockContext: cli.lineBlockContext,
      nativeBackend: cli.nativeBackend });
    const out = [];
    try {
      for (const f of cli.files) {
        try {
          const r = await engine.recognizeFile(path.resolve(f));
          const item = Object.assign({ file: f, ok: !r.error }, r, { file: f, ok: !r.error, error: r.error || undefined });
          if (cli.backendUrl || cli.nativeBackend) item.backend = engine.backendStatus();
          out.push(item);
        } catch (e) {
          out.push({ file: f, ok: false, error: String((e && e.stack) || e) });
        }
      }
      if (cli.json) console.log(JSON.stringify(out.length === 1 ? out[0] : out, null, 2));
      else if (out.length === 1) { if (out[0].ok) console.log(out[0].text); else { console.error('ERROR: ' + out[0].error); process.exitCode = 2; } }
      else for (const o of out) console.log((o.ok ? o.text : 'ERROR: ' + o.error) + '\t' + o.file);
      process.exitCode = out.every(x => x.ok) ? 0 : 2;
    } finally {
      try { engine.close(); } catch (e) {}
    }
  }
}
