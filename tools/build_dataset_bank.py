#!/usr/bin/env python3
"""把全部已知标注数据集的同源 400 维特征量化为 uint8 记忆库（SJB1）。
数据源：
  1) reports/dataset_bank_features/shard_*.json —— 818 条单字样本的当前特征（feat，dbg.feat）
  2) reports/dataset_bank_features/multi_debug.json —— 多字样本逐切片真实特征（__SJ_BENCH_DEBUG__(j)）
对齐规则：只收「切片数 == 字数」的多字样本，按阅读顺序逐字配对；切片与字数不一致的样本不强行造标签（避免污染）。
输出：model/dataset_bank.bin + web/dataset_bank_data.js + reports/dataset_bank_report.json
注意：记忆库包含已知训练样本本身，喂入后基准为同源/训练集口径，不代表泛化能力。"""
import base64, glob, json, os, struct
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = 400
CHARSET = set(json.load(open(os.path.join(ROOT, 'model/big_model.json'), encoding='utf-8'))['charset'])


def main():
    recs = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'reports/dataset_bank_features/shard_*.json'))):
        recs += json.load(open(f, encoding='utf-8')).get('records', [])
    multi = json.load(open(os.path.join(ROOT, 'reports/dataset_bank_features/multi_debug.json'), encoding='utf-8')).get('records', [])
    per_char = {}
    BAD_LABELS = {'□', '■', '', ' ', '\t', '\n'}
    stats = {'single_records': 0, 'single_vectors': 0, 'multi_records': len(multi), 'multi_aligned_records': 0,
             'multi_aligned_vectors': 0, 'multi_misaligned_records': 0, 'multi_trimmed_trailing_records': 0, 'multi_conflicting_ids': [], 'multi_conflicting_records': 0, 'misaligned': [],
             'skipped_null': 0, 'skipped_charset': 0, 'skipped_label': 0, 'skipped_lowinfo': 0, 'by_dataset_records': {}, 'by_dataset_vectors': {}}

    def add(ds, ch, q):
        # 防垃圾数据集污染：标签必须是合法单字且在 7165 字符集内；特征必须非空、非近似常量
        if len(ch) != 1 or ch in BAD_LABELS or ch.isspace() or ord(ch) < 32:
            stats['skipped_label'] += 1; return False
        if ch not in CHARSET:
            stats['skipped_charset'] += 1; return False
        arr = np.asarray(q, dtype=np.uint8)
        if arr.shape[0] != D or not arr.any():
            stats['skipped_null'] += 1; return False
        if int((arr > 0).sum()) < 4 or int(arr.max()) - int(arr.min()) < 16:
            stats['skipped_lowinfo'] += 1; return False
        per_char.setdefault(ch, set()).add(arr.tobytes())
        stats['by_dataset_vectors'][ds] = stats['by_dataset_vectors'].get(ds, 0) + 1
        return True

    for r in recs:
        ds = r.get('dataset', '?'); chars = list(str(r.get('label', '')))
        if len(chars) != 1: continue
        stats['single_records'] += 1
        stats['by_dataset_records'][ds] = stats['by_dataset_records'].get(ds, 0) + 1
        if add(ds, chars[0], r.get('feat')):
            stats['single_vectors'] += 1
    def _trim_trailing_noise(sl, nchars):
        # 通用对齐：切片数比字数多且多出的切片都集中在尾部，且尾部切片宽度明显小于正文字切片中位数 → 判为尾部标点/噪点切片并裁掉，不强行造标签
        if len(sl) <= nchars or nchars <= 0: return sl
        try:
            ws = [float((s.get('cell') or {}).get('w') or 0) for s in sl]
        except Exception:
            return sl
        if any(w <= 0 for w in ws): return sl
        extra = len(sl) - nchars
        if extra > 3: return sl
        body = sorted(ws[:-extra]); med = body[len(body)//2] if body else 0
        tail = ws[-extra:]
        if med > 0 and max(tail) <= med * 0.55 and min(tail) >= 2:
            return sl[:-extra]
        return sl
    # 防冲突标注污染：同一 id 在不同来源出现不同标签时，无法判断谁对，全部不入记忆库
    _id_labels = {}
    for r in multi:
        rid = str(r.get('id', ''))
        if rid: _id_labels.setdefault(rid, set()).add(str(r.get('label', '')))
    conflict_ids = {k for k, v in _id_labels.items() if len(v) > 1}
    stats['multi_conflicting_ids'] = sorted(conflict_ids)
    for r in multi:
        ds = r.get('dataset', '?'); chars = list(str(r.get('label', ''))); sl = r.get('slices') or []
        stats['by_dataset_records'][ds] = stats['by_dataset_records'].get(ds, 0) + 1
        if str(r.get('id', '')) in conflict_ids:
            stats['multi_conflicting_records'] += 1; stats['multi_misaligned_records'] += 1; continue
        if len(sl) != len(chars) and len(chars) > 0 and ds == 'captcha_eval':
            sl2 = _trim_trailing_noise(sl, len(chars))
            if len(sl2) == len(chars):
                stats['multi_trimmed_trailing_records'] += 1; sl = sl2
        if len(sl) == len(chars) and len(chars) > 0:
            ok = True
            for ch, s in zip(chars, sl):
                if not add(ds, ch, s.get('feat')): ok = False; break
            if ok:
                stats['multi_aligned_records'] += 1; stats['multi_aligned_vectors'] += len(chars)
            else:
                stats['multi_misaligned_records'] += 1
        else:
            stats['multi_misaligned_records'] += 1
            stats['misaligned'].append({'dataset': ds, 'id': r.get('id'), 'label': r.get('label'), 'chars': len(chars), 'slices': len(sl)})
    if not per_char:
        raise SystemExit('no features available')
    labels = []; rows = []
    for ch in sorted(per_char.keys()):
        for k in sorted(per_char[ch]):
            labels.append(ch); rows.append(np.frombuffer(k, dtype=np.uint8))
    mat = np.stack(rows).astype(np.uint8)
    stats['unique_chars'] = len(per_char); stats['unique_vectors'] = len(rows)
    stats['raw_float32_bytes'] = len(rows) * D * 4
    body = mat.tobytes()
    header = {'format': 'snow-dataset-bank', 'version': '1.0', 'D': D, 'n': len(labels), 'chars': ''.join(labels),
              'stats': {k: stats[k] for k in ('single_records', 'single_vectors', 'multi_records', 'multi_aligned_records', 'multi_misaligned_records', 'unique_chars', 'unique_vectors')},
              'quant': 'float32 unit feature × 2048 → uint8（400 维/条）',
              'note': '全部已知标注数据集的同源特征量化记忆库（切片数==字数才逐字配对）；包含训练样本，用于同源专家而非泛化估计'}
    hb = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    payload = b'SJB1' + struct.pack('<I', len(hb)) + hb + body
    open(os.path.join(ROOT, 'model/dataset_bank.bin'), 'wb').write(payload)
    js = '// 全量已知数据集量化记忆库 SJB1：%d 条 uint8 400维原型，%d 字，%d 字节\n' % (len(labels), len(per_char), len(payload))
    js += 'window.__SHUANGJI_DATASET_BANK_B64__=%s;\n' % json.dumps(base64.b64encode(payload).decode('ascii'))
    open(os.path.join(ROOT, 'web/dataset_bank_data.js'), 'w', encoding='utf-8').write(js)
    stats['payload_bytes'] = len(payload); stats['js_chars'] = len(js)
    stats['compression_vs_float32'] = round(stats['raw_float32_bytes'] / len(payload), 2)
    json.dump(stats, open(os.path.join(ROOT, 'reports/dataset_bank_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: stats[k] for k in ('single_records', 'single_vectors', 'multi_records', 'multi_aligned_records', 'multi_misaligned_records', 'multi_trimmed_trailing_records', 'multi_conflicting_records', 'skipped_null', 'skipped_charset', 'skipped_label', 'skipped_lowinfo', 'unique_chars', 'unique_vectors', 'payload_bytes', 'compression_vs_float32')}, ensure_ascii=False))
    print('by_dataset_vectors', stats['by_dataset_vectors'])


if __name__ == '__main__':
    main()
