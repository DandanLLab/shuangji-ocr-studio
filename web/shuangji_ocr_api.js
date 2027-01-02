/* 霜迹 OCR 工坊 · 轻量对外推理接口 SDK（v1.1.0，单文件，可直接 <script> 引入）
 *
 * 用法（任意前端/页面）：
 *   <script src="https://你的站点/.../web/shuangji_ocr_api.js"></script>
 *   <script>
 *     const r = await ShuangjiOCR.recognize(canvasOrImageOrImageDataOrBlob, { threshold: 128, simThreshold: 0.62 });
 *     console.log(r.text, r.slices, r.detail, r.summary, r.ms);
 *     const caps = await ShuangjiOCR.capabilities();   // 全部参数/默认值/范围/输入输出类型
 *   </script>
 *
 * 原理：SDK 自动创建一个隐藏 iframe 指向同目录 web/index.html?embed=1（或 options.engineUrl 指定的地址），
 *       用 postMessage 把图片像素与识别参数送进引擎、把结果送回来；同源/跨域/CDN/file:// 都可用。
 *       如果当前页面本身就加载了霜迹引擎（window.ShuangjiEngine），则直接同页调用，不建 iframe。
 *       纯本地推理：模型与数据来自引擎页面，不调用任何在线 OCR；Tesseract 教师模型默认关闭不加载。
 *       与完整前端界面共用同一套引擎（切片/去噪/大模型/专家/规则），识别参数与界面滑杆一一对应。
 *
 * 高级：const ocr = ShuangjiOCR.create({
 *         engineUrl: 'https://cdn.example.com/shuangji/web/index.html?embed=1',
 *         engineUrls: ['https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1', 'https://你的镜像/shuangji/web/index.html?embed=1'],
 *         bootTimeoutMs: 45000, timeoutMs: 120000, modelLoadTimeoutMs: 300000,
 *         quant: 'raw', defaultOptions: { threshold: 128, cleanTraj: true },
 *         backendUrl: 'http://127.0.0.1:8787', backendKey: '...', backendAccel: true, lineBlockContext: true
 *       });   // 可选后端原生加速；不传 backendUrl 时保持纯本地推理；多个引擎地址会按顺序自动回退
 *       await ocr.recognize(img); const b = await ocr.recognizeBatch([img1, img2]); await ocr.destroy();
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(root);
  else root.ShuangjiOCR = factory(root);
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this), function (root) {
  'use strict';
  var VERSION = '1.1.0';
  function scriptBase() {
    try {
      var cs = (typeof document !== 'undefined') ? document.currentScript : null;
      if (cs && cs.src) return String(cs.src).replace(/[^/]*$/, '');
    } catch (e) {}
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
  function mergeOptions(base, extra) {
    var out = {};
    if (base) for (var k in base) out[k] = base[k];
    if (extra) for (var k2 in extra) out[k2] = extra[k2];
    return out;
  }
  function buildEngineUrlList(options) {
    var list = [], raw = [];
    if (Array.isArray(options.engineUrls)) raw = options.engineUrls.slice();
    else if (typeof options.engineUrls === 'string' && options.engineUrls.replace(/\s+/g, '')) raw = options.engineUrls.split(/[\s,]+/);
    raw.forEach(function (u) {
      if (!u || !String(u).trim()) return;
      var o = mergeOptions(options, {}); o.engineUrl = String(u).trim(); delete o.engineUrls;
      var built = buildEngineUrl(o);
      if (list.indexOf(built) < 0) list.push(built);
    });
    if (!list.length) list.push(buildEngineUrl(options));
    return list;
  }
  function create(options) {
    options = options || {};
    var timeoutMs = options.timeoutMs || 120000;
    var modelTimeoutMs = options.modelLoadTimeoutMs || 300000;
    var bootTimeoutMs = options.bootTimeoutMs || 45000;
    var pollMs = options.pollMs || 250;
    var defaultOptions = mergeOptions(options.defaultOptions || options.recognizeDefaults || {}, {});
    var engineUrls = buildEngineUrlList(options);
    var state = { iframe: null, ready: false, status: null, pending: {}, seq: 0, readyPromise: null, readyResolve: null, readyReject: null,
      pingTimer: null, bootTimer: null, bootStartedAt: 0, booted: false, bootError: null, candidateIndex: 0, lastEngineUrl: engineUrls[0], destroyed: false, listening: false };

    function hasDirectEngine() {
      return !!(root && root.ShuangjiEngine && typeof root.ShuangjiEngine.recognizeImageData === 'function' && typeof root.ShuangjiEngine.status === 'function');
    }
    function directStatus() { try { return root.ShuangjiEngine.status(); } catch (e) { return null; } }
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
        if (d.ok) p.resolve(d.result); else p.reject(new Error(d.error || 'ShuangjiOCR engine error'));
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
      f.setAttribute('data-shuangji-ocr-engine', '1');
      f.setAttribute('aria-hidden', 'true');
      f.tabIndex = -1;
      f.style.cssText = 'position:fixed;left:-10000px;top:0;width:2px;height:2px;border:0;opacity:0;pointer-events:none;';
      f.src = url;
      (document.body || document.documentElement).appendChild(f);
      state.iframe = f;
      // 兜底：某些环境 iframe 的 load/ready 消息可能晚到或丢失，定时 ping 探活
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
      if (typeof document === 'undefined') throw new Error('ShuangjiOCR 浏览器模式需要 document；Node/CLI 请用 api/shuangji_ocr.mjs');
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
        var id = 'sj' + (++state.seq) + '_' + Date.now();
        var timer = setTimeout(function () {
          if (state.pending[id]) { delete state.pending[id]; reject(new Error('ShuangjiOCR 超时（' + method + '，' + timeoutMs + 'ms）')); }
        }, timeoutMs);
        state.pending[id] = {
          resolve: function (v) { clearTimeout(timer); resolve(v); },
          reject: function (e) { clearTimeout(timer); reject(e); }
        };
        var msg = { __shuangji: 'request', id: id, method: method };
        if (params) for (var k in params) msg[k] = params[k];
        try { state.iframe.contentWindow.postMessage(msg, '*', transfer || []); }
        catch (e) { delete state.pending[id]; clearTimeout(timer); reject(e); }
      });
    }
    function status() {
      if (hasDirectEngine()) return Promise.resolve(directStatus());
      return request('status');
    }
    async function capabilities() {
      var c = (hasDirectEngine() && typeof root.ShuangjiEngine.capabilities === 'function') ? await root.ShuangjiEngine.capabilities() : await request('capabilities');
      if (c && typeof c === 'object') c.tier = 'light';
      return c;
    }
    async function waitModelReady() {
      var t0 = Date.now(), lastErr = '';
      while (Date.now() - t0 < modelTimeoutMs) {
        if (state.bootError) throw new Error(state.bootError);
        try {
          var st = hasDirectEngine() ? directStatus() : await request('status');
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
      throw new Error('ShuangjiOCR 模型加载超时（' + modelTimeoutMs + 'ms）：' + (lastErr || JSON.stringify(state.status || {})));
    }
    async function ready() {
      if (state.destroyed) throw new Error('ShuangjiOCR 实例已销毁');
      if (state.bootError) throw new Error(state.bootError);
      if (hasDirectEngine()) return waitModelReady();
      initIframe();
      await state.readyPromise;
      clearPingTimer(); clearBootTimer();
      return waitModelReady();
    }
    // 浏览器侧把各种图片输入统一成 {width,height,data:Uint8ClampedArray}
    function loadImageElement(src, crossOrigin) {
      return new Promise(function (resolve, reject) {
        var img = new Image();
        if (crossOrigin) img.crossOrigin = 'anonymous';
        img.onload = function () { resolve(img); };
        img.onerror = function () { reject(new Error('图片加载失败：' + (String(src).slice(0, 80)))); };
        img.src = src;
      });
    }
    async function toImageData(input) {
      if (!input) throw new Error('ShuangjiOCR.recognize 需要图片输入（canvas / img / ImageData / Blob / URL / dataURL）');
      if (input.data && input.width && input.height) {
        var d = input.data;
        var copy = new Uint8ClampedArray(d.length); copy.set(d);
        return { width: input.width | 0, height: input.height | 0, data: copy };
      }
      if (typeof HTMLCanvasElement !== 'undefined' && input instanceof HTMLCanvasElement) {
        var ctx = input.getContext('2d');
        var id = ctx.getImageData(0, 0, input.width, input.height);
        return { width: id.width, height: id.height, data: new Uint8ClampedArray(id.data) };
      }
      if (typeof OffscreenCanvas !== 'undefined' && input instanceof OffscreenCanvas) {
        var id2 = input.getContext('2d').getImageData(0, 0, input.width, input.height);
        return { width: id2.width, height: id2.height, data: new Uint8ClampedArray(id2.data) };
      }
      var img = input;
      var revoke = null;
      if (typeof Blob !== 'undefined' && input instanceof Blob) {
        revoke = URL.createObjectURL(input);
        img = await loadImageElement(revoke, false);
      } else if (typeof input === 'string') {
        var isRemote = /^https?:\/\//i.test(input);
        img = await loadImageElement(input, isRemote);
      } else if (typeof ImageBitmap !== 'undefined' && input instanceof ImageBitmap) {
        // 直接在临时画布上绘制
      } else if (typeof HTMLImageElement !== 'undefined' && input instanceof HTMLImageElement) {
        if (!img.complete || !img.naturalWidth) img = await loadImageElement(img.src, false);
      } else {
        throw new Error('ShuangjiOCR 不支持的输入类型（支持 canvas / img / ImageData / ImageBitmap / OffscreenCanvas / Blob / File / URL / dataURL）');
      }
      try {
        // HTMLImageElement 在页面被 CSS 缩放时 img.width 是布局宽度，必须优先用 naturalWidth/naturalHeight 取原图像素
        var w = img.naturalWidth || img.width || 0, h = img.naturalHeight || img.height || 0;
        if (!w || !h) throw new Error('图片尺寸为 0');
        var cv = document.createElement('canvas'); cv.width = w; cv.height = h;
        var c2 = cv.getContext('2d'); c2.drawImage(img, 0, 0);
        var id3;
        try { id3 = c2.getImageData(0, 0, w, h); }
        catch (e) { throw new Error('读取图片像素失败（可能是跨域图片未开 CORS）：请给图片加 crossOrigin="anonymous"、改用 Blob/File，或直接传 canvas/ImageData'); }
        return { width: w, height: h, data: new Uint8ClampedArray(id3.data) };
      } finally {
        if (revoke) { try { URL.revokeObjectURL(revoke); } catch (e) {} }
      }
    }
    async function recognize(input, recOptions) {
      var opts = mergeOptions(defaultOptions, recOptions);
      var t0 = Date.now();
      await ready();
      var img = await toImageData(input);
      var res;
      if (hasDirectEngine()) {
        res = await root.ShuangjiEngine.recognizeImageData({ width: img.width, height: img.height, data: img.data }, opts);
      } else {
        var buf = img.data.buffer;
        res = await request('recognize', { width: img.width, height: img.height, rgba: buf, options: opts }, [buf]);
      }
      if (res && typeof res === 'object') { try { if (res.ms == null) res.ms = Date.now() - t0; res.apiMs = Date.now() - t0; } catch (e) {} }
      return res;
    }
    async function recognizePixels(width, height, rgba, recOptions) {
      var opts = mergeOptions(defaultOptions, recOptions);
      var t0 = Date.now();
      await ready();
      var res;
      if (hasDirectEngine()) res = await root.ShuangjiEngine.recognizePixels(width | 0, height | 0, rgba, opts);
      else {
        var copy = new Uint8ClampedArray(rgba.length); copy.set(rgba);
        res = await request('recognize', { width: width | 0, height: height | 0, rgba: copy.buffer, options: opts }, [copy.buffer]);
      }
      if (res && typeof res === 'object') { try { if (res.ms == null) res.ms = Date.now() - t0; res.apiMs = Date.now() - t0; } catch (e) {} }
      return res;
    }
    async function recognizeBatch(inputs, recOptions) {
      if (!Array.isArray(inputs)) throw new Error('recognizeBatch(inputs) 需要数组：[canvas/img/ImageData/Blob/URL/dataURL, ...]');
      var out = [];
      for (var i = 0; i < inputs.length; i++) {
        try {
          var r = await recognize(inputs[i], recOptions);
          out.push(r);
        } catch (e) {
          out.push({ error: String((e && e.message) || e), text: '', slices: 0, detail: [], inputIndex: i });
        }
      }
      return out;
    }
    function backendStatus() {
      if (hasDirectEngine()) { try { return Promise.resolve(root.ShuangjiEngine.backendStatus ? root.ShuangjiEngine.backendStatus() : null); } catch (e) { return Promise.reject(e); } }
      return request('backendStatus');
    }
    function destroy() {
      state.destroyed = true;
      if (state.pingTimer) { try { clearInterval(state.pingTimer); } catch (e) {} state.pingTimer = null; }
      if (state.bootTimer) { try { clearTimeout(state.bootTimer); } catch (e) {} state.bootTimer = null; }
      try { root.removeEventListener('message', onMsg); } catch (e) {}
      state.listening = false;
      if (state.iframe && state.iframe.parentNode) { try { state.iframe.parentNode.removeChild(state.iframe); } catch (e) {} }
      state.iframe = null;
      var err = new Error('ShuangjiOCR 实例已销毁');
      if (state.readyReject) { try { state.readyReject(err); } catch (e) {} state.readyReject = null; state.readyResolve = null; }
      for (var k in state.pending) { try { state.pending[k].reject(err); } catch (e) {} }
      state.pending = {};
    }
    return { version: VERSION, engineUrl: state.lastEngineUrl, engineUrls: engineUrls.slice(), ready: ready, status: status, capabilities: capabilities, backendStatus: backendStatus, recognize: recognize, recognizePixels: recognizePixels, recognizeBatch: recognizeBatch, toImageData: toImageData, destroy: destroy };
  }

  var defaultInstance = null;
  function getDefault() { if (!defaultInstance) defaultInstance = create({}); return defaultInstance; }
  return {
    version: VERSION,
    create: create,
    ready: function () { return getDefault().ready(); },
    status: function () { return getDefault().status(); },
    capabilities: function () { return getDefault().capabilities(); },
    backendStatus: function () { return getDefault().backendStatus(); },
    recognize: function (input, opts) { return getDefault().recognize(input, opts); },
    recognizePixels: function (w, h, d, opts) { return getDefault().recognizePixels(w, h, d, opts); },
    recognizeBatch: function (inputs, opts) { return getDefault().recognizeBatch(inputs, opts); },
    destroy: function () { if (defaultInstance) { defaultInstance.destroy(); defaultInstance = null; } }
  };
});
