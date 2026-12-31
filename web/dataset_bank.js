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
  window.__SJ_DATASET_BANK__ = { decode, score };
})();
