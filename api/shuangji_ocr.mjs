#!/usr/bin/env node
// 霜迹 OCR 工坊 · Node.js 轻量推理接口 / CLI（V38.3）
//
// 作为代码包引入（无需浏览器、无需启动后端）：
//   import { createOCR } from './api/shuangji_ocr.mjs';
//   const ocr = await createOCR();                       // 默认加载未量化通用大模型 raw
//   const r = await ocr.recognizeFile('测试.png');       // 或 await ocr.recognize('测试.png')
//   console.log(r.text, r.slices, r.detail, r.ms);
//
// 命令行直接推理：
//   node api/shuangji_ocr.mjs 图片1.png                 # 输出识别文字
//   node api/shuangji_ocr.mjs 图片1.png --json           # 输出完整 JSON（text/slices/detail/ms）
//   node api/shuangji_ocr.mjs a.png b.png --json         # 批量，输出数组
//
// 说明：与前端共用同一套 web/app.js 引擎（切片/去噪/通用大模型/专家/规则），依赖仓库内 web/ 与 model/ 数据；
//       PNG 解码优先用 pngjs，没有时自动回退 python3+PIL；不加载在线服务、不加载 Tesseract 教师模型。
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { initHeadless, recognizeFile, getSandbox } from '../tools/headless_app.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
let singleton = null;
let singletonQuant = null;

export async function createOCR(options = {}) {
  const quant = options.quant || 'raw';
  const silent = options.silent !== false;
  if (singleton && singletonQuant === quant) return singleton;
  const origErr = console.error;
  if (silent) console.error = () => {};
  let st;
  try { st = await initHeadless({ loadModel: true, quant }); }
  finally { console.error = origErr; }
  const sb = getSandbox();
  const engine = {
    version: '38.3',
    root: ROOT,
    quant,
    status() {
      try { return sb.__SJ_HEADLESS_STATUS__ ? JSON.parse(JSON.stringify(sb.__SJ_HEADLESS_STATUS__())) : st; } catch (e) { return st; }
    },
    async recognizeFile(file, recOptions) {
      const t0 = Date.now();
      const r = await recognizeFile(path.resolve(String(file)));
      r.ms = Date.now() - t0;
      return r;
    },
    async recognize(input, recOptions) {
      if (typeof input === 'string') return engine.recognizeFile(input, recOptions);
      if (input && typeof input === 'object' && input.filePath) return engine.recognizeFile(input.filePath, recOptions);
      if (input && input.width && input.height && input.data) {
        const fn = sb.__SJ_HEADLESS_RECOGNIZE__;
        if (!fn) throw new Error('霜迹无头引擎尚未就绪');
        const data = input.data instanceof Uint8ClampedArray ? input.data : new Uint8ClampedArray(input.data);
        const t0 = Date.now();
        const r = await fn(input.width | 0, input.height | 0, data);
        r.ms = Date.now() - t0;
        return r;
      }
      throw new Error('recognize(input) 需要图片文件路径，或 { width, height, data: Uint8ClampedArray RGBA }');
    }
  };
  singleton = engine; singletonQuant = quant;
  return engine;
}

// 单例快捷方法
export async function recognizeFileApi(file, recOptions) { const e = await createOCR(recOptions); return e.recognizeFile(file); }
export async function recognizeApi(input, recOptions) { const e = await createOCR(recOptions); return e.recognize(input, recOptions); }

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const asJson = args.includes('--json') || args.includes('-j');
  const quiet = args.includes('--quiet') || args.includes('-q');
  const files = args.filter(a => !a.startsWith('-'));
  if (!files.length) {
    console.log('用法: node api/shuangji_ocr.mjs <图片文件...> [--json] [--quiet]');
    process.exit(1);
  }
  const engine = await createOCR({ silent: true });
  const out = [];
  for (const f of files) {
    try {
      const r = await engine.recognizeFile(path.resolve(f));
      out.push({ file: f, ok: !r.error, text: r.text, slices: r.slices, ms: r.ms, detail: r.detail, error: r.error || undefined });
    } catch (e) {
      out.push({ file: f, ok: false, error: String((e && e.stack) || e) });
    }
  }
  if (asJson) console.log(JSON.stringify(out.length === 1 ? out[0] : out, null, 2));
  else if (out.length === 1) { if (out[0].ok) console.log(out[0].text); else { console.error('ERROR: ' + out[0].error); process.exitCode = 2; } }
  else for (const o of out) console.log((o.ok ? o.text : 'ERROR: ' + o.error) + '\t' + o.file);
  if (!quiet && asJson) { /* JSON 在 stdout，日志静默 */ }
  process.exit(out.every(x => x.ok) ? 0 : 2);
}
