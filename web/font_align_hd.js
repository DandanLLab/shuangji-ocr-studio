/* 高清字体×笔画对齐基准（32×32 骨架 · 12 开源字体家族 · Unicode 码点索引 · gzip 懒解码） */
(function(){
  'use strict';
  const N = 32, BITS = N * N, BYTES = BITS / 8;
  function b64bytes(s){ const bin = atob(s); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; }
  let _decodePromise = null;
  async function decode(){
    if (window.__SJ_FONT_ALIGN_HD_OBJ__) return window.__SJ_FONT_ALIGN_HD_OBJ__;
    if (_decodePromise) return _decodePromise;
    if (!window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__) throw new Error('no font align hd data');
    _decodePromise = (async function(){
      const gz = b64bytes(window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__);
      let raw;
      if (typeof DecompressionStream === 'function'){
        const ds = new DecompressionStream('gzip');
        const ab = await new Response(new Blob([gz]).stream().pipeThrough(ds)).arrayBuffer();
        raw = new Uint8Array(ab);
      } else { throw new Error('DecompressionStream unavailable'); }
      const cps = window.__SHUANGJI_FONT_ALIGN_HD_CODEPOINTS__ || [];
      const index = new Map(); for (let i = 0; i < cps.length; i++) if (!index.has(cps[i])) index.set(cps[i], i);
      const obj = { N, C: cps.length, fams: window.__SHUANGJI_FONT_ALIGN_HD_FAMS__ || [], bytes: raw, index };
      window.__SJ_FONT_ALIGN_HD_OBJ__ = obj; return obj;
    })().catch(function(e){ _decodePromise = null; throw e; });
    return _decodePromise;
  }
  const KD = 4096; const DISTW = new Float32Array(KD);
  for (let d = 0; d < KD; d++) DISTW[d] = Math.exp(-Math.sqrt(d) / 2.4);
  const zres = { score: 0, cham: 0, iou: 0, fam: '', pts: 0 };
  function detail(model, ch, mask, topK){
    if (!model || !mask) return zres;
    const cp = ch.codePointAt(0); const ci = model.index.get(cp); if (ci === undefined) return zres;
    const ipts = new Float32Array(BITS * 2); let nI = 0, ixn = 0, iyn = 0;
    for (let i = 0; i < BITS; i++) if (mask[i] > 0){ const x = i % N, y = (i / N) | 0; ipts[nI * 2] = x + 0.5; ipts[nI * 2 + 1] = y + 0.5; ixn += x + 0.5; iyn += y + 0.5; nI++; }
    if (!nI) return zres;
    const icx = ixn / nI, icy = iyn / nI;
    const ph = new Int32Array(N), pv = new Int32Array(N);
    for (let k = 0; k < nI; k++){ const x = ipts[k * 2] | 0, y = ipts[k * 2 + 1] | 0; ph[y]++; pv[x]++; }
    let bna = 0; for (let i = 0; i < N; i++) bna += ph[i] * ph[i] + pv[i] * pv[i];
    const C = model.C, bytes = model.bytes, fams = model.fams.length;
    // 第一遍：建模板骨架点、质心平移、行/列投影相似度（用于预筛字体家族）
    const pre = [];
    for (let f = 0; f < fams; f++){
      const off = (f * C + ci) * BYTES; if (off + BYTES > bytes.length) continue;
      const rp = []; let tx = 0, ty = 0;
      for (let i = 0; i < BITS; i++) if (bytes[off + (i >> 3)] & (1 << (i & 7))){ const x = i % N, y = (i / N) | 0; rp.push(x + 0.5, y + 0.5); tx += x + 0.5; ty += y + 0.5; }
      const nT = rp.length / 2; if (nT < 12) continue;
      const sdx = Math.round(icx - tx / nT), sdy = Math.round(icy - ty / nT);
      const cpts = new Float32Array(nT * 2); const chh = new Int32Array(N), cv = new Int32Array(N);
      for (let j = 0; j < nT; j++){
        const px = rp[j * 2] + sdx, py = rp[j * 2 + 1] + sdy; cpts[j * 2] = px; cpts[j * 2 + 1] = py;
        const xi = Math.max(0, Math.min(N - 1, Math.floor(px))), yi = Math.max(0, Math.min(N - 1, Math.floor(py)));
        chh[yi]++; cv[xi]++;
      }
      let d = 0, bnb = 0; for (let i = 0; i < N; i++){ d += ph[i] * chh[i] + pv[i] * cv[i]; bnb += chh[i] * chh[i] + cv[i] * cv[i]; }
      const proj = d / (Math.sqrt(bna * bnb) || 1);
      pre.push({ f, cpts, nT, proj });
    }
    if (!pre.length) return zres;
    let use = pre;
    if (topK && topK > 0 && pre.length > topK) use = pre.slice().sort((a, b) => b.proj - a.proj).slice(0, topK);
    let best = { score: 0, cham: 0, iou: 0, fam: '', pts: nI };
    const flags = new Uint8Array(BITS);
    for (const t of use){
      const nT = t.nT, cpts = t.cpts; const dI = new Float32Array(nI);
      for (let i = 0; i < nI; i++) dI[i] = 1e9;
      const dT = new Float32Array(nT); for (let j = 0; j < nT; j++) dT[j] = 1e9;
      flags.fill(0, 0, nT);
      let hitI = 0, hitT = 0;
      for (let i = 0; i < nI; i++){
        const px = ipts[i * 2], py = ipts[i * 2 + 1]; let mi = 1e9, hi = false;
        for (let j = 0; j < nT; j++){
          const dx = px - cpts[j * 2], dy = py - cpts[j * 2 + 1]; const dd = dx * dx + dy * dy;
          if (dd < mi) mi = dd; if (dd < dT[j]) dT[j] = dd;
          if (!hi && dx >= -1.05 && dx <= 1.05 && dy >= -1.05 && dy <= 1.05){ hi = true; }
          if (!flags[j] && dx >= -1.05 && dx <= 1.05 && dy >= -1.05 && dy <= 1.05){ flags[j] = 1; hitT++; }
        }
        dI[i] = mi; if (hi) hitI++;
      }
      let s1 = 0, s2 = 0;
      for (let i = 0; i < nI; i++){ const dd = dI[i] | 0; s1 += DISTW[dd < KD ? dd : KD - 1]; }
      for (let j = 0; j < nT; j++){ const dd = dT[j] | 0; s2 += DISTW[dd < KD ? dd : KD - 1]; }
      s1 /= nI; s2 /= nT;
      const cham = Math.max(0, 0.36 * s1 + 0.36 * s2 + 0.28 * t.proj);
      const prec = hitT / nT, rec = hitI / nI; const iou = (prec + rec) ? 2 * prec * rec / (prec + rec) : 0;
      const score = 0.55 * cham + 0.45 * iou;
      if (score > best.score) best = { score, cham, iou, fam: model.fams[t.f], pts: nT };
    }
    return best;
  }
  window.__SJ_FONT_ALIGN_HD__ = { decode, detail, version: '1.0', resolution: N };
  // 页面加载后自动懒解码一次，解码完成即作为精排高清笔画锚点生效；失败不影响基础识别
  if (typeof window !== 'undefined' && window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__) setTimeout(function(){ decode().catch(function(){}); }, 0);
})();
