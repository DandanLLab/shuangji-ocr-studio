#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 build_font_stroke_dataset.py 按字体家族并行生成的 FST1 分片合并为单个 FST1 文件。"""
import os, sys, json, struct, glob

def read_part(path):
    raw = open(path, 'rb').read()
    if raw[:4] != b'FST1': raise ValueError('bad FST1 ' + path)
    hlen, olen = struct.unpack('<II', raw[4:12])
    header = json.loads(raw[12:12 + hlen].decode('utf-8'))
    off_start = 12 + hlen
    data = raw[off_start + olen:]
    # 解析 offsets 表
    off_vals = []; families = []
    pos = off_start
    for hf in header.get('families', []):
        n = int(hf.get('chars') or header.get('charset_size') or 0)
        vals = list(struct.unpack('<%di' % n, raw[pos:pos + 4 * n])); pos += 4 * n
        families.append((hf, vals))
    return header, families, data

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--parts', default='/tmp/fst_parts')
    ap.add_argument('--out', default='model/font_stroke_trajectories.bin')
    ap.add_argument('--report', default='reports/font_stroke_dataset_report.json')
    ap.add_argument('--gzip', action='store_true', help='仅输出 .bin.gz 并删除未压缩临时文件，避免超过 GitHub 100MB 单文件限制')
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = sorted(glob.glob(os.path.join(a.parts, '*.bin')))
    if not files: raise SystemExit('no parts in ' + a.parts)
    all_fams = []; all_offs_val = []; merged_data = bytearray(); base = 0; charset = None; covered = 0; strokes = 0; points = 0
    for fp in files:
        h, fams, data = read_part(fp)
        if charset is None: charset = h.get('charset')
        for hf, vals in fams:
            hf = dict(hf)
            hf['data_start'] = base
            hf['data_end'] = base + len(data)
            hf['bytes'] = len(data)
            all_fams.append(hf); all_offs_val.append(vals)
            covered += int(hf.get('covered') or 0); strokes += int(hf.get('strokes') or 0)
        merged_data.extend(data); base += len(data)
    # 统计 points 保存在 parts reports 中无法直接汇总；这里按数据重新计数
    pos = 0; pts = 0
    while pos < len(merged_data):
        ns = merged_data[pos]; pos += 1
        for _ in range(ns):
            if pos >= len(merged_data): break
            np = merged_data[pos]; pos += 1
            pts += np; pos += np * 2
            if pos > len(merged_data): break
    # 重新写 header（charset/fams）
    offs_blob = bytearray()
    for vals in all_offs_val:
        offs_blob.extend(struct.pack('<%di' % len(vals), *vals))
    header = {'format': 'FST1', 'version': '1.0', 'grid': 256, 'bit_depth': 8,
              'charset_size': len(charset or ''), 'charset': charset or '',
              'source': 'model/font_stroke_align_hd.bin 32×32 字体骨架 → 8 邻域追踪笔画折线',
              'note': '每家族每字：uint8 笔画数 + 每笔 uint8 点数 + (x,y) uint8；offset 表为该家族每字在本家族 data_start 起的字节偏移（int32 LE）。',
              'families': all_fams}
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    out = b'FST1' + struct.pack('<II', len(hb), len(offs_blob)) + hb + bytes(offs_blob) + bytes(merged_data)
    op = os.path.join(root, a.out); os.makedirs(os.path.dirname(op), exist_ok=True); open(op, 'wb').write(out)
    if a.gzip:
        import gzip as _gz
        gzp = op + '.gz'
        with _gz.open(gzp, 'wb', compresslevel=9) as fz: fz.write(out)
        os.remove(op); op = gzp
    rep = {'format': 'FST1', 'families': len(all_fams), 'charset_size': len(charset or ''), 'covered_family_chars': covered,
           'max_possible': len(all_fams) * len(charset or ''), 'strokes': strokes, 'points': pts,
           'header_bytes': len(hb), 'offsets_bytes': len(offs_blob), 'data_bytes': len(merged_data),
           'file_bytes': len(out), 'out': os.path.relpath(op, root), 'gzip_bytes': (os.path.getsize(op) if a.gzip else None), 'parts': len(files)}
    rp = os.path.join(root, a.report); os.makedirs(os.path.dirname(rp), exist_ok=True)
    json.dump(rep, open(rp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('MERGED', json.dumps(rep, ensure_ascii=False))

if __name__ == '__main__': main()
