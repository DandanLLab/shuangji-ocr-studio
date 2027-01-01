#!/usr/bin/env node
// 构建「未量化 raw 大模型」的预解码运行时二进制包 web/big_model_runtime.bin.gz
// 输入：web/big_model_data.bin.gz（原始大模型 JSON 的 gzip 无损包）
// 输出：web/big_model_runtime.bin.gz（gzip 压缩的二进制包；原型字节与原始 base64 解码逐字节一致，不做任何量化/裁剪）
// 用法：node --max-old-space-size=2800 tools/build_runtime_pack.mjs
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(HERE);
const SRC = path.join(ROOT, 'web', 'big_model_data.bin.gz');
const OUT = path.join(ROOT, 'web', 'big_model_runtime.bin.gz');
const MAGIC = Buffer.from('SJRP', 'ascii');
const VERSION = 1;

function main() {
  const t0 = Date.now();
  const srcGz = fs.readFileSync(SRC);
  const sourceGzSize = srcGz.length;
  const sourceSha256 = crypto.createHash('sha256').update(srcGz).digest('hex');
  const raw = zlib.gunzipSync(srcGz).toString('utf8');
  const big = JSON.parse(raw);
  const fw = (big.feature && big.feature.width) || 20;
  const fh = (big.feature && big.feature.height) || 20;
  const D = fw * fh;
  if (big.feature && big.feature.quantized === 'int4') throw new Error('运行时二进制包只支持未量化 raw 原型，当前源模型是 int4');
  const charsetArr = Array.from(big.charset || '');
  const C = charsetArr.length;
  const charIndex = new Map();
  charsetArr.forEach((ch, i) => charIndex.set(ch, i));

  const chunks = [];
  let offset = 0;
  function push(chunk) {
    const pad = (8 - (offset % 8)) % 8;
    if (pad) { chunks.push(Buffer.alloc(pad)); offset += pad; }
    const start = offset;
    chunks.push(chunk);
    offset += chunk.length;
    return { offset: start, len: chunk.length };
  }
  function encodeList(protoArr) {
    const n = protoArr.length;
    const bytes = Buffer.allocUnsafe(n * D);
    const normsArr = new Float32Array(n);
    for (let c = 0; c < n; c++) {
      const b = Buffer.from(protoArr[c] || '', 'base64');
      const off = c * D;
      const m = Math.min(b.length, D);
      if (m > 0) b.copy(bytes, off, 0, m);
      let s = 0;
      for (let i = 0; i < D; i++) { const v = bytes[off + i]; s += v * v; }
      normsArr[c] = Math.sqrt(s) || 1;
    }
    const normsBuf = Buffer.from(normsArr.buffer, normsArr.byteOffset, normsArr.byteLength);
    return { n, bytes, normsBuf };
  }

  const proto = big.prototypes || {};
  const lists = [];
  const baseSrc = [['centroid', proto.centroid || []]];
  for (const [k, arr] of Object.entries(proto.by_group || {})) baseSrc.push([k, arr || []]);
  for (const [name, arr] of baseSrc) {
    const enc = encodeList(arr);
    const bytesPos = push(enc.bytes);
    const normsPos = push(enc.normsBuf);
    lists.push({ name, C: enc.n, offsetBytes: bytesPos.offset, lenBytes: bytesPos.len, offsetNorms: normsPos.offset, lenNorms: normsPos.len });
  }

  const extraLists = [];
  for (const ex of (proto.extra || [])) {
    const exChars = Array.from(ex.charset || '');
    const cents = ex.centroid || [];
    const idxs = [];
    const sel = [];
    for (let i = 0; i < exChars.length && i < cents.length; i++) {
      const ci = charIndex.get(exChars[i]);
      if (ci !== undefined) { idxs.push(ci); sel.push(cents[i]); }
    }
    const idxBuf = Buffer.alloc(idxs.length * 4);
    for (let i = 0; i < idxs.length; i++) idxBuf.writeInt32LE(idxs[i], i * 4);
    const enc = encodeList(sel);
    const idxPos = push(idxBuf);
    const bytesPos = push(enc.bytes);
    const normsPos = push(enc.normsBuf);
    extraLists.push({
      name: ex.name || 'extra', expertType: ex.expert_type || 'extra', expertId: ex.expert_id || '', priority: ex.priority || 50, C: enc.n,
      offsetIdxs: idxPos.offset, lenIdxs: idxPos.len, offsetBytes: bytesPos.offset, lenBytes: bytesPos.len, offsetNorms: normsPos.offset, lenNorms: normsPos.len
    });
  }

  const meta = Object.assign({}, big);
  delete meta.prototypes;
  const headerObj = {
    format: 'shuangji-runtime-pack-v1', version: VERSION, sourceGzSize, sourceSha256,
    created_at: new Date().toISOString().slice(0, 19) + 'Z',
    meta,
    model: { name: big.name || '通用字形模型', fw, fh, D, C, lists, extraLists }
  };
  let headerBuf = Buffer.from(JSON.stringify(headerObj), 'utf8');
  const hPad = (8 - (headerBuf.length % 8)) % 8;
  if (hPad) headerBuf = Buffer.concat([headerBuf, Buffer.alloc(hPad, 0x20)]);
  const prefix = Buffer.alloc(12);
  MAGIC.copy(prefix, 0);
  prefix.writeUInt32LE(VERSION, 4);
  prefix.writeUInt32LE(headerBuf.length, 8);
  const pack = Buffer.concat([prefix, headerBuf, ...chunks]);
  if (pack.length !== 12 + headerBuf.length + offset) throw new Error('pack length mismatch');
  const gz = zlib.gzipSync(pack, { level: 6 });
  const tmp = OUT + '.tmp';
  fs.writeFileSync(tmp, gz);
  fs.renameSync(tmp, OUT);
  console.log(JSON.stringify({
    out: OUT, bytes: gz.length, mb: +(gz.length / 1048576).toFixed(2),
    packRaw: pack.length, headerBytes: headerBuf.length, modelC: C, modelD: D, lists: lists.length, extraLists: extraLists.length,
    sourceGzSize, sourceSha256, elapsedMs: Date.now() - t0
  }, null, 1));
}
main();
