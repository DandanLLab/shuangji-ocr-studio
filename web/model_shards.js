/* 霜迹模型分片加载器 v2
 * 结构：顶层 manifest.json → 模型 manifest.json → 核心索引 index.json
 * index.json 记录：核心子集 coreParts（charset/meta/runtime_logic/noise/trajectory/codebook/residual…）、
 * 基础字符片 blocks、专家一级/二级片 experts。
 * 支持 eager（显式 lazy:false：全部基础片+专家片并行加载）与 lazy（默认按需：先核心+首块+高优先级专家；
 * 其余基础片/专家片通过 ensureNextBlock / ensureChar 按需加载，当前片没有该字符就查下一片/对应片）。
 */
(function () {
  'use strict';
  var TOP_CACHE = null;
  var MANIFEST_CACHE = Object.create(null);
  var STATE = { active: '', model: null, kind: '', loadedParts: 0, totalParts: 0, loadedBlocks: 0, totalBlocks: 0, loadedExpertShards: 0, totalExpertShards: 0, startedAt: 0, finishedAt: 0, error: '' };
  var ACCEL = { workerShards: 0, workerBytes: 0, workerMs: 0, fallbackShards: 0 };

  function resolveUrl(u, base) {
    try { return new URL(String(u), base || (location && location.href) || undefined).href; }
    catch (e) { return String(u || ''); }
  }
  function shardBaseUrl() {
    var locHref = (location && location.href) ? location.href : undefined;
    try {
      if (window.__SHUANGJI_MODEL_SHARDS_URL__) return resolveUrl(String(window.__SHUANGJI_MODEL_SHARDS_URL__).replace(/\/?$/, '/'), locHref);
      var rt = window.__SHUANGJI_BIG_MODEL_RUNTIME__;
      if (rt) return new URL('./model_shards/', resolveUrl(rt, locHref)).href;
    } catch (e) {}
    try {
      var sc = window.__SJ_SCRIPT_BASE_URL__ || (document.currentScript && document.currentScript.src);
      if (sc) return new URL('./model_shards/', resolveUrl(sc, locHref)).href;
    } catch (e) {}
    return resolveUrl('./web/model_shards/', locHref);
  }
  // 分片地址候选：手动指定 > 前端版本清单里的 CDN（固定提交，jsDelivr 主/备用）> 同源站点默认地址。
  // 任一地址失败自动切到下一个；CDN 与同源都可用时优先 CDN，被拦截/超时则快速回退同源。
  function isLocalPage() {
    try {
      if (typeof location === 'undefined') return false;
      if (location.protocol === 'file:' || (location.protocol !== 'http:' && location.protocol !== 'https:')) return true;
      var h = String(location.hostname || '').toLowerCase();
      if (!h || h === 'localhost' || h === '0.0.0.0' || h === '::1' || h === '[::1]') return true;
      if (/^127\./.test(h) || /^10\./.test(h) || /^192\.168\./.test(h) || /^169\.254\./.test(h)) return true;
      if (/^172\.(1[6-9]|2\d|3[01])\./.test(h)) return true;
      if (/\.local$/.test(h) || /^[^.]+$/.test(h)) return true; // mDNS/内网机器名
      return false;
    } catch (e) { return false; }
  }
  function shardBaseUrls(explicit) {
    var arr = [];
    function add(u) {
      if (!u) return;
      var b = String(u).replace(/\/?$/, '/');
      try { b = resolveUrl(b, (location && location.href) || undefined); } catch (e) {}
      if (b && arr.indexOf(b) < 0) arr.push(b);
    }
    if (explicit) { add(explicit); return arr; }
    try {
      if (window.__SHUANGJI_MODEL_SHARDS_URL__) { add(window.__SHUANGJI_MODEL_SHARDS_URL__); return arr; }
    } catch (e) {}
    // 本机/局域网/file:// 资源：全部跳过 CDN，只用本机分片
    if (!isLocalPage() && !window.__SJ_ROOT_ENTRY__) {
      try {
        var cdns = window.__SHUANGJI_MODEL_SHARDS_CDNS__;
        if (cdns && cdns.length) { for (var i = 0; i < cdns.length; i++) add(cdns[i]); }
        else if (window.__SHUANGJI_MODEL_SHARDS_CDN__) add(window.__SHUANGJI_MODEL_SHARDS_CDN__);
      } catch (e) {}
    }
    add(shardBaseUrl());
    return arr;
  }
  // Gitee 镜像：raw 直链无 CORS 头，浏览器改用 Gitee API contents（返回 base64 JSON，带 Access-Control-Allow-Origin: *）
  function isGiteeContentsApi(url) {
    return /^https:\/\/gitee\.com\/api\/v5\/repos\/[^/]+\/[^/]+\/contents\//i.test(String(url || ''));
  }
  function normalizeFetchUrl(url) {
    var s = String(url || '');
    if (isGiteeContentsApi(s) && !/[?&]ref=/.test(s)) s += (s.indexOf('?') >= 0 ? '&' : '?') + 'ref=master';
    return s;
  }
  function decodeGiteeContents(ab) {
    try {
      var obj = JSON.parse(new TextDecoder('utf-8').decode(new Uint8Array(ab)));
      if (!obj || typeof obj.content !== 'string') throw new Error('缺少 content');
      var bin = atob(obj.content.replace(/\s+/g, ''));
      var out = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      return out.buffer;
    } catch (e) {
      throw new Error('Gitee API 分片解码失败：' + String((e && e.message) || e));
    }
  }
  function decodeIfGitee(url, ab) {
    return isGiteeContentsApi(url) ? decodeGiteeContents(ab) : ab;
  }
  // 全链路测速：所有候选源同时拉 96KB 探针，全部完成后按耗时从快到慢排序，最快源优先；
  // 排序结果写入 localStorage（按前端版本缓存），刷新页面不再重复测速；某源失败自动走下一名。
  function pickPreferredBases(bases) {
    if (!bases || bases.length <= 1) return Promise.resolve(bases || []);
    var ver = (typeof window !== 'undefined' && window.__SJ_FRONTEND_VERSION__) ? String(window.__SJ_FRONTEND_VERSION__) : 'v1';
    var key = 'shuangji_shard_pref_base_' + ver;
    try {
      var raw = localStorage.getItem(key) || '';
      if (raw) {
        var saved = raw.charAt(0) === '[' ? JSON.parse(raw) : [raw];
        if (Array.isArray(saved)) {
          var valid = [];
          for (var si = 0; si < saved.length; si++) if (bases.indexOf(saved[si]) >= 0 && valid.indexOf(saved[si]) < 0) valid.push(saved[si]);
          if (valid.length) {
            for (var bi = 0; bi < bases.length; bi++) if (valid.indexOf(bases[bi]) < 0) valid.push(bases[bi]);
            return Promise.resolve(valid);
          }
        }
      }
    } catch (e) {}
    return new Promise(function (resolve) {
      var done = false, settled = 0, results = [], ctrls = [], timer = null;
      var PROBE_BYTES = 98304, MIN_OK = 32768;
      function finishAll() {
        if (done) return;
        done = true;
        if (timer) clearTimeout(timer);
        for (var ci = 0; ci < ctrls.length; ci++) { try { ctrls[ci].abort(); } catch (e) {} }
        results.sort(function (x, y) {
          if (x.ok !== y.ok) return x.ok ? -1 : 1;
          if (x.ok) return x.ms - y.ms;
          return 0;
        });
        var ordered = [];
        for (var ri = 0; ri < results.length; ri++) if (results[ri].ok && ordered.indexOf(results[ri].base) < 0) ordered.push(results[ri].base);
        for (var oi = 0; oi < bases.length; oi++) if (ordered.indexOf(bases[oi]) < 0) ordered.push(bases[oi]);
        try {
          window.__SJ_SHARD_SPEED_TEST__ = results.map(function (r) { return { base: r.base, ok: r.ok, ms: Math.round(r.ms), bytes: r.bytes, speedKBps: r.ms > 0 ? Math.round(r.bytes / r.ms) : 0 }; });
        } catch (e) {}
        if (ordered.length && results.length && results[0].ok) {
          try { localStorage.setItem(key, JSON.stringify(ordered)); } catch (e) {}
        }
        resolve(ordered.length ? ordered : bases.slice());
      }
      if (typeof AbortController === 'undefined' || typeof fetch !== 'function') { resolve(bases.slice()); return; }
      timer = setTimeout(finishAll, 4500);
      bases.forEach(function (base) {
        var url;
        var isGitee = isGiteeContentsApi(base);
        try {
          url = new URL(isGitee ? 'raw/experts/teacher-long-text-00.bin.gz' : 'raw/base-00.bin.gz', base).href;
          url = normalizeFetchUrl(url);
        } catch (e) {
          results.push({ base: base, ok: false, ms: 999999, bytes: 0 });
          if (++settled === bases.length) finishAll();
          return;
        }
        var ctrl = new AbortController(); ctrls.push(ctrl);
        var t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
        var headers = isGitee ? {} : { Range: 'bytes=0-' + (PROBE_BYTES - 1) };
        fetch(url, { headers: headers, cache: 'no-store', signal: ctrl.signal }).then(function (r) {
          if (!r || (r.status !== 206 && r.status !== 200)) throw new Error('HTTP ' + (r ? r.status : '?'));
          if (!r.body || typeof r.body.getReader !== 'function') {
            return r.arrayBuffer().then(function (ab) { return { bytes: Math.min(PROBE_BYTES, ab.byteLength) }; });
          }
          var reader = r.body.getReader(), got = 0;
          function pump() {
            return reader.read().then(function (res) {
              if (res.done || got >= PROBE_BYTES) { try { reader.cancel(); } catch (e) {} return { bytes: got }; }
              if (res.value && res.value.byteLength) got += res.value.byteLength;
              return pump();
            });
          }
          return pump();
        }).then(function (info) {
          var ms = ((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now()) - t0;
          var ok = info.bytes >= MIN_OK || (info.bytes >= 8192 && ms < 1200);
          results.push({ base: base, ok: ok, ms: ms, bytes: info.bytes });
          if (++settled === bases.length) finishAll();
        }).catch(function () {
          results.push({ base: base, ok: false, ms: 999999, bytes: 0 });
          if (++settled === bases.length) finishAll();
        });
      });
    });
  }
  function fetchOk(url, progress, fopts) {
    var idleMs = (fopts && Number(fopts.idleMs)) || 20000;
    var maxFailStreak = (fopts && Number(fopts.maxFailStreak)) || 5;
    var maxTries = (fopts && Number(fopts.maxTries)) || 30;
    var tries = 0, failStreak = 0, chunks = [], received = 0, total = 0, progressedAt = 0, lastReportAt = 0;
    function report(force) {
      if (!progress) return;
      var now = Date.now();
      if (!force && now - lastReportAt < 200) return;
      lastReportAt = now;
      try { progress(received, total); } catch (e) {}
    }
    function once() {
      var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
      var abortReason = '', idleTimer = null, slowTimer = null, before = received;
      function cleanup() { if (idleTimer) clearTimeout(idleTimer); if (slowTimer) clearTimeout(slowTimer); }
      function armIdle() { if (!ctrl) return; if (idleTimer) clearTimeout(idleTimer); idleTimer = setTimeout(function () { abortReason = abortReason || '网络停滞'; try { ctrl.abort(); } catch (e) {} }, idleMs); }
      armIdle();
      // 20 秒内几乎没有进展（<8KB）就断开并换新连接，用 Range 断点续传
      if (ctrl) slowTimer = setTimeout(function () { if (received - before < 8192) { abortReason = abortReason || '连接过慢'; try { ctrl.abort(); } catch (e) {} } }, idleMs);
      var headers = {};
      if (received > 0 && !isGiteeContentsApi(url)) headers['Range'] = 'bytes=' + received + '-';
      var baseU = normalizeFetchUrl(url);
      var u = baseU + (baseU.indexOf('?') >= 0 ? '&' : '?') + '_r=' + tries + '_' + Date.now();
      return fetch(u, { cache: 'default', headers: headers, signal: ctrl ? ctrl.signal : undefined }).then(function (r) {
        if (r && r.status === 416 && total && received >= total) { cleanup(); return true; }
        if (!r || !(r.ok || r.status === 206)) throw new Error('HTTP ' + (r ? r.status : '?') + ' ' + url);
        var cr = r.headers.get('content-range');
        var cl = parseInt(r.headers.get('content-length') || '0', 10) || 0;
        if (r.status === 200) { if (received > 0) { chunks = []; received = 0; } total = cl; }
        else if (cr) { var m = /bytes\s+\d+-\d+\/(\d+)/.exec(cr); if (m) total = parseInt(m[1], 10) || total; else if (cl) total = received + cl; }
        else if (cl) total = received + cl;
        report(true);
        if (!r.body || typeof r.body.getReader !== 'function') {
          return r.arrayBuffer().then(function (ab) { var u8 = new Uint8Array(ab); chunks.push(u8); received += u8.byteLength; cleanup(); report(true); return true; });
        }
        var reader = r.body.getReader();
        function pump() {
          return reader.read().then(function (res) {
            if (res.done) { cleanup(); return true; }
            if (res.value && res.value.byteLength) { chunks.push(res.value); received += res.value.byteLength; armIdle(); report(false); }
            return pump();
          });
        }
        return pump();
      }).catch(function (e) { cleanup(); throw (abortReason ? new Error(abortReason) : e); }).then(function () {
        if (total && received < total) throw new Error('下载不完整 ' + received + '/' + total);
        return true;
      });
    }
    function go() {
      tries++;
      return once().then(function () {
        var out = new Uint8Array(received), off = 0;
        for (var i = 0; i < chunks.length; i++) { out.set(chunks[i], off); off += chunks[i].byteLength; }
        report(true);
        return decodeIfGitee(url, out.buffer);
      }).catch(function (e) {
        var msg = String((e && e.message) || e);
        if (received > progressedAt) { failStreak = 0; progressedAt = received; } else failStreak++;
        // GitHub Pages 偶发 503/截断：连续 5 次毫无进展即失败（交上层回退），有续传进展时最多重连 30 次
        if (/^HTTP 4\d\d/.test(msg) || failStreak >= maxFailStreak || tries >= maxTries) throw e;
        return new Promise(function (res) { setTimeout(res, 250 * Math.min(tries, 6)); }).then(go);
      });
    }
    return go();
  }
  function maybeGunzip(ab) {
    var u = new Uint8Array(ab);
    if (!(u.length >= 2 && u[0] === 0x1f && u[1] === 0x8b)) return Promise.resolve(ab);
    if (typeof DecompressionStream === 'undefined') return Promise.reject(new Error('当前浏览器不支持 DecompressionStream'));
    return new Response(new Blob([ab]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  }
  function sha256Hex(ab) {
    try {
      if (!(window.crypto && crypto.subtle && crypto.subtle.digest)) return Promise.resolve('');
      return crypto.subtle.digest('SHA-256', ab).then(function (buf) {
        var b = new Uint8Array(buf), s = '';
        for (var i = 0; i < b.length; i++) s += ('0' + b[i].toString(16)).slice(-2);
        return s;
      }).catch(function () { return ''; });
    } catch (e) { return Promise.resolve(''); }
  }
  // 大分片（≥1MB，如 raw 的 base-00.bin.gz 7.6MB）在慢速静态托管上单连接只有几十~百 KB/s：
  // 切成 1MB 的 Range 分块并发下载（每块独立断点续传重试），服务端不支持 Range 或失败时退回单连接 fetchOk。
  function fetchRangeParallel(url, total, progress, fopts) {
    var CHUNK = 1024 * 1024, MAXCONC = 6;
    var idleMs = (fopts && Number(fopts.idleMs)) || 25000;
    var maxFailStreak = (fopts && Number(fopts.maxFailStreak)) || 5;
    var maxTries = (fopts && Number(fopts.maxTries)) || 15;
    if (!(total > 0) || typeof fetch !== 'function' || typeof AbortController === 'undefined'){ var ne = new Error('no range'); ne.code = 'NORANGE'; return Promise.reject(ne); }
    var chunks = [];
    for (var s = 0; s < total; s += CHUNK) chunks.push({ s: s, e: Math.min(total, s + CHUNK) - 1, buf: null, got: 0 });
    var lastReportAt = 0;
    function report(force) {
      if (!progress) return;
      var now = Date.now();
      if (!force && now - lastReportAt < 200) return;
      lastReportAt = now;
      var sum = 0;
      for (var i = 0; i < chunks.length; i++) sum += chunks[i].got;
      try { progress(Math.min(sum, total), total); } catch (e) {}
    }
    report(true);
    function fetchChunk(c, idx) {
      var need = c.e - c.s + 1;
      return new Promise(function (resolve, reject) {
        var tries = 0, failStreak = 0, progressed = 0, parts = [];
        function once() {
          tries++;
          var ctrl = new AbortController();
          var abortReason = '', idleTimer = setTimeout(function () { abortReason = abortReason || '网络停滞'; try { ctrl.abort(); } catch (e) {} }, idleMs);
          var headers = { Range: 'bytes=' + (c.s + c.got) + '-' + c.e };
          var u = url + (url.indexOf('?') >= 0 ? '&' : '?') + '_rc=' + idx + '_' + tries + '_' + Date.now();
          return fetch(u, { cache: 'default', headers: headers, signal: ctrl.signal }).then(function (r) {
            if (r && r.status === 200) { var ne = new Error('服务端不支持 Range'); ne.code = 'NORANGE'; throw ne; }
            if (!r || r.status !== 206) throw new Error('HTTP ' + (r ? r.status : '?'));
            if (!r.body || typeof r.body.getReader !== 'function') {
              return r.arrayBuffer().then(function (ab) {
                var u8 = new Uint8Array(ab);
                parts.push(u8); c.got += u8.byteLength; report(false);
                return true;
              });
            }
            var reader = r.body.getReader();
            function pump() {
              return reader.read().then(function (res) {
                if (res.done) return true;
                if (res.value && res.value.byteLength) {
                  parts.push(res.value); c.got += res.value.byteLength;
                  clearTimeout(idleTimer);
                  idleTimer = setTimeout(function () { abortReason = abortReason || '网络停滞'; try { ctrl.abort(); } catch (e) {} }, idleMs);
                  report(false);
                }
                return pump();
              });
            }
            return pump();
          }).then(function () {
            clearTimeout(idleTimer);
            if (c.got < need) throw new Error('分块不完整 ' + c.got + '/' + need);
            var out = new Uint8Array(c.got), off = 0;
            for (var i = 0; i < parts.length; i++) { out.set(parts[i], off); off += parts[i].byteLength; }
            c.buf = out;
            resolve();
          }).catch(function (e) {
            clearTimeout(idleTimer);
            if (e && e.code === 'NORANGE') { reject(e); return; }
            var msg = String((e && e.message) || e);
            if (abortReason) msg = abortReason;
            if (c.got > progressed) { failStreak = 0; progressed = c.got; } else failStreak++;
            if (/^HTTP 4\d\d/.test(msg) || failStreak >= maxFailStreak || tries >= maxTries) { reject(new Error('分块下载失败 ' + idx + '：' + msg)); return; }
            setTimeout(function () {
              parts = []; c.got = 0; report(false);
              once();
            }, 250 * Math.min(tries, 6));
          });
        }
        once();
      });
    }
    var nextIdx = 0, failed = null;
    function worker() {
      if (failed) return Promise.resolve();
      var i = nextIdx++;
      if (i >= chunks.length) return Promise.resolve();
      return fetchChunk(chunks[i], i).then(worker, function (e) { failed = e; throw e; });
    }
    var ps = [];
    for (var k = 0; k < Math.min(MAXCONC, chunks.length); k++) ps.push(worker());
    return Promise.all(ps).then(function () {
      if (failed) throw failed;
      var out = new Uint8Array(total), off = 0;
      for (var i = 0; i < chunks.length; i++) { out.set(chunks[i].buf, off); off += chunks[i].buf.byteLength; }
      report(true);
      return out.buffer;
    });
  }
  function fetchShardMain(url, rel, meta, opts) {
    var size = meta && Number(meta.bytes || meta.size || 0);
    var verify = !(opts && opts.verify === false);
    var prog = (opts && typeof opts.onProgress === 'function') ? function (rec, tot) { try { opts.onProgress(rel, rec, tot); } catch (e) {} } : null;
    function fetchNet() {
      var job;
      // 多源场景下快速失败：连接停滞/超时几秒就交给外层切备用地址，避免卡在 0% 上百秒
      var ff = !!(opts && (opts._failFast || opts.failFast));
      var subOpts = ff ? { idleMs: 7000, maxFailStreak: 1, maxTries: 1 } : null;
      if (size >= 1048576 && /^https?:/i.test(url) && !isGiteeContentsApi(url)) {
        job = fetchRangeParallel(url, size, prog, subOpts).catch(function (e) {
          if (ff && !(e && e.code === 'NORANGE')) throw e;
          // 并行分块失败（不支持 Range/某块多次超时）：退回单连接断点续传整片，不直接判定失败
          return fetchOk(url, prog, subOpts);
        });
      } else {
        job = fetchOk(url, prog, subOpts);
      }
      return job;
    }
    function finish(ab, fromCache) {
      var p = Promise.resolve();
      if (verify && meta && meta.sha256) {
        p = sha256Hex(ab).then(function (h) {
          if (h && h !== meta.sha256) {
            var er = new Error((fromCache ? '缓存分片已过期: ' : '分片 sha256 校验失败: ') + rel);
            if (fromCache) er.code = 'CACHE_STALE';
            throw er;
          }
        });
      }
      return p.then(function () {
        if (prog){ try { prog(ab.byteLength || size || 0, size || ab.byteLength || 0); } catch (e) {} }
        return maybeGunzip(ab);
      });
    }
    return cacheGetBuffer(url).then(function (cached) {
      if (cached && cached.byteLength) {
        return finish(cached, true).catch(function (e) {
          if (!e || e.code !== 'CACHE_STALE') throw e;
          // 缓存内容与当前分片清单不一致（分片已更新）：删除旧缓存并重新下载
          return openShardCache().then(function (c) { if (c) return c.delete(shardCacheKey(url)).catch(function () {}); }).then(fetchNet).then(function (ab) {
            cachePutBuffer(url, ab);
            return finish(ab, false);
          });
        });
      }
      return fetchNet().then(function (ab) {
        cachePutBuffer(url, ab);
        return finish(ab, false);
      });
    });
  }
  // 某个根地址失败、备用地址成功后，记住本页会话的优选根地址，后续分片不再重复先撞坏源
  var PREFERRED_SHARD_MODEL_BASE = Object.create(null);
  function fetchShard(base, rel, meta, opts) {
    // 同一分片可在多个根地址（CDN / 同源站点）下提供：逐个尝试，前一个失败自动切下一个
    var roots = [];
    function addRoot(root) {
      if (root && roots.indexOf(root) < 0) roots.push(root);
    }
    var alts = (opts && opts._altBases) || [];
    var prefRoot = PREFERRED_SHARD_MODEL_BASE[base];
    if (prefRoot) addRoot(prefRoot);
    addRoot(base);
    for (var ai = 0; ai < alts.length; ai++) addRoot(alts[ai]);
    var urls = [];
    for (var ri = 0; ri < roots.length; ri++) {
      try {
        var h = new URL(rel, roots[ri]).href;
        if (urls.indexOf(h) < 0) urls.push(h);
      } catch (e) {}
    }
    function fetchFromUrl(url, fopts) {
      var pool = null;
      if (!(fopts && fopts._noPool) && !(opts && opts.useWorkers === false) && /^https?:/i.test(url) && !isGiteeContentsApi(url)) {
        try {
          var accel = window.__SJ_MOBILE_ACCEL__;
          pool = accel && typeof accel.getPool === 'function' ? accel.getPool() : null;
        } catch (e) { pool = null; }
      }
      if (!pool) return fetchShardMain(url, rel, meta, fopts);
      var verify = !(opts && opts.verify === false);
      var t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
      var poolJob = pool.fetchShard(url, verify && meta && meta.sha256 ? { sha256: meta.sha256 } : null).then(function (res) {
        var now = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
        ACCEL.workerShards++;
        ACCEL.workerBytes += res.bytes || 0;
        ACCEL.workerMs += now - t0;
        return res.buf;
      });
      if (!(fopts && fopts._failFast) && urls.length <= 1) {
        return poolJob.catch(function () {
          ACCEL.fallbackShards++;
          return fetchShardMain(url, rel, meta, fopts);
        });
      }
      // 多源快速失败：Worker 下载也加超时，超时直接走主线程同源快速重试/切备用地址
      return new Promise(function (resolve, reject) {
        var settled = false;
        var timer = setTimeout(function () {
          if (settled) return; settled = true;
          ACCEL.fallbackShards++;
          fetchShardMain(url, rel, meta, Object.assign({}, fopts, { _failFast: true })).then(resolve, reject);
        }, 7000);
        poolJob.then(function (buf) { if (settled) return; settled = true; clearTimeout(timer); resolve(buf); }, function () {
          if (settled) return; settled = true; clearTimeout(timer); ACCEL.fallbackShards++;
          fetchShardMain(url, rel, meta, Object.assign({}, fopts, { _failFast: true })).then(resolve, reject);
        });
      });
    }
    var multi = urls.length > 1;
    function attempt(i, lastErr) {
      if (i >= urls.length) return Promise.reject(lastErr || new Error('分片下载失败：' + rel));
      var fopts = multi ? Object.assign({}, opts, { _failFast: true }) : opts;
      return fetchFromUrl(urls[i], fopts).then(function (buf) {
        if (roots[i] && roots[i] !== base) PREFERRED_SHARD_MODEL_BASE[base] = roots[i];
        else if (roots[i] === base && PREFERRED_SHARD_MODEL_BASE[base]) delete PREFERRED_SHARD_MODEL_BASE[base];
        return buf;
      }, function (e) {
        if (i + 1 < urls.length) {
          try { console.warn('分片地址失败，切换备用地址：' + rel + ' · ' + String((e && e.message) || e)); } catch (e2) {}
          try { window.__SJ_LAST_SHARD_FAILOVER__ = { rel: rel, from: urls[i], to: urls[i + 1], reason: String((e && e.message) || e), at: Date.now() }; } catch (e3) {}
          return attempt(i + 1, e);
        }
        throw e;
      });
    }
    return attempt(0, null);
  }
  function runPool(items, limit, fn) {
    var idx = 0;
    var n = Math.max(1, Math.min(limit || 6, items.length || 1));
    function worker() {
      if (idx >= items.length) return Promise.resolve();
      var i = idx++;
      return Promise.resolve().then(function () { return fn(items[i], i); }).then(worker);
    }
    var ps = [];
    for (var k = 0; k < n; k++) ps.push(worker());
    return Promise.all(ps);
  }
  // ===== 持久缓存：模型清单/索引/分片首次加载后写入 Cache Storage，刷新页面直接读取本地缓存，不再重复下载 =====
  var _shardCachePromise = null;
  function openShardCache() {
    if (typeof caches === 'undefined') return Promise.resolve(null);
    if (!_shardCachePromise) {
      var ver = (typeof window !== 'undefined' && window.__SJ_FRONTEND_VERSION__) ? String(window.__SJ_FRONTEND_VERSION__) : 'v1';
      try { _shardCachePromise = caches.open('shuangji-model-shards-' + ver).catch(function () { return null; }); }
      catch (e) { _shardCachePromise = Promise.resolve(null); }
    }
    return _shardCachePromise;
  }
  function shardCacheKey(url) {
    try { var u = new URL(url, (typeof location !== 'undefined' ? location.href : 'http://localhost/')); return u.origin + u.pathname; }
    catch (e) { return String(url).split('?')[0].split('#')[0]; }
  }
  function cacheGetBuffer(url) {
    return openShardCache().then(function (c) {
      if (!c) return null;
      return c.match(shardCacheKey(url)).then(function (r) {
        if (!r) return null;
        return r.arrayBuffer().then(function (ab) {
          try { window.__SJ_LAST_SHARD_CACHE_HIT__ = { url: shardCacheKey(url), at: Date.now() }; } catch (e) {}
          return ab;
        });
      }).catch(function () { return null; });
    }).catch(function () { return null; });
  }
  function cachePutBuffer(url, ab) {
    return openShardCache().then(function (c) {
      if (!c) return;
      try { return c.put(shardCacheKey(url), new Response(ab.slice(0), { headers: { 'Content-Type': 'application/octet-stream', 'X-SJ-Cached-At': String(Date.now()) } })); }
      catch (e) {}
    }).catch(function () {});
  }
  // 顶层清单探测：先读持久缓存，未命中时带短超时请求，CDN 被墙/超时时快速切下一个候选地址，避免长时间卡在重试
  function fetchJsonWithTimeout(url, timeoutMs) {
    return cacheGetBuffer(url).then(function (cached) {
      if (cached && cached.byteLength) {
        try { return JSON.parse(new TextDecoder('utf-8').decode(new Uint8Array(cached))); } catch (e) {}
      }
      var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
      var tid = setTimeout(function () { try { if (ctrl) ctrl.abort(); } catch (e) {} }, timeoutMs || 6500);
      return fetch(normalizeFetchUrl(url), { cache: 'default', signal: ctrl ? ctrl.signal : undefined }).then(function (r) {
        clearTimeout(tid);
        if (!r || !r.ok) throw new Error('HTTP ' + (r ? r.status : '?'));
        return r.arrayBuffer();
      }, function (e) { clearTimeout(tid); throw e; }).then(function (ab) {
        ab = decodeIfGitee(url, ab);
        var copy = ab.slice(0);
        cachePutBuffer(url, copy);
        return JSON.parse(new TextDecoder('utf-8').decode(ab));
      });
    });
  }
  function fetchJson(url) {
    return cacheGetBuffer(url).then(function (cached) {
      if (cached && cached.byteLength){
        try { return JSON.parse(new TextDecoder('utf-8').decode(new Uint8Array(cached))); } catch (e) {}
      }
      return fetchOk(url).then(function (ab) {
        var copy = ab.slice(0);
        cachePutBuffer(url, copy);
        return JSON.parse(new TextDecoder('utf-8').decode(ab));
      });
    });
  }
  function loadTop(base) {
    if (TOP_CACHE) return Promise.resolve(TOP_CACHE);
    return fetchJsonWithTimeout(new URL('manifest.json', base).href + '?v=' + Date.now(), 6500).then(function (m) {
      if (!m || m.format !== 'shuangji-model-shards-v1') throw new Error('不是有效的分片顶层清单');
      TOP_CACHE = m; return m;
    });
  }
  function loadModelIndex(base, entry) {
    var key = base + '|' + entry.manifest;
    if (MANIFEST_CACHE[key]) return Promise.resolve(MANIFEST_CACHE[key]);
    var murl = new URL(entry.manifest, base).href + '?v=' + Date.now();
    return fetchJson(murl).then(function (mf) {
      if (!mf || mf.format !== 'shuangji-model-manifest-v1' || !mf.index) throw new Error('模型入口 manifest 格式错误');
      var iurl = new URL(mf.index.file, new URL(entry.manifest, base)).href + '?v=' + Date.now();
      return fetchJson(iurl).then(function (idx) {
        if (!idx || idx.format !== 'shuangji-model-index-v1') throw new Error('核心索引 index.json 格式错误');
        var r = { manifest: mf, index: idx };
        MANIFEST_CACHE[key] = r; return r;
      });
    });
  }
  function jsonPart(buf, fallback) {
    try { return JSON.parse(new TextDecoder('utf-8').decode(buf)); } catch (e) { return fallback; }
  }
  function nonEmptyObj(o) { return o && Object.keys(o).length ? o : null; }

  function loadCoreParts(base, index, opts) {
    var parts = index.coreParts || [];
    var map = Object.create(null);
    STATE.totalParts = parts.length; STATE.loadedParts = 0;
    return runPool(parts, opts.concurrency || 6, function (p) {
      return fetchShard(base, p.file, p, opts).then(function (buf) {
        map[p.role || p.id] = map[p.role || p.id] || [];
        map[p.role || p.id].push({ meta: p, buf: buf });
        STATE.loadedParts++;
      });
    }).then(function () { return map; });
  }
  function assembleRawCore(partMap, index) {
    var charsetBuf = partMap.charset && partMap.charset[0] ? partMap.charset[0].buf : null;
    if (!charsetBuf) throw new Error('raw 核心缺少 charset 子集');
    var charsetStr = new TextDecoder('utf-8').decode(charsetBuf);
    var charset = Array.from(charsetStr);
    var C = charset.length;
    var metaArr = partMap.meta || [];
    var meta = metaArr.length ? jsonPart(metaArr[0].buf, {}) : {};
    var D = Number(meta.D || 400), fw = Number(meta.fw || 20), fh = Number(meta.fh || 20);
    var lists = (index.baseLists || meta.baseLists || []).map(function (li) {
      return { name: li.name || 'base', C: C, bytes: new Uint8Array(C * D), norms: new Float32Array(C), loaded: new Uint8Array(C) };
    });
    if (!lists.length) throw new Error('raw 核心索引缺少 baseLists');
    var runtime_logic = nonEmptyObj(partMap.runtime_logic ? jsonPart(partMap.runtime_logic[0].buf, {}) : null);
    var noise_model = nonEmptyObj(partMap.noise_model ? jsonPart(partMap.noise_model[0].buf, {}) : null);
    var trajectory_model = nonEmptyObj(partMap.trajectory_model ? jsonPart(partMap.trajectory_model[0].buf, {}) : null);
    var wm = partMap.weights_metrics ? jsonPart(partMap.weights_metrics[0].buf, {}) : {};
    var obj = Object.assign({}, meta, { charset: charsetStr, runtime_logic: runtime_logic, noise_model: noise_model,
      trajectory_model: trajectory_model, weights: wm.weights || null, metrics: wm.metrics || meta.metrics || {} });
    return { charset: charset, charsetStr: charsetStr, C: C, D: D, fw: fw, fh: fh, meta: obj, lists: lists,
      runtime_logic: runtime_logic, noise_model: noise_model, trajectory_model: trajectory_model, weights: wm.weights || null, metrics: obj.metrics || {} };
  }
  function applyRawBaseBlock(st, model, buf, block) {
    var C = st.C, D = st.D, start = block.start, end = block.end, cnt = end - start;
    var off = 0;
    for (var li = 0; li < model.lists.length; li++) {
      var L = model.lists[li];
      var bytesLen = cnt * D;
      L.bytes.set(new Uint8Array(buf, off, bytesLen), start * D);
      off += bytesLen;
      if (off % 4 !== 0) throw new Error('raw 分片对齐错误');
      L.norms.set(new Float32Array(buf, off, cnt), start);
      off += cnt * 4;
      L.loaded.fill(1, start, end);
    }
  }
  function applyRawExpertShard(model, ex, shard, buf) {
    var D = model.D, cnt = shard.count;
    var idxs = new Int32Array(buf, 0, cnt);
    var bytesOff = cnt * 4;
    var bytes = new Uint8Array(buf, bytesOff, cnt * D);
    var normsOff = bytesOff + cnt * D;
    var norms = new Float32Array(buf, normsOff, cnt);
    model.extraLists.push({ name: ex.name || ex.id, expertType: ex.type || 'extra', expertId: ex.source_expert_id || ex.id || '', priority: ex.priority || 50, idxs: idxs, bytes: bytes, norms: norms, C: cnt });
  }
  function assembleQuantCore(partMap, index) {
    var charsetBuf = partMap.charset && partMap.charset[0] ? partMap.charset[0].buf : null;
    if (!charsetBuf) throw new Error('quant 核心缺少 charset 子集');
    var charsetStr = new TextDecoder('utf-8').decode(charsetBuf);
    var charset = Array.from(charsetStr);
    var C = charset.length;
    var meta = partMap.meta && partMap.meta.length ? jsonPart(partMap.meta[0].buf, {}) : {};
    var M = Number(meta.nsub || index.nsub), K = Number(meta.k || index.k), sd = Number(meta.subdim || index.subdim), D = Number(meta.D || index.D || 400);
    var codebookBuf = partMap.codebook && partMap.codebook[0] ? partMap.codebook[0].buf : null;
    if (!codebookBuf) throw new Error('quant 核心缺少 codebook 子集');
    var codebook = new Uint8Array(codebookBuf, 0, M * K * sd);
    var cbNorms = new Float32Array(M * K);
    for (var m = 0; m < M; m++) for (var k = 0; k < K; k++) {
      var s = 0, o = (m * K + k) * sd;
      for (var d = 0; d < sd; d++) { var v = codebook[o + d]; s += v * v; }
      cbNorms[m * K + k] = s;
    }
    var residualBufs = (partMap.residual || []).slice().sort(function (a, b) { return (a.meta.start || 0) - (b.meta.start || 0); });
    var rc = Number(index.residualCount || meta.residual_count || 0);
    var residualIdx = new Uint16Array(rc), residualBytes = new Uint8Array(rc * D);
    if (partMap.residual_index && partMap.residual_index[0] && partMap.residual_index[0].buf.byteLength >= rc * 2) {
      residualIdx.set(new Uint16Array(partMap.residual_index[0].buf, 0, rc));
    }
    var filled = 0;
    for (var ri = 0; ri < residualBufs.length; ri++) {
      var rb = residualBufs[ri], cnt = Number(rb.meta.count || 0);
      var start = Number(rb.meta.start != null ? rb.meta.start : filled);
      var chunkIdx = new Uint16Array(rb.buf, 0, cnt);
      if (!(partMap.residual_index && partMap.residual_index[0])) residualIdx.set(chunkIdx, start);
      residualBytes.set(new Uint8Array(rb.buf, cnt * 2, cnt * D), start * D);
      filled = Math.max(filled, start + cnt);
    }
    var residualNorms = new Float32Array(rc);
    for (var r = 0; r < rc; r++) {
      var ss = 0, ro = r * D;
      for (var dd = 0; dd < D; dd++) { var vv = residualBytes[ro + dd]; ss += vv * vv; }
      residualNorms[r] = Math.sqrt(ss) || 1;
    }
    var residualByChar = Object.create(null);
    for (var ri2 = 0; ri2 < rc; ri2++) { var gi = residualIdx[ri2]; (residualByChar[gi] || (residualByChar[gi] = [])).push(ri2); }
    var baseListMeta = (index.baseLists || []).filter(function (x) { return (x.kind || 'base') === 'base'; });
    if (!baseListMeta.length) baseListMeta = (meta.lists || []).filter(function (x) { return (x.kind || 'base') === 'base'; });
    var lists = baseListMeta.map(function (li) {
      return { codec: true, codes: new Uint8Array(M * C), norms: new Float32Array(C), C: C, name: li.name || 'base', loaded: new Uint8Array(C) };
    });
    var runtime_logic = nonEmptyObj(partMap.runtime_logic ? jsonPart(partMap.runtime_logic[0].buf, {}) : null);
    var noise_model = nonEmptyObj(partMap.noise_model ? jsonPart(partMap.noise_model[0].buf, {}) : null);
    var trajRaw = partMap.trajectory_model ? jsonPart(partMap.trajectory_model[0].buf, {}) : null;
    var trajectory_model = null;
    if (trajRaw && Object.keys(trajRaw).length) {
      // trajectory.json.gz 存的是 SJG2 的 trajectory_model_q（uint8 坐标），还原成运行时的 0..1 浮点块
      if (trajRaw.trajectory_model_q) trajRaw = trajRaw.trajectory_model_q;
      var traj = Object.assign({}, trajRaw); delete traj.trajectory_model_q;
      if (Array.isArray(traj.patterns) && traj.patterns.length && Array.isArray((traj.patterns[0].blocks || [])[0])) {
        traj.patterns = traj.patterns.map(function (p) {
          return { fp: p.fp, w: p.w, h: p.h, blocks: (p.blocks || []).map(function (b) {
            return { x: b[0] / 255, y: b[1] / 255, w: b[2] / 255, h: b[3] / 255 };
          }) };
        });
      }
      trajectory_model = traj;
    }
    var wm = partMap.weights_metrics ? jsonPart(partMap.weights_metrics[0].buf, {}) : {};
    return { charset: charset, charsetStr: charsetStr, C: C, D: D, M: M, K: K, sd: sd, codebook: codebook, cbNorms: cbNorms,
      residualIdx: residualIdx, residualBytes: residualBytes, residualNorms: residualNorms, residualByChar: residualByChar,
      lists: lists, meta: meta, runtime_logic: runtime_logic, noise_model: noise_model, trajectory_model: trajectory_model,
      weights: wm.weights || null, metrics: wm.metrics || meta.metrics || {} };
  }
  function applyQuantBaseBlock(st, model, buf, block) {
    var C = st.C, M = st.M, start = block.start, end = block.end, cnt = end - start;
    var u = new Uint8Array(buf), off = 0;
    for (var li = 0; li < model.lists.length; li++) {
      var L = model.lists[li];
      for (var m = 0; m < M; m++) {
        var src = u.subarray(off, off + cnt); off += cnt;
        L.codes.set(src, m * C + start);
      }
      if (off % 4 !== 0) throw new Error('quant 分片对齐错误');
      L.norms.set(new Float32Array(buf, off, cnt), start); off += cnt * 4;
      L.loaded.fill(1, start, end);
    }
  }
  function applyQuantExpertShard(model, st, ex, shard, buf) {
    var M = st.M, cnt = shard.count, off = 0;
    var idxs = new Int32Array(buf, 0, cnt); off += cnt * 4;
    var codes = new Uint8Array(M * cnt);
    for (var m = 0; m < M; m++) {
      codes.set(new Uint8Array(buf, off, cnt), m * cnt); off += cnt;
    }
    if (off % 4 !== 0) throw new Error('quant 专家分片对齐错误');
    var norms = new Float32Array(buf, off, cnt);
    model.extraLists.push({ codec: true, codes: codes, norms: norms, C: cnt, idxs: idxs,
      name: ex.name || ex.id || 'extra', expertType: ex.type || 'extra', expertId: ex.source_expert_id || ex.id || '', priority: ex.priority || 50 });
  }

  function loadModel(id, opts) {
    opts = opts || {};
    if (typeof fetch === 'undefined' || typeof DecompressionStream === 'undefined') return Promise.reject(new Error('当前环境不支持分片加载'));
    if (location.protocol === 'file:' && opts.allowFile !== true) return Promise.reject(new Error('file:// 离线模式使用整包回退'));
    var bases = shardBaseUrls(opts.baseUrl);
    if (!bases.length) bases = [shardBaseUrl()];
    function tryBase(i, lastErr) {
      if (i >= bases.length) return Promise.reject(lastErr || new Error('没有可用的模型分片地址'));
      var base = bases[i];
      TOP_CACHE = null;
      return loadTop(base).then(function (top) {
        var altRoots = bases.filter(function (_b, j) { return j !== i; });
        var o = Object.assign({}, opts, { baseUrl: base, _altRootBases: altRoots });
        return loadModelOnBase(id, o, base, top).catch(function (e) {
          if (i + 1 < bases.length) {
            try { console.warn('分片主地址加载失败，切换备用地址：' + base + ' · ' + String((e && e.message) || e)); } catch (e2) {}
            return tryBase(i + 1, e);
          }
          throw e;
        });
      }, function (e) {
        if (i + 1 < bases.length) {
          try { console.warn('分片清单获取失败，切换备用地址：' + base + ' · ' + String((e && e.message) || e)); } catch (e2) {}
          return tryBase(i + 1, e);
        }
        throw e;
      });
    }
    return pickPreferredBases(bases).then(function (ordered) {
      bases = ordered && ordered.length ? ordered : bases;
      return tryBase(0, null);
    });
  }
  function loadModelOnBase(id, opts, base, top) {
    if (base.charAt(base.length - 1) !== '/') base += '/';
    var t0 = (window.performance && performance.now) ? performance.now() : Date.now();
    STATE.active = id; STATE.error = ''; STATE.startedAt = t0;
    STATE.loadedParts = 0; STATE.totalParts = 0; STATE.loadedBlocks = 0; STATE.totalBlocks = 0; STATE.loadedExpertShards = 0; STATE.totalExpertShards = 0;
    var concurrency = opts.concurrency || 6;
    var entry = null;
    for (var i = 0; i < (top.models || []).length; i++) if (top.models[i].id === id) { entry = top.models[i]; break; }
    if (!entry) { STATE.error = '分片清单中没有模型: ' + id; return Promise.reject(new Error('分片清单中没有模型: ' + id)); }
    return loadModelIndex(base, entry).then(function (mi) { return { top: top, entry: entry, manifest: mi.manifest, index: mi.index }; }).then(function (ctx) {
      var entry = ctx.entry, mf = ctx.manifest, index = ctx.index;
      // 备用根地址下的同模型目录：单个分片在当前地址失败时自动改从备用地址（如 CDN / 同源站点互备）下载
      var altRoots = opts._altRootBases || [];
      var altModelBases = [];
      for (var ari = 0; ari < altRoots.length; ari++) {
        try {
          var ab = new URL(entry.manifest, altRoots[ari]).href.replace(/[^/]*$/, '');
          if (altModelBases.indexOf(ab) < 0) altModelBases.push(ab);
        } catch (e) {}
      }
      if (altModelBases.length) opts = Object.assign({}, opts, { _altBases: altModelBases });
      var isRaw = entry.kind === 'raw' || index.kind === 'raw';
      var lazy = opts.lazy !== false; // 默认按需分片：需要哪一片加载哪一片，不用不加载
      // 模型内所有分片（coreParts / blocks / experts）都相对该模型目录（如 raw/ 或 pq8-40/）解析，不是分片根目录
      var modelBase = new URL(entry.manifest, base).href.replace(/[^/]*$/, '');
      return loadCoreParts(modelBase, index, opts).then(function (partMap) {
        var model, st;
        if (isRaw) {
          st = assembleRawCore(partMap, index);
          model = { name: st.meta.name || '通用字形模型', charset: st.charset, C: st.C, fw: st.fw, fh: st.fh, D: st.D,
            lists: st.lists, extraLists: [], experts: st.meta.experts || null,
            expertCount: ((st.meta.experts || {}).experts || []).length, metrics: st.metrics || {},
            runtime_logic: st.runtime_logic, noise_model: st.noise_model, trajectory_model: st.trajectory_model,
            weights: st.weights, sharded: true, shardedKind: 'raw' };
        } else {
          st = assembleQuantCore(partMap, index);
          var meta = st.meta;
          model = { format: 'snow-glyph-codec', codec: true, codecVersion: meta.version, name: meta.name || '通用字形模型',
            charset: st.charset, C: st.C, fw: Number(meta.fw) || 20, fh: Number(meta.fh) || 20, D: st.D,
            nsub: st.M, k: st.K, subdim: st.sd, codeBits: meta.code_bits || meta.bit_width || 8,
            codebook: st.codebook, cbNorms: st.cbNorms, lists: st.lists, extraLists: [],
            residualIdx: st.residualIdx, residualBytes: st.residualBytes, residualNorms: st.residualNorms, residualByChar: st.residualByChar,
            experts: null, expertCount: (index.experts || []).length, metrics: st.metrics || {},
            variantId: meta.variant_id || id, variantLabel: meta.variant_label || index.label || id,
            bitWidth: meta.bit_width || meta.code_bits || 8, nVectors: index.nVectors || meta.n_vectors || 0,
            reconCosineP05: index.reconCosineP05 || meta.recon_cosine_p05 || 0, residualCount: st.residualIdx.length,
            quantSample: meta.quant_sample || 0, sourceBytes: index.sourceBytes || meta.source_bytes || 0,
            reconCosine: index.reconCosine || meta.recon_cosine_mean || 0, noise_model: st.noise_model,
            trajectory_model: st.trajectory_model, weights: st.weights, runtime_logic: st.runtime_logic,
            sharded: true, shardedKind: 'quant' };
        }
        STATE.model = id; STATE.kind = isRaw ? 'raw' : 'quant';
        STATE.totalBlocks = (index.blocks || []).length;
        STATE.totalExpertShards = 0;
        (index.experts || []).forEach(function (ex) { STATE.totalExpertShards += (ex.shards || []).length; });
        var blocks = index.blocks || [];
        var experts = index.experts || [];
        var blockById = Object.create(null);
        var blockByChar = new Int32Array(st.C);
        for (var _bci = 0; _bci < st.C; _bci++) blockByChar[_bci] = -1;
        blocks.forEach(function (blk, bi) {
          blockById[blk.id] = blk;
          var s0 = Math.max(0, blk.start | 0), e0 = Math.min(st.C, blk.end | 0);
          for (var ci = s0; ci < e0; ci++) blockByChar[ci] = bi;
        });
        var loadedBlocks = Object.create(null);
        var blockLoading = Object.create(null);
        var loadedExpertShards = Object.create(null);
        var expertShardLoading = Object.create(null);
        var expertLoadedChars = Object.create(null);
        var expertById = Object.create(null);
        experts.forEach(function (ex) { expertById[ex.id] = ex; });
        var charIndexMap = null;
        var charShardLookup = null; // 全局字 -> [[expert,shard],...] 倒排表，O(1) 定位所有相关专家片
        var hasUnrangedExpertShards = false;

        function loadBlock(blk) {
          if (!blk) return Promise.resolve(null);
          if (loadedBlocks[blk.id]) return Promise.resolve(blk);
          if (blockLoading[blk.id]) return blockLoading[blk.id];
          blockLoading[blk.id] = fetchShard(modelBase, blk.file, blk, opts).then(function (buf) {
            if (!loadedBlocks[blk.id]) {
              if (isRaw) applyRawBaseBlock(st, model, buf, blk); else applyQuantBaseBlock(st, model, buf, blk);
              loadedBlocks[blk.id] = true;
              STATE.loadedBlocks++;
            }
            delete blockLoading[blk.id];
            return blk;
          }).catch(function (e) { delete blockLoading[blk.id]; throw e; });
          return blockLoading[blk.id];
        }
        function noteExpertShardChars(ex, buf, sh) {
          var cnt = sh.count | 0;
          var arr = new Int32Array(buf, 0, cnt);
          var set = expertLoadedChars[ex.id] || (expertLoadedChars[ex.id] = Object.create(null));
          for (var i = 0; i < cnt; i++) set[arr[i]] = true;
        }
        function loadExpertShard(ex, sh) {
          var key = ex.id + '|' + sh.file;
          if (loadedExpertShards[key]) return Promise.resolve(sh);
          if (expertShardLoading[key]) return expertShardLoading[key];
          expertShardLoading[key] = fetchShard(modelBase, sh.file, sh, opts).then(function (buf) {
            if (!loadedExpertShards[key]) {
              noteExpertShardChars(ex, buf, sh);
              if (isRaw) applyRawExpertShard(model, ex, sh, buf); else applyQuantExpertShard(model, st, ex, sh, buf);
              loadedExpertShards[key] = true;
              STATE.loadedExpertShards++;
            }
            delete expertShardLoading[key];
            return sh;
          }).catch(function (e) { delete expertShardLoading[key]; throw e; });
          return expertShardLoading[key];
        }
        function loadExpertGroup(ex) {
          return runPool(ex.shards || [], concurrency, function (sh) { return loadExpertShard(ex, sh); }).then(function () { return ex; });
        }
        function charIndexOf(ch) {
          if (!charIndexMap) {
            charIndexMap = Object.create(null);
            for (var i = 0; i < st.charset.length; i++) charIndexMap[st.charset[i]] = i;
          }
          return charIndexMap[ch];
        }
        function shardContainsChar(sh, c) {
          if (sh && sh.charRanges && sh.charRanges.length) {
            for (var i = 0; i < sh.charRanges.length; i++) {
              var rg = sh.charRanges[i];
              if (c >= rg[0] && c <= rg[1]) return true;
            }
            return false;
          }
          if (sh && sh.charMin != null && sh.charMax != null) return c >= sh.charMin && c <= sh.charMax;
          return true; // 旧版分片无字符区间索引时，需要加载后才能确认是否包含
        }
        function buildCharShardLookup() {
          charShardLookup = new Map();
          hasUnrangedExpertShards = false;
          experts.forEach(function (ex) {
            (ex.shards || []).forEach(function (sh) {
              var rng = sh.charRanges;
              if (!rng || !rng.length) { hasUnrangedExpertShards = true; return; }
              for (var ri = 0; ri < rng.length; ri++) {
                var a = rng[ri][0], b = rng[ri][1];
                for (var c = a; c <= b; c++) {
                  var arr = charShardLookup.get(c);
                  if (!arr) { arr = []; charShardLookup.set(c, arr); }
                  arr.push([ex, sh]);
                }
              }
            });
          });
        }
        // 快速反查：给出某个字所属的基础片 + 所有专家片（O(1) 倒排表，缺元数据的旧片才回退扫描）
        function findCharShards(ch) {
          var c = charIndexOf(ch);
          if (c == null) return null;
          if (!charShardLookup) buildCharShardLookup();
          var bi = blockByChar[c];
          var pairs = charShardLookup.get(c) || [];
          var shards = [];
          var seen = Object.create(null);
          pairs.forEach(function (pair) {
            var ex = pair[0], sh = pair[1], key = ex.id + '|' + sh.file;
            if (seen[key]) return;
            seen[key] = true;
            shards.push({ expertId: ex.id, expertName: ex.name, expertType: ex.type, priority: Number(ex.priority || 50),
                          shard: sh, loaded: !!loadedExpertShards[key] });
          });
          if (hasUnrangedExpertShards) {
            experts.forEach(function (ex) {
              (ex.shards || []).forEach(function (sh) {
                if (sh.charRanges && sh.charRanges.length) return;
                var key = ex.id + '|' + sh.file;
                if (seen[key]) return;
                seen[key] = true;
                shards.push({ expertId: ex.id, expertName: ex.name, expertType: ex.type, priority: Number(ex.priority || 50),
                              shard: sh, loaded: !!loadedExpertShards[key], unranged: true });
              });
            });
          }
          shards.sort(function (a, b) { return (b.priority - a.priority) || String(a.expertId).localeCompare(String(b.expertId)); });
          return { char: ch, index: c, block: bi >= 0 ? blocks[bi] : null, shards: shards };
        }
        function ensureChar(ch, eopts) {
          var c = charIndexOf(ch);
          if (c == null) return Promise.resolve({ char: ch, loaded: false, reason: 'not_in_charset' });
          if (!charShardLookup) buildCharShardLookup();
          var work = [];
          var bi = blockByChar[c];
          if (bi >= 0) work.push(loadBlock(blocks[bi]));
          var remainingGroups = 0;
          if (!(eopts && eopts.experts === false)) {
            var byExpert = new Map();
            var pairs = charShardLookup.get(c) || [];
            for (var pi = 0; pi < pairs.length; pi++) {
              var ex = pairs[pi][0], sh = pairs[pi][1];
              var key = ex.id + '|' + sh.file;
              if (loadedExpertShards[key]) continue;
              var loadedSet = expertLoadedChars[ex.id];
              if (loadedSet && loadedSet[c]) continue;
              var arr = byExpert.get(ex);
              if (!arr) { arr = []; byExpert.set(ex, arr); }
              if (arr.indexOf(sh) < 0) arr.push(sh);
            }
            if (hasUnrangedExpertShards) {
              // 兼容旧分片：只有缺 charRanges 的片才扫描匹配
              experts.forEach(function (ex) {
                (ex.shards || []).forEach(function (sh) {
                  if (sh.charRanges && sh.charRanges.length) return;
                  if (!shardContainsChar(sh, c)) return;
                  var key = ex.id + '|' + sh.file;
                  if (loadedExpertShards[key]) return;
                  var arr = byExpert.get(ex);
                  if (!arr) { arr = []; byExpert.set(ex, arr); }
                  if (arr.indexOf(sh) < 0) arr.push(sh);
                });
              });
            }
            // 专家按优先级从高到低分批加载：清晰样本高置信后即可早停，慢网不用一次下完全部专家片
            var maxExperts = (eopts && Number(eopts.maxExperts) > 0) ? Math.floor(Number(eopts.maxExperts)) : 0;
            var groups = Array.from(byExpert.entries());
            groups.sort(function (a, b) { return (Number(b[0].priority || 50) - Number(a[0].priority || 50)) || String(a[0].id).localeCompare(String(b[0].id)); });
            var picked = 0;
            for (var gi = 0; gi < groups.length; gi++) {
              var g = groups[gi];
              if (maxExperts && picked >= maxExperts) { remainingGroups++; continue; }
              picked++;
              (function (ex, hit) {
                work.push(runPool(hit, Math.max(1, Math.min(concurrency, 3)), function (sh) { return loadExpertShard(ex, sh); }).catch(function (e) { STATE.error = String(e && e.message || e); }));
              })(g[0], g[1]);
            }
          }
          return Promise.all(work).then(function () {
            var hitExperts = [];
            Object.keys(expertLoadedChars).forEach(function (eid) { if (expertLoadedChars[eid] && expertLoadedChars[eid][c]) hitExperts.push(eid); });
            return { char: ch, index: c, loaded: true, blockId: bi >= 0 ? blocks[bi].id : '', experts: hitExperts, remaining: remainingGroups };
          });
        }
        function ensureNextBlock() {
          for (var i = 0; i < blocks.length; i++) if (!loadedBlocks[blocks[i].id]) return loadBlock(blocks[i]);
          return Promise.resolve(null);
        }
        function ensureBlock(idOrIdx) {
          var blk = (typeof idOrIdx === 'number') ? blocks[idOrIdx] : blockById[idOrIdx];
          if (!blk) return Promise.reject(new Error('未知字符块: ' + idOrIdx));
          return loadBlock(blk);
        }
        function ensureExpert(expertId) {
          var ex = expertById[expertId] || experts.filter(function (x) { return x.id === expertId || x.source_expert_id === expertId; })[0];
          if (!ex) return Promise.reject(new Error('未知专家: ' + expertId));
          return loadExpertGroup(ex);
        }
        function ensureAll() {
          var ps = [];
          blocks.forEach(function (blk) { ps.push(loadBlock(blk)); });
          experts.forEach(function (ex) { ps.push(loadExpertGroup(ex)); });
          return Promise.all(ps).then(function () { return { blocks: blocks.length, experts: experts.length }; });
        }
        function hasUnloadedBlocks() {
          for (var i = 0; i < blocks.length; i++) if (!loadedBlocks[blocks[i].id]) return true;
          return false;
        }
        var firstBlocks = lazy ? blocks.slice(0, 1) : blocks;
        var firstExperts = lazy ? experts.filter(function (ex) { return Number(ex.priority || 50) >= 80; }) : experts;
        var initPromise = Promise.all([
          runPool(firstBlocks, concurrency, loadBlock),
          runPool(firstExperts, concurrency, loadExpertGroup)
        ]);
        return initPromise.then(function () {
          STATE.finishedAt = (window.performance && performance.now) ? performance.now() : Date.now();
          var info = isRaw
            ? { id: 'raw', label: index.label || '未量化原始大模型（分片）', bits: 0, nsub: 0, k: 0, raw: true, sharded: true, dynamic: true, lazy: lazy, shardMs: Math.round(STATE.finishedAt - t0) }
            : { id: model.variantId || id, label: model.variantLabel || index.label || id, bits: model.bitWidth || index.bits || 0,
                nsub: model.nsub, k: model.k, cos: model.reconCosine || index.reconCosine || 0,
                p05: model.reconCosineP05 || index.reconCosineP05 || 0, residual: model.residualCount || index.residualCount || 0,
                raw: false, sharded: true, dynamic: true, lazy: lazy, shardMs: Math.round(STATE.finishedAt - t0) };
          var obj = isRaw ? st.meta : model;
          var accelInfo = null;
          try { accelInfo = window.__SJ_MOBILE_ACCEL__ && window.__SJ_MOBILE_ACCEL__.probeSync ? window.__SJ_MOBILE_ACCEL__.probeSync() : null; } catch (e) {}
          try { window.__SJ_MODEL_SHARDS_STATS__ = Object.assign({}, STATE, { models: (ctx.top.models || []).map(function (x) { return x.id; }), accel: Object.assign({}, ACCEL), mobileAccel: accelInfo }); } catch (e) {}
          var api = {
            dynamic: true,
            model: model, state: st, manifest: mf, index: index, kind: isRaw ? 'raw' : 'quant', lazy: lazy,
            ensureAll: ensureAll,
            ensureChar: ensureChar,
            findCharShards: findCharShards,
            ensureExpert: ensureExpert,
            ensureBlock: ensureBlock,
            ensureNextBlock: ensureNextBlock,
            hasUnloadedBlocks: hasUnloadedBlocks,
            loadedBlockIds: function () { return Object.keys(loadedBlocks); },
            stats: function () { return { loadedBlocks: STATE.loadedBlocks, totalBlocks: blocks.length, loadedExpertShards: STATE.loadedExpertShards, totalExpertShards: STATE.totalExpertShards, lazy: lazy, lookupBuilt: !!charShardLookup, unrangedExpertShards: hasUnrangedExpertShards }; }
          };
          return { model: model, obj: obj, kind: isRaw ? 'raw' : 'quant', info: info, manifest: mf, index: index, lazy: lazy, api: api };
        });
      });
    }).catch(function (e) {
      STATE.error = String(e && e.message || e);
      throw e;
    });
  }

  window.__SJ_MODEL_SHARDS__ = {
    version: 3,
    defaultBaseUrl: shardBaseUrl,
    baseUrls: function () { return shardBaseUrls(); },
    isLocalPage: isLocalPage,
    loadModel: loadModel,
    state: function () { return Object.assign({}, STATE); },
    accel: function () { return Object.assign({}, ACCEL); },
    clearCache: function () { TOP_CACHE = null; for (var k in MANIFEST_CACHE) delete MANIFEST_CACHE[k]; }
  };
})();
