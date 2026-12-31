#!/usr/bin/env node
// 纯 Node.js 字体码表（cmap）读取工具：支持 .ttf/.otf 与 .ttc（按 face index）。
// 用法：
//   node tools/font_cmap.mjs /path/font.ttf [faceIndex] [--cjk] [--json]
// 也可作为模块：import { readFontCmap, readFontCjk } from './font_cmap.mjs'
import fs from 'node:fs';

function readTables(buf, fontOffset) {
  const numTables = buf.readUInt16BE(fontOffset + 4);
  const tables = {};
  for (let i = 0; i < numTables; i++) {
    const p = fontOffset + 12 + i * 16;
    const tag = buf.toString('ascii', p, p + 4);
    const offset = buf.readUInt32BE(p + 8);
    const length = buf.readUInt32BE(p + 12);
    tables[tag] = { offset, length };
  }
  return tables;
}

function parseCmapSubtable(buf, off) {
  const format = buf.readUInt16BE(off);
  const cps = new Set();
  if (format === 12) {
    const nGroups = buf.readUInt32BE(off + 12);
    for (let g = 0; g < nGroups; g++) {
      const p = off + 16 + g * 12;
      const start = buf.readUInt32BE(p), end = buf.readUInt32BE(p + 4);
      for (let cp = start; cp <= end; cp++) cps.add(cp);
    }
  } else if (format === 4) {
    const segCount = buf.readUInt16BE(off + 6) / 2;
    const endOff = off + 14;
    const startOff = endOff + segCount * 2 + 2;
    const deltaOff = startOff + segCount * 2;
    const rangeOff = deltaOff + segCount * 2;
    for (let s = 0; s < segCount; s++) {
      const end = buf.readUInt16BE(endOff + s * 2);
      const start = buf.readUInt16BE(startOff + s * 2);
      if (start === 0xFFFF) continue;
      const delta = buf.readInt16BE(deltaOff + s * 2);
      const ro = buf.readUInt16BE(rangeOff + s * 2);
      for (let cp = start; cp <= end; cp++) {
        let gid;
        if (ro === 0) gid = (cp + delta) & 0xFFFF;
        else {
          const glyphOff = rangeOff + s * 2 + ro + (cp - start) * 2;
          if (glyphOff + 2 > buf.length) continue;
          gid = buf.readUInt16BE(glyphOff);
          if (gid !== 0) gid = (gid + delta) & 0xFFFF;
        }
        if (gid !== 0) cps.add(cp);
      }
    }
  } else if (format === 6) {
    const first = buf.readUInt16BE(off + 6), count = buf.readUInt16BE(off + 8);
    for (let i = 0; i < count; i++) {
      const gid = buf.readUInt16BE(off + 10 + i * 2);
      if (gid !== 0) cps.add(first + i);
    }
  }
  return cps;
}

export function readFontCmap(fontPath, faceIndex = 0) {
  const buf = fs.readFileSync(fontPath);
  let fontOffset = 0;
  const magic = buf.toString('ascii', 0, 4);
  if (magic === 'ttcf') {
    const numFonts = buf.readUInt32BE(8);
    const idx = Math.max(0, Math.min(numFonts - 1, faceIndex));
    fontOffset = buf.readUInt32BE(12 + idx * 4);
  }
  const tables = readTables(buf, fontOffset);
  if (!tables.cmap) throw new Error('字体没有 cmap 表：' + fontPath);
  const base = tables.cmap.offset;
  const numSub = buf.readUInt16BE(base + 2);
  const candidates = [];
  for (let i = 0; i < numSub; i++) {
    const p = base + 4 + i * 8;
    const platform = buf.readUInt16BE(p), encoding = buf.readUInt16BE(p + 2), subOff = base + buf.readUInt32BE(p + 4);
    const fmt = buf.readUInt16BE(subOff);
    // 优先：Windows UCS-4(format 12) / Unicode / Windows BMP(format 4)
    const score = (fmt === 12 ? 100 : fmt === 4 ? 80 : 0) + (platform === 3 && encoding === 10 ? 20 : platform === 0 ? 15 : platform === 3 && encoding === 1 ? 10 : 0);
    if (score > 0) candidates.push({ score, subOff });
  }
  candidates.sort((a, b) => b.score - a.score);
  const all = new Set();
  for (const c of candidates.slice(0, 1)) {
    for (const cp of parseCmapSubtable(buf, c.subOff)) all.add(cp);
  }
  return Array.from(all).sort((a, b) => a - b);
}

export function readFontCjk(fontPath, faceIndex = 0) {
  return readFontCmap(fontPath, faceIndex).filter(cp => cp >= 0x4E00 && cp <= 0x9FFF).map(cp => String.fromCodePoint(cp));
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [fontPath, idxArg, ...flags] = process.argv.slice(2);
  if (!fontPath) { console.error('用法: node tools/font_cmap.mjs 字体路径 [faceIndex] [--cjk] [--json]'); process.exit(1); }
  const idx = /^\d+$/.test(idxArg || '') ? Number(idxArg) : 0;
  const cps = flags.includes('--cjk') ? readFontCjk(fontPath, idx).map(c => c.codePointAt(0)) : readFontCmap(fontPath, idx);
  if (flags.includes('--json')) {
    console.log(JSON.stringify({ font: fontPath, faceIndex: idx, count: cps.length, chars: cps.map(cp => String.fromCodePoint(cp)).join('') }, null, 2));
  } else {
    console.log(`${fontPath} [face ${idx}] cmap 字符数：${cps.length}`);
    console.log(cps.slice(0, 80).map(cp => String.fromCodePoint(cp)).join(''));
  }
}
