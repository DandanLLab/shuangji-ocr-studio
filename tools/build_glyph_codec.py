#!/usr/bin/env python3
"""把大模型字形原型压成「子码本 + 索引」字形编码（Product Quantization）。

思路对齐芝麻/绿豆 TTS：大信息量放在码表和索引里，运行时只做查表相加，
不再保存 23 万条 400 维浮点/字节原型。输出：
  model/glyph_codec.bin        二进制（file:// 与训练校验用）
  web/glyph_codec_data.js      单文件离线 JS 资源（base64）
"""
import argparse, base64, json, math, os, struct, sys, time
import numpy as np
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def b64d(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype=np.uint8)


def collect_lists(big):
    """按运行时 loadGlyphModelObject 的顺序收集所有原型列表。"""
    out = []
    p = big['prototypes']
    for i, s in enumerate(p.get('centroid') or []):
        pass
    def add(name, chars, cents, meta=None, kind='extra'):
        cs = list(chars)
        vecs = []
        # 大模型里某些 extra 的 charset 长度与 centroid 可能不完全一致；按运行时逻辑对齐
        for i in range(min(len(cs), len(cents))):
            vecs.append(b64d(cents[i])[:400])
        if not vecs:
            return
        raw_arr = np.stack(vecs).astype(np.uint8)
        arr = raw_arr.astype(np.float32)
        # 关键：原型只用于余弦相似度，先按单位长度归一化再量化；否则粗笔/稀疏字因范数差异把码本带偏
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        arr = np.clip(np.rint(arr / np.maximum(norms, 1e-6) * 255.0), 0, 255).astype(np.uint8)
        mm = dict(meta or {}); mm['kind'] = kind
        out.append(dict(name=name, chars=cs[:len(vecs)], arr=arr, raw=raw_arr, meta=mm))
    add('大模型主原型', big['charset'], p.get('centroid') or [], kind='base')
    for gname, arr in (p.get('by_group') or {}).items():
        add('字体分组·' + gname, big['charset'], arr, kind='base')
    for ex in (p.get('extra') or []):
        add(ex.get('name', 'extra') + '·主', ex.get('charset', ''), ex.get('centroid') or [],
            {k: ex[k] for k in ('expert_type', 'expert_id', 'priority') if k in ex}, kind='extra')
        # 运行时只读取 extra.centroid（分字体数据已拼在 extra.charset / centroid 里）；fonts 仅是元数据
    return out


