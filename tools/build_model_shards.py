#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把霜迹大模型、8 档量化码包与 21 个专家拆成可分片加载的文件。

产物目录（默认 web/model_shards/）：
  manifest.json                         顶层清单：字符块划分 + 各模型入口
  <model>/manifest.json                 模型入口（只记录 label/kind 与 index.json 索引文件指针）
  <model>/index.json                    核心索引：基础片、专家一级/二级片、核心子集 coreParts
  <model>/core/...                      核心片拆出的子集（charset / meta / runtime_logic / noise /
                                        trajectory / weights_metrics / codebook / residual_index / residual-XX）
  <model>/base-XX.bin.gz                基础字符片（按字符区间切块）
  <model>/experts/<id>-XX.bin.gz        专家一级=专家包，二级=原型块（每块 <= expert-chunk 条）

设计原则：
  - 原始 raw 分片从 web/big_model_runtime.bin.gz 的 SJRP 预解码包逐字节切片，无量化、无裁剪；
  - 量化档位分片直接从 SJG2 码包（model/glyph_codec.bin 与 web/glyph_codec_data_<id>.js）解码后重排：
    码本、残差索引、残差精确原型都拆成核心子集，基础片按同样字符区间存解码后的 uint8 PQ 索引（m-major）
    + norms，专家片按专家拆子块；
  - 所有分片 gzip 压缩；manifest/index 记录每片 bytes/sha256/count。前端加载器合并出与整包等价模型。
  - 前端整包保留为回退；file:// 离线仍走整包。

用法：
  python3 tools/build_model_shards.py                 # 构建 raw + 全部 8 档
  python3 tools/build_model_shards.py --models raw    # 只构建 raw
  python3 tools/build_model_shards.py --block-size 8000 --expert-chunk 8000 --residual-chunk 2048
