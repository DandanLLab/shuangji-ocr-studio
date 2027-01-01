/* 霜迹 OCR 工坊 · Tesseract.js 辅助优化模块（双引擎一致性校验 + 低置信回退重排）
 *
 * 定位：本地通用大模型为主引擎；Tesseract.js 只在「低置信 / 候选接近打平 / 空结果」时被按需调用，
 *       用字符级双引擎对齐投票给出保守校正 —— 仅当 Tesseract 读出的字符本就在该切片候选表内、
 *       且该切片置信不高（或候选分差很小）时才采纳；不做查表、不整段替换原文。
 *
 * 纯本地资源、零 CDN、可离线（含 file:// 双击打开）：
 *   1) HTTP/局域网（web/vendor/tesseract/ 下按文件加载）：
 *        tesseract.min.js / worker.min.js              tesseract.js 7.0.0（Apache-2.0）
 *        core/tesseract-core-*‑lstm.wasm.js            tesseract.js-core 7.0.0（Apache-2.0，按浏览器 SIMD 能力自动选档）
 *        lang/chi_sim.traineddata.gz / eng...          @tesseract.js-data 4.0.0_best_int（Apache-2.0）
 *   2) file:// 双击打开（浏览器禁止 fetch/Worker 读本地文件）：
 *        懒加载同目录 offline_bundle.js（内嵌 worker + lstm 内核 + 中英语言包），
 *        页面内解压后以 Blob Worker 启动，worker 内 fetch 被本地映射表接管，全程不联网。
 *     两种方式都失败时静默跳过，不影响主引擎识别结果。
 */
