#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字体字形 → 笔画轨迹数据集（FST1）构建器：把字体数据集的训练表示从“整字像素”升级为“字形骨架笔画轨迹”。

数据源：model/font_stroke_align_hd.bin（28 字体家族 × 7165 码点 · 32×32 字体骨架位图，已由 build_font_stroke_align_hd.py 生成）。
做法：每个字体家族的每个字形骨架 → 8 邻域图追踪 → 端点/分叉点拆成笔画折线 → 包围盒等比归一化到 256 网格 8bit 坐标（SJS 轨迹同口径）。
输出：
  - model/font_stroke_trajectories.bin  FST1 二进制：字体家族 × 码点 → 笔画折线（uint8 x/y），可直接用于字体笔画训练/字形渲染
  - reports/font_stroke_dataset_report.json 覆盖/笔画数/点数/体积/样例
  - dataset/font_stroke_dataset/sample.jsonl 少量可读样例（charset 与笔画轨迹，便于检查）
用法：
  python3 tools/build_font_stroke_dataset.py                 # 全 28 家族 × 7165 字
  python3 tools/build_font_stroke_dataset.py --families harmonyos,lxgw --limit 200
说明：字体训练可读取 FST1 中每个字形的 strokes，渲染为 20×20 骨架/加粗笔画原型（与前端 stroke_codex 渲染同口径），
      也可直接把 strokes 喂给轨迹识别/字体重建；笔锋/粗细参考画像见 model/stroke_brush_profiles.json。
