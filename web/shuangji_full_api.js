/* 霜迹 OCR 工坊 · 全量 API 浏览器 SDK（v1.1.0，单文件，可直接 <script> 引入）
 * 全量 API = 与完整前端界面同能力：识别 + 模型/量化档位 + 参数/去噪模板 + 数据集(导入/导出/保存样本/删除)
 *           + 训练(当前数据集快速训练/小模型/导出权重模型) + 教师模型(默认关闭，仅打分/打标/难例/行框校验，不改识别结果)
 *           + 后端地址联动。
 * 轻量 API (`web/shuangji_ocr_api.js` / `api/shuangji_ocr.mjs`) 只有推理（recognize/recognizePixels/recognizeBatch）。
 *
 * 用法：
 *   <script src="https://你的站点/.../web/shuangji_full_api.js"></script>
 *   <script>
 *     const full = ShuangjiFull.create();           // 或 ShuangjiFull. 顶层快捷方法
 *     const caps = await full.capabilities();       // 全部方法/参数说明
 *     const r = await full.recognize(img, { threshold: 128 });
 *     const ds = await full.listDatasets();
 *     await full.loadImage(img, { name: '测试图' });
 *     await full.saveRecognitionAsSamples('识别文字');   // 把当前切片识别结果按框顺序保存为样本
 *     await full.trainActiveDataset();
 *   </script>
 *
 * 原理同轻量 SDK：隐藏 iframe 打开同目录 index.html?embed=1，postMessage 桥接引擎页内的 window.ShuangjiFull；
 * 若当前页本身就加载了完整前端（存在 window.ShuangjiFull），则直接同页调用，不建 iframe。
 * 支持 engineUrls 多个引擎地址按序回退、bootTimeoutMs 引擎页响应超时（默认 45000ms，避免一直“加载中”）。
 * 纯本地离线：模型/数据集来自引擎页，不调用在线 OCR；Tesseract 教师默认关闭，只有显式 setTeacherEnabled(true) 才加载且只反哺训练。
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(root);
  else root.ShuangjiFull = factory(root);
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this), function (root) {
  'use strict';
  var VERSION = '1.1.0';
  function scriptBase() {
    try { var cs = (typeof document !== 'undefined') ? document.currentScript : null; if (cs && cs.src) return String(cs.src).replace(/[^/]*$/, ''); } catch (e) {}
    return './web/';
  }
  var DEFAULT_BASE = scriptBase();
  function delay(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }
  function upsertParam(url, key, value) {
    var ek = encodeURIComponent(key), ev = encodeURIComponent(String(value));
    var re = new RegExp('([?&])' + ek.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '=[^&]*');
    if (re.test(url)) return url.replace(re, '$1' + ek + '=' + ev);
    return url + (url.indexOf('?') >= 0 ? '&' : '?') + ek + '=' + ev;
  }
  function backendOptions(options) {
    var b = (options && options.backend && typeof options.backend === 'object') ? options.backend : {};
    var url = (options.backendUrl !== undefined ? options.backendUrl : (b.url !== undefined ? b.url : ''));
    var key = (options.backendKey !== undefined ? options.backendKey : (options.apiKey !== undefined ? options.apiKey : (b.key !== undefined ? b.key : '')));
    var accelRaw = (options.backendAccel !== undefined ? options.backendAccel : (b.accel !== undefined ? b.accel : b.enabled));
    var ctxRaw = (options.lineBlockContext !== undefined ? options.lineBlockContext : b.context);
    return {
      url: String(url || '').trim().replace(/\/+$/, ''),
      key: String(key || '').trim(),
      accel: (accelRaw === undefined || accelRaw === null) ? !!url : !!accelRaw,
      accelExplicit: accelRaw !== undefined && accelRaw !== null,
      context: (ctxRaw === undefined || ctxRaw === null) ? false : !!ctxRaw,
      contextExplicit: ctxRaw !== undefined && ctxRaw !== null
    };
  }
  function buildEngineUrl(options) {
    var url;
    if (options.engineUrl) url = String(options.engineUrl);
    else if (options.baseUrl) url = String(options.baseUrl).replace(/\/?$/, '/') + (options.entry || 'web/index.html');
    else url = DEFAULT_BASE + (options.entry || 'index.html');
    if (options.quant) {
      var q = 'quant=' + encodeURIComponent(options.quant);
      if (!new RegExp('[?&]' + q + '(?:&|$)').test(url)) url += (url.indexOf('?') >= 0 ? '&' : '?') + q;
    }
    var bk = backendOptions(options);
    if (bk.url) url = upsertParam(url, 'backend', bk.url);
    if (bk.key) url = upsertParam(url, 'key', bk.key);
    if (bk.accelExplicit || bk.url) url = upsertParam(url, 'backendAccel', bk.accel ? '1' : '0');
    if (bk.contextExplicit || bk.context) url = upsertParam(url, 'lineBlockContext', bk.context ? '1' : '0');
    if (!/(?:\?|&)embed=1(?:&|$)/.test(url)) url += (url.indexOf('?') >= 0 ? '&' : '?') + 'embed=1';
    return url;
  }
  function buildEngineUrlList(options) {
    var list = [], raw = [];
    if (Array.isArray(options.engineUrls)) raw = options.engineUrls.slice();
    else if (typeof options.engineUrls === 'string' && options.engineUrls.replace(/\s+/g, '')) raw = options.engineUrls.split(/[\s,]+/);
    raw.forEach(function (u) {
      if (!u || !String(u).trim()) return;
      var o = {}; for (var k in options) o[k] = options[k];
      o.engineUrl = String(u).trim(); delete o.engineUrls;
      var built = buildEngineUrl(o);
      if (list.indexOf(built) < 0) list.push(built);
    });
    if (!list.length) list.push(buildEngineUrl(options));
    return list;
  }
  function create(options) {
    options = options || {};
    var timeoutMs = options.timeoutMs || 180000;
    var bootTimeoutMs = options.bootTimeoutMs || 45000;
    var modelTimeoutMs = options.modelLoadTimeoutMs || 300000;
    var pollMs = options.pollMs || 250;
    var engineUrls = buildEngineUrlList(options);
    var state = { iframe: null, ready: false, status: null, pending: {}, seq: 0, readyPromise: null, readyResolve: null, readyReject: null,
      pingTimer: null, bootTimer: null, bootStartedAt: 0, booted: false, bootError: null, candidateIndex: 0, lastEngineUrl: engineUrls[0], destroyed: false, listening: false };

    function hasDirect() { return !!(root && root.ShuangjiFull && root.ShuangjiFull.__shuangjiFullEngine === true && typeof root.ShuangjiFull.capabilities === 'function'); }
    function directStatus() { try { return root.ShuangjiFull.status(); } catch (e) { return null; } }
    function clearBootTimer() { if (state.bootTimer) { clearTimeout(state.bootTimer); state.bootTimer = null; } }
    function clearPingTimer() { if (state.pingTimer) { clearInterval(state.pingTimer); state.pingTimer = null; } }
    function markReady() {
      if (state.ready) return;
      state.ready = true; state.booted = true;
      clearBootTimer(); clearPingTimer();
      if (state.readyResolve) { var r = state.readyResolve; state.readyResolve = null; r(state.status); }
    }
    function removeIframe() {
      clearPingTimer(); clearBootTimer();
      if (state.iframe && state.iframe.parentNode) { try { state.iframe.parentNode.removeChild(state.iframe); } catch (e) {} }
      state.iframe = null; state.ready = false;
    }
    function onMsg(ev) {
      var d = ev.data;
      if (!d || typeof d !== 'object' || !d.__shuangji) return;
      if (d.__shuangji === 'boot-error') {
        failBoot('引擎页启动失败：' + String(d.error || '脚本加载失败') + '（' + state.lastEngineUrl + '）', true);
        return;
      }
      if (d.__shuangji === 'ready') {
        state.status = d.status || state.status;
        markReady();
        return;
      }
      if (d.__shuangji === 'response' && d.id && state.pending[d.id]) {
        var p = state.pending[d.id]; delete state.pending[d.id];
        if (d.ok) p.resolve(d.result); else p.reject(new Error(d.error || 'ShuangjiFull engine error'));
      }
    }
    function failBoot(reason, tryNext) {
      if (state.destroyed || state.bootError) return;
      removeIframe();
      if (tryNext !== false && state.candidateIndex + 1 < engineUrls.length) {
        state.candidateIndex++;
        startAttempt();
        return;
      }
      state.bootError = reason;
      var err = new Error(reason);
      var rej = state.readyReject; state.readyReject = null; state.readyResolve = null;
      for (var k in state.pending) { try { state.pending[k].reject(err); } catch (e) {} }
      state.pending = {};
      if (rej) { try { rej(err); } catch (e) {} }
    }
    function startAttempt() {
      var url = engineUrls[state.candidateIndex];
      state.lastEngineUrl = url;
      state.booted = false;
      var f = document.createElement('iframe');
      f.setAttribute('data-shuangji-full-engine', '1');
      f.setAttribute('aria-hidden', 'true');
      f.tabIndex = -1;
      f.style.cssText = 'position:fixed;left:-10000px;top:0;width:2px;height:2px;border:0;opacity:0;pointer-events:none;';
      f.src = url;
      (document.body || document.documentElement).appendChild(f);
      state.iframe = f;
      var bootLimitMs = Math.max(300000, bootTimeoutMs * 2);
      state.bootStartedAt = Date.now();
      var armBootTimer = function () {
        clearBootTimer();
        state.bootTimer = setTimeout(function () {
          if (state.booted || state.destroyed) return;
          failBoot('引擎页 ' + (Math.round(bootTimeoutMs / 100) / 10) + ' 秒内未响应：' + url + '（可能是网络无法访问该地址或加载过慢；请检查网络，或用 engineUrls 提供备用引擎地址）', true);
        }, Math.max(1000, bootTimeoutMs));
      };
      armBootTimer();
      var ping = function () {
        if (state.destroyed || state.ready) return;
        try {
          var id = '__ping_' + (++state.seq);
          state.pending[id] = { resolve: function (st) {
            if (st && st.bootFailed) { failBoot('引擎页启动失败：' + (st.lastError || '引擎脚本加载失败') + '（' + url + '）', true); return; }
            if (st && st.booting) {
              // 引擎页启动引导仍在加载脚本（有进度响应）：续期探活超时，但不视为就绪；整体启动超过 bootLimitMs 才报错
              if (Date.now() - state.bootStartedAt > bootLimitMs) { failBoot('引擎页启动超时（' + Math.round(bootLimitMs / 1000) + ' 秒仍在加载脚本）：' + url, true); return; }
              armBootTimer(); return;
            }
            markReady();
          }, reject: function () {} };
          f.contentWindow.postMessage({ __shuangji: 'request', id: id, method: 'ping' }, '*');
        } catch (e) {}
      };
      state.pingTimer = setInterval(ping, 600);
      ping();
      f.addEventListener('load', ping);
      f.addEventListener('error', function () { failBoot('引擎页 iframe 加载失败：' + url, true); });
    }
    function initIframe() {
      if (state.iframe || state.destroyed) return;
      if (state.bootError) throw new Error(state.bootError);
      if (typeof document === 'undefined') throw new Error('ShuangjiFull 浏览器模式需要 document；Node 全量 API 请用 api/shuangji_full.mjs');
      if (!state.listening) { root.addEventListener('message', onMsg); state.listening = true; }
      if (!state.readyPromise) {
        state.readyPromise = new Promise(function (res, rej) { state.readyResolve = res; state.readyReject = rej; });
        try { state.readyPromise.catch(function () {}); } catch (e) {}
      }
      startAttempt();
    }
    function request(method, params, transfer) {
      if (state.bootError) return Promise.reject(new Error(state.bootError));
      initIframe();
      if (!state.ready) return state.readyPromise.then(function () { return request(method, params, transfer); });
      return new Promise(function (resolve, reject) {
        var id = 'sf' + (++state.seq) + '_' + Date.now();
        var timer = setTimeout(function () { if (state.pending[id]) { delete state.pending[id]; reject(new Error('ShuangjiFull 超时（' + method + '，' + timeoutMs + 'ms）')); } }, timeoutMs);
        state.pending[id] = { resolve: function (v) { clearTimeout(timer); resolve(v); }, reject: function (e) { clearTimeout(timer); reject(e); } };
        var msg = { __shuangji: 'request', id: id, method: method };
        if (params) for (var k in params) msg[k] = params[k];
        try { state.iframe.contentWindow.postMessage(msg, '*', transfer || []); } catch (e) { delete state.pending[id]; clearTimeout(timer); reject(e); }
      });
    }
    function callFull(name, args, transfer) {
      if (hasDirect()) {
        try { return Promise.resolve(root.ShuangjiFull[name].apply(root.ShuangjiFull, args || [])); } catch (e) { return Promise.reject(e); }
      }
      return request('full', { name: name, args: args || [] }, transfer);
    }
    async function waitModelReady() {
      var t0 = Date.now(), lastErr = '';
      while (Date.now() - t0 < modelTimeoutMs) {
        if (state.bootError) throw new Error(state.bootError);
        try {
          var st = hasDirect() ? directStatus() : await request('status');
          state.status = st;
          lastErr = (st && st.lastError) || '';
          if (st && st.bootFailed) throw new Error('引擎页启动失败：' + (st.lastError || '引擎脚本加载失败') + '（' + state.lastEngineUrl + '）');
          if (st && (st.big || (st.models && st.models > 0))) return st;
        } catch (e) {
          lastErr = String((e && e.message) || e);
          if (state.bootError) throw new Error(state.bootError);
          if (/^引擎页启动失败/.test(lastErr)) throw e;
        }
        await delay(pollMs);
      }
      throw new Error('ShuangjiFull 模型加载超时（' + modelTimeoutMs + 'ms）：' + (lastErr || JSON.stringify(state.status || {})));
    }
    async function ready() {
      if (state.destroyed) throw new Error('ShuangjiFull 实例已销毁');
      if (state.bootError) throw new Error(state.bootError);
      if (hasDirect()) return waitModelReady();
      initIframe();
      await state.readyPromise;
      clearPingTimer(); clearBootTimer();
      return waitModelReady();
    }
    function loadImageElement(src, crossOrigin) {
      return new Promise(function (resolve, reject) {
        var img = new Image();
        if (crossOrigin) img.crossOrigin = 'anonymous';
        img.onload = function () { resolve(img); };
        img.onerror = function () { reject(new Error('图片加载失败：' + String(src).slice(0, 80))); };
        img.src = src;
      });
    }
    async function toImageData(input) {
      if (!input) throw new Error('需要图片输入（canvas / img / ImageData / ImageBitmap / OffscreenCanvas / Blob / File / URL / dataURL）');
      if (input.data && input.width && input.height) { var d = input.data; var copy = new Uint8ClampedArray(d.length); copy.set(d); return { width: input.width | 0, height: input.height | 0, data: copy }; }
      if (typeof HTMLCanvasElement !== 'undefined' && input instanceof HTMLCanvasElement) { var id = input.getContext('2d').getImageData(0, 0, input.width, input.height); return { width: id.width, height: id.height, data: new Uint8ClampedArray(id.data) }; }
      if (typeof OffscreenCanvas !== 'undefined' && input instanceof OffscreenCanvas) { var id2 = input.getContext('2d').getImageData(0, 0, input.width, input.height); return { width: id2.width, height: id2.height, data: new Uint8ClampedArray(id2.data) }; }
      var img = input; var revoke = null;
      if (typeof Blob !== 'undefined' && input instanceof Blob) { revoke = URL.createObjectURL(input); img = await loadImageElement(revoke, false); }
      else if (typeof input === 'string') { img = await loadImageElement(input, /^https?:\/\//i.test(input)); }
      else if (typeof ImageBitmap !== 'undefined' && input instanceof ImageBitmap) { /* draw directly */ }
      else if (typeof HTMLImageElement !== 'undefined' && input instanceof HTMLImageElement) { if (!img.complete || !img.naturalWidth) img = await loadImageElement(img.src, false); }
      else throw new Error('不支持的图片输入类型');
      try {
        // HTMLImageElement 在页面被 CSS 缩放时 img.width 是布局宽度，必须优先用 naturalWidth/naturalHeight 取原图像素
        var w = img.naturalWidth || img.width || 0, h = img.naturalHeight || img.height || 0;
        if (!w || !h) throw new Error('图片尺寸为 0');
        var cv = document.createElement('canvas'); cv.width = w; cv.height = h;
        var c2 = cv.getContext('2d'); c2.drawImage(img, 0, 0);
        var id3; try { id3 = c2.getImageData(0, 0, w, h); } catch (e) { throw new Error('读取图片像素失败（可能是跨域图片未开 CORS）：请给图片加 crossOrigin="anonymous" 或改用 Blob/File/canvas'); }
        return { width: w, height: h, data: new Uint8ClampedArray(id3.data) };
      } finally { if (revoke) { try { URL.revokeObjectURL(revoke); } catch (e) {} } }
    }
    async function recognizeImageData(img, recOptions) {
      var t0 = Date.now();
      if (!img || !img.width || !img.height || !img.data) return { error: 'invalid ImageData（需要 {width,height,data} RGBA）', text: '', slices: 0, detail: [] };
      var copy = new Uint8ClampedArray(img.data.length); copy.set(img.data);
      await ready();
      var res;
      if (hasDirect()) res = await root.ShuangjiFull.recognizeImageData({ width: img.width, height: img.height, data: copy }, recOptions);
      else { var buf = copy.buffer; res = await request('recognize', { width: img.width | 0, height: img.height | 0, rgba: buf, options: recOptions || {} }, [buf]); }
      if (res && typeof res === 'object') { try { res.apiMs = Date.now() - t0; } catch (e) {} }
      return res;
    }
    async function recognizePixels(width, height, rgba, recOptions) {
      var t0 = Date.now();
      await ready();
      var res;
      if (hasDirect()) res = await root.ShuangjiFull.recognizePixels(width | 0, height | 0, rgba, recOptions);
      else { var copy = new Uint8ClampedArray(rgba.length); copy.set(rgba); res = await request('recognize', { width: width | 0, height: height | 0, rgba: copy.buffer, options: recOptions || {} }, [copy.buffer]); }
      if (res && typeof res === 'object') { try { res.apiMs = Date.now() - t0; } catch (e) {} }
      return res;
    }
    async function recognize(input, recOptions) {
      await ready();
      var img = await toImageData(input);
      return recognizeImageData(img, recOptions);
    }
    async function recognizeInput(input, recOptions) { return recognize(input, recOptions); }
    async function recognizeBatch(inputs, recOptions) {
      if (!Array.isArray(inputs)) throw new Error('recognizeBatch(inputs) 需要数组');
      var out = [];
      for (var i = 0; i < inputs.length; i++) {
        try { out.push(await recognize(inputs[i], recOptions)); }
        catch (e) { out.push({ error: String((e && e.message) || e), text: '', slices: 0, detail: [], inputIndex: i }); }
      }
      return out;
    }
    async function loadImagePixels(width, height, rgba, opts) {
      await ready();
      var copy = new Uint8ClampedArray(rgba.length); copy.set(rgba);
      return callFull('loadImagePixels', [width | 0, height | 0, copy, opts || {}]);
    }
    async function loadImage(input, opts) {
      await ready();
      var img = await toImageData(input);
      return loadImagePixels(img.width, img.height, img.data, opts);
    }
    function destroy() {
      state.destroyed = true;
      if (state.pingTimer) { try { clearInterval(state.pingTimer); } catch (e) {} state.pingTimer = null; }
      if (state.bootTimer) { try { clearTimeout(state.bootTimer); } catch (e) {} state.bootTimer = null; }
      try { root.removeEventListener('message', onMsg); } catch (e) {}
      state.listening = false;
      if (state.iframe && state.iframe.parentNode) { try { state.iframe.parentNode.removeChild(state.iframe); } catch (e) {} }
      state.iframe = null;
      var err = new Error('ShuangjiFull 实例已销毁');
      if (state.readyReject) { try { state.readyReject(err); } catch (e) {} state.readyReject = null; state.readyResolve = null; }
      for (var k in state.pending) { try { state.pending[k].reject(err); } catch (e) {} }
      state.pending = {};
    }
    var api = {
      version: VERSION, tier: 'full', engineUrl: state.lastEngineUrl, engineUrls: engineUrls.slice(),
      ready: ready, status: function () { return hasDirect() ? Promise.resolve(directStatus()) : request('status'); },
      capabilities: function () { return callFull('capabilities', []); },
      recognize: recognize, recognizeInput: recognizeInput, recognizeImageData: recognizeImageData, recognizePixels: recognizePixels, recognizeBatch: recognizeBatch,
      loadImage: loadImage, loadImagePixels: loadImagePixels,
      destroy: destroy, toImageData: toImageData
    };
    function bind(name) { return function () { var args = Array.prototype.slice.call(arguments); return callFull(name, args); }; }
    ['getParams', 'setParams', 'resetParams', 'listDenoiseTemplates', 'applyDenoiseTemplate', 'getQuantConfig', 'switchQuant', 'listModels', 'reloadModels', 'loadAllGlyphModels',
     'getLastRecognition', 'getCurrentImage', 'listDatasets', 'getActiveDataset', 'setActiveDataset', 'listSamples', 'importDatasetText', 'exportDatasets', 'datasetCounts',
     'saveSample', 'saveRecognitionAsSamples', 'removeSample', 'trainActiveDataset', 'trainAndExportModel', 'trainSmallModel',
     'getTeacherConfig', 'setTeacherEnabled', 'teacherScore', 'teacherLabel', 'getTeacherHardCases', 'getTeacherHardCasesJsonl', 'clearTeacherHardCases',
     'getBackendUrl', 'setBackendUrl', 'backendStatus', 'backendCall'
    ].forEach(function (n) { api[n] = bind(n); });
    return api;
  }
  var defaultInstance = null;
  function getDefault() { if (!defaultInstance) defaultInstance = create({}); return defaultInstance; }
  var out = { version: VERSION, tier: 'full', create: create, destroy: function () { if (defaultInstance) { defaultInstance.destroy(); defaultInstance = null; } } };
  ['ready', 'status', 'capabilities', 'recognize', 'recognizeInput', 'recognizeImageData', 'recognizePixels', 'recognizeBatch', 'loadImage', 'loadImagePixels',
   'getParams', 'setParams', 'resetParams', 'listDenoiseTemplates', 'applyDenoiseTemplate', 'getQuantConfig', 'switchQuant', 'listModels', 'reloadModels', 'loadAllGlyphModels',
   'getLastRecognition', 'getCurrentImage', 'listDatasets', 'getActiveDataset', 'setActiveDataset', 'listSamples', 'importDatasetText', 'exportDatasets', 'datasetCounts',
   'saveSample', 'saveRecognitionAsSamples', 'removeSample', 'trainActiveDataset', 'trainAndExportModel', 'trainSmallModel',
   'getTeacherConfig', 'setTeacherEnabled', 'teacherScore', 'teacherLabel', 'getTeacherHardCases', 'getTeacherHardCasesJsonl', 'clearTeacherHardCases',
   'getBackendUrl', 'setBackendUrl', 'backendStatus', 'backendCall'
  ].forEach(function (n) { out[n] = function () { var inst = getDefault(); return inst[n].apply(inst, arguments); }; });
  return out;
});
