/* 霜迹全量已知数据集量化记忆库 v1（SJB1）：逐切片 400 维同源特征 uint8 量化原型。
 * 运行时懒解码，按全局字表索引做余弦评分叠加到编码包分数上（只提高命中字分数，不改写其它字）。
 * 注意：记忆库包含训练样本本身，同源基准分数不代表泛化能力。 */
(function(){
  'use strict';
  function b64Bytes(b64){ const bin = atob(b64); const n = bin.length; const out = new Uint8Array(n); for (let i = 0; i < n; i++) out[i] = bin.charCodeAt(i); return out; }
  function decode(b64){
    const bin = b64Bytes(b64);
    if (bin[0] !== 0x53 || bin[1] !== 0x4a || bin[2] !== 0x42 || bin[3] !== 0x31) throw new Error('不是有效的数据集记忆库');
    const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
    const hlen = dv.getUint32(4, true);
    const header = JSON.parse(new TextDecoder('utf-8').decode(bin.subarray(8, 8 + hlen)));
    const base = 8 + hlen, D = header.D || 400, n = header.n || 0;
    const bytes = bin.subarray(base, base + n * D);
    const labels = Array.from(header.chars || '');
    const norms = new Float32Array(n);
    for (let p = 0; p < n; p++){
      let s = 0; const off = p * D;
      for (let d = 0; d < D; d++){ const v = bytes[off + d]; s += v * v; }
      norms[p] = Math.sqrt(s) || 1;
    }
    return { format: 'snow-dataset-bank', version: header.version || '1.0', D, n, labels, bytes, norms, header, ready: false };
  }
  function ensureIndex(bank, model){
    if (bank.ready && bank._model === model) return;
    const map = Object.create(null); const cs = model.charset || [];
    for (let i = 0; i < cs.length; i++) map[cs[i]] = i;
    const idx = new Int32Array(bank.n);
    for (let p = 0; p < bank.n; p++){ const gi = map[bank.labels[p]]; idx[p] = gi == null ? -1 : gi; }
    bank.idx = idx; bank._model = model; bank.ready = true;
  }
  function score(q, model, outScores){
    if (!q || !model || !outScores) return;
    ensureIndex(this, model);
    const D = this.D, bytes = this.bytes, norms = this.norms, idx = this.idx, n = this.n;
    for (let p = 0; p < n; p++){
      const gi = idx[p]; if (gi < 0) continue;
      let dot = 0; const off = p * D;
      for (let d = 0; d < D; d++) dot += q[d] * bytes[off + d];
      const sc = dot / norms[p];
      if (sc > outScores[gi]) outScores[gi] = sc;
    }
  }
  // 返回某候选字在记忆库中与查询特征最匹配的原型（归一化向量 + 余弦分），供 raw 模型结构精排复用；
  // 否则 raw 路径可被记忆库抬升原始分、精排却拿通用原型算 cc/IoU，导致「原始分 1.0 被精排压回 0.93」。
  function bestProto(q, model, chOrIdx){
    if (!q || !model) return null;
    ensureIndex(this, model);
    let gi = typeof chOrIdx === 'string' ? (model.charset || []).indexOf(chOrIdx) : (chOrIdx | 0);
    if (gi < 0) return null;
    if (!this._buckets){
      const b = new Array((model.charset || []).length);
      for (let p = 0; p < this.n; p++){ const g = this.idx[p]; if (g >= 0){ (b[g] || (b[g] = [])).push(p); } }
      this._buckets = b;
    }
    const list = this._buckets[gi]; if (!list || !list.length) return null;
    const D = this.D, bytes = this.bytes, norms = this.norms;
    let bestP = -1, bestSc = -Infinity;
    for (let k = 0; k < list.length; k++){
      const p = list[k], off = p * D; let dot = 0;
      for (let d = 0; d < D; d++) dot += q[d] * bytes[off + d];
      const sc = dot / norms[p];
      if (sc > bestSc){ bestSc = sc; bestP = p; }
    }
    if (bestP < 0) return null;
    const v = new Float32Array(D), off = bestP * D, nm = norms[bestP] || 1;
    for (let d = 0; d < D; d++) v[d] = bytes[off + d] / nm;
    return { p: v, score: bestSc };
  }
  window.__SJ_DATASET_BANK__ = { decode, score, bestProto };
})();