def kmeans_cb(samples, K, crit_iter=14, seed=7):
    cv2.setRNGSeed(seed)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, crit_iter, 0.2)
    _, labels, centers = cv2.kmeans(samples.astype(np.float32), K, None, crit, 1, cv2.KMEANS_PP_CENTERS)
    return np.clip(np.rint(centers), 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', default=os.path.join(ROOT, 'model/big_model.json'))
    ap.add_argument('--out-bin', default=os.path.join(ROOT, 'model/glyph_codec.bin'))
    ap.add_argument('--out-js', default=os.path.join(ROOT, 'web/glyph_codec_data.js'))
    ap.add_argument('--nsub', type=int, default=20)
    ap.add_argument('--k', type=int, default=256)
    ap.add_argument('--bits', type=int, default=8, help='索引比特位宽：8=原 256 码字；6/5/4 为低比特量化（K=2^bits，按位打包）')
    ap.add_argument('--sample', type=int, default=12000)
    ap.add_argument('--variant-id', default='', help='量化档位 ID（默认 pq{bits}-{nsub}）')
    ap.add_argument('--variant-label', default='', help='量化档位显示名')
    ap.add_argument('--meta-out', default='', help='可选：写出该档位元数据 JSON')
    args = ap.parse_args()

    t0 = time.time()
    big = json.load(open(args.input, encoding='utf-8'))
    lists = collect_lists(big)
    total_vecs = sum(len(x['arr']) for x in lists)
    print('lists', len(lists), 'vectors', total_vecs, 'load %.1fs' % (time.time() - t0), flush=True)
    D = 400
    if args.nsub <= 0 or D % args.nsub:
        raise SystemExit('nsub 必须整除 400')
    M = args.nsub
    sd = D // M
    bits = int(args.bits)
    if bits not in (4, 5, 6, 8):
        raise SystemExit('bits 只支持 4/5/6/8')
    K = args.k if bits == 8 else (1 << bits)
    code_bits = bits
    variant_id = args.variant_id or f'pq{bits}-{M}'
    variant_label = args.variant_label or f'{bits}-bit · PQ {M}×{K}'

    rng = np.random.default_rng(20261231)
    all_arr = np.concatenate([x['arr'] for x in lists], axis=0)
    if len(all_arr) > args.sample:
        pick = rng.choice(len(all_arr), args.sample, replace=False)
        sample = all_arr[pick]
    else:
        sample = all_arr
    print('kmeans sample', sample.shape, 'M', M, 'K', K, 'subdim', sd, flush=True)

    codebooks = np.zeros((M, K, sd), dtype=np.uint8)
    for m in range(M):
        s = sample[:, m * sd:(m + 1) * sd].astype(np.float32)
        cb = kmeans_cb(s, K)
        codebooks[m] = cb
        print('  sub %02d/%d done %.1fs' % (m + 1, M, time.time() - t0), flush=True)

    # 编码所有列表：codes 布局 [m, c]
    encoded = []
    for ci, item in enumerate(lists):
        arr = item['arr'].astype(np.float32)
        C = len(arr)
        codes = np.zeros((M, C), dtype=np.uint8)
        for m in range(M):
            x = arr[:, m * sd:(m + 1) * sd]
            cb = codebooks[m].astype(np.float32)
            # 距离 = |x|^2 + |cb|^2 - 2 x·cb，逐块避免大矩阵
            cb2 = (cb * cb).sum(1)
            out = np.empty(C, dtype=np.uint8)
            step = 4096
            for s0 in range(0, C, step):
                xb = x[s0:s0 + step]
                dist = cb2[None, :] - 2.0 * (xb @ cb.T)
                out[s0:s0 + step] = np.argmin(dist, axis=1).astype(np.uint8)
            codes[m] = out
        encoded.append(codes)
        print('  encode list %02d/%d C=%d %.1fs' % (ci + 1, len(lists), C, time.time() - t0), flush=True)

    # 微型残差码表：ASCII 全部 + 形近字重排器涉及的字，保留精确原型（≈1% 体积），
    # 修正低位宽码本对细笔画/形近字造成的边界误差。
    residual_chars = set(chr(c) for c in range(33, 127))
    rr_path = os.path.join(ROOT, 'model/targeted_reranker.json')
    if os.path.exists(rr_path):
        try:
            for p in (json.load(open(rr_path, encoding='utf-8')).get('pairs') or []):
                residual_chars.add(p.get('a')); residual_chars.add(p.get('b'))
        except Exception:
            pass
    residual_chars.update(list('噪清沽嗓喋查鲁雪网码系本中文字验证密码登录注册成功数据模轨迹测试样本信号网络系统输入汉母×'))
    residual_chars.discard(None)
    gchars = big['charset']; gmap0 = {ch: i for i, ch in enumerate(gchars)}
    res_idx = []; res_vecs = []
    for li, item in enumerate(lists):
        # ASCII 与形近字残差保留全部原型组（含字体/字重包），存原始字节确保余弦评分与原大模型逐位一致
        src_chars = item['chars']
        raw_src = item['raw']
        for c in range(len(raw_src)):
            ch = src_chars[c] if c < len(src_chars) else None
            gi = gmap0.get(ch, -1) if ch is not None else -1
            if gi >= 0 and ch in residual_chars:
                res_idx.append(gi); res_vecs.append(raw_src[c].astype(np.uint8).tobytes())
    print('residual vectors', len(res_vecs), 'chars', len(residual_chars), 'bytes', len(res_vecs) * 400, flush=True)

    # 质量自检：随机抽样重建余弦相似度
    cs = []
    for _ in range(4000):
        item = lists[int(rng.integers(0, len(lists)))]
        if not len(item['arr']):
            continue
        c = int(rng.integers(0, len(item['arr'])))
        ci = lists.index(item)
        rec = np.concatenate([codebooks[m, encoded[ci][m, c]].astype(np.float32) for m in range(M)])
        orig = item['arr'][c].astype(np.float32)
        den = (np.linalg.norm(rec) * np.linalg.norm(orig)) or 1.0
        cs.append(float(rec @ orig / den))
    cs = np.array(cs)
    print('reconstruction cosine mean %.4f p05 %.4f min %.4f' % (cs.mean(), np.percentile(cs, 5), cs.min()), flush=True)

    # 轨迹块也量化：坐标/宽高由 float 压成 uint8（1/255 精度），运行时还原成小数
    qtraj = None
    tm = big.get('trajectory_model')
    if tm:
        qtraj = {'format': tm.get('format'), 'version': tm.get('version'), 'name': tm.get('name'),
                 'metrics': tm.get('metrics'), 'created': tm.get('created'), 'quantized': 'uint8/255', 'patterns': []}
        for p in (tm.get('patterns') or []):
            qb = []
            for b in (p.get('blocks') or []):
                qb.append([max(0, min(255, int(round(float(b.get(k, 0)) * 255)))) for k in ('x', 'y', 'w', 'h')])
            qtraj['patterns'].append({'fp': p.get('fp'), 'w': p.get('w'), 'h': p.get('h'), 'blocks': qb})
    header = {
        'format': 'snow-glyph-codec', 'version': '1.0', 'name': big.get('name', '大模型'),
        'variant_id': variant_id, 'variant_label': variant_label, 'bit_width': code_bits,
        'quant_sample': int(args.sample),
        'charset': big['charset'], 'fw': 20, 'fh': 20, 'D': D,
        'nsub': M, 'k': K, 'subdim': sd, 'code_bits': code_bits,
        'lists': [], 'noise_model': big.get('noise_model'), 'trajectory_model_q': qtraj,
        'weights': big.get('weights'), 'metrics': big.get('metrics'),
        'source_bytes': int(total_vecs * D), 'n_vectors': int(total_vecs),
        'recon_cosine_mean': float(cs.mean()), 'recon_cosine_p05': float(np.percentile(cs, 5)),
    }
    blobs = []
    gmap = {ch: i for i, ch in enumerate(big['charset'])}
    def pack_codes(codes, b):
        if b == 8:
            return codes.tobytes()
        flat = codes.reshape(-1)  # m-major 顺序：m*C+c
        bitarr = np.unpackbits(flat[:, None], axis=1, bitorder='little')[:, :b].reshape(-1)
        return np.packbits(bitarr, bitorder='little').tobytes()
    meta_code_bytes = int((M * code_bits + 7) // 8)
    header['code_bytes_per_vector'] = meta_code_bytes
    for item, codes in zip(lists, encoded):
        meta = dict(item['meta'])
        meta.update({'name': item['name'], 'C': int(codes.shape[1])})
        if meta.get('kind') == 'extra':
            # 额外专家原型只覆盖部分字符，存全局字符下标（与运行时 extra.idxs 对齐）
            idx = np.array([gmap.get(ch, -1) for ch in item['chars']], dtype=np.int32)
            meta['idxs'] = base64.b64encode(idx.astype('<i4').tobytes()).decode('ascii')
        header['lists'].append(meta)
        blobs.append(pack_codes(codes, code_bits))
    header['codebook_bytes'] = int(codebooks.size)
    logic_p = os.path.join(ROOT, 'model/runtime_logic.json')
    if os.path.isfile(logic_p):
        header['runtime_logic'] = json.load(open(logic_p, encoding='utf-8'))
    header['residual_count'] = len(res_vecs)
    header['residual_idx_b64'] = base64.b64encode(np.array(res_idx, dtype='<u2').tobytes()).decode('ascii')
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJG2' + struct.pack('<I', len(hb)) + hb + codebooks.tobytes() + b''.join(blobs) + np.array(res_idx, dtype='<u2').tobytes() + b''.join(res_vecs)
    os.makedirs(os.path.dirname(args.out_bin), exist_ok=True)
    open(args.out_bin, 'wb').write(payload)
    b64 = base64.b64encode(payload).decode('ascii')
    js = '// 字形编码：%s · %d-bit 比特量化子码本 + 索引（%d 条原型，原始 %d 字节，码包 %d 字节，重建余弦均值 %.4f）\n' % (
        variant_label, code_bits, total_vecs, total_vecs * D, len(payload), cs.mean())
    js += 'window.__SJ_QUANT_B64__ = window.__SJ_QUANT_B64__ || {};\n'
    js += 'window.__SJ_QUANT_B64__[%s] = %s;\n' % (json.dumps(variant_id), json.dumps(b64))
    js += 'window.__SHUANGJI_GLYPH_CODEC_B64__ = window.__SJ_QUANT_B64__[%s];\n' % json.dumps(variant_id)
    open(args.out_js, 'w', encoding='utf-8').write(js)
    meta = {
        'id': variant_id, 'label': variant_label, 'bits': code_bits, 'nsub': int(M), 'k': int(K),
        'subdim': int(sd), 'sample': int(args.sample), 'n_vectors': int(total_vecs),
        'bytes': int(len(payload)), 'js_bytes': int(len(js.encode('utf-8'))),
        'residual_count': int(len(res_vecs)), 'recon_cosine_mean': float(cs.mean()),
        'recon_cosine_p05': float(np.percentile(cs, 5)), 'source_bytes': int(total_vecs * D),
        'out_bin': os.path.relpath(args.out_bin, ROOT), 'out_js': os.path.relpath(args.out_js, ROOT),
    }
    if args.meta_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.meta_out)), exist_ok=True)
        json.dump(meta, open(args.meta_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('WROTE', args.out_bin, len(payload), 'bytes;', args.out_js, len(js), 'chars; total %.1fs' % (time.time() - t0))
    print('ratio %.1fx vs raw prototype bytes' % (total_vecs * D / len(payload)))


if __name__ == '__main__':
    main()
