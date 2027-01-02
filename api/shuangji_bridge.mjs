#!/usr/bin/env node
// 霜迹 OCR 工坊 · JSON-Lines 持久桥（供 Python 库 shuangji_ocr 使用；也可被其它语言直接复用）
// 启动：node api/shuangji_bridge.mjs --quant raw [--tier light|full]
// 协议：每行一个 JSON 请求 {"id":1,"api":"light"|"full","method":"recognizeFile","params":[路径,{threshold:128}]}
//      每行一个 JSON 响应 {"id":1,"ok":true,"result":{...}} 或 {"id":1,"ok":false,"error":"..."}
// 说明：真正加载引擎延迟到第一条业务请求；启动时发一行 {"event":"ready"}；stdout 只输出协议 JSON。
import readline from 'node:readline';
import { createFull } from './shuangji_full.mjs';
import { API_VERSION, ENGINE_VERSION } from './shuangji_full.mjs';
import { runtimeInfo } from './shuangji_runtime.mjs';

const argv = process.argv.slice(2);
function arg(name, def) { const i = argv.indexOf(name); return i >= 0 && i + 1 < argv.length ? argv[i + 1] : def; }
const QUANT = arg('--quant', 'raw');
const BACKEND_URL = arg('--backend-url', '');
const BACKEND_KEY = process.env.SHUANGJI_BACKEND_KEY || arg('--backend-key', '');
const BACKEND_ACCEL_RAW = arg('--backend-accel', undefined);
const LINE_BLOCK_CONTEXT_RAW = arg('--line-block-context', undefined);
const parseOptBool = (v) => (v === undefined ? undefined : /^(1|true|yes|on)$/i.test(String(v)));
const BACKEND_ACCEL = parseOptBool(BACKEND_ACCEL_RAW);
const LINE_BLOCK_CONTEXT = parseOptBool(LINE_BLOCK_CONTEXT_RAW);
const writeLine = (obj) => process.stdout.write(JSON.stringify(obj) + '\n');
console.log = () => {};
console.error = () => {};

let full = null;
async function ensure() {
  if (!full) full = await createFull({ quant: QUANT, silent: true, backendUrl: BACKEND_URL, backendKey: BACKEND_KEY, backendAccel: BACKEND_ACCEL, lineBlockContext: LINE_BLOCK_CONTEXT });
  return full;
}
function lightCapabilities(c) {
  const x = Object.assign({}, c, {
    tier: 'light', apiVersion: API_VERSION, runtime: 'node-light-api',
    methods: ['ready', 'status', 'capabilities', 'recognize', 'recognizeFile', 'recognizePixels', 'recognizeBatch'],
    features: { inference: true, modelManagement: false, dataset: false, training: false, teacher: false, backendBridge: true, backendAccel: true }
  });
  delete x.teacher; delete x.fullFeatures;
  return x;
}
function pixelsParams(p) {
  // 兼容 {width,height,rgba_base64,options} 或 [width,height,rgba_base64,options]
  let width, height, b64, options;
  if (Array.isArray(p)) { width = p[0]; height = p[1]; b64 = p[2]; options = p[3]; }
  else { width = p.width; height = p.height; b64 = p.rgba_base64 != null ? p.rgba_base64 : p.rgba; options = p.options; }
  if (typeof b64 !== 'string') throw new Error('像素请求缺少 rgba_base64');
  return { width: width | 0, height: height | 0, data: new Uint8ClampedArray(Buffer.from(b64, 'base64')), options: options || undefined };
}
async function handle(req) {
  const api = req.api || 'light';
  const method = String(req.method || '');
  const params = req.params == null ? [] : req.params;
  if (method === 'ping') return { pong: true, loaded: !!full };
  if (method === 'runtimeInfo') return runtimeInfo();
  const f = await ensure();
  if (api === 'light') {
    if (method === 'status') return f.status();
    if (method === 'capabilities') return lightCapabilities(await f.capabilities());
    if (method === 'backendStatus') return f.backendStatus();
    if (method === 'setBackend') return f.setBackend(params[0] || {});
    if (method === 'recognizeFile') return f.recognizeFile(params[0], params[1] || {});
    if (method === 'recognize') return f.recognize(params[0], params[1] || {});
    if (method === 'recognizePixels') { const x = pixelsParams(params[0] || params); return f.recognizePixels(x.width, x.height, x.data, x.options); }
    if (method === 'recognizeBatch') return f.recognizeBatch(params[0] || [], params[1] || {});
    throw new Error('轻量 API 只提供推理方法（status/capabilities/recognize/recognizeFile/recognizePixels/recognizeBatch），不支持：' + method);
  }
  if (method === 'recognizePixels') { const x = pixelsParams(params[0] || params); return f.recognizePixels(x.width, x.height, x.data, x.options); }
  if (method === 'loadImagePixels') { const x = pixelsParams(params[0] || params); return f.loadImagePixels(x.width, x.height, x.data, x.options || {}); }
  if (typeof f[method] !== 'function') throw new Error('不存在的方法：' + method);
  return await f[method].apply(f, Array.isArray(params) ? params : [params]);
}
writeLine({ event: 'ready', ok: true, apiVersion: API_VERSION, engineVersion: ENGINE_VERSION, quant: QUANT });
const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
let chain = Promise.resolve();
rl.on('line', (line) => {
  line = String(line || '').trim();
  if (!line) return;
  let req; try { req = JSON.parse(line); } catch (e) { writeLine({ id: null, ok: false, error: '请求不是合法 JSON' }); return; }
  const id = req.id;
  chain = chain.then(async () => {
    try { const result = await handle(req); writeLine({ id, ok: true, result }); }
    catch (e) { writeLine({ id, ok: false, error: String((e && e.stack) || e) }); }
  });
});
rl.on('close', () => { chain.then(() => process.exit(0)); });