"""
import argparse, base64, gzip, hashlib, json, os, re, struct, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT_DEFAULT = ROOT / 'web' / 'model_shards'
ALL_QUANTS = ['pq8-40', 'pq6-40', 'pq5-40', 'pq4-40', 'pq8-20', 'pq6-20', 'pq5-20', 'pq4-20']


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


_CACHE_PATH = None
_CACHE = {}
_STATS = {'written': 0, 'reused': 0, 'unchanged': 0}


def load_build_cache(out_dir: Path):
    """增量构建缓存：记录每片 raw_sha256 与旧文件 bytes/gzip_sha256，命中则完全跳过重压与写盘。"""
    global _CACHE_PATH, _CACHE
    _CACHE_PATH = out_dir / '.shard_build_cache.json'
    _CACHE = {}
    try:
        if _CACHE_PATH.is_file():
            obj = json.loads(_CACHE_PATH.read_text(encoding='utf-8'))
            if isinstance(obj, dict) and isinstance(obj.get('files'), dict):
                _CACHE = obj['files']
    except Exception:
        _CACHE = {}


def save_build_cache():
    if _CACHE_PATH is None:
        return
    try:
        tmp = _CACHE_PATH.with_suffix('.json.tmp')
        tmp.write_text(json.dumps({'format': 'shuangji-shard-build-cache-v1', 'files': _CACHE}, ensure_ascii=False, indent=0), encoding='utf-8')
        os.replace(tmp, _CACHE_PATH)
    except Exception as e:
        print('[cache] save failed:', e, flush=True)


def write_gz(path: Path, data: bytes) -> dict:
    """确定性 gzip（mtime=0）+ 增量复用：数据未变时不重压、不改写文件、哈希不变。"""
    path = Path(path)
    key = str(path.resolve())
    raw_sha = hashlib.sha256(data).hexdigest()
    ent = _CACHE.get(key)
    if isinstance(ent, dict) and ent.get('raw_sha256') == raw_sha and path.is_file():
        try:
            if path.stat().st_size == ent.get('bytes') and sha256(path.read_bytes()) == ent.get('sha256'):
                _STATS['reused'] += 1
                return {'bytes': ent['bytes'], 'raw_bytes': ent['raw_bytes'], 'sha256': ent['sha256']}
        except Exception:
            pass
    gz = gzip.compress(data, 6, mtime=0)
    info = {'bytes': len(gz), 'raw_bytes': len(data), 'sha256': sha256(gz)}
    path.parent.mkdir(parents=True, exist_ok=True)
    existed_same = False
    try:
        if path.is_file() and path.read_bytes() == gz:
            existed_same = True
    except Exception:
        pass
    if not existed_same:
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_bytes(gz)
        os.replace(tmp, path)
    _STATS['unchanged' if existed_same else 'written'] += 1
    _CACHE[key] = {'raw_sha256': raw_sha, **info}
    # 注意：不返回 file 字段，避免调用方 {'file': fn, **info} 时被 basename 覆盖掉 experts/ 等子目录前缀
    return info


def compute_char_ranges(idxs) -> list:
    """把分片包含的全局字符下标压成连续区间 [[start,end],...]，供前端按需分片精确查找。"""
    vals = sorted(set(int(x) for x in idxs))
    ranges = []
    if not vals:
        return ranges
    s = prev = vals[0]
    for v in vals[1:]:
        if v == prev + 1:
            prev = v
            continue
        ranges.append([s, prev])
        s = prev = v
    ranges.append([s, prev])
    return ranges


def clean_expert_file_id(raw_id: str, idx: int, used: set) -> str:
    s = re.sub(r'[^A-Za-z0-9_.-]+', '-', str(raw_id or '')).strip('-') or ('expert-%d' % idx)
    base = s
    n = 2
    while s in used:
        s = '%s-%d' % (base, n)
        n += 1
    used.add(s)
    return s


def write_index_and_manifest(cur: Path, mid: str, kind: str, label: str, idx: dict) -> dict:
    """index.json 是核心索引文件（记录 coreParts / blocks / experts）；manifest.json 是入口指针。"""
    idx = dict(idx)
    idx.update({'format': 'shuangji-model-index-v1', 'version': 1, 'id': mid, 'kind': kind,
                'label': label, 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S')})
    index_path = cur / 'index.json'
    old_index = None
    if index_path.is_file():
        try:
            old_index = json.loads(index_path.read_text(encoding='utf-8'))
        except Exception:
            old_index = None
    same_semantic = isinstance(old_index, dict) and {k: v for k, v in old_index.items() if k != 'generated_at'} == {k: v for k, v in idx.items() if k != 'generated_at'}
    if same_semantic:
        index_bytes = index_path.read_bytes()
    else:
        index_bytes = json.dumps(idx, ensure_ascii=False, indent=1).encode('utf-8')
        tmp = cur / 'index.json.tmp'
        tmp.write_bytes(index_bytes)
        os.replace(tmp, index_path)
    entry = {'format': 'shuangji-model-manifest-v1', 'version': 1, 'id': mid, 'kind': kind,
             'label': label, 'index': {'file': 'index.json', 'bytes': len(index_bytes), 'sha256': sha256(index_bytes)}}
    entry_text = json.dumps(entry, ensure_ascii=False, indent=1)
    mp = cur / 'manifest.json'
    if not (mp.is_file() and mp.read_text(encoding='utf-8') == entry_text):
        mp.write_text(entry_text, encoding='utf-8')
    return entry


def write_core_parts(cur: Path, parts: dict) -> list:
    """parts: [(id, role, filename, bytes)]；返回 index.coreParts 记录列表。"""
    out = []
    core_dir = cur / 'core'
    for cid, role, fn, data in parts:
        info = write_gz(core_dir / fn, data)
        out.append({'id': cid, 'role': role, 'file': 'core/' + fn,
                    'bytes': info['bytes'], 'raw_bytes': info['raw_bytes'], 'sha256': info['sha256']})
    return out


# ---------------------------------------------------------------------------
# raw: 从 web/big_model_runtime.bin.gz (SJRP v1) 切片
# ---------------------------------------------------------------------------
def build_raw(out_dir: Path, block_size: int, expert_chunk: int):
    src = ROOT / 'web' / 'big_model_runtime.bin.gz'
    if not src.is_file():
        raise FileNotFoundError('缺少 %s；先运行 node --max-old-space-size=2800 tools/build_runtime_pack.mjs' % src)
    print('[raw] reading', src, flush=True)
    raw = gzip.decompress(src.read_bytes())
    if raw[:4] != b'SJRP':
        raise ValueError('不是 SJRP 运行时包')
    ver, hl = struct.unpack_from('<II', raw, 4)
    if ver != 1:
        raise ValueError('不支持的 SJRP 版本 %s' % ver)
    header = json.loads(raw[12:12 + hl].decode('utf-8'))
    meta = header.get('meta') or {}
    m = header.get('model') or {}
    D = int(m.get('D') or 400)
    C = int(m.get('C') or 0)
    charset = meta.get('charset') or ''
    if C != len(charset):
        raise ValueError('charset 长度 %d 与模型 C=%d 不一致' % (len(charset), C))
    base = 12 + hl
    cur = out_dir / 'raw'
    cur.mkdir(parents=True, exist_ok=True)
    keep_raw = set()

    # 基础片：每个基础 list 按字符区间 [start,end) 切片，字节 + float32 norms
    list_metas = m.get('lists') or []
    blocks = []
    n_blocks = (C + block_size - 1) // block_size
    list_specs = []
    for li in list_metas:
        ob, lb = int(li['offsetBytes']), int(li['lenBytes'])
        on, ln = int(li['offsetNorms']), int(li['lenNorms'])
        if lb != C * D or ln != C * 4:
            raise ValueError('基础 list 尺寸异常 %s: bytes=%d norms=%d' % (li.get('name'), lb, ln))
        list_specs.append({'name': li.get('name') or 'base', 'C': C,
                           'bytesView': memoryview(raw)[base + ob:base + ob + lb],
                           'normsView': memoryview(raw)[base + on:base + on + ln]})
    for bi in range(n_blocks):
        start = bi * block_size
        end = min(C, start + block_size)
        cnt = end - start
        parts = []
        for spec in list_specs:
            parts.append(spec['bytesView'][start * D:end * D].tobytes())
            parts.append(spec['normsView'][start * 4:end * 4].tobytes())
        blob = b''.join(parts)
        fn = 'base-%02d.bin.gz' % bi
        info = write_gz(cur / fn, blob)
        keep_raw.add(str((cur / fn).resolve()))
        blocks.append({'id': 'b%02d' % bi, 'start': start, 'end': end, 'count': cnt,
                       'file': fn, **info})
        print('[raw] base %s %d-%d %d B' % (fn, start, end, info['bytes']), flush=True)

    # 专家分片：每个 extraList 拆成若干二级子片，子片结构 = idxs int32 + bytes + norms float32
    extra_metas = m.get('extraLists') or []
    experts = []
    used = set()
    expert_dir = cur / 'experts'
    expert_dir.mkdir(parents=True, exist_ok=True)
    for ei, ex in enumerate(extra_metas):
        Ec = int(ex.get('C') or 0)
        if Ec <= 0:
            continue
        oi, li_ = int(ex['offsetIdxs']), int(ex['lenIdxs'])
        ob, lb = int(ex['offsetBytes']), int(ex['lenBytes'])
        on, ln = int(ex['offsetNorms']), int(ex['lenNorms'])
        if li_ != Ec * 4 or lb != Ec * D or ln != Ec * 4:
            raise ValueError('专家尺寸异常 %s: C=%d idxs=%d bytes=%d norms=%d' % (ex.get('name'), Ec, li_, lb, ln))
        idxs_np = np.frombuffer(raw, dtype='<i4', count=Ec, offset=base + oi)
        # 按全局字符下标稳定排序后再切片：同一字的多个字体/字重原型集中在同一片，按需加载一片即可拿到该字全部原型
        order = np.argsort(idxs_np, kind='stable')
        idxs_sorted = idxs_np[order].copy()
        bytes_mat = np.frombuffer(raw, dtype=np.uint8, count=Ec * D, offset=base + ob).reshape(Ec, D)
        norms_np = np.frombuffer(raw, dtype='<f4', count=Ec, offset=base + on)
        eid_raw = ex.get('expertId') or ('extra-%d' % ei)
        eid = clean_expert_file_id(eid_raw, ei, used)
        subshards = []
        n_sub = (Ec + expert_chunk - 1) // expert_chunk
        for si in range(n_sub):
            s = si * expert_chunk
            e = min(Ec, s + expert_chunk)
            sub_order = order[s:e]
            blob = (idxs_sorted[s:e].astype('<i4').tobytes()
                    + bytes_mat[sub_order].tobytes()
                    + norms_np[sub_order].astype('<f4').tobytes())
            fn = 'experts/%s-%02d.bin.gz' % (eid, si)
            info = write_gz(cur / fn, blob)
            keep_raw.add(str((cur / fn).resolve()))
            subshards.append({'file': fn, 'start': s, 'end': e, 'count': e - s,
                              'charRanges': compute_char_ranges(idxs_sorted[s:e]), **info})
        experts.append({'id': eid, 'source_expert_id': str(eid_raw), 'type': ex.get('expertType') or 'extra',
                        'priority': int(ex.get('priority') or 50), 'name': ex.get('name') or eid,
                        'C': Ec, 'shards': subshards})
        print('[raw] expert %s %s C=%d sub=%d' % (eid, ex.get('expertType'), Ec, len(subshards)), flush=True)

    # 核心片拆子集：charset / meta / runtime_logic / noise / trajectory / weights_metrics
    charset_bytes = charset.encode('utf-8')
    meta_only = {k: v for k, v in meta.items() if k not in ('charset', 'runtime_logic', 'noise_model', 'trajectory_model', 'weights', 'metrics')}
    meta_only.update({'name': meta.get('name') or m.get('name') or '通用字形模型', 'fw': int(m.get('fw') or 20), 'fh': int(m.get('fh') or 20), 'D': D, 'charsetSize': C})
    wm = {'weights': meta.get('weights'), 'metrics': meta.get('metrics')}
    parts = [
        ('charset', 'charset', 'charset.bin.gz', charset_bytes),
        ('meta', 'meta', 'meta.json.gz', json.dumps(meta_only, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('runtime_logic', 'runtime_logic', 'runtime-logic.json.gz', json.dumps(meta.get('runtime_logic') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('noise', 'noise_model', 'noise.json.gz', json.dumps(meta.get('noise_model') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('trajectory', 'trajectory_model', 'trajectory.json.gz', json.dumps(meta.get('trajectory_model') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('weights_metrics', 'weights_metrics', 'weights-metrics.json.gz', json.dumps(wm, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
    ]
    core_parts = write_core_parts(cur, parts)
    # 仅清理不再被索引引用的旧分片；未变分片由 write_gz 缓存复用，不删不重写
    for old in cur.glob('base-*.bin.gz'):
        if str(old.resolve()) not in keep_raw:
            old.unlink()
    for old in (cur / 'experts').glob('*.bin.gz'):
        if str(old.resolve()) not in keep_raw:
            old.unlink()
    label = '未量化原始大模型（分片加载 · 逐字节等同 SJRP 整包）'
    idx = {
        'model': 'raw', 'charsetSize': C, 'fw': int(m.get('fw') or 20), 'fh': int(m.get('fh') or 20), 'D': D,
        'blockSize': block_size, 'expertChunk': expert_chunk,
        'baseLists': [{'name': s['name'], 'C': C} for s in list_specs],
        'coreParts': core_parts, 'blocks': blocks, 'experts': experts,
        'source': {'runtimePack': 'web/big_model_runtime.bin.gz', 'bytes': src.stat().st_size,
                   'sourceGzSize': header.get('sourceGzSize'), 'sourceSha256': header.get('sourceSha256')},
    }
    entry = write_index_and_manifest(cur, 'raw', 'raw', label, idx)
    summary = {'id': 'raw', 'kind': 'raw', 'label': label, 'manifest': 'raw/manifest.json',
               'charsetSize': C, 'bits': 0, 'blockSize': block_size, 'expertChunk': expert_chunk}
    print('[raw] index=%d parts=%d blocks=%d experts=%d' % ((cur / 'index.json').stat().st_size, len(core_parts), len(blocks), len(experts)), flush=True)
    return summary


# ---------------------------------------------------------------------------
# quant: 解析 SJG2 (model/glyph_codec.bin 或 web/glyph_codec_data_<id>.js)
# ---------------------------------------------------------------------------
def read_sjg2_bytes(vid: str) -> bytes:
    if vid == 'pq8-40':
        return (ROOT / 'model' / 'glyph_codec.bin').read_bytes()
    p = ROOT / 'web' / ('glyph_codec_data_%s.js' % vid)
    if not p.is_file():
        raise FileNotFoundError('缺少 %s；先运行 python3 tools/build_quant_variants.py --sample 8000' % p)
    txt = p.read_text(encoding='utf-8')
    m = re.search(r'__SJ_QUANT_B64__\[["\']%s["\']\]\s*=\s*"([A-Za-z0-9+/=]+)"' % re.escape(vid), txt)
    if not m:
        raise ValueError('%s 中找不到 __SJ_QUANT_B64__[%s]' % (p, vid))
    return base64.b64decode(m.group(1))


def parse_sjg2(vid: str):
    raw = read_sjg2_bytes(vid)
    if raw[:4] != b'SJG2':
        raise ValueError('不是 SJG2 码包: ' + vid)
    hl = struct.unpack_from('<I', raw, 4)[0]
    header = json.loads(raw[8:8 + hl].decode('utf-8'))
    pos = 8 + hl
    M, K, sd, D = int(header['nsub']), int(header['k']), int(header['subdim']), int(header['D'])
    code_bits = int(header.get('code_bits') or 8)
    codebook = raw[pos:pos + M * K * sd]
    pos += M * K * sd
    code_stride = max(1, (M * code_bits + 7) // 8)
    lists = []
    for meta in (header.get('lists') or []):
        C = int(meta['C'])
        # 与 build_glyph_codec.py 的 pack_codes 完全一致：flat m-major 连续位流，
        # 实际字节数 = ceil(C*M*code_bits/8)，不能按 code_bytes_per_vector*C 读（5-bit×20 子空间会多出半字节/向量）
        nbytes = C * M if code_bits == 8 else (C * M * code_bits + 7) // 8
        block = raw[pos:pos + nbytes]
        pos += nbytes
        if code_bits == 8:
            codes = np.frombuffer(block, dtype=np.uint8, count=C * M).reshape(M, C).copy()
        else:
            bits = np.unpackbits(np.frombuffer(block, dtype=np.uint8), bitorder='little')[:C * M * code_bits]
            bits = bits.reshape(M * C, code_bits).astype(np.uint16)
            weights = (1 << np.arange(code_bits, dtype=np.uint16))
            codes = (bits * weights).sum(axis=1).astype(np.uint8).reshape(M, C).copy()
        lists.append((meta, codes))
    rc = int(header.get('residual_count') or 0)
    residual_idx = np.frombuffer(raw, dtype='<u2', count=rc, offset=pos).copy()
    pos += rc * 2
    residual_bytes = raw[pos:pos + rc * D]
    pos += rc * D
    if pos > len(raw):
        raise ValueError('SJG2 截断: %s pos=%d len=%d' % (vid, pos, len(raw)))
    return header, codebook, lists, residual_idx, residual_bytes


def build_quant(vid: str, out_dir: Path, block_size: int, expert_chunk: int, residual_chunk: int):
    print('[quant %s] reading SJG2' % vid, flush=True)
    header, codebook, lists, residual_idx, residual_bytes = parse_sjg2(vid)
    charset = header['charset']
    C = len(charset)
    M, K, sd, D = int(header['nsub']), int(header['k']), int(header['subdim']), int(header['D'])
    code_bits = int(header.get('code_bits') or 8)
    cur = out_dir / vid
    cur.mkdir(parents=True, exist_ok=True)
    (cur / 'experts').mkdir(parents=True, exist_ok=True)
    keep_q = set()

    cb = np.frombuffer(codebook, dtype=np.uint8).reshape(M, K, sd).astype(np.float32)
    cb_sq = (cb * cb).sum(axis=2)
    base_lists = []
    extra_lists = []
    for meta, codes in lists:
        if meta.get('kind') == 'base':
            if codes.shape[1] != C:
                raise ValueError('base list C=%d != charset %d' % (codes.shape[1], C))
            base_lists.append((meta, codes))
        else:
            extra_lists.append((meta, codes))
    if not base_lists:
        raise ValueError('SJG2 没有 base list')

    # 基础块：每块包含每个 base list：按 m 平面存 C_range 个 uint8 code + norms(C_range float32)
    blocks = []
    n_blocks = (C + block_size - 1) // block_size
    base_meta = []
    for li, (meta, codes) in enumerate(base_lists):
        norms = np.sqrt(sum(cb_sq[m][codes[m]] for m in range(M))).astype(np.float32)
        # 与 glyph_codec.decode 的 `Math.sqrt(s) || 1` 对齐：全零占位向量（如尚未补全的字体风格组）范数记 1 而不是 0
        norms[norms == 0] = 1.0
        base_meta.append({'name': meta.get('name') or ('base-%d' % li), 'C': C, 'norms': norms})
    for bi in range(n_blocks):
        start = bi * block_size
        end = min(C, start + block_size)
        cnt = end - start
        parts = []
        for (meta, codes), bm in zip(base_lists, base_meta):
            for m in range(M):
                parts.append(codes[m, start:end].astype(np.uint8).tobytes())
            parts.append(bm['norms'][start:end].astype('<f4').tobytes())
        blob = b''.join(parts)
        fn = 'base-%02d.bin.gz' % bi
        info = write_gz(cur / fn, blob)
        keep_q.add(str((cur / fn).resolve()))
        blocks.append({'id': 'b%02d' % bi, 'start': start, 'end': end, 'count': cnt,
                       'file': fn, **info})
        if bi == 0 or bi == n_blocks - 1:
            print('[quant %s] base %s %d-%d %d B' % (vid, fn, start, end, info['bytes']), flush=True)

    # 专家片：每个 extra 拆成二级子片；每片 = idxs int32 + [m 平面 Csub uint8] + norms float32
    experts = []
    used = set()
    for ei, (meta, codes) in enumerate(extra_lists):
        Ec = int(codes.shape[1])
        if Ec <= 0:
            continue
        idxs_all = np.frombuffer(base64.b64decode(meta.get('idxs') or ''), dtype='<i4', count=Ec).copy()
        # 与 raw 分片同序：按字符下标稳定排序后再切片，同一字全部字体原型聚在同一专家片
        order = np.argsort(idxs_all, kind='stable')
        idxs_all = idxs_all[order].copy()
        codes = codes[:, order]
        norms_all = np.sqrt(sum(cb_sq[m][codes[m]] for m in range(M))).astype(np.float32)
        norms_all[norms_all == 0] = 1.0
        eid_raw = meta.get('expert_id') or meta.get('expertId') or ('extra-%d' % ei)
        eid = clean_expert_file_id(eid_raw, ei, used)
        subshards = []
        n_sub = (Ec + expert_chunk - 1) // expert_chunk
        for si in range(n_sub):
            s = si * expert_chunk
            e = min(Ec, s + expert_chunk)
            parts = [idxs_all[s:e].astype('<i4').tobytes()]
            for m in range(M):
                parts.append(codes[m, s:e].astype(np.uint8).tobytes())
            parts.append(norms_all[s:e].astype('<f4').tobytes())
            blob = b''.join(parts)
            fn = 'experts/%s-%02d.bin.gz' % (eid, si)
            info = write_gz(cur / fn, blob)
            keep_q.add(str((cur / fn).resolve()))
            subshards.append({'file': fn, 'start': s, 'end': e, 'count': e - s,
                              'charRanges': compute_char_ranges(idxs_all[s:e]), **info})
        experts.append({'id': eid, 'source_expert_id': str(eid_raw),
                        'type': meta.get('expert_type') or meta.get('expertType') or 'extra',
                        'priority': int(meta.get('priority') or 50),
                        'name': meta.get('name') or eid, 'C': Ec, 'shards': subshards})

    # 核心片拆子集：charset / meta / runtime_logic / noise / trajectory / codebook / residual_index / residual-XX
    charset_bytes = charset.encode('utf-8')
    meta_only = {k: v for k, v in header.items() if k not in (
        'charset', 'lists', 'runtime_logic', 'noise_model', 'trajectory_model_q', 'weights', 'metrics',
        'residual_idx_b64')}
    meta_only.update({'name': header.get('name') or '通用字形模型', 'fw': int(header.get('fw') or 20),
                      'fh': int(header.get('fh') or 20), 'D': D, 'charsetSize': C,
                      'nsub': M, 'k': K, 'subdim': sd, 'code_bits': code_bits})
    wm = {'weights': header.get('weights'), 'metrics': header.get('metrics')}
    rc = len(residual_idx)
    parts = [
        ('charset', 'charset', 'charset.bin.gz', charset_bytes),
        ('meta', 'meta', 'meta.json.gz', json.dumps(meta_only, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('runtime_logic', 'runtime_logic', 'runtime-logic.json.gz', json.dumps(header.get('runtime_logic') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('noise', 'noise_model', 'noise.json.gz', json.dumps(header.get('noise_model') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('trajectory', 'trajectory_model', 'trajectory.json.gz', json.dumps(header.get('trajectory_model_q') or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('weights_metrics', 'weights_metrics', 'weights-metrics.json.gz', json.dumps(wm, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        ('codebook', 'codebook', 'codebook.bin.gz', codebook),
        ('residual_index', 'residual_index', 'residual-index.bin.gz', residual_idx.astype('<u2').tobytes()),
    ]
    # 残差精确原型也拆成核心子集（每片 = count uint16 idx + count*D bytes），按 residual_chunk 切
    res_parts = []
    n_res = (rc + residual_chunk - 1) // residual_chunk
    for ri in range(n_res):
        s = ri * residual_chunk
        e = min(rc, s + residual_chunk)
        blob = (residual_idx[s:e].astype('<u2').tobytes()
                + residual_bytes[s * D:e * D])
        fn = 'residual-%02d.bin.gz' % ri
        info = write_gz(cur / 'core' / fn, blob)
        keep_q.add(str((cur / 'core' / fn).resolve()))
        res_parts.append({'id': 'residual-%02d' % ri, 'role': 'residual', 'file': 'core/' + fn,
                          'start': s, 'end': e, 'count': e - s,
                          'bytes': info['bytes'], 'raw_bytes': info['raw_bytes'], 'sha256': info['sha256']})
    core_parts = write_core_parts(cur, parts) + res_parts
    for old in cur.glob('base-*.bin.gz'):
        if str(old.resolve()) not in keep_q:
            old.unlink()
    for old in cur.glob('core/residual-*.bin.gz'):
        if str(old.resolve()) not in keep_q:
            old.unlink()
    for old in (cur / 'experts').glob('*.bin.gz'):
        if str(old.resolve()) not in keep_q:
            old.unlink()
    label = header.get('variant_label') or vid
    idx = {
        'model': vid, 'charsetSize': C, 'bits': code_bits, 'nsub': M, 'k': K, 'subdim': sd, 'D': D,
        'fw': int(header.get('fw') or 20), 'fh': int(header.get('fh') or 20),
        'blockSize': block_size, 'expertChunk': expert_chunk, 'residualChunk': residual_chunk,
        'baseLists': [{'name': bm['name'], 'C': C} for bm in base_meta],
        'nVectors': int(header.get('n_vectors') or 0),
        'reconCosine': float(header.get('recon_cosine_mean') or 0),
        'reconCosineP05': float(header.get('recon_cosine_p05') or 0),
        'residualCount': rc, 'sourceBytes': int(header.get('source_bytes') or 0),
        'coreParts': core_parts, 'blocks': blocks, 'experts': experts,
        'source': {'variant': vid, 'fullBytes': len(read_sjg2_bytes(vid))},
    }
    entry = write_index_and_manifest(cur, vid, 'quant', label, idx)
    summary = {'id': vid, 'kind': 'quant', 'label': label, 'manifest': '%s/manifest.json' % vid,
               'charsetSize': C, 'bits': code_bits, 'blockSize': block_size, 'expertChunk': expert_chunk,
               'reconCosine': idx['reconCosine']}
    print('[quant %s] index=%d parts=%d blocks=%d experts=%d' % (vid, (cur / 'index.json').stat().st_size, len(core_parts), len(blocks), len(experts)), flush=True)
    return summary


def write_top_manifest(out_dir: Path, models: dict, block_size: int):
    order = ['raw'] + ALL_QUANTS
    entries = [models[x] for x in order if x in models]
    top = {'format': 'shuangji-model-shards-v1', 'version': 1,
           'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
           'note': '分片模型顶层清单；每个模型入口 manifest 指向核心索引 index.json（核心子集 coreParts + 基础片 + 专家一级/二级片）。',
           'blockSize': block_size, 'models': entries}
    mp = out_dir / 'manifest.json'
    old = None
    if mp.is_file():
        try:
            old = json.loads(mp.read_text(encoding='utf-8'))
        except Exception:
            old = None
    if isinstance(old, dict) and {k: v for k, v in old.items() if k != 'generated_at'} == {k: v for k, v in top.items() if k != 'generated_at'}:
        return
    mp.write_text(json.dumps(top, ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', default=str(OUT_DEFAULT))
    ap.add_argument('--models', default='all', help='all 或逗号分隔：raw,pq8-40,...')
    ap.add_argument('--block-size', type=int, default=8000)
    ap.add_argument('--expert-chunk', type=int, default=8000)
    ap.add_argument('--residual-chunk', type=int, default=2048)
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    load_build_cache(out_dir)
    want = args.models.strip()
    targets = (['raw'] + ALL_QUANTS) if want in ('all', '') else [x.strip() for x in want.split(',') if x.strip()]
    models = {}
    for mid in ['raw'] + ALL_QUANTS:
        mp = out_dir / mid / 'manifest.json'
        if mp.is_file():
            try:
                ent = json.loads(mp.read_text(encoding='utf-8'))
                # 旧版没有 index 指针的跳过（重新构建对应模型时会覆盖）
                if isinstance(ent.get('index'), dict):
                    models[mid] = {'id': ent.get('id', mid), 'kind': ent.get('kind', 'raw' if mid == 'raw' else 'quant'),
                                   'label': ent.get('label', mid), 'manifest': '%s/manifest.json' % mid,
                                   'blockSize': args.block_size, 'expertChunk': args.expert_chunk}
                    # 从 index 补体积/位数信息
                    try:
                        ix = json.loads((out_dir / mid / 'index.json').read_text(encoding='utf-8'))
                        models[mid].update({'charsetSize': ix.get('charsetSize'), 'bits': ix.get('bits', 0),
                                            'blockSize': ix.get('blockSize', args.block_size),
                                            'expertChunk': ix.get('expertChunk', args.expert_chunk)})
                    except Exception:
                        pass
            except Exception:
                pass
    for mid in targets:
        if mid == 'raw':
            models[mid] = build_raw(out_dir, args.block_size, args.expert_chunk)
        elif mid in ALL_QUANTS:
            models[mid] = build_quant(mid, out_dir, args.block_size, args.expert_chunk, args.residual_chunk)
        else:
            raise SystemExit('未知模型: %s' % mid)
    write_top_manifest(out_dir, models, args.block_size)
    save_build_cache()
    print('INCREMENTAL_STATS', json.dumps(_STATS, ensure_ascii=False), flush=True)
    print('DONE', out_dir, 'models=', ','.join(models.keys()), flush=True)


if __name__ == '__main__':
    main()
