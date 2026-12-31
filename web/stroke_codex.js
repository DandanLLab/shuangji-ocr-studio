/* 霜迹笔画码表 v3 高清版：多语言量化笔画（SJS3 8bit/256 格，兼容旧 SJS1/SJS2）。
 * 语言/书写系统：简体中文、繁体中文、日文汉字、日文假名、韩文汉字、韩文谚文字母、注音符号、拉丁字母/数字、希腊字母、西里尔字母、其它符号。
 * 数据来源：MakeMeAHanzi / AnimCJK（Arphic Public License / LGPL-3.0）、hanzi-writer-data-youyin（上游数据许可）、DejaVuSans-Bold 骨架。
 * 全部笔画 RDP eps=3 简化 + 8bit 坐标量化（0..255，grid 256；每笔最多 16 点），运行时按语言+字符懒解码、按需渲染，不常驻大特征。
 * 提供：decode / get / render / similarity / languages（距离变换 + 投影轮廓，纯前端无依赖）。 */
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
  function languages(model){
    if (!model) return [];
    if (model.meta) return model.meta.map(x => ({ id: x.id, name: x.name, desc: x.desc, sources: x.sources, n: x.n }));
    return [{ id: 'default', name: '旧版笔画码表', desc: '', sources: [], n: model.n || 0 }];
  }
  window.__SJ_STROKE_CODEX__ = { decode, get: strokesOf, render: render, similarity: similarity, languages, resolve: resolve, version: '3.0' };
})();