(function (root) {
  'use strict';

  var state = { worker: null, loading: null, busy: false, ready: false, err: '', mode: '', last: null, workerUrl: '' };

  function cfg() {
    try { return (((root.__SHUANGJI_CONFIG__ || {}).frontend || {}).tesseractAux) || {}; } catch (e) { return {}; }
  }

  function vendorBase() {
    try {
      var cs = document.currentScript;
      if (cs && cs.src) return String(cs.src).replace(/[^/]*$/, '') + 'vendor/tesseract/';
    } catch (e) {}
    return './web/vendor/tesseract/';
  }
  var BASE = vendorBase();

  function lsGet(k) { try { return root.localStorage ? root.localStorage.getItem(k) : null; } catch (e) { return null; } }
  function isFileProto() { try { return !!(root.location && root.location.protocol === 'file:'); } catch (e) { return false; } }

  function supported() {
    return typeof root.Worker !== 'undefined' && typeof root.WebAssembly !== 'undefined' && typeof root.Blob !== 'undefined';
  }

  function enabled() {
    var c = cfg();
    if (c.enabled === false) return false;
    var v = lsGet('shuangji_tesseract_aux');
    if (v === '0') return false;
    return true;
  }

  /* ---------- 纯算法部分（浏览器/Node 通用；tools/tesseract_aux_bench.mjs 复用同一份） ---------- */

  var NOISE_RE = /^[\s|_~`'"“”‘’\-—]$/;
  function isNoiseChar(ch) { return !ch || NOISE_RE.test(ch); }

  function normText(s) {
    s = String(s == null ? '' : s);
    s = s.replace(/[\s\u3000\u00a0]+/g, '');
    // 只在串里有拉丁/数字时做全角→半角（与前端 normalizeLatinWidth 同口径），纯中文标点保持原样
    if (/[A-Za-z0-9\uFF10-\uFF19\uFF21-\uFF3A\uFF41-\uFF5A]/.test(s)) {
      s = s.replace(/[\uFF01-\uFF5E]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xFEE0); });
    }
    return s;
  }
  function normOne(ch) {
    if (!ch) return ch;
    var c = ch.charCodeAt(0);
    if (c >= 0xFF01 && c <= 0xFF5E) return String.fromCharCode(c - 0xFEE0);
    return ch;
  }

  // Levenshtein 对齐（返回编辑操作序列：eq / sub / del(本地多) / ins(本地缺)）
  function alignOps(a, b) {
    var n = a.length, m = b.length;
    var dp = new Array((n + 1) * (m + 1));
    var i, j;
    for (i = 0; i <= n; i++) dp[i * (m + 1)] = i;
    for (j = 0; j <= m; j++) dp[j] = j;
    for (i = 1; i <= n; i++) {
      for (j = 1; j <= m; j++) {
        var cost = a[i - 1] === b[j - 1] ? 0 : 1;
        var x = dp[(i - 1) * (m + 1) + (j - 1)] + cost;
        var y = dp[(i - 1) * (m + 1) + j] + 1;
        var z = dp[i * (m + 1) + (j - 1)] + 1;
        dp[i * (m + 1) + j] = Math.min(x, y, z);
      }
    }
    var ops = [];
    i = n; j = m;
    while (i > 0 || j > 0) {
      if (i > 0 && j > 0 && dp[i * (m + 1) + j] === dp[(i - 1) * (m + 1) + (j - 1)] + (a[i - 1] === b[j - 1] ? 0 : 1)) {
        ops.push({ type: a[i - 1] === b[j - 1] ? 'eq' : 'sub', li: i - 1, ti: j - 1 });
        i--; j--;
      } else if (i > 0 && dp[i * (m + 1) + j] === dp[(i - 1) * (m + 1) + j] + 1) {
        ops.push({ type: 'del', li: i - 1, ti: j });
        i--;
      } else {
        ops.push({ type: 'ins', li: i, ti: j - 1 });
        j--;
      }
    }
    ops.reverse();
    return { ops: ops, dist: dp[n * (m + 1) + m] };
  }

  /* 双引擎字符对齐投票
   * o = { localText, labels:[...], slices:[{score,candidates:[{char,score}]}], tessText, cfg }
   * 返回 { used, text, changes:[{pos,from,to,localScore,candScore,gap,why}], skipped } */
  function alignVote(o) {
    o = o || {};
    var c = o.cfg || {};
    var local = String(o.localText == null ? '' : o.localText);
    var tess = normText(o.tessText);
    var slices = o.slices || [];
    var out = { used: true, text: local, changes: [], skipped: '', tessText: tess };
    if (!tess) { out.skipped = 'empty-tess'; return out; }
    var maxChars = c.maxChars != null ? c.maxChars : 48;
    if (tess.length > maxChars || local.length > maxChars) { out.skipped = 'too-long'; return out; }

    // ① 空结果兜底：本地 0 片/空串，且 Tesseract 有结果
    if (!local) {
      if (c.allowEmptyFallback === false) { out.skipped = 'empty-local-disabled'; return out; }
      out.text = tess; out.changes.push({ pos: -1, from: '', to: tess, why: 'empty-fallback' });
      return out;
    }
    var labels = (o.labels && o.labels.length === local.length) ? o.labels.slice() : local.split('');
    if (labels.length !== local.length) { out.skipped = 'label-len-mismatch'; return out; }

    var lowThr = c.lowScoreThreshold != null ? c.lowScoreThreshold : 0.80;
    var gapThr = c.minGapThreshold != null ? c.minGapThreshold : 0.06;
    var minCand = c.minCandScore != null ? c.minCandScore : 0.25;

    var al = alignOps(local.split(''), tess.split(''));
    if (al.dist > Math.max(2, Math.ceil(local.length * 0.6))) { out.skipped = 'align-dist-too-big'; return out; }

    var chars = local.split('');
    for (var k = 0; k < al.ops.length; k++) {
      var op = al.ops[k];
      if (op.type !== 'sub') continue;
      var from = chars[op.li], to = tess[op.ti];
      if (from === to || isNoiseChar(to)) continue;
      var sl = slices[op.li];
      if (!sl) continue;
      var cands = sl.candidates || [];
      var hit = null;
      for (var q = 0; q < cands.length; q++) {
        if (cands[q] && (cands[q].char === to || normOne(cands[q].char) === normOne(to))) { hit = cands[q]; break; }
      }
      if (!hit) continue;                                  // 只采纳「本就在候选表里」的字，绝不凭空改写
      if ((hit.score || 0) < minCand) continue;
      var localScore = sl.score != null ? sl.score : ((cands[0] && cands[0].score) || 0);
      var topCh = labels[op.li];
      var sec = 0;
      for (var w = 0; w < cands.length; w++) {
        if (cands[w] && cands[w].char !== topCh && normOne(cands[w].char) !== normOne(topCh)) { sec = Math.max(sec, cands[w].score || 0); }
      }
      var gap = localScore - sec;
      var why = '';
      if (localScore < lowThr) why = 'low-score';
      else if (gap < gapThr) why = 'small-gap';
      else if ((hit.score || 0) >= localScore * 0.92) why = 'cand-close';
      if (!why) continue;
      chars[op.li] = to;
      out.changes.push({ pos: op.li, from: from, to: to, localScore: Math.round(localScore * 1000) / 1000, candScore: Math.round((hit.score || 0) * 1000) / 1000, gap: Math.round(gap * 1000) / 1000, why: why });
    }
    if (out.changes.length) out.text = chars.join('');
    return out;
  }

  /* 是否需要调用 Tesseract：只有低置信切片、候选打平或空结果才跑（高置信图零开销） */
  function shouldRun(payload) {
    var c = cfg();
    var p = payload || {};
    var text = String(p.text || '');
    if (text.length > (c.maxChars != null ? c.maxChars : 48)) return false;
    if (!p.picked || !p.picked.length) return text === '';
    var lowThr = c.lowScoreThreshold != null ? c.lowScoreThreshold : 0.80;
    var gapThr = c.minGapThreshold != null ? c.minGapThreshold : 0.06;
    for (var i = 0; i < p.picked.length; i++) {
      var r = p.picked[i];
      if (!r) continue;
      if ((r.score || 0) < lowThr) return true;
      var cs = r.candidates || [];
      if (cs.length >= 2) {
        var topCh = r.label || (cs[0] && cs[0].char) || '';
        var top = r.score != null ? r.score : ((cs[0] && cs[0].score) || 0), sec = 0;
        for (var j = 0; j < cs.length; j++) {
          if (cs[j] && cs[j].char !== topCh) sec = Math.max(sec, cs[j].score || 0);
        }
        if (top - sec < gapThr) return true;
      }
    }
    return false;
  }

  /* ---------- 浏览器侧：懒加载 Tesseract.js worker ---------- */

  function loadScript(src) {
    return new Promise(function (res, rej) {
      var s = document.createElement('script');
      s.src = src;
      s.onload = function () { res(); };
      s.onerror = function () { rej(new Error('加载失败 ' + src)); };
      (document.head || document.body || document.documentElement).appendChild(s);
    });
  }

  function ensureTesseractGlobal() {
    if (typeof root.Tesseract !== 'undefined') return Promise.resolve(root.Tesseract);
    return loadScript(BASE + 'tesseract.min.js').then(function () {
      if (typeof root.Tesseract === 'undefined') throw new Error('tesseract.min.js 已加载但未导出 Tesseract');
      return root.Tesseract;
    });
  }

  function baseOptions() {
    var c = cfg();
    return {
      lang: c.lang || 'chi_sim+eng',
      oem: c.oem != null ? c.oem : 1
    };
  }

  // 方式一：HTTP/局域网 —— 直接加载 vendor 文件
  function createWorkerHttp() {
    return ensureTesseractGlobal().then(function (T) {
      var o = baseOptions();
      return T.createWorker(o.lang, o.oem, {
        workerPath: BASE + 'worker.min.js',
        corePath: BASE + 'core',
        langPath: BASE + 'lang',
        workerBlobURL: true,
        logger: function () {},
        errorHandler: function (e) { state.err = String((e && e.message) || e); }
      });
    });
  }

  /* 方式二：file:// 纯离线 —— 解压内嵌 offline_bundle.js，Blob Worker 启动；worker 内 fetch 由本地映射表接管 */
  function b64ToBytes(b64) {
    var bin = root.atob(b64), len = bin.length, out = new Uint8Array(len);
    for (var i = 0; i < len; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function gunzipText(u8) {
    if (typeof root.DecompressionStream === 'undefined') return Promise.reject(new Error('浏览器不支持 DecompressionStream，无法解压离线 Tesseract 资源'));
    var stream = new root.Blob([u8]).stream().pipeThrough(new root.DecompressionStream('gzip'));
    return new root.Response(stream).arrayBuffer().then(function (ab) {
      return new TextDecoder('utf-8').decode(new Uint8Array(ab));
    });
  }

  var FETCH_SHIM = [
    '(function(){',
    '  var files = self.__SJ_OFFLINE_LANG__ || {};',
    '  var orig = self.fetch ? self.fetch.bind(self) : null;',
    '  function toBytes(b64){ var bin = atob(b64); var n = bin.length; var out = new Uint8Array(n); for (var i=0;i<n;i++) out[i]=bin.charCodeAt(i); return out; }',
    '  self.fetch = function(input, init){',
    '    var url = "";',
    '    try { url = (typeof input === "string") ? input : ((input && input.url) || String(input)); } catch (e) {}',
    '    for (var name in files) {',
    '      if (url.length >= name.length && url.slice(-name.length) === name) {',
    '        var resp = new Response(toBytes(files[name]), { status: 200, headers: { "Content-Type": "application/octet-stream" } });',
    '        return Promise.resolve(resp);',
    '      }',
    '    }',
    '    if (orig) return orig(input, init);',
    '    return Promise.reject(new Error("offline: fetch blocked " + url));',
    '  };',
    '})();'
  ].join('\n');

  function loadOfflineBundle() {
    if (root.__SJ_TESSERACT_OFFLINE_BUNDLE__) return Promise.resolve(root.__SJ_TESSERACT_OFFLINE_BUNDLE__);
    return loadScript(BASE + 'offline_bundle.js').then(function () {
      if (!root.__SJ_TESSERACT_OFFLINE_BUNDLE__) throw new Error('offline_bundle.js 未导出资源包');
      return root.__SJ_TESSERACT_OFFLINE_BUNDLE__;
    });
  }

  function buildOfflineWorkerUrl() {
    return loadOfflineBundle().then(function (bundle) {
      var files = bundle.files || {};
      if (!files['worker.min.js'] || !files['core-lstm.wasm.js']) throw new Error('离线资源包缺少 worker/core');
      var langMap = {};
      for (var k in files) { if (/\.traineddata\.gz$/.test(k)) langMap[k] = files[k].b64; }
      return Promise.all([
        gunzipText(b64ToBytes(files['worker.min.js'].b64)),
        gunzipText(b64ToBytes(files['core-lstm.wasm.js'].b64))
      ]).then(function (arr) {
        var workerText = arr[0], coreText = arr[1];
        // 内核在前（定义全局 TesseractCore，getCore 检测到后不再 importScripts），再是 fetch 接管垫片，最后是 worker 本体
        var src = coreText + '\n;\nself.__SJ_OFFLINE_LANG__=' + JSON.stringify(langMap) + ';\n' + FETCH_SHIM + '\n;\n' + workerText;
        var url = root.URL.createObjectURL(new root.Blob([src], { type: 'application/javascript' }));
        state.workerUrl = url;
        return url;
      });
    });
  }

  function createWorkerOffline() {
    return Promise.all([ensureTesseractGlobal(), buildOfflineWorkerUrl()]).then(function (arr) {
      var T = arr[0], blobUrl = arr[1];
      var o = baseOptions();
      var RealWorker = root.Worker;
      var Wrapped = function () { return new RealWorker(blobUrl); };
      Wrapped.prototype = RealWorker.prototype;
      root.Worker = Wrapped;
      var p;
      try {
        p = T.createWorker(o.lang, o.oem, {
          workerPath: BASE + 'worker.min.js',
          corePath: BASE + 'core/tesseract-core-lstm.wasm.js',
          langPath: 'sj-offline-lang',
          cacheMethod: 'none',
          workerBlobURL: true,
          logger: function () {},
          errorHandler: function (e) { state.err = String((e && e.message) || e); }
        });
      } finally {
        root.Worker = RealWorker;
      }
      return p;
    });
  }

  function ensureWorker() {
    if (state.worker) return Promise.resolve(state.worker);
    if (state.loading) return state.loading;
    var p;
    if (isFileProto()) {
      state.mode = 'offline-bundle';
      p = createWorkerOffline();
    } else {
      state.mode = 'http-vendor';
      p = createWorkerHttp().catch(function (e1) {
        // 本地 HTTP 也读不到 vendor（例如只拷贝了离线资源包）→ 退回内嵌离线包
        state.mode = 'offline-bundle-fallback';
        return createWorkerOffline();
      });
    }
    state.loading = p.then(function (w) {
      state.worker = w; state.ready = true; state.err = ''; return w;
    });
    state.loading.catch(function (e) { state.err = String((e && e.message) || e); state.loading = null; });
    return state.loading;
  }

  function recognize(source, opts) {
    var c = cfg(); opts = opts || {};
    var psm = opts.psm != null ? opts.psm : (c.psm != null ? c.psm : '7');
    var timeoutMs = c.timeoutMs != null ? c.timeoutMs : 20000;
    return ensureWorker().then(function (w) {
      return w.setParameters({ tessedit_pageseg_mode: String(psm) }).catch(function () {}).then(function () {
        return w.recognize(source);
      });
    }).then(function (r) {
      return { text: (r && r.data && r.data.text) || '', confidence: (r && r.data && r.data.confidence) || 0 };
    });
  }

  function refineFromImageData(imgData, payload) {
    if (state.busy) return Promise.resolve(null);
    if (!imgData || !imgData.data) return Promise.resolve(null);
    state.busy = true;
    try {
      var cv = document.createElement('canvas');
      cv.width = imgData.width; cv.height = imgData.height;
      var ctx = cv.getContext('2d');
      var id = ctx.createImageData(imgData.width, imgData.height);
      id.data.set(imgData.data);
      ctx.putImageData(id, 0, 0);
      return recognize(cv).then(function (out) {
        var c0 = cfg();
        var vote = alignVote({ localText: payload.text || '', labels: payload.labels, slices: payload.picked, tessText: out.text, cfg: c0 });
        vote.conf = out.confidence;
        vote.mode = state.mode;
        state.last = vote;
        return vote;
      }).catch(function (e) {
        state.err = String((e && e.message) || e);
        return { used: false, error: state.err, text: payload.text || '', changes: [] };
      }).then(function (v) { state.busy = false; return v; }, function (e) { state.busy = false; throw e; });
    } catch (e) {
      state.busy = false;
      return Promise.resolve({ used: false, error: String((e && e.message) || e), text: (payload && payload.text) || '', changes: [] });
    }
  }

  var api = {
    version: '1.1',
    alg: 'dual-engine-align-vote',
    supported: supported,
    enabled: enabled,
    shouldRun: shouldRun,
    recognize: recognize,
    refineFromImageData: refineFromImageData,
    reset: function () { try { if (state.worker) state.worker.terminate(); } catch (e) {} state.worker = null; state.loading = null; state.ready = false; state.busy = false; },
    status: function () { return { ready: state.ready, busy: state.busy, err: state.err, base: BASE, mode: state.mode, supported: supported(), enabled: enabled(), fileProto: isFileProto() }; },
    // 纯算法（Node 基准复用）
    normText: normText,
    alignOps: alignOps,
    alignVote: alignVote
  };
  root.__SJ_TESSERACT_AUX__ = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this));
