#!/usr/bin/env node
// 无头运行霜迹前端 app.js（Node.js + 轻量 DOM/Canvas 桩，不启动浏览器）
// 用途：独立跑通用大模型与全部前端规则（切片/去噪/密度阈值/轨迹/后处理规则），供基准与命令行调用。
import fs from 'fs'; import path from 'path'; import zlib from 'zlib'; import vm from 'vm'; import { fileURLToPath } from 'url'; import { createRequire } from 'module';
import { findRuntimeRoot } from '../api/shuangji_runtime.mjs';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const _RUNTIME_HIT = findRuntimeRoot();
const ROOT = (_RUNTIME_HIT && _RUNTIME_HIT.root) || path.dirname(__dirname);
const require = createRequire(import.meta.url);
let PNG = null; try { PNG = require('/opt/vm/preinstall/npm-global/lib/node_modules/pngjs').PNG; } catch(e) { try { PNG = require('pngjs').PNG; } catch(e2) { PNG = null; /* 没有 pngjs 时 decodePng 自动回退 PIL */ } }

const elCache = new Map();
const DEFAULTS = { thresholdSlider: '128', denoiseSlider: '0', sliceSlider: '0', simSlider: '0.62', areaSlider: '70', modalThresholdSlider: '128', modalDenoiseSlider: '0' };
const CHECKS = new Set(['cleanTraj','cleanIsolated','skipClean','keepGlyph','rememberTraj']);
function makeCtx(canvas){
  const noop = ()=>{};
  // 无头 Canvas 2D 像素状态：支持 putImageData / drawImage(缩放) / getImageData，
  // 供 setImageData 对超长图（最长边 >1500）做与浏览器一致的等比缩小；此前桩直接返回空白，
  // 会让 1240x1754 这类竖版页图在无头/CLI 中整图变成空像素。
  const st = { pixels: null, w: 0, h: 0 };
  const ensure = () => {
    const cw = Math.max(1, canvas.width | 0), ch = Math.max(1, canvas.height | 0);
    if (!st.pixels || st.w !== cw || st.h !== ch){ st.pixels = new Uint8ClampedArray(cw * ch * 4); st.w = cw; st.h = ch; }
    return st;
  };
  const base = {
    __state: st, canvas,
    fillStyle:'#000', strokeStyle:'#000', font:'14px sans-serif', textAlign:'left', globalAlpha:1, lineWidth:1, shadowBlur:0, shadowColor:'#000',
    createImageData(w, h){ return { width: w|0, height: h|0, data: new Uint8ClampedArray(Math.max(1,w|0) * Math.max(1,h|0) * 4) }; },
    putImageData(img, dx, dy){
      const s = ensure(); const x0 = dx | 0, y0 = dy | 0;
      if (!img || !img.data) return;
      for (let y = 0; y < img.height; y++){
        const ty = y0 + y; if (ty < 0 || ty >= s.h) continue;
        for (let x = 0; x < img.width; x++){
          const tx = x0 + x; if (tx < 0 || tx >= s.w) continue;
          const si = (y * img.width + x) * 4, di = (ty * s.w + tx) * 4;
          s.pixels[di] = img.data[si]; s.pixels[di+1] = img.data[si+1]; s.pixels[di+2] = img.data[si+2]; s.pixels[di+3] = img.data[si+3];
        }
      }
    },
    getImageData(x, y, w, h){
      const s = ensure(); const x0 = x | 0, y0 = y | 0, ww = Math.max(1, w | 0), hh = Math.max(1, h | 0);
      const out = new Uint8ClampedArray(ww * hh * 4);
      for (let yy = 0; yy < hh; yy++){
        const sy = y0 + yy; if (sy < 0 || sy >= s.h) continue;
        for (let xx = 0; xx < ww; xx++){
          const sx = x0 + xx; if (sx < 0 || sx >= s.w) continue;
          const si = (sy * s.w + sx) * 4, di = (yy * ww + xx) * 4;
          out[di] = s.pixels[si]; out[di+1] = s.pixels[si+1]; out[di+2] = s.pixels[si+2]; out[di+3] = s.pixels[si+3];
        }
      }
      return { width: ww, height: hh, data: out };
    },
    drawImage(src, ...a){
      const dst = ensure();
      let sState = null;
      try { sState = src && src.__ctx && src.__ctx.__state; } catch(e){}
      if (!sState || !sState.pixels) return;
      const sw0 = sState.w, sh0 = sState.h;
      let sx = 0, sy = 0, sw = sw0, sh = sh0, dx = 0, dy = 0, dw = dst.w, dh = dst.h;
      if (a.length === 2){ dx = a[0]; dy = a[1]; dw = sw0; dh = sh0; }
      else if (a.length === 4){ dx = a[0]; dy = a[1]; dw = a[2]; dh = a[3]; }
      else if (a.length === 8){ sx = a[0]; sy = a[1]; sw = a[2]; sh = a[3]; dx = a[4]; dy = a[5]; dw = a[6]; dh = a[7]; }
      if (sw <= 0 || sh <= 0 || dw <= 0 || dh <= 0) return;
      // 双线性缩放（浏览器 canvas 2D 缩小的近似），保持灰度抗锯齿，避免最近邻造成笔画粗细跳变
      for (let yy = 0; yy < Math.round(dh); yy++){
        const ty = dy + yy; if (ty < 0 || ty >= dst.h) continue;
        const fy = ((yy + 0.5) * sh / dh - 0.5) + sy; const y0 = Math.floor(fy); const wy = fy - y0;
        for (let xx = 0; xx < Math.round(dw); xx++){
          const tx = dx + xx; if (tx < 0 || tx >= dst.w) continue;
          const fx = ((xx + 0.5) * sw / dw - 0.5) + sx; const x0 = Math.floor(fx); const wx = fx - x0;
          const xi0 = Math.max(0, Math.min(sw0 - 1, x0)), xi1 = Math.max(0, Math.min(sw0 - 1, x0 + 1));
          const yi0 = Math.max(0, Math.min(sh0 - 1, y0)), yi1 = Math.max(0, Math.min(sh0 - 1, y0 + 1));
          const di = (ty * dst.w + tx) * 4;
          for (let c = 0; c < 4; c++){
            const p00 = sState.pixels[(yi0 * sw0 + xi0) * 4 + c], p10 = sState.pixels[(yi0 * sw0 + xi1) * 4 + c];
            const p01 = sState.pixels[(yi1 * sw0 + xi0) * 4 + c], p11 = sState.pixels[(yi1 * sw0 + xi1) * 4 + c];
            const v = (p00 * (1 - wx) + p10 * wx) * (1 - wy) + (p01 * (1 - wx) + p11 * wx) * wy;
            dst.pixels[di + c] = Math.round(v);
          }
        }
      }
    },
    measureText(s){ return { width: String(s||'').length * 8 }; },
    createLinearGradient(){ return { addColorStop: noop }; }, createRadialGradient(){ return { addColorStop: noop }; },
    getTransform(){ return { a:1,b:0,c:0,d:1,e:0,f:0 }; },
  };
  return new Proxy(base, {
    get(t,k){
      if (k in t) return t[k];
      return noop;
    },
    set(t,k,v){ t[k]=v; return true; }
  });
}
function makeEl(tag='div', id=''){
  const el = {
    id, tagName: String(tag||'div').toUpperCase(), nodeName: String(tag||'div').toUpperCase(),
    value: DEFAULTS[id] != null ? DEFAULTS[id] : '', checked: CHECKS.has(id), disabled:false,
    textContent:'', innerHTML:'', outerHTML:'', style:{}, dataset:{}, files:[], children:[], parentNode:null,
    width: 300, height: 150, className:'', href:'', src:'', type:'button', title:'', hidden:false, offsetWidth:300, offsetHeight:150,
    classList:{ add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    addEventListener(){}, removeEventListener(){}, appendChild(c){ this.children.push(c); try { if (c && String(c.tagName||'').toUpperCase()==='SCRIPT' && c.src){ const rel = scriptRelFromSrc(c.src); runFile(rel, { required:false }); setTimeout(()=>{ try { if (typeof c.onload === 'function') c.onload(); } catch(e){ console.error('[script-src] onload err', e.message); } }, 0); } } catch(e){ console.error('[script-src] fail', c && c.src, e.message); try { if (typeof c.onerror === 'function') c.onerror(e); } catch(_){} } return c; }, removeChild(c){ const i=this.children.indexOf(c); if(i>=0) this.children.splice(i,1); return c; }, remove(){}, insertBefore(c){ this.children.push(c); return c; },
    querySelector(sel){ const k='__qs_'+(sel||''); if(!this[k]) this[k]=makeEl('div'); return this[k]; }, querySelectorAll(sel){ if(String(sel||'').includes('canvas')){ if(!this.__canvases) this.__canvases=[makeEl('canvas'),makeEl('canvas')]; return this.__canvases; } return []; }, closest(){ return null; },
    getContext(){ if(!this.__ctx) this.__ctx = makeCtx(this); return this.__ctx; },
    getBoundingClientRect(){ return { left:0, top:0, right:this.width, bottom:this.height, width:this.width, height:this.height }; },
    toDataURL(){ return 'data:image/png;base64,'; },
    focus(){}, blur(){}, select(){}, click(){}, setAttribute(){}, getAttribute(){ return null; }, removeAttribute(){}, scrollIntoView(){}, contains(){ return false; }, dispatchEvent(){ return true; },
    getElementsByTagName(){ return []; }, getElementsByClassName(){ return []; }, matches(){ return false; }
  };
  return el;
}
function scriptRelFromSrc(src){ let pathname=''; try { pathname = decodeURIComponent(new URL(String(src), 'http://127.0.0.1:8796/%E9%9C%9C%E8%BF%B9.html').pathname); } catch(e) { pathname = String(src); } let rel = pathname.replace(/^\/+/, ''); if (!rel.startsWith('web/')) rel = 'web/' + rel.replace(/^\.\//, ''); return rel; }
function getEl(id){ if(!elCache.has(id)) elCache.set(id, makeEl('div', id)); return elCache.get(id); }
const documentStub = {
  getElementById: getEl,
  createElement: (tag)=> makeEl(tag),
  querySelector: (sel)=> (String(sel||'').includes('glyph_codec_data') ? { src:'./web/glyph_codec_data.js' } : null), querySelectorAll: ()=> [],
  addEventListener(){}, removeEventListener(){}, createEvent(){ return { initEvent(){}, initCustomEvent(){} }; },
  body: makeEl('body'), head: makeEl('head'), documentElement: makeEl('html'),
  currentScript: null, readyState:'complete', hidden:false, visibilityState:'visible', title:'', cookie:'',
  execCommand(){ return false; }
};
const storeMap = new Map();
const storageStub = { getItem:k=>storeMap.has(k)?storeMap.get(k):null, setItem:(k,v)=>storeMap.set(k,String(v)), removeItem:k=>storeMap.delete(k), clear:()=>storeMap.clear(), key:i=>Array.from(storeMap.keys())[i]||null, get length(){ return storeMap.size; } };
const locStub = { protocol:'http:', href:'http://127.0.0.1:8796/%E9%9C%9C%E8%BF%B9.html', search:'', hash:'', origin:'http://127.0.0.1:8796', host:'127.0.0.1:8796', hostname:'127.0.0.1', port:'8796', pathname:'/%E9%9C%9C%E8%BF%B9.html' };
// 本地文件 fetch 桩：按浏览器 HTTP 模式读取项目内资源（model/noise_model.json、models_manifest.json、web/big_model_data.bin.gz 等），复刻浏览器加载逻辑
// 配置了后端地址后，/api/ 请求会透传到真实后端（可选原生加速）；未配置时保持纯离线，/api/ 仍拒绝。
const realFetch = (typeof globalThis.fetch === 'function') ? globalThis.fetch.bind(globalThis) : null;
function currentBackendBase(){
  try {
    const el = getEl('backendUrlInput');
    let v = String((el && el.value) || storageStub.getItem('shuangji_backend_url') || '').trim().replace(/\/+$/, '');
    return v;
  } catch (e) { return ''; }
}
async function fileFetch(url, opts){ const u = String(url||''); if (u.startsWith('/api/') || u.includes('/api/')){
  const base = currentBackendBase();
  if (!base) throw new Error('headless: backend disabled');
  if (!realFetch) throw new Error('headless: global fetch unavailable（需要 Node.js 18+）');
  const target = /^https?:\/\//i.test(u) ? u : (base + (u.startsWith('/') ? u : '/' + u));
  return await realFetch(target, opts || {});
}
  let pathname; try { pathname = decodeURIComponent(new URL(u, 'http://127.0.0.1:8796/%E9%9C%9C%E8%BF%B9.html').pathname); } catch(e) { pathname = u; } const fp = path.join(ROOT, pathname.replace(/^\/+/, '')); try { const st = fs.statSync(fp); if (!st.isFile()) return new Response('', { status:404 }); const buf = fs.readFileSync(fp); return new Response(buf, { status:200, headers:{ 'content-type': fp.endsWith('.json') ? 'application/json' : 'application/octet-stream' } }); } catch(e){ return new Response('', { status:404 }); } }
const sandbox = {
  console, document: documentStub, localStorage: storageStub, sessionStorage: storageStub, location: locStub,
  navigator: { userAgent:'node-headless', language:'zh-CN', languages:['zh-CN'], platform:'linux', clipboard:{ writeText: async()=>{} } },
  alert: (m)=>{ sandbox.__lastAlert = String(m); }, confirm: ()=>false, prompt: ()=>null,
  setTimeout, clearTimeout, setInterval, clearInterval, queueMicrotask, Promise, Uint8Array, Uint8ClampedArray, Uint16Array, Uint32Array, Int8Array, Int16Array, Int32Array, Float32Array, Float64Array, ArrayBuffer, DataView,
  TextDecoder, TextEncoder, Blob, URL, atob, btoa, AbortSignal, AbortController, performance, crypto,
  fetch: fileFetch,
  requestAnimationFrame: (fn)=> setTimeout(fn, 0), cancelAnimationFrame: clearTimeout,
  ResizeObserver: class { observe(){} unobserve(){} disconnect(){} }, IntersectionObserver: class { observe(){} unobserve(){} disconnect(){} },
  MutationObserver: class { observe(){} disconnect(){} },
  FileReader: class { readAsDataURL(){} readAsText(){} }, Image: class {},
  DecompressionStream: globalThis.DecompressionStream, Response: globalThis.Response,
  addEventListener(){}, removeEventListener(){}, dispatchEvent(){ return true; }, matchMedia:()=>({ matches:false, addEventListener(){}, removeEventListener(){} }),
  getComputedStyle:()=>({ getPropertyValue:()=>'', width:'0px', height:'0px' }), scrollTo(){}, resizeTo(){}, innerWidth:1280, innerHeight:800, devicePixelRatio:1,
  onerror:null, onload:null, name:'', status:'', closed:false,
};
sandbox.window = sandbox; sandbox.self = sandbox; sandbox.globalThis = sandbox;
const ctx = vm.createContext(sandbox);

function runFile(rel, { required=true } = {}){
  const p = path.join(ROOT, rel);
  try { vm.runInContext(fs.readFileSync(p, 'utf8'), ctx, { filename: rel }); }
  catch(e){ if (required) throw new Error('load '+rel+': '+(e && e.stack || e)); else console.error('[warn] load '+rel+':', e.message); }
}

function normalizeBackendOptions(opts = {}){
  const b = (opts && typeof opts.backend === 'object' && opts.backend) ? opts.backend : {};
  const has = (k) => Object.prototype.hasOwnProperty.call(opts, k);
  const hasB = (k) => Object.prototype.hasOwnProperty.call(b, k);
  const urlSpecified = has('backendUrl') || hasB('url') || has('url');
  const keySpecified = has('backendKey') || hasB('key') || has('apiKey');
  const accelSpecified = has('backendAccel') || hasB('accel') || hasB('enabled');
  const ctxSpecified = has('lineBlockContext') || hasB('context');
  const url = String(has('backendUrl') ? opts.backendUrl : (hasB('url') ? b.url : (opts.url || '')) || '').trim();
  const key = String(has('backendKey') ? opts.backendKey : (hasB('key') ? b.key : (opts.apiKey || '')) || '').trim();
  const accel = accelSpecified ? !!(has('backendAccel') ? opts.backendAccel : (hasB('accel') ? b.accel : b.enabled)) : (!!url);
  const context = ctxSpecified ? !!(has('lineBlockContext') ? opts.lineBlockContext : b.context) : false;
  return { urlSpecified, url, keySpecified, key, accelSpecified: accelSpecified || urlSpecified, accel, ctxSpecified, context };
}

// 可选后端/原生加速配置：设置后端地址、密钥以及是否开启原生特征加速/整行整块上下文重排。
// 不传后端地址时关闭加速，保持纯前端无后端行为。
export function configureBackend(opts = {}){
  const cfg = normalizeBackendOptions(opts);
  if (cfg.urlSpecified){
    const u = cfg.url.replace(/\/+$/, '');
    const el = getEl('backendUrlInput'); el.value = u;
    if (u){ storageStub.setItem('shuangji_backend_url', u); storageStub.setItem('shuangji_backend_manual', '1'); }
    else { storageStub.removeItem('shuangji_backend_url'); storageStub.removeItem('shuangji_backend_manual'); }
  }
  if (cfg.keySpecified){
    const k = cfg.key; const kel = getEl('backendKeyInput'); kel.value = k;
    if (k) storageStub.setItem('shuangji_backend_key', k); else storageStub.removeItem('shuangji_backend_key');
  }
  if (cfg.accelSpecified){
    const on = !!cfg.accel;
    sandbox.__SJ_BACKEND_ACCEL__ = on;
    try { const t = getEl('backendAccelToggle'); t.checked = on; } catch (e) {}
    if (on) storageStub.setItem('shuangji_backend_accel', '1'); else storageStub.removeItem('shuangji_backend_accel');
  }
  if (cfg.ctxSpecified){
    const on = !!cfg.context;
    sandbox.__SJ_LINE_BLOCK_CONTEXT_ENABLED__ = on;
    try { const t = getEl('lineBlockContextToggle'); t.checked = on; } catch (e) {}
    if (on) storageStub.setItem('shuangji_line_block_context', '1'); else storageStub.removeItem('shuangji_line_block_context');
  }
  return getHeadlessBackendStatus();
}

export function getHeadlessBackendStatus(){
  let stats = null; try { stats = sandbox.__SJ_BACKEND_ACCEL_STATS__ ? JSON.parse(JSON.stringify(sandbox.__SJ_BACKEND_ACCEL_STATS__)) : null; } catch (e) {}
  let ctxStats = null; try { ctxStats = sandbox.__SJ_LINE_BLOCK_STATS__ ? JSON.parse(JSON.stringify(sandbox.__SJ_LINE_BLOCK_STATS__)) : null; } catch (e) {}
  return {
    url: currentBackendBase(),
    hasKey: !!(getEl('backendKeyInput').value || storageStub.getItem('shuangji_backend_key')),
    accel: !!sandbox.__SJ_BACKEND_ACCEL__,
    lineBlockContext: !!sandbox.__SJ_LINE_BLOCK_CONTEXT_ENABLED__,
    officialPureLocalDefault: true,
    accelStats: stats,
    lineBlockStats: ctxStats,
  };
}

export async function initHeadless({ loadModel = true, quant = 'raw', shards = '', backendUrl = '', backendKey = '', backendAccel, lineBlockContext, backend } = {}){
  sandbox.__SHUANGJI_BENCH_HONEST__ = true;
  try {
    let q = (quant && quant !== 'raw') ? ('quant=' + encodeURIComponent(quant)) : (quant === 'raw' ? 'quant=raw' : '');
    if (shards) q += (q ? '&' : '') + 'shards=' + encodeURIComponent(shards);
    locStub.search = q ? ('?' + q) : '';
    locStub.href = 'http://127.0.0.1:8796/%E9%9C%9C%E8%BF%B9.html' + locStub.search;
  } catch(e){}
  const scripts = ['web/big_model_data.js','web/model_shards.js','web/config.js','web/line_block_context_data.js','web/line_block_context.js','web/context_model.js','web/targeted_reranker.js','web/custom_model_adapters.js','web/builtin_datasets_data.js','web/glyph_codec.js','web/stroke_codex.js','web/stroke_codex_data.js','web/stroke_brush_data.js','web/dataset_bank.js','web/dataset_bank_data.js','web/font_align_hd_data.js','web/error_brush_specialist_data.js','web/handdrawn_stroke_data.js','web/font_align_hd.js','web/font_stroke_coupling_data.js','web/font_stroke_coupling.js','web/mandatory_gate_status.js','web/provided_vectors.js','web/builtin_sentences_data.js','web/builtin_fonts_data.js'];
  for (const s of scripts) { const _t=Date.now(); runFile(s, { required: ['web/config.js','web/stroke_codex.js'].includes(s) }); console.error('[script]', s, Date.now()-_t+'ms'); }
  try { if (sandbox.__SHUANGJI_CONFIG__ && sandbox.__SHUANGJI_CONFIG__.frontend) sandbox.__SHUANGJI_CONFIG__.frontend.autoRecognizeDelayMs = 1000000000; } catch(e){}
  sandbox.__SJ_LAST_FINAL_TEXT__ = '';
  if (loadModel){
    let cached = null;
    Object.defineProperty(sandbox, '__SHUANGJI_BIG_MODEL__', { configurable:true, get(){ if(!cached){ const gz = fs.readFileSync(path.join(ROOT,'web/big_model_data.bin.gz')); cached = JSON.parse(zlib.gunzipSync(gz).toString('utf8')); } return cached; } });
  }
  // 高清字体骨架锚点懒解码是异步的：无头初始化先等它完成，保证第一张干净单字就启用锚点精排
  try { if (sandbox.__SJ_FONT_ALIGN_HD__ && sandbox.__SJ_FONT_ALIGN_HD__.decode) await sandbox.__SJ_FONT_ALIGN_HD__.decode(); console.error('[hd-align] decoded'); } catch(e) { console.error('[hd-align] decode fail', String(e)); }
  runFile('web/app.js'); console.error('[script] web/app.js loaded');
  for (let i=0;i<200;i++){
    const st = sandbox.__SJ_HEADLESS_STATUS__ ? sandbox.__SJ_HEADLESS_STATUS__() : null;
    if (i%20===0) console.error('[wait]', i, JSON.stringify(st));
    if (st && st.big && st.models > 0){
      if (backendUrl || backendKey || backendAccel !== undefined || lineBlockContext !== undefined || backend) configureBackend({ backendUrl, backendKey, backendAccel, lineBlockContext, backend });
      return st;
    }
    await new Promise(r=>setTimeout(r, 50));
  }
  return sandbox.__SJ_HEADLESS_STATUS__ ? sandbox.__SJ_HEADLESS_STATUS__() : { error:'app not initialized' };
}

export function decodePng(file){
  return decodeImageBuffer(fs.readFileSync(file), file);
}

// 从内存字节解码图片（PNG 优先 pngjs；其它格式或缺失 pngjs 时回退 python3+PIL 转 RGBA）
export function decodeImageBuffer(buf, filenameHint='image.png'){
  if (PNG){ try { const png = PNG.sync.read(Buffer.from(buf)); return { width: png.width, height: png.height, data: new Uint8ClampedArray(png.data) }; } catch(e){} }
  const os = require('node:os'); const cp = require('node:child_process'); const pathm = require('node:path');
  const ext = pathm.extname(String(filenameHint || '')) || '.img';
  const inTmp = pathm.join(os.tmpdir(), 'sj_headless_in_' + process.pid + '_' + Date.now() + ext);
  const rawTmp = pathm.join(os.tmpdir(), 'sj_headless_raw_' + process.pid + '_' + Date.now() + '.rgba');
  fs.writeFileSync(inTmp, buf);
  try {
    const py = 'import sys;from PIL import Image\nim=Image.open(sys.argv[1]).convert("RGBA")\nopen(sys.argv[2],"wb").write(im.tobytes())\nsys.stdout.write("%d %d"%(im.width,im.height))';
    const out = cp.execFileSync('python3', ['-c', py, inTmp, rawTmp]).toString().trim().split(/\s+/);
    const w = parseInt(out[0], 10), h = parseInt(out[1], 10);
    if (!(w > 0) || !(h > 0)) throw new Error('PIL 解码失败：尺寸无效');
    return { width: w, height: h, data: new Uint8ClampedArray(fs.readFileSync(rawTmp)) };
  } finally {
    try{ fs.unlinkSync(inTmp); }catch(_){}
    try{ fs.unlinkSync(rawTmp); }catch(_){}
  }
}

export async function recognizeFile(file, options){
  const img = decodePng(file);
  const fn = sandbox.__SJ_HEADLESS_RECOGNIZE__;
  if (!fn) throw new Error('headless hook absent');
  const data = new Uint8ClampedArray(img.data); // fresh copy (app may invert in place)
  return await fn(img.width, img.height, data, options || undefined);
}

export function getSandbox(){ return sandbox; }

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)){
  const a = process.argv.slice(2);
  const st = await initHeadless();
  console.error('HEADLESS_STATUS', JSON.stringify(st));
  if (a.length){
    const t0 = Date.now(); const r = await recognizeFile(a[0]); r.ms = Date.now()-t0;
    console.log(JSON.stringify(r));
  }
  process.exit(0);
}
