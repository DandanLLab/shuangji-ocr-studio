/* 霜迹字形编码 v1：子码本 + 索引的查表评分（产品量化 / ADC）。
 * 设计对齐极小 TTS：码表常驻很小，识别时只做查表相加，不再保存 23 万条 400 维原型。
 * 纯前端、无 fetch、无后端；file:// 与 http:// 都能用。 */
(function(){
  'use strict';
  function b64Bytes(b64){
    const bin = atob(b64); const n = bin.length; const out = new Uint8Array(n);
    for (let i = 0; i < n; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function decode(b64){
    const bin = b64Bytes(b64);
    if (bin[0] !== 0x53 || bin[1] !== 0x4a || bin[2] !== 0x47 || bin[3] !== 0x32) throw new Error('不是有效的字形编码包');
    const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
    const hlen = dv.getUint32(4, true);
    const header = JSON.parse(new TextDecoder('utf-8').decode(bin.subarray(8, 8 + hlen)));
    let pos = 8 + hlen;
    const M = header.nsub, K = header.k, sd = header.subdim, D = header.D;
    const codeBits = header.code_bits || 8;
    const codeStride = Math.max(1, Math.ceil(M * codeBits / 8));
    const cb = bin.subarray(pos, pos + M * K * sd); pos += M * K * sd;
    const cbNorms = new Float32Array(M * K);
    for (let m = 0; m < M; m++) for (let k = 0; k < K; k++){
      let s = 0; const off = (m * K + k) * sd;
      for (let d = 0; d < sd; d++){ const v = cb[off + d]; s += v * v; }
      cbNorms[m * K + k] = s;
    }
    const lists = [], extraLists = [];
    for (const meta of header.lists){
      const C = meta.C;
      let codes;
      if (codeBits === 8){
        codes = bin.subarray(pos, pos + C * M); pos += C * M;
      } else {
        // 码流是 m-major 连续位流（见 build_glyph_codec.pack_codes），字节数按整个 list 取整；
        // 不能按 code_bytes_per_vector(=ceil(M*bits/8)) 乘 C，否则 5-bit×20 子空间每字符多读半字节导致后续 list 与残差全部错位。
        const packedBytes = Math.ceil(C * M * codeBits / 8);
        const packed = bin.subarray(pos, pos + packedBytes); pos += packedBytes;
        codes = new Uint8Array(C * M);
        const mask = (1 << codeBits) - 1; let acc = 0, nb = 0, bp = 0;
        for (let i = 0; i < C * M; i++){
          while (nb < codeBits){ acc |= (packed[bp++] || 0) << nb; nb += 8; }
          codes[i] = acc & mask; acc >>>= codeBits; nb -= codeBits;
        }
      }
      const norms = new Float32Array(C);
      for (let c = 0; c < C; c++){
        let s = 0;
        for (let m = 0; m < M; m++) s += cbNorms[m * K + codes[m * C + c]];
        norms[c] = Math.sqrt(s) || 1;
      }
      if (meta.kind === 'base'){
        lists.push({ codec: true, codes, norms, C, name: meta.name });
      } else {
        const ib = b64Bytes(meta.idxs); const idxs = new Int32Array(ib.length >> 2);
        const idv = new DataView(ib.buffer, ib.byteOffset, ib.byteLength);
        for (let i = 0; i < idxs.length; i++) idxs[i] = idv.getInt32(i * 4, true);
        extraLists.push({ codec: true, codes, norms, C, idxs, name: meta.name || 'extra', expertType: meta.expert_type || 'extra', expertId: meta.expert_id || '', priority: meta.priority || 50 });
      }
    }
    // 微型残差码表：ASCII + 形近字重排器涉及的字符，保留 400 维精确原型
    const rc = header.residual_count || 0;
    const residualIdx = new Uint16Array(rc);
    if (rc){
      const idv = new DataView(bin.buffer, bin.byteOffset + pos, rc * 2);
      for (let i = 0; i < rc; i++) residualIdx[i] = idv.getUint16(i * 2, true);
      pos += rc * 2;
    }
    const residualBytes = bin.subarray(pos, pos + rc * D);
    const residualNorms = new Float32Array(rc);
    for (let i = 0; i < rc; i++){
      let s = 0; const off = i * D;
      for (let d = 0; d < D; d++){ const v = residualBytes[off + d]; s += v * v; }
      residualNorms[i] = Math.sqrt(s) || 1;
    }
    const residualByChar = Object.create(null);
    for (let i = 0; i < rc; i++){ const gi = residualIdx[i]; (residualByChar[gi] || (residualByChar[gi] = [])).push(i); }
    let traj = header.trajectory_model || null;
    if (header.trajectory_model_q){
      const q = header.trajectory_model_q; traj = Object.assign({}, q, { trajectory_model_q: undefined });
      traj.patterns = (q.patterns || []).map(p => ({ fp: p.fp, w: p.w, h: p.h, blocks: (p.blocks || []).map(b => ({ x: b[0] / 255, y: b[1] / 255, w: b[2] / 255, h: b[3] / 255 })) }));
    }
    return { format: 'snow-glyph-codec', codec: true, codecVersion: header.version, name: header.name, charset: Array.from(header.charset || ''), C: Array.from(header.charset || '').length,
      fw: header.fw, fh: header.fh, D, nsub: M, k: K, subdim: sd, codeBits, codebook: cb, cbNorms, lists, extraLists,
      residualIdx, residualBytes, residualNorms, residualByChar,
      experts: null, expertCount: header.lists.filter(x => x.kind === 'extra').length, metrics: header.metrics || {},
      variantId: header.variant_id || '', variantLabel: header.variant_label || '', bitWidth: header.bit_width || codeBits,
      nVectors: header.n_vectors || 0, reconCosineP05: header.recon_cosine_p05 || 0,
      residualCount: header.residual_count || 0, quantSample: header.quant_sample || 0,
      sourceBytes: header.source_bytes || 0, reconCosine: header.recon_cosine_mean || 0,
      noise_model: header.noise_model || null, trajectory_model: traj, weights: header.weights || null,
      runtime_logic: header.runtime_logic || null };
  }
  // 查询投影：q 的每个子向量与全部 256 个码字做内积，得到 M×K 查表
  function makeTable(q, m){
    const M = m.nsub, K = m.k, sd = m.subdim, cb = m.codebook;
    const tab = new Float32Array(M * K);
    for (let si = 0; si < M; si++){
      const qoff = si * sd, toff = si * K;
      for (let k = 0; k < K; k++){
        let dot = 0; const off = (si * K + k) * sd;
        for (let d = 0; d < sd; d++) dot += q[qoff + d] * cb[off + d];
        tab[toff + k] = dot;
      }
    }
    return tab;
  }
  function score(q, m, outScores){
    const M = m.nsub, K = m.k, C = m.C;
    const tab = makeTable(q, m);
    for (let c = 0; c < C; c++) outScores[c] = -1;
    for (const li of m.lists){
      const codes = li.codes, norms = li.norms, LC = li.C;
      for (let c = 0; c < LC; c++){
        if (li.loaded && !li.loaded[c]) continue; // 分片按块加载：未加载字符范围先跳过，懒加载完成后自动参与
        let s = 0;
        for (let si = 0; si < M; si++) s += tab[si * K + codes[si * LC + c]];
        const sc = s / norms[c];
        if (sc > outScores[c]) outScores[c] = sc;
      }
    }
    const _radCfg = ((m.runtime_logic || {}).radical_expert) || {};
    const _radW = _radCfg.score_weight != null ? Number(_radCfg.score_weight) : 0.88;
    const _radDirect = String(_radCfg.direct_chars || '');
    const _radDirectW = _radCfg.direct_weight != null ? Number(_radCfg.direct_weight) : 0.99;
    for (const ex of m.extraLists){
      const codes = ex.codes, norms = ex.norms, idxs = ex.idxs, LC = ex.C;
      const _isRadEx = (_radCfg.enabled !== false && ex.expertType === 'radical_specialist');
      for (let c = 0; c < LC; c++){
        let s = 0;
        for (let si = 0; si < M; si++) s += tab[si * K + codes[si * LC + c]];
        const gi = idxs[c];
        const _exW = _isRadEx ? ((_radDirect && m.charset && _radDirect.indexOf(m.charset[gi]) >= 0) ? _radDirectW : _radW) : 1;
        const sc = (s / norms[c]) * _exW;
        if (gi >= 0 && sc > outScores[gi]) outScores[gi] = sc;
      }
    }
    // 残差精确原型：只对少数形近/ASCII 字覆盖 ADC 分数，恢复低位宽码本损失的边界精度
    const rc = m.residualIdx.length, D = m.D, rb = m.residualBytes, rn = m.residualNorms, ri = m.residualIdx;
    for (let r = 0; r < rc; r++){
      let dot = 0; const off = r * D;
      for (let i = 0; i < D; i++) dot += q[i] * rb[off + i];
      const sc = dot / rn[r], gi = ri[r];
      if (sc > outScores[gi]) outScores[gi] = sc;
    }
  }
  // 精确残差原型（给精排结构复核用）；没有残差则返回 null
  function protoExact(m, c, q){
    if (!m.residualByChar) return null;
    const arr = m.residualByChar[c]; if (!arr || !arr.length) return null;
    const D = m.D, rb = m.residualBytes; let best = arr[0], bestScore = -1e9;
    for (const r of arr){
      let dot = 0; const off = r * D;
      if (q){ for (let i = 0; i < D; i++) dot += q[i] * rb[off + i]; }
      const sc = dot / (m.residualNorms[r] || 1);
      if (sc > bestScore){ bestScore = sc; best = r; }
    }
    const p = new Float32Array(D), off = best * D, nm = m.residualNorms[best] || 1;
    for (let i = 0; i < D; i++) p[i] = rb[off + i] / nm;
    return p;
  }
  // 还原单个原型的归一化特征（只给精排/调试用，不常驻）
  function proto(m, li, c){
    const M = m.nsub, K = m.k, sd = m.subdim, D = m.D, cb = m.codebook, codes = li.codes, LC = li.C;
    const p = new Float32Array(D);
    for (let si = 0; si < M; si++){
      const off = (si * K + codes[si * LC + c]) * sd, po = si * sd;
      for (let d = 0; d < sd; d++) p[po + d] = cb[off + d];
    }
    const nm = li.norms[c] || 1;
    for (let i = 0; i < D; i++) p[i] /= nm;
    return p;
  }
  window.__SJ_GLYPH_CODEC__ = { decode, makeTable, score, proto, protoOf: proto, protoExact };
})();
