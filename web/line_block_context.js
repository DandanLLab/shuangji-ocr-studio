/* 整行/整块上下文编码与候选重排（离线、白盒、可影子评估）
 * 依赖 window.__SHUANGJI_LINE_BLOCK_CONTEXT__（由 tools/train_line_block_context.py 生成）
 * 不查表、不自动补字；只在已有候选表内按行内 bigram 上下文做保守重排。
 */
(function (root) {
  'use strict';
  var MODEL_KEY = '__SHUANGJI_LINE_BLOCK_CONTEXT__';
  var FORMAT_ENC = 'snow-line-block-encoding';
  var cache = null;
  var state = { model: null, decoded: false, bigrams: null, byPrev: null, uni: null, uniMap: null };

  function normText(s) {
    return String(s == null ? '' : s).replace(/\r\n?/g, '\n');
  }
  function isHan(ch) {
    if (!ch) return false;
    var o = ch.codePointAt(0);
    return (o >= 0x4e00 && o <= 0x9fff) || (o >= 0x3400 && o <= 0x4dbf);
  }
  function b64ToBytes(b64) {
    if (typeof atob === 'function') {
      var bin = atob(b64);
      var out = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      return out;
    }
    return new Uint8Array(Buffer.from(b64, 'base64'));
  }
  function bytesToB64(u8) {
    if (typeof btoa === 'function') {
      var s = '';
      for (var i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]);
      return btoa(s);
    }
    return Buffer.from(u8).toString('base64');
  }
  function writeVarint(arr, n) {
    n = n >>> 0;
    while (n >= 0x80) { arr.push((n & 0x7f) | 0x80); n = n >>> 7; }
    arr.push(n);
  }
  function readVarint(bytes, st) {
    var x = 0, shift = 0, b;
    while (st.p < bytes.length) {
      b = bytes[st.p++];
      x += (b & 0x7f) * Math.pow(2, shift);
      if (!(b & 0x80)) return x;
      shift += 7;
      if (shift > 35) throw new Error('varint overflow');
    }
    throw new Error('varint truncated');
  }
  function writeSigned(arr, n) { writeVarint(arr, n >= 0 ? n * 2 : (-n) * 2 - 1); }
  function readSigned(bytes, st) {
    var z = readVarint(bytes, st);
    return (z % 2 === 0) ? z / 2 : -(z + 1) / 2;
  }

  function ensureModel() {
    if (!state.model) {
      var m = root[MODEL_KEY];
      if (m && m.format === 'snow-line-block-context') {
        state.model = m;
        state.decoded = false;
      }
    }
    return state.model;
  }
  function ensureDecoded() {
    var m = ensureModel();
    if (!m) return null;
    if (state.decoded) return state;
    var chars = m.charset || '';
    var uni = Object.create(null);
    var counts = m.counts || [];
    for (var i = 0; i < chars.length; i++) uni[chars[i]] = counts[i] || 0;
    var byPrev = Object.create(null);
    var bytes = b64ToBytes(m.bigrams_b64 || '');
    var st = { p: 0 };
    var n = chars.length;
    var prevKey = 0;
    var total = 0;
    while (st.p < bytes.length) {
      var delta = readVarint(bytes, st);
      var cnt = readVarint(bytes, st);
      var key = prevKey + delta;
      prevKey = key;
      var a = Math.floor(key / n), b = key % n;
      var ac = chars[a], bc = chars[b];
      if (!byPrev[ac]) byPrev[ac] = Object.create(null);
      byPrev[ac][bc] = cnt;
      total++;
    }
    state.uni = uni;
    state.byPrev = byPrev;
    state.decoded = true;
    state.totalBigrams = total;
    return state;
  }
  function bigramCount(a, b) {
    var st = ensureDecoded();
    if (!st || !isHan(a) || !isHan(b)) return 0;
    var row = st.byPrev[a];
    return row && row[b] ? row[b] : 0;
  }
  function unigramCount(a) {
    var st = ensureDecoded();
    return st && st.uni && st.uni[a] ? st.uni[a] : 0;
  }
  function logProb(prev, cur) {
    var st = ensureDecoded();
    if (!st) return -20;
    var n = Math.max(1, (st.model.charset || '').length);
    var num = bigramCount(prev, cur) + 0.5;
    var den = unigramCount(prev) + 0.5 * n;
    return Math.log(num / den);
  }

  function hanIndex(ch) {
    var m = ensureModel();
    if (!m) return -1;
    if (!m._ci) {
      var map = Object.create(null);
      for (var i = 0; i < m.charset.length; i++) map[m.charset[i]] = i;
      m._ci = map;
    }
    return m._ci[ch] != null ? m._ci[ch] : -1;
  }
  function encodeChar(ch) {
    var i = hanIndex(ch);
    if (i >= 0) return i;
    return -(ch.codePointAt(0) + 1);
  }
  function decodeToken(t) {
    var m = ensureModel();
    if (t >= 0) return (m && m.charset[t] != null) ? m.charset[t] : '';
    return String.fromCodePoint(-t - 1);
  }
  function encodeLine(text) {
    var out = [];
    var arr = Array.from(String(text == null ? '' : text));
    for (var i = 0; i < arr.length; i++) out.push(encodeChar(arr[i]));
    return out;
  }
  function decodeLine(tokens) {
    var s = '';
    for (var i = 0; i < tokens.length; i++) s += decodeToken(tokens[i]);
    return s;
  }
  function encodeBlock(text) {
    var lines = normText(text).split('\n').map(encodeLine);
    return { format: FORMAT_ENC, version: '1.0', lines: lines, lineCount: lines.length,
      tokenCount: lines.reduce(function (s, x) { return s + x.length; }, 0) };
  }
  function decodeBlock(enc) {
    var lines = (enc && enc.lines) || [];
    return lines.map(decodeLine).join('\n');
  }
  function serializeBlock(enc) {
    var lines = (enc && enc.lines) || [];
    var buf = [];
    writeVarint(buf, lines.length);
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      writeVarint(buf, line.length);
      for (var j = 0; j < line.length; j++) writeSigned(buf, line[j]);
    }
    return bytesToB64(new Uint8Array(buf));
  }
  function deserializeBlock(b64) {
    var bytes = b64ToBytes(b64);
    var st = { p: 0 };
    var lc = readVarint(bytes, st), lines = [];
    for (var i = 0; i < lc; i++) {
      var n = readVarint(bytes, st), line = [];
      for (var j = 0; j < n; j++) line.push(readSigned(bytes, st));
      lines.push(line);
    }
    if (st.p !== bytes.length) throw new Error('trailing bytes');
    return { format: FORMAT_ENC, version: '1.0', lines: lines, lineCount: lines.length,
      tokenCount: lines.reduce(function (s, x) { return s + x.length; }, 0) };
  }

  function ctxNeighbors(ctx) {
    if (typeof ctx === 'string') {
      var s = Array.from(ctx);
      return { prev: s.length ? s[s.length - 1] : '', next: '' };
    }
    if (!ctx) return { prev: '', next: '' };
    if (ctx.prevText != null || ctx.nextText != null) {
      var p = Array.from(String(ctx.prevText || ''));
      var nx = Array.from(String(ctx.nextText || ''));
      return { prev: p.length ? p[p.length - 1] : (ctx.prev || ''), next: nx.length ? nx[0] : (ctx.next || '') };
    }
    if (ctx.prev != null || ctx.next != null) {
      var p2 = Array.from(String(ctx.prev || '')), n2 = Array.from(String(ctx.next || ''));
      return { prev: p2.length ? p2[p2.length - 1] : '', next: n2.length ? n2[0] : '' };
    }
    return { prev: '', next: '' };
  }
  function scoreChar(prev, cur, next) {
    var s = 0, used = 0;
    if (prev && isHan(prev)) { s += logProb(prev, cur); used++; }
    if (next && isHan(next)) { s += logProb(cur, next); used++; }
    return { score: used ? s / used : -20, used: used, support: (prev ? bigramCount(prev, cur) : 0) + (next ? bigramCount(cur, next) : 0) };
  }
  function analyze(gm, ctx, opts) {
    opts = opts || {};
    var minSupport = opts.minSupport != null ? opts.minSupport : 1;
    var minDelta = opts.minDelta != null ? opts.minDelta : 0.35;
    var scoreGapMax = opts.scoreGapMax != null ? opts.scoreGapMax : 0.08;
    var trustTop1Min = opts.trustTop1Min != null ? opts.trustTop1Min : 0.995;
    var out = { applied: false, reason: '', from: gm && gm.char, to: gm && gm.char, delta: 0 };
    if (!gm || !gm.char || !Array.isArray(gm.candidates) || gm.candidates.length < 2) { out.reason = 'no-candidates'; return out; }
    if (!ensureModel()) { out.reason = 'no-model'; return out; }
    var nb = ctxNeighbors(ctx);
    if (!nb.prev && !nb.next) { out.reason = 'no-context'; return out; }
    if (gm.hdStrong) { out.reason = 'hd-strong'; return out; }
    var c0 = { char: gm.char, score: gm.score != null ? gm.score : (gm.candidates[0].score || 0) };
    if (!isHan(c0.char)) { out.reason = 'non-han-top'; return out; }
    if (c0.score >= trustTop1Min) { out.reason = 'trust-top1'; return out; }
    if (c0.score - (gm.candidates[0].score || 0) > scoreGapMax) { out.reason = 'gap-too-wide'; return out; }
    var top = scoreChar(nb.prev, c0.char, nb.next);
    var best = null, bestScore = -1e9;
    for (var i = 0; i < gm.candidates.length; i++) {
      var c = gm.candidates[i];
      if (!c || !c.char || c.char === c0.char || !isHan(c.char)) continue;
      if (c0.score - (c.score || 0) > scoreGapMax) continue;
      var sc = scoreChar(nb.prev, c.char, nb.next);
      if (sc.support < minSupport) continue;
      if (sc.score > bestScore) { bestScore = sc.score; best = c; }
    }
    if (!best) { out.reason = 'no-supported-alt'; return out; }
    var delta = bestScore - top.score;
    out.delta = delta;
    out.from = c0.char;
    out.to = best.char;
    if (delta < minDelta) { out.reason = 'delta-below-threshold'; return out; }
    if (top.support === 0 && bestScore <= -19) { out.reason = 'sparse'; return out; }
    out.applied = true;
    out.reason = 'bigram';
    out.score = top.score;
    out.altScore = bestScore;
    return out;
  }
  function rescore(gm, ctx, opts) {
    opts = opts || {};
    if (opts.enabled !== true) return gm;
    var a = analyze(gm, ctx, opts);
    if (!a.applied) return gm;
    var topCand = gm.candidates[0] || { char: gm.char, score: gm.score };
    var altCand = null;
    for (var i = 0; i < gm.candidates.length; i++) if (gm.candidates[i].char === a.to) { altCand = gm.candidates[i]; break; }
    if (!altCand) return gm;
    var rest = gm.candidates.filter(function (c) { return c !== altCand; });
    return Object.assign({}, gm, {
      char: altCand.char,
      score: Math.max(gm.score != null ? gm.score : 0, altCand.score || 0),
      candidates: [altCand].concat(rest),
      lineBlockContextApplied: true,
      lineBlockContextDelta: a.delta
    });
  }
  function groupSlicesIntoLines(slices, opts) {
    opts = opts || {};
    var arr = Array.isArray(slices) ? slices : [];
    var lineOf = new Array(arr.length).fill(0);
    if (!arr.length) return { lineOf: lineOf, lineCount: 0, lines: [] };
    var hs = [];
    for (var k = 0; k < arr.length; k++) {
      var sl = arr[k] || {};
      var c = sl.cell || sl;
      var h = Number(c.lineH || c.h || 0);
      if (h > 0) hs.push(h);
    }
    hs.sort(function (a, b) { return a - b; });
    var medH = hs.length ? hs[Math.floor(hs.length / 2)] : 0;
    var tolDefault = opts.tolerance != null ? Number(opts.tolerance) : Math.max(2, 0.55 * (medH || 12));
    var rows = arr.map(function (sl, i) {
      var c = (sl && sl.cell) || sl || {};
      var y = (typeof c.lineCy === 'number') ? c.lineCy : (Number(c.y || 0) + Number(c.h || 0) / 2);
      var x = Number(c.x || 0);
      var h = Number(c.lineH || c.h || medH || 12);
      return { i: i, y: y, x: x, tol: opts.tolerance != null ? Number(opts.tolerance) : Math.max(2, 0.55 * h) };
    });
    rows.sort(function (a, b) { return a.y - b.y || a.x - b.x; });
    var line = -1, cy = null, n = 0;
    for (var j = 0; j < rows.length; j++) {
      var r = rows[j];
      if (cy === null || Math.abs(r.y - cy) > Math.max(tolDefault, r.tol)) {
        line++; cy = r.y; n = 1;
      } else {
        cy = (cy * n + r.y) / (n + 1); n++;
      }
      lineOf[r.i] = line;
    }
    var lines = [];
    for (var i = 0; i < arr.length; i++) {
      if (!lines[lineOf[i]]) lines[lineOf[i]] = [];
      lines[lineOf[i]].push(i);
    }
    return { lineOf: lineOf, lineCount: line + 1, lines: lines };
  }

  function rescoreSequence(items, opts) {
    opts = opts || {};
    var enabled = opts.enabled === true;
    var arr = (Array.isArray(items) ? items : []).map(function (it) {
      var o = Object.assign({}, it || {});
      if (o.gm && typeof o.gm === 'object') {
        o.gm = Object.assign({}, o.gm, { candidates: (o.gm.candidates || []).map(function (c) { return Object.assign({}, c); }) });
      }
      return o;
    });
    if (!arr.length) return { items: arr, applied: 0, shadow: 0, changes: [], enabled: enabled };
    if (!ensureModel()) return { items: arr, applied: 0, shadow: 0, changes: [], enabled: enabled, reason: 'no-model' };
    var groups = Object.create(null);
    for (var i = 0; i < arr.length; i++) {
      var ln = arr[i].line != null ? arr[i].line : 0;
      if (!groups[ln]) groups[ln] = [];
      groups[ln].push(i);
    }
    var changes = [], appliedCount = 0, shadowCount = 0;
    var passes = enabled ? 2 : 1;
    for (var pass = 0; pass < passes; pass++) {
      var keys = Object.keys(groups);
      for (var ki = 0; ki < keys.length; ki++) {
        var idxs = groups[keys[ki]];
        var chars = idxs.map(function (ix) { return (arr[ix].gm && arr[ix].gm.char) || ''; });
        for (var p = 0; p < idxs.length; p++) {
          var item = arr[idxs[p]];
          var gm = item.gm;
          if (!gm || !gm.char || item.locked) continue;
          var ctx = {
            prevText: chars.slice(Math.max(0, p - 8), p).join(''),
            nextText: chars.slice(p + 1, p + 9).join('')
          };
          if (!ctx.prevText && !ctx.nextText) continue;
          var diag = analyze(gm, ctx, opts);
          if (!diag.applied) continue;
          changes.push({ line: keys[ki], pos: p, from: diag.from, to: diag.to, delta: diag.delta, pass: pass });
          if (enabled) {
            var nextGm = rescore(gm, ctx, Object.assign({}, opts, { enabled: true }));
            if (nextGm !== gm && nextGm.char !== gm.char) {
              arr[idxs[p]].gm = nextGm;
              chars[p] = nextGm.char;
              appliedCount++;
            }
          } else {
            shadowCount++;
          }
        }
      }
    }
    return { items: arr, applied: appliedCount, shadow: shadowCount, changes: changes, enabled: enabled };
  }

  function modelInfo() {
    var m = ensureModel();
    if (!m) return null;
    ensureDecoded();
    return { format: m.format, version: m.version, charset: m.charset.length, bigram_count: m.bigram_count,
      decoded_bigram_count: state.totalBigrams, bigrams_bytes: m.bigrams_bytes, line_count: m.line_count,
      block_count: m.block_count };
  }

  var API = {
    format: 'shuangji-line-block-context', version: '1.0',
    reload: function () { state.model = null; state.decoded = false; state.uni = null; state.byPrev = null; return ensureModel(); },
    modelInfo: modelInfo,
    encodeLine: encodeLine, decodeLine: decodeLine,
    encodeBlock: encodeBlock, decodeBlock: decodeBlock,
    serializeBlock: serializeBlock, deserializeBlock: deserializeBlock,
    bigramCount: bigramCount, unigramCount: unigramCount,
    analyze: analyze, rescore: rescore,
    groupSlicesIntoLines: groupSlicesIntoLines, rescoreSequence: rescoreSequence
  };
  root.ShuangjiLineBlockContext = API;
  if (typeof module !== 'undefined' && module.exports) module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
