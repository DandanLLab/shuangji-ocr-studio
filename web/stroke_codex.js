/* 霜迹笔画码表 v3.1 细化高清版：多语言量化笔画（SJS3 8bit/256 格，RDP eps=1.2 + 轨迹步长≤22/1024 加密 + 每笔最多 32 点；兼容旧 SJS1/SJS2/SJS3.0）。
 * 语言/书写系统：简体中文、繁体中文、日文汉字、日文假名、韩文汉字、韩文谚文字母、注音符号、拉丁字母/数字、希腊字母、西里尔字母、其它符号。
 * 数据来源：MakeMeAHanzi / AnimCJK（Arphic Public License / LGPL-3.0）、hanzi-writer-data-youyin（上游数据许可）、DejaVuSans-Bold 骨架。
 * 全部笔画 RDP eps=1.2 细化 + 轨迹步长≤22/1024 插值加密 + 8bit 坐标量化（0..255，grid 256；每笔最多 32 点），运行时按语言+字符懒解码、按需渲染，不常驻大特征。
 * 提供：decode / get / render / trajectory / inputTrajectory / similarity / languages（细化笔画轨迹 + 距离变换 + 投影轮廓，纯前端无依赖）。 */
(function(){
  'use strict';
  function b64Bytes(b64){ const bin = atob(b64); const n = bin.length; const out = new Uint8Array(n); for (let i = 0; i < n; i++) out[i] = bin.charCodeAt(i); return out; }
  function parseBlock(body){
    const n = body.length;
    const chars = Array.from(body._chars || '');
    const offsets = new Int32Array(n + 1); let p = 0;
    for (let i = 0; i < n; i++){
      offsets[i] = p;
      const ns = body[p++] || 0;
      for (let s = 0; s < ns; s++){ const np = body[p++] || 0; p += np * 2; }
    }
    offsets[n] = p;
    const index = Object.create(null); for (let i = 0; i < n; i++) index[chars[i]] = i;
    return { chars, index, offsets, body, n };
  }
  function decodeSingleSJS1(bin, header, body){
    const chars = Array.from(header.chars || ''); const n = chars.length;
    const offsets = new Int32Array(n + 1); let p = 0;
    for (let i = 0; i < n; i++){
      offsets[i] = p;
      const ns = body[p++] || 0;
      for (let s = 0; s < ns; s++){ const np = body[p++] || 0; p += np * 2; }
    }
    offsets[n] = p;
    const index = Object.create(null); for (let i = 0; i < n; i++) index[chars[i]] = i;
    const m = { chars, index, offsets, body, n };
    return { format: 'snow-stroke-codex', version: '1.0', header, models: { 'default': m }, order: ['default'], defaultLang: 'default',
             chars, index, offsets, body, n, legacy: true };
  }
  function decode(b64){
    const bin = b64Bytes(b64);
    if (bin[0] !== 0x53 || bin[1] !== 0x4a || bin[2] !== 0x53 || (bin[3] !== 0x31 && bin[3] !== 0x32 && bin[3] !== 0x33)) throw new Error('不是有效的笔画码表');
    const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
    const hlen = dv.getUint32(4, true);
    const header = JSON.parse(new TextDecoder('utf-8').decode(bin.subarray(8, 8 + hlen)));
    const base = 8 + hlen;
    if (bin[3] === 0x31) return decodeSingleSJS1(bin, header, bin.subarray(base));
    // SJS2 与 SJS3 的块结构一致（ns,np,x,y 字节流）；SJS3 仅把 x/y 从 6bit 扩到 8bit、每笔最多 16 点。
    const models = {}; const order = []; const meta = [];
    for (const hl of (header.languages || [])){
      const sub = bin.subarray(base + (hl.offset || 0), base + (hl.offset || 0) + (hl.bytes || 0));
      sub._chars = hl.chars || '';
      // parseBlock 读取 sub._chars 长度的字符表；与 body 分离存储避免重复复制
      const chars = Array.from(hl.chars || ''); const n = chars.length;
      const offsets = new Int32Array(n + 1); let p = 0;
      for (let i = 0; i < n; i++){
        offsets[i] = p;
        const ns = sub[p++] || 0;
        for (let s = 0; s < ns; s++){ const np = sub[p++] || 0; p += np * 2; }
      }
      offsets[n] = p;
      const index = Object.create(null); for (let i = 0; i < n; i++) index[chars[i]] = i;
      models[hl.id] = { chars, index, offsets, body: sub, n };
      order.push(hl.id);
      meta.push({ id: hl.id, name: hl.name || hl.id, desc: hl.desc || '', sources: hl.sources || [], n });
    }
    const defId = models['zh-Hans'] ? 'zh-Hans' : order[0];
    const def = defId ? models[defId] : { chars: [], index: Object.create(null), offsets: new Int32Array(1), body: new Uint8Array(0), n: 0 };
    return { format: 'snow-stroke-codex', version: header.version || '2.0', header, models, order, meta, defaultLang: defId,
             chars: def.chars, index: def.index, offsets: def.offsets, body: def.body, n: def.n, legacy: false };
  }
  function resolve(model, ch, lang){
    if (!model) return null;
    if (model.legacy) return (model.index[ch] != null) ? { id: 'default', m: model, idx: model.index[ch] } : null;
    if (lang){
      const m = model.models[lang];
      if (m && m.index[ch] != null) return { id: lang, m, idx: m.index[ch] };
    }
    for (const id of model.order){ const m = model.models[id]; if (m && m.index[ch] != null) return { id, m, idx: m.index[ch] }; }
    return null;
  }
  const cache = Object.create(null);
  function strokesOf(model, ch, lang){
    const hit = resolve(model, ch, lang); if (!hit) return null;
    const { id, m, idx } = hit;
    const ck = id + '#' + idx;
    if (cache[ck] && cache[ck].body === m.body) return cache[ck].strokes;
    const { body, offsets } = m; let p = offsets[idx];
    const ns = body[p++] || 0; const out = [];
    for (let s = 0; s < ns; s++){
      const np = body[p++] || 0; const st = [];
      for (let i = 0; i < np; i++){ st.push([body[p], body[p + 1]]); p += 2; }
      out.push(st);
    }
    cache[ck] = { body: m.body, strokes: out };
    return out;
  }
  // 渲染为 grid×grid 的二值笔画图（0/1），>0 表示笔画经过
  function render(model, ch, grid, lang){
    const G = grid || 20; const strokes = strokesOf(model, ch, lang); if (!strokes) return null;
    // 与输入特征一致：先取笔画包围盒，再等比缩放并居中到 G×G（留 2 格边距）
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, any = false;
    for (const st of strokes) for (const p of st){ any = true; if (p[0] < minX) minX = p[0]; if (p[0] > maxX) maxX = p[0]; if (p[1] < minY) minY = p[1]; if (p[1] > maxY) maxY = p[1]; }
    if (!any) return null;
    const bw = Math.max(1, maxX - minX), bh = Math.max(1, maxY - minY);
    const sc = Math.min((G - 4) / bw, (G - 4) / bh);
    const ox = (G - bw * sc) / 2, oy = (G - bh * sc) / 2;
    const out = new Uint8Array(G * G);
    const plot = (x, y) => { const ix = Math.max(0, Math.min(G - 1, Math.floor((x - minX) * sc + ox))), iy = Math.max(0, Math.min(G - 1, Math.floor((y - minY) * sc + oy))); out[iy * G + ix] = 1; };
    for (const st of strokes){
      if (!st.length) continue;
      if (st.length === 1){ plot(st[0][0], st[0][1]); continue; }
      for (let i = 1; i < st.length; i++){
        const x0 = st[i - 1][0], y0 = st[i - 1][1], x1 = st[i][0], y1 = st[i][1];
        const dx = x1 - x0, dy = y1 - y0; const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) * sc * 1.5));
        for (let k = 0; k <= steps; k++) plot(x0 + dx * k / steps, y0 + dy * k / steps);
      }
    }
    return out;
  }
  // 20×20 Zhang-Suen 细化：把输入墨迹压成 1 像素骨架，笔画粗细差异不再干扰笔画码表比对
  function thin20(bin, G){
    let changed = true, guard = 0;
    while (changed && guard++ < 20){
      changed = false;
      for (let step = 0; step < 2; step++){
        const rm = [];
        for (let y = 1; y < G - 1; y++) for (let x = 1; x < G - 1; x++){
          if (!bin[y * G + x]) continue;
          const p2 = bin[(y - 1) * G + x], p3 = bin[(y - 1) * G + x + 1], p4 = bin[y * G + x + 1], p5 = bin[(y + 1) * G + x + 1];
          const p6 = bin[(y + 1) * G + x], p7 = bin[(y + 1) * G + x - 1], p8 = bin[y * G + x - 1], p9 = bin[(y - 1) * G + x - 1];
          const B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9; if (B < 2 || B > 6) continue;
          const A = (!p2 && p3 ? 1 : 0) + (!p3 && p4 ? 1 : 0) + (!p4 && p5 ? 1 : 0) + (!p5 && p6 ? 1 : 0) + (!p6 && p7 ? 1 : 0) + (!p7 && p8 ? 1 : 0) + (!p8 && p9 ? 1 : 0) + (!p9 && p2 ? 1 : 0);
          if (A !== 1) continue;
          if (step === 0){ if (p2 * p4 * p6 || p4 * p6 * p8) continue; }
          else { if (p2 * p4 * p8 || p2 * p6 * p8) continue; }
          rm.push(y * G + x);
        }
        if (rm.length){ changed = true; for (const i of rm) bin[i] = 0; }
      }
    }
    return bin;
  }
  // 输入 20×20 归一化灰度特征：阈值化后细化成骨架点，供距离变换比对
  function inputPoints(feature, G){
    let mx = 0; for (let i = 0; i < G * G; i++) if (feature[i] > mx) mx = feature[i];
    const th = Math.max(0.06, mx * 0.22);
    const bin = new Uint8Array(G * G); const wt = new Float32Array(G * G);
    for (let i = 0; i < G * G; i++){ if (feature[i] >= th){ bin[i] = 1; wt[i] = feature[i]; } }
    thin20(bin, G);
    const pts = [];
    for (let i = 0; i < G * G; i++) if (bin[i]){ const x = i % G, y = (i / G) | 0; pts.push(x + 0.5, y + 0.5, Math.max(0.15, wt[i])); }
    if (!pts.length) for (let i = 0; i < G * G; i++) if (feature[i] >= th){ const x = i % G, y = (i / G) | 0; pts.push(x + 0.5, y + 0.5, feature[i]); }
    return pts;
  }
  // 轨迹几何指纹（与后端 backend/stroke_trajectory.py 的 stroke_geometry 完全同口径）：
  // 宽高比 + 逐笔中心位置（上下左右）+ 逐笔长度（保持笔画顺序）+ 总轨迹相对长度。
  // 只依赖笔画自身包围盒归一化，抗平移/缩放/网格差异，专门区分形近字的「位置、宽高、长短」差异。
  function polyLen(st){ let t = 0; for (let i = 1; i < st.length; i++) t += Math.hypot(st[i][0] - st[i - 1][0], st[i][1] - st[i - 1][1]); return t; }
  function strokeGeometry(strokes){
    const clean = (strokes || []).filter(st => st && st.length).map(st => st.map(p => [+p[0], +p[1]]));
    if (!clean.length) return null;
    let minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
    for (const st of clean) for (const p of st){ if (p[0] < minX) minX = p[0]; if (p[0] > maxX) maxX = p[0]; if (p[1] < minY) minY = p[1]; if (p[1] > maxY) maxY = p[1]; }
    const w = Math.max(1e-6, maxX - minX), h = Math.max(1e-6, maxY - minY), diag = Math.hypot(w, h);
    const lens = clean.map(polyLen); const maxLen = Math.max(...lens, 1e-9) || 1; const total = lens.reduce((a, b) => a + b, 0) || 1;
    const desc = clean.map((st, i) => { let sx = 0, sy = 0; for (const p of st){ sx += p[0]; sy += p[1]; } const cx = sx / st.length, cy = sy / st.length; return { cx: (cx - minX) / w, cy: (cy - minY) / h, len: lens[i] / maxLen, len_share: lens[i] / total }; });
    const lenSorted = lens.map(l => l / maxLen).sort((a, b) => a - b);
    return { n: clean.length, aspect: w / h, total_rel: total / Math.max(1e-6, diag), strokes: desc, lenSorted };
  }
  function strokeGeometrySimilarity(g1, g2){
    if (!g1 || !g2) return 0;
    const n1 = g1.n, n2 = g2.n;
    const countSim = n1 === n2 ? 1 : Math.max(0, 1 - Math.abs(n1 - n2) / Math.max(1, Math.max(n1, n2)));
    const a1 = Math.max(1e-3, Math.min(1e3, g1.aspect)), a2 = Math.max(1e-3, Math.min(1e3, g2.aspect));
    const aspectSim = Math.exp(-Math.min(3, Math.abs(Math.log(a1 / a2))));
    const totalSim = Math.min(g1.total_rel, g2.total_rel) / Math.max(1e-9, Math.max(g1.total_rel, g2.total_rel));
    const s1 = g1.strokes, s2 = g2.strokes; const m = Math.min(s1.length, s2.length);
    let strokeSim = 0;
    if (m > 0){
      let posMean = 0, lenOrder = 0, lenSet = 0;
      for (let i = 0; i < m; i++){
        const a = s1[i], b = s2[i]; const d = Math.hypot(a.cx - b.cx, a.cy - b.cy);
        posMean += Math.exp(-d / 0.22);
        lenOrder += Math.min(a.len, b.len) / Math.max(1e-9, Math.max(a.len, b.len));
      }
      posMean /= m; lenOrder /= m;
      const mm = Math.min(g1.lenSorted.length, g2.lenSorted.length);
      for (let i = 0; i < mm; i++) lenSet += Math.min(g1.lenSorted[i], g2.lenSorted[i]) / Math.max(1e-9, Math.max(g1.lenSorted[i], g2.lenSorted[i]));
      lenSet = mm ? lenSet / mm : 0;
      const cover = m / Math.max(1, Math.max(n1, n2));
      strokeSim = cover * (0.50 * posMean + 0.36 * lenOrder + 0.14 * lenSet);
    }
    return Math.max(0, Math.min(1, 0.18 * countSim + 0.20 * aspectSim + 0.16 * totalSim + 0.46 * strokeSim));
  }
  // 任意笔画轨迹渲染到 G×G（bbox 等比缩放居中，留 2 格边距；与 render(model,ch) 同口径）
  function renderStrokeList(strokes, grid){
    const G = grid || 20; const clean = (strokes || []).filter(st => st && st.length); if (!clean.length) return null;
    let minX = 1e18, maxX = -1e18, minY = 1e18, maxY = -1e18;
    for (const st of clean) for (const p of st){ if (p[0] < minX) minX = p[0]; if (p[0] > maxX) maxX = p[0]; if (p[1] < minY) minY = p[1]; if (p[1] > maxY) maxY = p[1]; }
    const bw = Math.max(1, maxX - minX), bh = Math.max(1, maxY - minY);
    const sc = Math.min((G - 4) / bw, (G - 4) / bh), ox = (G - bw * sc) / 2, oy = (G - bh * sc) / 2;
    const out = new Uint8Array(G * G);
    const plot = (x, y) => { const ix = Math.max(0, Math.min(G - 1, Math.floor((x - minX) * sc + ox))), iy = Math.max(0, Math.min(G - 1, Math.floor((y - minY) * sc + oy))); out[iy * G + ix] = 1; };
    for (const st of clean){
      if (st.length === 1){ plot(st[0][0], st[0][1]); continue; }
      for (let i = 1; i < st.length; i++){
        const x0 = st[i - 1][0], y0 = st[i - 1][1], x1 = st[i][0], y1 = st[i][1]; const dx = x1 - x0, dy = y1 - y0;
        const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) * sc * 1.5));
        for (let k = 0; k <= steps; k++) plot(x0 + dx * k / steps, y0 + dy * k / steps);
      }
    }
    return out;
  }
  // 纯形状相似度（骨架距离对称 + 投影轮廓），用于任意轨迹两两比对
  function maskShapeSimilarity(cmask, imask, G){
    if (!cmask || !imask) return 0;
    const g = G || 20; const cpts = []; for (let y = 0; y < g; y++) for (let x = 0; x < g; x++) if (cmask[y * g + x]) cpts.push(x + 0.5, y + 0.5);
    const feat = new Float32Array(g * g); for (let i = 0; i < g * g; i++) feat[i] = imask[i] ? 1 : 0;
    const ipts = inputPoints(feat, g); if (!cpts.length || !ipts.length) return 0;
    let s1 = 0, wsum = 0;
    for (let i = 0; i < ipts.length; i += 3){ let dmin = 1e9; for (let j = 0; j < cpts.length; j += 2){ const d = (ipts[i] - cpts[j]) ** 2 + (ipts[i + 1] - cpts[j + 1]) ** 2; if (d < dmin) dmin = d; } s1 += Math.exp(-Math.sqrt(dmin) / 2.2) * ipts[i + 2]; wsum += ipts[i + 2]; }
    s1 = wsum ? s1 / wsum : 0;
    let s2 = 0; for (let j = 0; j < cpts.length; j += 2){ let dmin = 1e9; for (let i = 0; i < ipts.length; i += 3){ const d = (ipts[i] - cpts[j]) ** 2 + (ipts[i + 1] - cpts[j + 1]) ** 2; if (d < dmin) dmin = d; } s2 += Math.exp(-Math.sqrt(dmin) / 2.2); }
    s2 = cpts.length ? s2 / cpts.length : 0;
    const ph = new Float32Array(g), pv = new Float32Array(g), chh = new Float32Array(g), cv = new Float32Array(g);
    for (let y = 0; y < g; y++) for (let x = 0; x < g; x++){ const v = feat[y * g + x]; ph[y] += v; pv[x] += v; if (cmask[y * g + x]){ chh[y] += 1; cv[x] += 1; } }
    const cos = (a, b) => { let d = 0, na = 0, nb = 0; for (let i = 0; i < g; i++){ d += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; } return d / ((Math.sqrt(na) * Math.sqrt(nb)) || 1); };
    const proj = (cos(ph, chh) + cos(pv, cv)) / 2;
    // 几何补充项（与后端 similarity_with_points 同口径）：宽高比 + 相对质心位置 + 骨架轨迹长度/密度
    let geo = 0.5;
    try {
      const geoOf = (xs, ys) => { if (!xs.length) return null; let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, sx = 0, sy = 0; for (let i = 0; i < xs.length; i++){ const x = xs[i], y = ys[i]; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; sx += x; sy += y; } const w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0); return { aspect: w / h, cx: (sx / xs.length - x0) / w, cy: (sy / ys.length - y0) / h, lenRel: xs.length / Math.max(1, Math.hypot(w, h)) }; };
      const cxs = [], cys = []; for (let j = 0; j < cpts.length; j += 2){ cxs.push(cpts[j]); cys.push(cpts[j + 1]); }
      const ixs = [], iys = []; for (let i = 0; i < ipts.length; i += 3){ ixs.push(ipts[i]); iys.push(ipts[i + 1]); }
      const cg = geoOf(cxs, cys), ig = geoOf(ixs, iys);
      if (cg && ig){
        const ar = Math.exp(-Math.min(2.5, Math.abs(Math.log(Math.max(1e-3, Math.min(1e3, cg.aspect)) / Math.max(1e-3, Math.min(1e3, ig.aspect))))));
        const ps = Math.exp(-Math.hypot(cg.cx - ig.cx, cg.cy - ig.cy) / 0.28);
        const ls = Math.min(cg.lenRel, ig.lenRel) / Math.max(1e-6, Math.max(cg.lenRel, ig.lenRel));
        geo = 0.34 * ar + 0.36 * ps + 0.30 * ls;
      }
    } catch (e) { geo = 0.5; }
    return Math.max(0, 0.31 * s1 + 0.31 * s2 + 0.24 * proj + 0.14 * geo);
  }
  // ---------------------------------------------------------------------------
  // 笔锋 / 粗细（笔宽像素、起收笔锋、顿笔峰值、粗细变化率、轨迹密度）——与后端 stroke_trajectory.py 同口径
  // 归一化：坐标自身包围盒最大边为 1，笔宽占包围盒最大边百分比；参考画像由 64×64 墨迹 EDT÷52×100 得到。
  // 输入轨迹点支持 [x,y] 或 [x,y,width]（width 与 x/y 同坐标单位；给出即可直接提取像素笔宽与笔锋曲线）。
  // ---------------------------------------------------------------------------
  function _bpct(a, b){ return Math.max(0, 1 - Math.min(1, Math.abs(a - b) / 100)); }
  function referenceBrush(ch){
    try {
      const d = window.__SJ_STROKE_BRUSH_DATA__; const p = d && d.profiles && d.profiles[ch];
      if (!p || p.length < 5) return null;
      return { widthPct: p[0], cvPct: p[1], tipPct: p[2], peakPct: p[3], densityPct: p[4],
               strokes: p[5], stroke_widths_pct: p[6] || null, corner_pct: p[7] != null ? p[7] : null,
               detached_pct: p[8] != null ? p[8] : null, source: 'reference' };
    } catch (e) { return null; }
  }
  function brushProfileOf(strokes, opts){
    if (!strokes || !strokes.length) return null;
    if (opts && opts.brush && typeof opts.brush === 'object') return opts.brush;
    const clean = strokes.filter(st => st && st.length);
    if (!clean.length) return null;
    let minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
    const ws = [];
    for (const st of clean) for (const p of st){
      const x = +p[0], y = +p[1];
      if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (p.length >= 3 && isFinite(+p[2]) && +p[2] > 0) ws.push(+p[2]);
    }
    const span = Math.max(1e-6, maxX - minX, maxY - minY);
    if (!ws.length) return null; // 没有笔宽信息时交给形状+几何，不硬造
    const wPct = ws.map(w => w / span * 100);
    const mean = wPct.reduce((a, b) => a + b, 0) / wPct.length;
    if (!(mean > 0)) return null;
    const sd = Math.sqrt(wPct.reduce((a, b) => a + (b - mean) * (b - mean), 0) / wPct.length);
    const sorted = wPct.slice().sort((a, b) => a - b); const p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
    // 起收笔笔锋：每笔首/尾点宽度均值 ÷ 全笔均宽
    let epSum = 0, epN = 0;
    for (const st of clean){
      if (st.length < 2) continue;
      const a = st[0], b = st[st.length - 1];
      if (a.length >= 3 && +a[2] > 0){ epSum += +a[2] / span * 100; epN++; }
      if (b.length >= 3 && +b[2] > 0){ epSum += +b[2] / span * 100; epN++; }
    }
    const tip = epN ? (epSum / epN) / mean : 1;
    let totalLen = 0; for (const st of clean) totalLen += polyLen(st);
    const density = totalLen / span * 100;
    // 每一笔每一画的粗细（各笔均宽/整字均宽×100，降序前 8）与棱角/转折锐度
    const sws = [];
    const turns = [];
    for (const st of clean){
      let wsSum = 0, wn = 0;
      for (const p of st){ if (p.length >= 3 && +p[2] > 0){ wsSum += +p[2]; wn++; } }
      if (wn) sws.push((wsSum / wn) / span * 100 / mean * 100);
      for (let i = 1; i < st.length - 1; i++){
        const v1x = +st[i][0] - +st[i - 1][0], v1y = +st[i][1] - +st[i - 1][1];
        const v2x = +st[i + 1][0] - +st[i][0], v2y = +st[i + 1][1] - +st[i][1];
        const n1 = Math.hypot(v1x, v1y), n2 = Math.hypot(v2x, v2y);
        if (n1 < 1e-6 || n2 < 1e-6) continue;
        const cs = Math.max(-1, Math.min(1, (v1x * v2x + v1y * v2y) / (n1 * n2)));
        turns.push(Math.acos(cs) * 180 / Math.PI);
      }
    }
    const cornerPct = turns.length ? +(100 * turns.filter(t => t >= 45).length / turns.length).toFixed(2) : 0;
    const out = { widthPct: +mean.toFixed(2), cvPct: +Math.min(150, sd / mean * 100).toFixed(2),
             tipPct: +Math.min(165, Math.max(35, tip * 100)).toFixed(2),
             peakPct: +Math.min(250, p95 / mean * 100).toFixed(2), densityPct: +density.toFixed(2),
             strokes: clean.length, corner_pct: cornerPct, source: 'input' };
    if (sws.length) out.stroke_widths_pct = sws.sort((a, b) => b - a).slice(0, 8).map(v => +Math.min(250, Math.max(15, v)).toFixed(2));
    return out;
  }
  // 从 G×G 墨迹掩码直接提取笔锋画像（欧氏距离变换 + 细化骨架，归一化到字形包围盒百分比；与参考画像同口径）
  function brushProfileFromMask(mask, G){
    if (!mask) return null;
    const g = G || 20; const ink = []; let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    for (let y = 0; y < g; y++) for (let x = 0; x < g; x++) if (mask[y * g + x]){ ink.push([x, y]); if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y; }
    if (ink.length < 2) return null;
    const span = Math.max(1e-6, maxX - minX + 1, maxY - minY + 1);
    // 背景距离（含画布外扩 2 格的边界，使边缘笔画的笔宽不被画布边截断）
    const bg = []; for (let y = -2; y < g + 2; y++) for (let x = -2; x < g + 2; x++) if (x < 0 || y < 0 || x >= g || y >= g || !mask[y * g + x]) bg.push([x, y]);
    if (!bg.length) return null;
    const dist = new Float32Array(g * g);
    for (const [x, y] of ink){ let dmin = 1e9; for (let k = 0; k < bg.length; k++){ const dx = x - bg[k][0], dy = y - bg[k][1]; const d = dx * dx + dy * dy; if (d < dmin) dmin = d; } dist[y * g + x] = Math.sqrt(dmin); }
    // 骨架（与 inputPoints 同口径）：用于笔宽采样、端点笔锋、轨迹密度
    const bin = new Uint8Array(g * g); for (const [x, y] of ink) bin[y * g + x] = 1; thin20(bin, g);
    const spts = []; for (let y = 0; y < g; y++) for (let x = 0; x < g; x++) if (bin[y * g + x]) spts.push([x, y]);
    if (!spts.length) return null;
    const ws = spts.map(([x, y]) => Math.max(0.5, 2 * dist[y * g + x] - 1));
    const mean = ws.reduce((a, b) => a + b, 0) / ws.length; if (!(mean > 0)) return null;
    const sd = Math.sqrt(ws.reduce((a, b) => a + (b - mean) * (b - mean), 0) / ws.length);
    const sorted = ws.slice().sort((a, b) => a - b); const p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
    // 端点（8 邻域仅 1 邻居）局部笔宽 / 全笔均宽 = 起收笔笔锋
    let epSum = 0, epN = 0;
    for (const [x, y] of spts){ let nb = 0; for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++){ if (!dx && !dy) continue; const xx = x + dx, yy = y + dy; if (xx >= 0 && yy >= 0 && xx < g && yy < g && bin[yy * g + xx]) nb++; } if (nb <= 1){ epSum += Math.max(0.5, 2 * dist[y * g + x] - 1); epN++; } }
    const tip = epN ? (epSum / epN) / mean : 1;
    const scale = 100 / span; // 笔宽 px ÷ 字形跨度 × 100，与参考画像 52px 内区归一化同口径
    return { widthPct: +(mean * scale).toFixed(2), cvPct: +Math.min(150, sd / mean * 100).toFixed(2),
             tipPct: +Math.min(165, Math.max(35, tip * 100)).toFixed(2),
             peakPct: +Math.min(250, p95 / mean * 100).toFixed(2),
             densityPct: +(spts.length * scale).toFixed(2), source: 'mask' };
  }
  function brushSimilarity(a, b){
    if (!a || !b) return 0;
    const wa = Math.max(0.5, +a.widthPct || 0), wb = Math.max(0.5, +b.widthPct || 0);
    const widthSim = Math.exp(-Math.min(3, Math.abs(Math.log(wa / wb))));
    const cvSim = Math.max(0, 1 - Math.min(1, Math.abs((+a.cvPct || 0) - (+b.cvPct || 0)) / 80));
    const tipSim = Math.max(0, 1 - Math.min(1, Math.abs((+a.tipPct || 100) - (+b.tipPct || 100)) / 80));
    const peakSim = Math.max(0, 1 - Math.min(1, Math.abs((+a.peakPct || 100) - (+b.peakPct || 100)) / 100));
    const da = Math.max(1, +a.densityPct || 0), db = Math.max(1, +b.densityPct || 0);
    const denSim = Math.min(da, db) / Math.max(da, db);
    const base = 0.34 * widthSim + 0.18 * cvSim + 0.18 * tipSim + 0.12 * peakSim + 0.18 * denSim;
    let extra = 0, avail = 0;
    const ga = a.stroke_widths_pct || a.strokeWidthsPct || (a.widths ? a.widths : null), gb = b.stroke_widths_pct || b.strokeWidthsPct || (b.widths ? b.widths : null);
    if (Array.isArray(ga) && ga.length && Array.isArray(gb) && gb.length){
      const m = Math.min(ga.length, gb.length); let diff = 0;
      for (let i = 0; i < m; i++) diff += Math.abs(Math.max(1, +ga[i]) - Math.max(1, +gb[i]));
      const cover = m / Math.max(ga.length, gb.length);
      extra += 0.08 * Math.max(0, 1 - Math.min(1, (diff / m) / 80)) * cover; avail += 0.08;
    }
    const ca = a.corner_pct != null ? +a.corner_pct : null, cb = b.corner_pct != null ? +b.corner_pct : null;
    if (ca != null && cb != null && !isNaN(ca) && !isNaN(cb)){ extra += 0.04 * Math.max(0, 1 - Math.min(1, Math.abs(ca - cb) / 60)); avail += 0.04; }
    const da2 = a.detached_pct != null ? +a.detached_pct : null, db2 = b.detached_pct != null ? +b.detached_pct : null;
    if (da2 != null && db2 != null && !isNaN(da2) && !isNaN(db2)){ extra += 0.03 * Math.max(0, 1 - Math.min(1, Math.abs(da2 - db2) / 60)); avail += 0.03; }
    if (avail > 0) return Math.max(0, Math.min(1, base * (1 - avail) + extra));
    return Math.max(0, Math.min(1, base));
  }
  // 前端直接吃轨迹：inputStrokes（任意网格/坐标/像素宽、无需先转图片）↔ 码表候选字
  // 形状 + 几何（上下左右位置/宽高/笔画长短）+ 笔锋（像素笔宽/起收笔锋/顿笔粗细变化）三路并重
  function trajectorySimilarity(inputStrokes, model, ch, grid, lang, opts){
    const G = grid || 20; const cs = strokesOf(model, ch, lang); if (!cs) return { score: 0, shapeSim: 0, geoSim: 0, brushSim: 0 };
    const cmask = render(model, ch, G, lang); const imask = renderStrokeList(inputStrokes, G);
    const shapeSim = maskShapeSimilarity(cmask, imask, G);
    const geoSim = strokeGeometrySimilarity(strokeGeometry(inputStrokes), strokeGeometry(cs));
    let brushSim = 0, ib = null;
    try { ib = (opts && opts.brush) || brushProfileOf(inputStrokes, opts); const rb = referenceBrush(ch); if (ib && rb){ brushSim = brushSimilarity(ib, rb); } } catch (e) { brushSim = 0; }
    const score = brushSim > 0 ? Math.max(0, 0.56 * shapeSim + 0.34 * geoSim + 0.10 * brushSim) : Math.max(0, 0.62 * shapeSim + 0.38 * geoSim);
    return { score, shapeSim, geoSim, brushSim, hasBrush: !!ib };
  }
  function similarity(model, ch, feature, G, lang){
    const g = G || 20; const mask = render(model, ch, g, lang); if (!mask) return 0;
    const cpts = []; for (let y = 0; y < g; y++) for (let x = 0; x < g; x++) if (mask[y * g + x]) cpts.push(x + 0.5, y + 0.5);
    const ipts = inputPoints(feature, g); if (!cpts.length || !ipts.length) return 0;
    // 候选笔画点 → 最近输入墨迹点的距离（双向对称，抵抗噪点与粗细变化）
    let s1 = 0, wsum = 0;
    for (let i = 0; i < ipts.length; i += 3){
      let dmin = 1e9;
      for (let j = 0; j < cpts.length; j += 2){ const d = (ipts[i] - cpts[j]) ** 2 + (ipts[i + 1] - cpts[j + 1]) ** 2; if (d < dmin) dmin = d; }
      s1 += Math.exp(-Math.sqrt(dmin) / 2.2) * ipts[i + 2]; wsum += ipts[i + 2];
    }
    s1 = wsum ? s1 / wsum : 0;
    let s2 = 0;
    for (let j = 0; j < cpts.length; j += 2){
      let dmin = 1e9;
      for (let i = 0; i < ipts.length; i += 3){ const d = (ipts[i] - cpts[j]) ** 2 + (ipts[i + 1] - cpts[j + 1]) ** 2; if (d < dmin) dmin = d; }
      s2 += Math.exp(-Math.sqrt(dmin) / 2.2);
    }
    s2 = cpts.length ? s2 / cpts.length : 0;
    // 水平/垂直投影轮廓（各 20 格）余弦，补充“长短对齐”的整体结构
    const ph = new Float32Array(g), pv = new Float32Array(g), chh = new Float32Array(g), cv = new Float32Array(g);
    for (let y = 0; y < g; y++) for (let x = 0; x < g; x++){
      const v = feature[y * g + x]; ph[y] += v; pv[x] += v;
      if (mask[y * g + x]){ chh[y] += 1; cv[x] += 1; }
    }
    const cos = (a, b) => { let d = 0, na = 0, nb = 0; for (let i = 0; i < g; i++){ d += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; } return d / ((Math.sqrt(na) * Math.sqrt(nb)) || 1); };
    const proj = (cos(ph, chh) + cos(pv, cv)) / 2;
    return Math.max(0, 0.36 * s1 + 0.36 * s2 + 0.28 * proj);
  }
  // 候选字笔画轨迹（已细化的多段折线，按 G×G 归一化）——前端可直接把轨迹证据交给大模型/调试面板
  function trajectory(model, ch, grid, lang){
    const G = grid || 20; const strokes = strokesOf(model, ch, lang); if (!strokes) return null;
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, any = false;
    for (const st of strokes) for (const p of st){ any = true; if (p[0] < minX) minX = p[0]; if (p[0] > maxX) maxX = p[0]; if (p[1] < minY) minY = p[1]; if (p[1] > maxY) maxY = p[1]; }
    if (!any) return null;
    const bw = Math.max(1, maxX - minX), bh = Math.max(1, maxY - minY);
    const sc = Math.min((G - 4) / bw, (G - 4) / bh);
    const ox = (G - bw * sc) / 2, oy = (G - bh * sc) / 2;
    const out = strokes.map(st => st.map(p => [+((p[0] - minX) * sc + ox).toFixed(3), +((p[1] - minY) * sc + oy).toFixed(3)]));
    return { grid: G, strokeCount: out.length, pointCount: out.reduce((a, s) => a + s.length, 0), strokes: out };
  }
  // 输入特征 → 细化骨架轨迹点（与 similarity 的 inputPoints 同口径），供直接把轨迹交给模型/可视化
  function inputTrajectory(feature, grid){
    const G = grid || 20; const ipts = inputPoints(feature, G); const pts = [];
    for (let i = 0; i < ipts.length; i += 3) pts.push([+ipts[i].toFixed(3), +ipts[i + 1].toFixed(3), +ipts[i + 2].toFixed(3)]);
    return { grid: G, pointCount: pts.length, points: pts };
  }
  function languages(model){
    if (!model) return [];
    if (model.meta) return model.meta.map(x => ({ id: x.id, name: x.name, desc: x.desc, sources: x.sources, n: x.n }));
    return [{ id: 'default', name: '旧版笔画码表', desc: '', sources: [], n: model.n || 0 }];
  }
  window.__SJ_STROKE_CODEX__ = { decode, get: strokesOf, render: render, renderStrokeList: renderStrokeList, trajectory: trajectory, inputTrajectory: inputTrajectory, similarity: similarity, trajectorySimilarity: trajectorySimilarity, strokeGeometry: strokeGeometry, strokeGeometrySimilarity: strokeGeometrySimilarity, brushProfileOf, brushProfileFromMask, brushSimilarity, referenceBrush, languages, resolve: resolve, version: '3.1' };
})();
