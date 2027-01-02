/* 霜迹 OCR 工坊 · Tesseract.js 教师模型模块（v2.0：教师打分 / 教师打标 / 难例挖掘 / 行框校验）
 *
 * 定位：默认关闭、不加载任何 Tesseract 资源；只有用户在前端显式打开「Tesseract.js 教师模型」开关后，
 *       才把它当作教师模型使用 —— 目的是反哺我们的数据集与模型训练（教师打分、教师打标保存样本、
 *       难例 JSONL 导出、行/词框校验切片漏切多切），绝不改写运行时识别结果（主引擎仍是自研统一大模型）。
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

  var state = { worker: null, loading: null, busy: false, ready: false, err: '', mode: '', last: null, workerUrl: '', customLang: null };

  function cfg() {
    try { return (((root.__SHUANGJI_CONFIG__ || {}).frontend || {}).tesseractAux) || {}; } catch (e) { return {}; }
  }

  function vendorBase() {
    try {
      var cs = document.currentScript;
      var baseSrc = (typeof window !== 'undefined' && window.__SJ_SCRIPT_BASE_URL__) || (cs && cs.src) || '';
      if (baseSrc) return String(baseSrc).replace(/[^/]*$/, '') + 'vendor/tesseract/';
    } catch (e) {}
    return './web/vendor/tesseract/';
  }
  var BASE = vendorBase();

  function lsGet(k) { try { return root.localStorage ? root.localStorage.getItem(k) : null; } catch (e) { return null; } }
  function isFileProto() { try { return !!(root.location && root.location.protocol === 'file:'); } catch (e) { return false; } }

  function supported() {
    return typeof root.Worker !== 'undefined' && typeof root.WebAssembly !== 'undefined' && typeof root.Blob !== 'undefined';
  }

  // 教师模型默认关闭：只有 localStorage 显式打开（'1'）或配置 enabled === true 才算开启；
  // 旧键 shuangji_tesseract_aux 是 V38.2 的默认开启辅助开关，V38.3 起不再读取（默认关闭）。
  function enabled() {
    var v = lsGet('shuangji_tesseract_teacher');
    if (v === '1') return true;
    if (v === '0') return false;
    var c = cfg();
    return c.enabled === true;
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

  function normConf(v) {
    v = Number(v || 0);
    if (!isFinite(v) || v <= 0) return 0;
    return v > 1 ? Math.min(1, v / 100) : Math.min(1, v);
  }
  function r3(x) { x = Number(x || 0); return Math.round(x * 1000) / 1000; }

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
    var localArr = Array.from(local), tessArr = Array.from(tess);
    if (!tessArr.length) { out.skipped = 'empty-tess'; return out; }
    var maxChars = c.maxChars != null ? c.maxChars : 48;
    if (tessArr.length > maxChars || localArr.length > maxChars) { out.skipped = 'too-long'; return out; }

    // ① 空结果兜底：本地 0 片/空串，且 Tesseract 有结果
    if (!localArr.length) {
      if (c.allowEmptyFallback === false) { out.skipped = 'empty-local-disabled'; return out; }
      out.text = tess; out.changes.push({ pos: -1, from: '', to: tess, why: 'empty-fallback' });
      return out;
    }
    var labels = (o.labels && o.labels.length === localArr.length) ? o.labels.slice() : localArr.slice();
    if (labels.length !== localArr.length) { out.skipped = 'label-len-mismatch'; return out; }

    var lowThr = c.lowScoreThreshold != null ? c.lowScoreThreshold : 0.80;
    var gapThr = c.minGapThreshold != null ? c.minGapThreshold : 0.06;
    var minCand = c.minCandScore != null ? c.minCandScore : 0.25;

    var al = alignOps(localArr, tessArr);
    if (al.dist > Math.max(2, Math.ceil(localArr.length * 0.6))) { out.skipped = 'align-dist-too-big'; return out; }

    var chars = localArr.slice();
    for (var k = 0; k < al.ops.length; k++) {
      var op = al.ops[k];
      if (op.type !== 'sub') continue;
      var from = chars[op.li], to = tessArr[op.ti];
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

  /* ================= 教师能力（纯算法，Node/浏览器通用） ================= */

  /* 语言模型教师先验：用教师读出的字符给「已有候选」加权重排。
   * 只给候选表内与教师字一致的候选加 teacherPriorWeight × 教师置信（默认 0.12×0..1），
   * 不引入候选表外的新字；返回按 priorScore 降序的新数组。 */
  function rerankByTeacher(cands, teacherChar, teacherConf, weight) {
    var w = weight != null ? Number(weight) : 0.12;
    if (!isFinite(w) || w < 0) w = 0;
    var tc = normConf(teacherConf);
    var tch = teacherChar ? normOne(teacherChar) : '';
    var arr = (cands || []).map(function (c, i) {
      var ch = c && c.char != null ? String(c.char) : '';
      var base = c && c.score != null ? Number(c.score) : 0;
      var match = !!tch && !!ch && normOne(ch) === tch;
      var boost = match ? w * tc : 0;
      return { char: ch, base: base, teacherMatch: match, teacherPriorBoost: r3(boost), priorScore: r3(base + boost), origRank: i + 1 };
    });
    arr.sort(function (a, b) { return (b.priorScore - a.priorScore) || (b.base - a.base) || (a.origRank - b.origRank); });
    for (var k = 0; k < arr.length; k++) arr[k].priorRank = k + 1;
    return arr;
  }

  /* 教师打分：逐片把本地大模型 Top1 与教师（Tesseract）对齐结果比对，
   * 记录教师字是否在候选表内、候选分/本地分/分差、教师置信、教师先验重排结果与判定：
   *   agree（一致）/ teacher-corrected（低置信或分差小且候选表内，教师可纠正，仅作为教师建议记录）/
   *   teacher-candidate-kept（候选表内但本地够可信，保留本地）/ teacher-out-of-candidates（教师字不在候选表）/
   *   teacher-missing（教师少字）/ teacher-noise（教师读出噪声符号）/ no-slice。
   * 只读不改：不修改本地识别文本。 */
  function teacherScore(o) {
    o = o || {};
    var c = o.cfg || {};
    var local = String(o.localText == null ? '' : o.localText);
    var tess = normText(o.tessText);
    var slices = o.slices || [];
    var localArr = Array.from(local), tessArr = Array.from(tess);
    var labels = (o.labels && o.labels.length === localArr.length) ? o.labels.slice() : localArr.slice();
    var overallConf = normConf(o.teacherConfidence);
    var charConfs = (o.teacherCharConfs && o.teacherCharConfs.length === tessArr.length) ? o.teacherCharConfs.map(normConf) : null;
    if (charConfs && charConfs.length) {
      var _sumC = 0; for (var _ci = 0; _ci < charConfs.length; _ci++) _sumC += charConfs[_ci];
      overallConf = _sumC / charConfs.length;
    }
    var out = { scores: [], summary: { total: 0, agree: 0, differ: 0, corrected: 0, keptLocal: 0, outOfCandidates: 0, teacherMissing: 0, teacherNoise: 0, extraTeacher: 0, teacherConfidence: r3(overallConf), dist: 0, skipped: '' } };
    var sum = out.summary;
    if (!tessArr.length) { sum.skipped = 'empty-teacher'; return out; }
    var maxChars = c.maxChars != null ? c.maxChars : 48;
    if (localArr.length > maxChars || tessArr.length > maxChars * 2) { sum.skipped = 'too-long'; return out; }
    if (!localArr.length) { sum.skipped = 'empty-local'; return out; }

    var lowThr = c.lowScoreThreshold != null ? c.lowScoreThreshold : 0.80;
    var gapThr = c.minGapThreshold != null ? c.minGapThreshold : 0.06;
    var minCand = c.minCandScore != null ? c.minCandScore : 0.25;
    var weight = c.teacherPriorWeight != null ? c.teacherPriorWeight : 0.12;
    var al = alignOps(localArr, tessArr);
    sum.dist = al.dist;

    var map = {}, extra = 0;
    for (var a = 0; a < al.ops.length; a++) {
      var op0 = al.ops[a];
      if (op0.type === 'eq' || op0.type === 'sub') map[op0.li] = { op: op0.type, ti: op0.ti, ch: tessArr[op0.ti] };
      else if (op0.type === 'del') map[op0.li] = { op: 'del', ti: -1, ch: '' };
      else extra++;
    }
    sum.extraTeacher = extra;
    sum.total = localArr.length;

    for (var i = 0; i < localArr.length; i++) {
      var topCh = labels[i] || localArr[i] || '';
      var sl = slices[i];
      var cands = (sl && sl.candidates) || [];
      var localScore = sl && sl.score != null ? Number(sl.score) : ((cands[0] && cands[0].score) || 0);
      var sec = 0;
      for (var w = 0; w < cands.length; w++) {
        if (cands[w] && normOne(cands[w].char) !== normOne(topCh)) sec = Math.max(sec, Number(cands[w].score) || 0);
      }
      var gap = localScore - sec;
      var m = map[i] || { op: 'none', ti: -1, ch: '' };
      var tch = m.ch || '';
      var inCand = false, candScore = 0, candRank = -1;
      for (var q = 0; q < cands.length; q++) {
        if (cands[q] && tch && normOne(cands[q].char) === normOne(tch)) { inCand = true; candScore = Number(cands[q].score) || 0; candRank = q + 1; break; }
      }
      var tconf = charConfs && m.ti >= 0 ? charConfs[m.ti] : overallConf;
      var ranked = rerankByTeacher(cands, tch, tconf, weight);
      var priorTop = ranked.length ? ranked[0].char : '';
      var priorRank = -1;
      for (var z = 0; z < ranked.length; z++) { if (ranked[z].char === tch && normOne(ranked[z].char) === normOne(tch)) { priorRank = ranked[z].priorRank; break; } }
      var rec = {
        pos: i, local: topCh, teacher: tch, op: m.op,
        localScore: r3(localScore), gap: r3(gap),
        inCand: inCand, candScore: r3(candScore), candRank: candRank,
        teacherConf: r3(tconf),
        priorTop: priorTop, priorRank: priorRank,
        priorBoost: inCand ? r3(weight * tconf) : 0,
        verdict: '', why: ''
      };
      if (!sl) {
        rec.verdict = 'no-slice';
      } else if (!tch) {
        rec.verdict = 'teacher-missing'; sum.teacherMissing++;
      } else if (normOne(tch) === normOne(topCh)) {
        rec.verdict = 'agree'; sum.agree++;
      } else if (isNoiseChar(tch)) {
        rec.verdict = 'teacher-noise'; sum.teacherNoise++;
      } else if (inCand) {
        var why = '';
        if (localScore < lowThr) why = 'low-score';
        else if (gap < gapThr) why = 'small-gap';
        else if (candScore >= localScore * 0.92) why = 'cand-close';
        rec.why = why;
        if (candScore >= minCand && why) { rec.verdict = 'teacher-corrected'; sum.corrected++; }
        else { rec.verdict = 'teacher-candidate-kept'; sum.keptLocal++; }
      } else {
        rec.verdict = 'teacher-out-of-candidates'; sum.outOfCandidates++;
      }
      out.scores.push(rec);
    }
    sum.differ = sum.total - sum.agree;
    return out;
  }

  /* 行/词框校验：把教师返回的词框/行框（blocks，原图像素坐标）与我们的切片 cell 对比，
   * 找「疑似漏切」（框内应含字数 > 命中切片数）、「疑似多切」（命中切片数 > 应含字数）与
   * 「教师未覆盖切片」（切片不在任何框内，可能多切/噪点或教师漏行）。
   * Tesseract 对 CJK 的词框常失真（整行框/重叠框），所以先检查词框是否可靠：
   *   可靠 → 用词框做细校验；不可靠 → 回退行框做行级校验（行框 + 整行字数）。
   * 只做诊断，不改切片、不改结果。 */
  function bboxVerify(o) {
    o = o || {};
    var slices = o.slices || [];
    var words = (o.words || []).filter(function (w) { return w && w.bbox; });
    var lines = (o.lines || []).filter(function (l) { return l && l.bbox; });
    var out = { ok: true, level: '', words: words.length, lines: lines.length, coveredSlices: 0, uncovered: [], missing: [], extraSlices: 0, summary: '', skipped: '' };
    function bboxValid(b) {
      return !!(b && isFinite(b.x0) && isFinite(b.y0) && isFinite(b.x1) && isFinite(b.y1) && b.x1 > b.x0 && b.y1 > b.y0);
    }
    function charsOf(t) { return Array.from(String(t || '').replace(/\s+/g, '')); }
    function cellOf(sl) { return (sl && sl.cell) ? sl.cell : (sl || {}); }
    function centerIn(cell, b, padYRatio) {
      var cx = cell.x + cell.w / 2, cy = cell.y + cell.h / 2;
      var padX = Math.max(2, (b.x1 - b.x0) * 0.08), padY = Math.max(2, (b.y1 - b.y0) * (padYRatio || 0.35));
      return cx >= b.x0 - padX && cx <= b.x1 + padX && cy >= b.y0 - padY && cy <= b.y1 + padY;
    }
    function overlapArea(cell, b) {
      var ix = Math.max(0, Math.min(cell.x + cell.w, b.x1) - Math.max(cell.x, b.x0));
      var iy = Math.max(0, Math.min(cell.y + cell.h, b.y1) - Math.max(cell.y, b.y0));
      return ix * iy;
    }
    function matchesRegion(cell, b) {
      if (centerIn(cell, b, level === 'line' ? 0.45 : 0.35)) return true;
      var ix = Math.max(0, Math.min(cell.x + cell.w, b.x1) - Math.max(cell.x, b.x0));
      var iy = Math.max(0, Math.min(cell.y + cell.h, b.y1) - Math.max(cell.y, b.y0));
      if (ix <= 0 || iy <= 0) return false;
      var bh = b.y1 - b.y0, cw = cell.w || 1, ch = cell.h || 1;
      // 切片 cell 常延伸到图片边缘（如最后一片含大片空白），中心点会落在行框外；
      // 只要与区域内侧有足够横向/纵向重叠（≥ 0.35 字高）就算命中该区域。
      return iy >= 0.35 * Math.min(bh, ch) && ix >= Math.max(2, 0.35 * Math.min(bh, cw));
    }
    function wordsReliable(ws, lns) {
      if (!ws.length) return false;
      var totalW = 0, lineW = 0, areas = [];
      for (var i = 0; i < ws.length; i++) {
        if (!bboxValid(ws[i].bbox)) return false;
        totalW += ws[i].bbox.x1 - ws[i].bbox.x0;
        areas.push((ws[i].bbox.x1 - ws[i].bbox.x0) * (ws[i].bbox.y1 - ws[i].bbox.y0));
      }
      for (var j = 0; j < lns.length; j++) if (bboxValid(lns[j].bbox)) lineW += lns[j].bbox.x1 - lns[j].bbox.x0;
      if (lineW > 0 && totalW > lineW * 1.35 + 4) return false;   // 词框宽度之和远超行宽 → 框重叠/膨胀
      for (var a = 0; a < ws.length; a++) for (var b = a + 1; b < ws.length; b++) {
        var ba = ws[a].bbox, bb = ws[b].bbox;
        var ix = Math.max(0, Math.min(ba.x1, bb.x1) - Math.max(ba.x0, bb.x0));
        var iy = Math.max(0, Math.min(ba.y1, bb.y1) - Math.max(ba.y0, bb.y0));
        var inter = ix * iy;
        var minArea = Math.min(areas[a], areas[b]);
        if (inter > 0 && inter > 0.5 * Math.max(1, minArea)) return false; // 词框大面积互相重叠 → 不可靠
      }
      return true;
    }
    var validLines = lines.filter(function (l) { return bboxValid(l.bbox) && charsOf(l.text).length > 0; });
    var validWords = words.filter(function (w) { return bboxValid(w.bbox) && charsOf(w.text).length > 0; });
    var regions = [], level = '';
    if (validWords.length && wordsReliable(validWords, validLines)) { regions = validWords; level = 'word'; }
    else if (validLines.length) { regions = validLines; level = 'line'; }
    else if (validWords.length) { regions = validWords; level = 'word'; }
    out.level = level;
    if (!regions.length) { out.skipped = 'no-teacher-boxes'; out.summary = '行框校验：教师未返回可用词框/行框，跳过'; return out; }

    var regionMatched = regions.map(function () { return []; });
    var sliceRegion = [];
    for (var si = 0; si < slices.length; si++) {
      var cell = cellOf(slices[si]);
      var bi = -1, bestScore = 0;
      for (var wi = 0; wi < regions.length; wi++) {
        var bb = regions[wi].bbox;
        var area = overlapArea(cell, bb);
        var inside = centerIn(cell, bb, level === 'line' ? 0.45 : 0.35);
        var matched = matchesRegion(cell, bb);
        var score = (inside ? 1e6 : 0) + (matched ? 5e5 : 0) + area;
        if (matched && score > bestScore) { bestScore = score; bi = wi; }
      }
      sliceRegion.push(bi);
      if (bi >= 0) regionMatched[bi].push(slices[si] && slices[si].index != null ? slices[si].index : si);
      else out.uncovered.push(slices[si] && slices[si].index != null ? slices[si].index : si);
    }
    var extraTotal = 0;
    for (var r = 0; r < regions.length; r++) {
      var expected = charsOf(regions[r].text).length;
      var matched = regionMatched[r].length;
      if (matched < expected) {
        out.missing.push({ text: regions[r].text || '', bbox: regions[r].bbox, expected: expected, matched: matched, short: expected - matched });
      } else if (matched > expected) {
        extraTotal += matched - expected;
      }
    }
    out.extraSlices = extraTotal;
    out.coveredSlices = slices.length - out.uncovered.length;
    out.ok = out.missing.length === 0 && out.uncovered.length === 0 && extraTotal === 0;
    var levelName = level === 'line' ? '行框（词框不可靠已回退）' : '词框';
    if (out.ok) {
      out.summary = '行框校验通过：' + levelName + ' ' + regions.length + ' 个，覆盖全部 ' + slices.length + ' 片切片';
    } else {
      var parts = [];
      var shortTotal = out.missing.reduce(function (acc, m) { return acc + m.short; }, 0);
      if (out.missing.length) {
        parts.push('疑似漏切 ' + shortTotal + ' 字（' + out.missing.slice(0, 3).map(function (m) { return (m.text || '').replace(/\s+/g, '') + ' 应 ' + m.expected + ' 片只切到 ' + m.matched + ' 片'; }).join('；') + '）');
      }
      if (extraTotal) parts.push('疑似多切 ' + extraTotal + ' 片（框内切片数多于教师字数）');
      if (out.uncovered.length) {
        parts.push('教师未覆盖切片 ' + out.uncovered.length + ' 片（第 ' + out.uncovered.slice(0, 8).map(function (ix) { return ix + 1; }).join('、') + ' 片）');
      }
      out.summary = '行框校验异常：' + levelName + ' ' + regions.length + ' 个，覆盖切片 ' + out.coveredSlices + '/' + slices.length + '；' + parts.join('；');
    }
    return out;
  }

  /* 教师逐片打标：把教师整行文本按对齐（有本地逐字）或按位次（字数=切片数）映射到每个切片；
   * 返回 { ok, chars[], extras[], mode:'align'|'positional'|'whole-line'|'mismatch', skipped }。 */
  function teacherLabelPerSlice(o) {
    o = o || {};
    var tess = normText(o.tessText);
    var slices = o.slices || [];
    var local = String(o.localText == null ? '' : o.localText);
    if (!tess) return { ok: false, skipped: 'empty-teacher', chars: [], extras: [], text: '', mode: 'empty' };
    if (!slices.length) return { ok: true, skipped: '', chars: tess.split(''), extras: [], text: tess, mode: 'whole-line' };
    if (local && local.length === slices.length) {
      var al = alignOps(local.split(''), tess.split(''));
      var outChars = [];
      for (var i = 0; i < slices.length; i++) outChars.push('');
      var extras = [];
      for (var k = 0; k < al.ops.length; k++) {
        var op = al.ops[k];
        if (op.type === 'eq' || op.type === 'sub') outChars[op.li] = tess[op.ti];
        else if (op.type === 'ins') extras.push({ pos: op.li, char: tess[op.ti] });
      }
      var complete = outChars.every(function (ch) { return !!ch; }) && extras.length === 0;
      return { ok: complete, skipped: complete ? '' : 'align-incomplete', chars: outChars, extras: extras, text: outChars.join(''), mode: 'align', dist: al.dist };
    }
    if (tess.length === slices.length) return { ok: true, skipped: '', chars: tess.split(''), extras: [], text: tess, mode: 'positional' };
    return { ok: false, skipped: 'count-mismatch', chars: [], extras: [], text: tess, mode: 'mismatch', slices: slices.length, teacherChars: tess.length };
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
    if (state.customLang) return { lang: state.customLang.code, oem: c.oem != null ? c.oem : 1, gzip: false };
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
  function bytesToB64(u8) {
    var s = '', chunk = 0x8000;
    for (var i = 0; i < u8.length; i += chunk) s += String.fromCharCode.apply(null, u8.subarray(i, Math.min(u8.length, i + chunk)));
    return root.btoa(s);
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
      if (state.customLang && state.customLang.data) langMap[state.customLang.code + '.traineddata'] = bytesToB64(state.customLang.data);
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
          gzip: o.gzip !== false,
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
    if (state.customLang) {
      // 手动载入的 LSTM 黑盒模型：走本地离线资源包 + Blob Worker，把选中的 traineddata 注入 worker fetch 映射
      state.mode = 'manual-custom-lstm';
      p = createWorkerOffline();
    } else if (isFileProto()) {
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

  // 把 tesseract.js 的 data（含 blocks）提取成教师需要的文本/置信度/词框/行框/符号/逐字置信
  function extractTeacherData(data) {
    data = data || {};
    var text = data.text || '';
    var confidence = data.confidence != null ? data.confidence : 0;
    var words = [], lines = [], symbols = [];
    try {
      var blocks = data.blocks || [];
      for (var bi = 0; bi < blocks.length; bi++) {
        var paras = (blocks[bi] && blocks[bi].paragraphs) || [];
        for (var pi = 0; pi < paras.length; pi++) {
          var lns = (paras[pi] && paras[pi].lines) || [];
          for (var li = 0; li < lns.length; li++) {
            var ln = lns[li] || {};
            lines.push({ text: ln.text || '', confidence: ln.confidence != null ? ln.confidence : 0, bbox: ln.bbox || null });
            var ws = ln.words || [];
            for (var wi = 0; wi < ws.length; wi++) {
              var wd = ws[wi] || {};
              words.push({ text: wd.text || '', confidence: wd.confidence != null ? wd.confidence : 0, bbox: wd.bbox || null });
              var syms = wd.symbols || [];
              for (var si = 0; si < syms.length; si++) {
                var sy = syms[si] || {};
                symbols.push({ text: sy.text || '', confidence: sy.confidence != null ? sy.confidence : 0, bbox: sy.bbox || null });
              }
            }
          }
        }
      }
    } catch (e) {}
    var norm = normText(text);
    var confs = [];
    try {
      for (var k = 0; k < symbols.length; k++) {
        var cs = String(symbols[k].text || '').replace(/\s+/g, '');
        if (!cs) continue;
        var arr = Array.from(cs);
        for (var q = 0; q < arr.length; q++) confs.push(normConf(symbols[k].confidence));
      }
    } catch (e2) { confs = []; }
    var eff = confidence;
    if (confs.length && confs.length === norm.length) {
      var cs2 = 0; for (var kc = 0; kc < confs.length; kc++) cs2 += confs[kc];
      eff = Math.round(100 * cs2 / confs.length);
    }
    return { text: text, confidence: confidence, effectiveConfidence: eff, words: words, lines: lines, symbols: symbols, charConfs: confs.length === norm.length ? confs : null, normText: norm };
  }

  function recognize(source, opts) {
    var c = cfg(); opts = opts || {};
    var psm = opts.psm != null ? opts.psm : (c.psm != null ? c.psm : '7');
    return ensureWorker().then(function (w) {
      return w.setParameters({ tessedit_pageseg_mode: String(psm) }).catch(function () {}).then(function () {
        var p;
        try { p = w.recognize(source, {}, { text: true, blocks: true }); } catch (e) { p = w.recognize(source); }
        return Promise.resolve(p).catch(function () { return w.recognize(source); });
      });
    }).then(function (r) {
      var out = extractTeacherData((r && r.data) || {});
      return out;
    });
  }

  // 教师评估（只打分/只建议，绝不改写运行时识别结果）：
  // 返回教师逐片打分、行框校验、教师建议校正（suggestedChanges，仅作训练/审计记录）。
  function evaluateTeacher(imgData, payload) {
    payload = payload || {};
    if (state.busy) return Promise.resolve({ used: false, error: 'busy', suggestedChanges: [] });
    if (!imgData || !imgData.data) return Promise.resolve({ used: false, error: 'no-image', suggestedChanges: [] });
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
        var localText = String(payload.text == null ? '' : payload.text);
        var vote = { text: localText, changes: [], skipped: '' };
        try {
          vote = alignVote({ localText: localText, labels: payload.labels, slices: payload.picked, tessText: out.text, cfg: Object.assign({}, c0, { allowEmptyFallback: false }) });
        } catch (e) {}
        var ts = { scores: [], summary: { skipped: 'error' } };
        try {
          ts = teacherScore({ localText: localText, labels: payload.labels, slices: payload.picked || [], tessText: out.text, teacherConfidence: out.confidence, teacherCharConfs: out.charConfs, cfg: c0 });
        } catch (e) {}
        var bb = null;
        try {
          if (c0.bboxVerify !== false) bb = bboxVerify({ slices: payload.cells || payload.slices || [], words: out.words || [], lines: out.lines || [] });
        } catch (e) { bb = { ok: true, skipped: 'error', summary: '' }; }
        var res = {
          used: true, mode: state.mode, conf: out.effectiveConfidence != null ? out.effectiveConfidence : out.confidence, confRaw: out.confidence,
          text: localText,                        // 运行时文本保持不变（教师不改写识别结果）
          tessText: out.normText || normText(out.text),
          rawTessText: out.text || '',
          suggestedText: vote.text || localText,
          suggestedChanges: vote.changes || [],
          skipped: vote.skipped || '',
          teacherScores: ts.scores || [],
          teacherSummary: ts.summary || {},
          bbox: bb,
          words: out.words || [],
          lines: out.lines || []
        };
        state.last = res;
        return res;
      }).catch(function (e) {
        state.err = String((e && e.message) || e);
        return { used: false, error: state.err, text: payload.text || '', tessText: '', suggestedChanges: [], teacherScores: [], teacherSummary: {} };
      }).then(function (v) { state.busy = false; return v; }, function (e) { state.busy = false; throw e; });
    } catch (e) {
      state.busy = false;
      return Promise.resolve({ used: false, error: String((e && e.message) || e), text: (payload && payload.text) || '', suggestedChanges: [] });
    }
  }

  // 兼容旧调用名：返回教师建议（changes = suggestedChanges），不用于改写前端结果
  function refineFromImageData(imgData, payload) {
    return evaluateTeacher(imgData, payload).then(function (r) {
      if (r && r.used) { r.changes = r.suggestedChanges || []; }
      return r;
    });
  }

  // 手动载入/替换 LSTM 黑盒模型文件（.traineddata / .traineddata.gz）。只保存在当前页面内存，刷新后回到默认配置。
  function loadCustomModel(file) {
    if (!file) return Promise.reject(new Error('缺少 LSTM 模型文件'));
    var reader = (typeof file.arrayBuffer === 'function')
      ? file.arrayBuffer()
      : new Promise(function (res, rej) { var fr = new root.FileReader(); fr.onload = function () { res(fr.result); }; fr.onerror = function () { rej(new Error('读取模型文件失败')); }; fr.readAsArrayBuffer(file); });
    return reader.then(function (buf) {
      var u8 = new Uint8Array(buf || []);
      if (!u8.length) throw new Error('LSTM 模型文件为空');
      try { if (state.worker) state.worker.terminate(); } catch (e) {}
      if (state.workerUrl) { try { root.URL.revokeObjectURL(state.workerUrl); } catch (e2) {} state.workerUrl = ''; }
      state.worker = null; state.loading = null; state.ready = false; state.err = ''; state.last = null; state.busy = false;
      state.customLang = { code: 'sjs_custom', data: u8, name: file.name || 'custom.traineddata' };
      state.mode = 'manual-custom-lstm';
      return ensureWorker().then(function () {
        return { ok: true, name: state.customLang.name, bytes: u8.length, mode: state.mode };
      }).catch(function (e) {
        state.err = String((e && e.message) || e);
        state.worker = null; state.loading = null; state.ready = false;
        throw new Error('LSTM 模型载入失败：' + state.err);
      });
    });
  }
  function unloadCustomModel() {
    try { if (state.worker) state.worker.terminate(); } catch (e) {}
    if (state.workerUrl) { try { root.URL.revokeObjectURL(state.workerUrl); } catch (e2) {} state.workerUrl = ''; }
    state.worker = null; state.loading = null; state.ready = false; state.err = ''; state.busy = false; state.last = null; state.customLang = null; state.mode = '';
    return true;
  }

  var api = {
    version: '2.0',
    alg: 'teacher-score-align-vote-bbox-verify',
    role: 'teacher-training-only',
    supported: supported,
    enabled: enabled,
    shouldRun: shouldRun,
    recognize: recognize,
    evaluateTeacher: evaluateTeacher,
    refineFromImageData: refineFromImageData,
    loadCustomModel: loadCustomModel,
    unloadCustomModel: unloadCustomModel,
    reset: function () { unloadCustomModel(); },
    status: function () { return { version: '2.0', ready: state.ready, busy: state.busy, err: state.err, base: BASE, mode: state.mode, supported: supported(), enabled: enabled(), role: 'teacher-training-only', fileProto: isFileProto(), custom: !!state.customLang, customModel: state.customLang ? state.customLang.name : '' }; },
    // 纯算法（Node 自测/基准复用）
    normText: normText,
    normConf: normConf,
    alignOps: alignOps,
    alignVote: alignVote,
    rerankByTeacher: rerankByTeacher,
    teacherScore: teacherScore,
    bboxVerify: bboxVerify,
    teacherLabelPerSlice: teacherLabelPerSlice,
    extractTeacherData: extractTeacherData
  };
  root.__SJ_TESSERACT_AUX__ = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this));
