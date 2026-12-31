// Node.js 字形模型与快速匹配/训练公共库
import fs from 'node:fs';

export function decodeProtoList(list) {
  return list.map(s => {
    const b = Buffer.from(s, 'base64');
    const v = new Float32Array(b.length);
    let n = 0;
    for (let i = 0; i < b.length; i++) { v[i] = b[i]; n += v[i] * v[i]; }
    n = Math.sqrt(n) || 1;
    for (let i = 0; i < b.length; i++) v[i] /= n;
    return v;
  });
}

export function loadModel(modelPath) {
  const m = JSON.parse(fs.readFileSync(modelPath, 'utf8'));
  m._chars = [...m.charset];
  m._n = m.feature.width * m.feature.height;
  m._protos = [{ name: 'centroid', list: decodeProtoList(m.prototypes.centroid) }];
  for (const [g, lst] of Object.entries(m.prototypes.by_group || {})) m._protos.push({ name: g, list: decodeProtoList(lst) });
  return m;
}

export function featureB64ToVec(b64, n) {
  const b = Buffer.from(b64, 'base64');
  const v = new Float32Array(n);
  let norm = 0;
  for (let i = 0; i < Math.min(n, b.length); i++) { v[i] = b[i]; norm += v[i] * v[i]; }
  norm = Math.sqrt(norm) || 1;
  for (let i = 0; i < n; i++) v[i] /= norm;
  return v;
}

export function matchFeature(model, featureB64, topk = 5) {
  const q = featureB64ToVec(featureB64, model._n);
  const chars = model._chars;
  const score = new Float32Array(chars.length);
  for (const p of model._protos) {
    for (let c = 0; c < chars.length; c++) {
      const v = p.list[c]; let s = 0;
      for (let i = 0; i < model._n; i++) s += v[i] * q[i];
      if (s > score[c]) score[c] = s;
    }
  }
  return Array.from(score.keys()).sort((a, b) => score[b] - score[a]).slice(0, topk)
    .map(i => ({ char: chars[i], score: score[i] }));
}

// 从样本特征快速训练原型（每个标签求平均并 L2 归一化）
export function trainPrototypes(samples, featureSize = 20) {
  const n = featureSize * featureSize;
  const acc = new Map();
  for (const s of samples) {
    const label = s.label || s.text;
    if (!label) continue;
    const v = featureB64ToVec(s.feature_b64 || s.feature || '', n);
    if (!acc.has(label)) acc.set(label, { sum: new Float32Array(n), count: 0 });
    const a = acc.get(label);
    for (let i = 0; i < n; i++) a.sum[i] += v[i];
    a.count++;
  }
  const chars = []; const protos = [];
  for (const [label, a] of acc) {
    if ([...label].length !== 1) continue;
    let norm = 0;
    for (let i = 0; i < n; i++) norm += a.sum[i] * a.sum[i];
    norm = Math.sqrt(norm) || 1;
    const u8 = Buffer.alloc(n);
    for (let i = 0; i < n; i++) u8[i] = Math.max(0, Math.min(255, Math.round(a.sum[i] / norm * 255)));
    chars.push(label);
    protos.push(u8.toString('base64'));
  }
  return { chars, protos };
}