"""
import os, sys, json, struct, time, argparse
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = 32; BITS = N * N; BYTES = (BITS + 7) // 8

def unpack_mask(raw):
    b = np.frombuffer(raw, np.uint8)
    return np.unpackbits(b, bitorder='little')[:BITS].reshape(N, N).astype(bool)

_NEI = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

def trace_mask_strokes(mask):
    """32×32 骨架位图 → 笔画折线列表（8 邻域图，端点/分叉点打断；每个连通分支至少一条）。"""
    pts = [(int(y), int(x)) for y, x in np.argwhere(mask)]
    if not pts: return []
    pset = set(pts)
    def nbrs(p):
        y, x = p; out = []
        for dy, dx in _NEI:
            q = (y + dy, x + dx)
            if q in pset: out.append(q)
        return out
    deg = {p: len(nbrs(p)) for p in pts}
    nodes = set(p for p in pts if deg[p] != 2)  # 端点(1) / 孤立(0) / 分叉(>=3)
    visited_edges = set(); strokes = []
    def edge(a, b): return (a, b) if a <= b else (b, a)
    def walk(start, nxt):
        path = [start, nxt]; visited_edges.add(edge(start, nxt))
        cur = nxt; prev = start
        while cur not in nodes:
            cand = [q for q in nbrs(cur) if q != prev and edge(cur, q) not in visited_edges]
            if not cand: break
            # 优先走未访问边，保持方向连续
            q = cand[0]; visited_edges.add(edge(cur, q)); path.append(q); prev, cur = cur, q
        return path
    # 1) 从所有非二度节点出发沿未访问边走（分叉点会被拆成多条笔画分支）
    for p in sorted(nodes):
        for q in sorted(nbrs(p)):
            if edge(p, q) in visited_edges: continue
            strokes.append(walk(p, q))
    # 2) 纯环（没有端点/分叉点）：任取一点绕环走完
    for p in sorted(pts):
        if any(edge(p, q) not in visited_edges for q in nbrs(p)):
            q = next(q for q in sorted(nbrs(p)) if edge(p, q) not in visited_edges)
            path = walk(p, q)
            # 环首尾相接则闭合
            if path and p in nbrs(path[-1]): path.append(p)
            strokes.append(path)
    # 3) 孤立单像素或残余
    seen = set(p for st in strokes for p in st)
    for p in sorted(nodes):
        if p not in seen and not nbrs(p): strokes.append([p])
    # 过滤空/单点碎片噪声（保留长度>=2）
    out = []
    for st in strokes:
        if len(st) < 2: continue
        # 简化共线点（保留转折）
        simp = [st[0]]
        for i in range(1, len(st) - 1):
            a, b, c = st[i - 1], st[i], st[i + 1]
            if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0]): simp.append(b)
        simp.append(st[-1])
        out.append(simp)
    return out


def quantize_strokes(strokes, grid=256, margin=8):
    if not strokes: return []
    xs = [x for st in strokes for (y, x) in st]; ys = [y for st in strokes for (y, x) in st]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    bw = max(1, maxx - minx); bh = max(1, maxy - miny); inner = grid - margin * 2
    sc = min(inner / bw, inner / bh); ox = (grid - bw * sc) / 2.0; oy = (grid - bh * sc) / 2.0
    out = []
    for st in strokes:
        q = []
        for (y, x) in st:
            px = int(round(min(grid - 1, max(0, (x - minx) * sc + ox))))
            py = int(round(min(grid - 1, max(0, (y - miny) * sc + oy))))
            if not q or q[-1] != [px, py]: q.append([px, py])
        if q: out.append(q)
    return out


def pack_char(strokes_q):
    """每字：uint8 笔画数 + 每笔 uint8 点数 + x,y uint8（点数≤255 截断）。"""
    b = bytearray([min(255, len(strokes_q))])
    for st in strokes_q[:255]:
        pts = st[:255]
        b.append(len(pts))
        for x, y in pts:
            b.append(int(x)); b.append(int(y))
    return bytes(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--families', default='', help='只构建指定字体家族 id（逗号分隔），默认全部')
    ap.add_argument('--limit', type=int, default=0, help='只构建前 N 个字符（调试）')
    ap.add_argument('--out', default='model/font_stroke_trajectories.bin')
    a = ap.parse_args()
    t0 = time.time()
    big = json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', '')))
    fh = json.load(open(os.path.join(ROOT, 'reports/font_align_hd_report.json'), encoding='utf-8'))
    C = int(fh.get('charset_size') or len(charset))
    fams = fh.get('families') or []
    want = set(x.strip() for x in a.families.split(',') if x.strip())
    raw = open(os.path.join(ROOT, 'model/font_stroke_align_hd.bin'), 'rb').read()
    per = C * BYTES
    chars = charset[:a.limit] if a.limit > 0 else charset
    nC = len(chars)
    header_fams = []; body = bytearray(); total_strokes = 0; total_pts = 0; covered = 0; sample = []
    for fi, f in enumerate(fams):
        fid = f.get('id')
        if want and fid not in want: continue
        base = fi * per
        fam_bytes = 0; fam_cov = 0; fam_strokes = 0; fam_start = len(body); fam_offsets = []
        for ci, ch in enumerate(chars):
            seg = raw[base + ci * BYTES: base + (ci + 1) * BYTES]
            mask = unpack_mask(seg) if any(seg) else None
            strokes_q = []
            if mask is not None and mask.any():
                st = trace_mask_strokes(mask)
                strokes_q = quantize_strokes(st, 256, 8)
            packed = pack_char(strokes_q)
            # 记录每字在本家族数据段内的字节偏移便于随机读取
            fam_offsets.append(len(body) - fam_start)
            body.extend(packed); fam_bytes += len(packed)
            if strokes_q:
                fam_cov += 1; total_strokes += len(strokes_q); total_pts += sum(len(s) for s in strokes_q); fam_strokes += len(strokes_q)
                if fid in ('harmonyos', 'lxgw') and ch in ('雪', '土', '士', '日', '曰', '一', 'r', 'A') and len([x for x in sample if x['font'] == fid and x['char'] == ch]) == 0:
                    sample.append({'font': fid, 'char': ch, 'strokes': strokes_q})
        covered += fam_cov
        # offset table 存为 int32 数组（紧随 header 之后按 family 存）
        header_fams.append({'id': fid, 'name': f.get('name'), 'index': fi, 'chars': nC, 'covered': fam_cov,
                            'strokes': fam_strokes, 'bytes': fam_bytes, 'offsets': fam_offsets})
        print('font', fid, 'covered', fam_cov, '/', nC, 'bytes', fam_bytes, flush=True)
    header = {'format': 'FST1', 'version': '1.0', 'grid': 256, 'bit_depth': 8,
              'charset': chars, 'charset_size': nC, 'source': 'model/font_stroke_align_hd.bin 32×32 字体骨架 → 8 邻域追踪笔画折线',
              'note': '每家族每字：uint8 笔画数 + 每笔 uint8 点数 + (x,y) uint8；offset 表为该家族每字在 body 中的字节偏移（int32 LE）。',
              'families': header_fams}
    # body 先放所有家族的 offset 表，再放 data
    offsets_blob = bytearray(); data_blob = bytearray()
    # 重新组织：前面 loop 把 packed 直接写入 body；这里按 family 拆出 offset 数组
    # 简单可靠：重扫 header_fams 用 offsets 切片取数据（内存中已有 body，按顺序家族数据连续）
    data_blob = bytes(body)
    off_vals = []; data_cursor = 0
    for hf in header_fams:
        offs = hf.pop('offsets')
        off_vals.append(offs)
        hf['data_start'] = data_cursor
        hf['data_end'] = data_cursor + hf['bytes']
        data_cursor += hf['bytes']
        offsets_blob.extend(struct.pack('<%di' % len(offs), *offs))
    header_bytes = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    out = b'FST1' + struct.pack('<II', len(header_bytes), len(offsets_blob)) + header_bytes + bytes(offsets_blob) + data_blob
    op = os.path.join(ROOT, a.out); os.makedirs(os.path.dirname(op), exist_ok=True); open(op, 'wb').write(out)
    rep = {'format': 'FST1', 'families': len(header_fams), 'charset_size': nC, 'covered_family_chars': covered,
           'max_possible': len(header_fams) * nC, 'strokes': total_strokes, 'points': total_pts,
           'header_bytes': len(header_bytes), 'offsets_bytes': len(offsets_blob), 'data_bytes': len(data_blob),
           'file_bytes': len(out), 'out': a.out, 'elapsed_sec': round(time.time() - t0, 1), 'samples': sample[:8]}
    json.dump(rep, open(os.path.join(ROOT, 'reports/font_stroke_dataset_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # 样例 JSONL（可读，供训练检查）
    sd = os.path.join(ROOT, 'dataset/font_stroke_dataset'); os.makedirs(sd, exist_ok=True)
    with open(os.path.join(sd, 'sample.jsonl'), 'w', encoding='utf-8') as f:
        for smp in sample[:8]:
            f.write(json.dumps(smp, ensure_ascii=False) + '\n')
    print('FONT_STROKE_DATASET', json.dumps({k: rep[k] for k in ('families','charset_size','covered_family_chars','strokes','points','file_bytes','elapsed_sec')}, ensure_ascii=False), flush=True)
    print('samples', json.dumps(sample[:2], ensure_ascii=False)[:360], flush=True)

if __name__ == '__main__': main()
