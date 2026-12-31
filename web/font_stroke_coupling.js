/* 字体字形 ↔ 高清笔画库耦合修复运行时（FSC1 · 32×32 · Unicode 码点索引 · gzip 懒解码）
 * 职责：读取耦合表，暴露每字 12 字体家族对齐分与最佳家族；
 *       chooseMask(ch, alignModel, codexModel) 在笔画缺失时回退到耦合字体字形（修复锚点），
 *       否则优先返回高清笔画库渲染出的 32×32 笔画骨架。
 */
(function(){
  'use strict';
  const N = 32, BITS = N * N, BYTES = BITS / 8;
  function b64bytes(s){ const bin = atob(s); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; }
  async function decode(){
    if (window.__SJ_FONT_CODEX_COUPLING_OBJ__) return window.__SJ_FONT_CODEX_COUPLING_OBJ__;
    if (!window.__SHUANGJI_COUPLING_GZ_B64__) throw new Error('no font-stroke coupling data');
    const gz = b64bytes(window.__SHUANGJI_COUPLING_GZ_B64__);
    let raw;
    if (typeof DecompressionStream === 'function'){
      const ds = new DecompressionStream('gzip');
      const ab = await new Response(new Blob([gz]).stream().pipeThrough(ds)).arrayBuffer();
      raw = new Uint8Array(ab);
    } else { throw new Error('DecompressionStream unavailable'); }
    if (raw[0] !== 0x46 || raw[1] !== 0x53 || raw[2] !== 0x43 || raw[3] !== 0x31) throw new Error('bad coupling magic');
    const hlen = raw[4] | (raw[5] << 8) | (raw[6] << 16) | (raw[7] << 24);
    const header = JSON.parse(new TextDecoder().decode(raw.subarray(8, 8 + hlen)));
    const recBytes = header.bytes_per_char || (header.families.length + 2);
    const data = raw.subarray(8 + hlen);
    const C = header.charset_size || (data.length / recBytes | 0);
    const index = new Map(); const chars = Array.from(header.charset);
    for (let i = 0; i < C; i++){ const cp = chars[i].codePointAt(0); if (!index.has(cp)) index.set(cp, i); }
    const obj = { N, C, F: header.families.length, fams: header.families, index, bytes: data, recBytes, repairThreshold: header.repair_threshold };
    window.__SJ_FONT_CODEX_COUPLING_OBJ__ = obj; return obj;
  }
  function recOf(obj, cp){
    const ci = obj.index.get(cp); if (ci === undefined) return null;
    const off = ci * obj.recBytes; const b = obj.bytes;
    const scores = new Uint8Array(obj.F);
    for (let k = 0; k < obj.F; k++) scores[k] = b[off + k];
    const bestFam = b[off + obj.F]; const flags = b[off + obj.F + 1];
    return { ci, scores, bestFam, bestScore: scores[bestFam] || 0,
             repaired: !!(flags & 1), hasCodex: !!(flags & 2), fontAvailable: !!(flags & 4) };
  }
  async function get(ch){
    const obj = await decode(); const r = recOf(obj, ch.codePointAt(0));
    if (!r) return null;
    return { char: ch, bestFam: obj.fams[r.bestFam], bestFamIndex: r.bestFam, bestScore: r.bestScore / 255,
             scores: Array.from(r.scores, v => v / 255), repaired: r.repaired, hasCodex: r.hasCodex, fontAvailable: r.fontAvailable };
  }
  function fontMask(alignModel, famIdx, ci){
    if (!alignModel || !alignModel.bytes) return null;
    const C = alignModel.C || 1; const off = (famIdx * C + ci) * BYTES;
    if (off + BYTES > alignModel.bytes.length) return null;
    const b = alignModel.bytes; const mask = new Uint8Array(BITS); let any = false;
    for (let i = 0; i < BITS; i++){ if (b[off + (i >> 3)] & (1 << (i & 7))){ mask[i] = 1; any = true; } }
    return any ? mask : null;
  }
  // 返回该字的首选 32×32 骨架锚点：缺笔画/修复项用耦合字体字形回退，其余用 SJS3 笔画库渲染
  async function chooseMask(ch, alignModel, codexModel, lang){
    const obj = await decode(); const r = recOf(obj, ch.codePointAt(0));
    if (!r) return null;
    const fam = obj.fams[r.bestFam];
    const ci = (alignModel && alignModel.index) ? (alignModel.index.has(ch.codePointAt(0)) ? alignModel.index.get(ch.codePointAt(0)) : -1) : r.ci;
    if (r.repaired && alignModel && ci >= 0){
      const m = fontMask(alignModel, r.bestFam, ci);
      if (m) return { source: 'font', fam, score: r.bestScore / 255, repaired: true, mask: m };
    }
    if (r.hasCodex && codexModel && window.__SJ_STROKE_CODEX__){
      const m = window.__SJ_STROKE_CODEX__.render(codexModel, ch, N, lang);
      if (m) return { source: 'codex', fam, score: r.bestScore / 255, repaired: false, mask: m };
    }
    if (r.fontAvailable && alignModel && ci >= 0){
      const m = fontMask(alignModel, r.bestFam, ci);
      if (m) return { source: 'font', fam, score: r.bestScore / 255, repaired: r.repaired, mask: m };
    }
    return null;
  }
  function stats(){
    const obj = window.__SJ_FONT_CODEX_COUPLING_OBJ__; if (!obj) return null;
    let repaired = 0, hasCodex = 0, fontAvailable = 0, missing = 0;
    for (let i = 0; i < obj.C; i++){ const off = i * obj.recBytes; const fl = obj.bytes[off + obj.F + 1]; if (fl & 1) repaired++; if (fl & 2) hasCodex++; else missing++; if (fl & 4) fontAvailable++; }
    return { C: obj.C, F: obj.F, repaired, hasCodex, missing, fontAvailable, repairThreshold: obj.repairThreshold, fams: obj.fams };
  }
  window.__SJ_FONT_CODEX_COUPLING__ = { decode, get, chooseMask, stats, version: '1.0', resolution: N };
  if (typeof window !== 'undefined' && window.__SHUANGJI_COUPLING_GZ_B64__) setTimeout(function(){ decode().catch(function(){}); }, 0);
})();
