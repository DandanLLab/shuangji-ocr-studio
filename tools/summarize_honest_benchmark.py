#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""聚合诚实验收基准分片报告：严格整串 / 归一化整串 / 字级准确率，并合并缺失素材与字体报告。"""
import json, glob, os, sys, unicodedata
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def norm(s):
    s = str(s or '').strip()
    out = []
    for c in s:
        o = ord(c)
        if 0xFF01 <= o <= 0xFF5E: c = chr(o - 0xFEE0)
        if c == '\u3000': c = ' '
        if c.isspace(): continue
        out.append(c)
    return ''.join(out).lower()

def lev(a, b):
    n, m = len(a), len(b)
    if not n and not m: return 0
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]; dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j-1] + 1, prev + (a[i-1] != b[j-1]))
            prev = cur
    return dp[m]

def char_level(exp, got):
    exp = norm(exp); got = norm(got)
    if not exp: return 0, 0
    d = lev(exp, got)
    # 对齐正确字数近似：长度 - 编辑距离，按期望字数计算比例；错位替换/漏字都会被扣
    return max(0, len(exp) - d), len(exp)

def main():
    # 可选目录覆盖：python3 tools/summarize_honest_benchmark.py reports/honest_v35 [out.json]
    shard_dir = sys.argv[1] if len(sys.argv) > 1 else 'reports/honest'
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'reports/full_benchmark_honest.json')
    shard_files = sorted(glob.glob(os.path.join(ROOT, shard_dir, 'shard*.json')))
    by_key = {}
    errors = []
    for f in shard_files:
        d = json.load(open(f, encoding='utf-8'))
        errors += d.get('pageErrors', [])
        for r in d.get('records', []): by_key[r['dataset'] + '|' + r['id']] = r
    manifest = json.load(open(os.path.join(ROOT, 'reports/bench_manifest/manifest.json'), encoding='utf-8'))
    missing = json.load(open(os.path.join(ROOT, 'reports/bench_manifest/missing.json'), encoding='utf-8'))
    summary = {}
    # 基准对齐：旧分片里 universal 用旧下标 id，修复后的 manifest 用 source 作为 id。
    # 1) 修复回来的 808 条 universal 样本与 imported_ddddocr_teacher / imported_llm_synth 是同一批图，直接复用同源结果；
    # 2) 原 252 条 universal 样本按 source 文件名 + label 对齐旧分片结果。
    imported_by_sid = {}
    for k, r in by_key.items():
        if r.get('dataset') in ('imported_ddddocr_teacher', 'imported_llm_synth') and r.get('id'):
            imported_by_sid[r['id']] = r
    old_uni = {}
    for k, r in by_key.items():
        if r.get('dataset') == 'universal':
            key = (os.path.basename(str(r.get('source', ''))), str(r.get('label', '')).strip())
            old_uni.setdefault(key, r)
    aligned_reused = 0; aligned_matched = 0
    for item in manifest:
        r = by_key.get(item['dataset'] + '|' + item['id'])
        if not r and item['dataset'] == 'universal':
            sid = item.get('source_id', '')
            if sid in imported_by_sid:
                r = imported_by_sid[sid]; aligned_reused += 1
            else:
                key = (os.path.basename(str(item.get('source', ''))), str(item.get('label', '')).strip())
                r = old_uni.get(key)
                if r: aligned_matched += 1
        if not r: continue
        ds = item['dataset']; s = summary.setdefault(ds, {'n': 0, 'exact': 0, 'norm': 0, 'char_ok': 0, 'char_n': 0, 'single_n': 0, 'single_exact': 0, 'single_norm': 0, 'timeouts': 0, 'fails': [], 'chars_n': 0})
        exp = item.get('label', '')
        if not exp:  # 无标注截图只记录输出，不计分
            continue
        got = r.get('got', '')
        s['n'] += 1
        e = exp.strip(); g = got.strip()
        strict = (e == g)
        nrm = (norm(e) == norm(g))
        s['exact'] += int(strict); s['norm'] += int(nrm)
        if r.get('timeout'): s['timeouts'] += 1
        if len(e) == 1:
            s['single_n'] += 1; s['single_exact'] += int(strict); s['single_norm'] += int(nrm)
        co, cn = char_level(e, got); s['char_ok'] += co; s['char_n'] += cn; s['chars_n'] += len(e)
        if not nrm and len(s['fails']) < 12: s['fails'].append({'id': item['id'], 'exp': e, 'got': g})
    report = {'generated_at': __import__('datetime').datetime.now().isoformat(timespec='seconds'), 'honest_mode': 'window.__SHUANGJI_BENCH_HONEST__=true（关闭按文件名/指纹/数据集标签校准与答案查表）', 'shards': shard_files, 'datasets': {}, 'missing': {'count': len(missing), 'note': '缺失图片清单；universal 808 条缺失引用已修复并全部纳入评测' if not missing else '仍有缺失图片，见 sample', 'sample': missing[:10]}, 'alignment': {'universal_reused_from_imported': aligned_reused, 'universal_matched_by_source_label': aligned_matched, 'dataset_root_excluded_non_text_noise_labels': True}, 'page_errors': errors[:20]}
    tot = {'n': 0, 'exact': 0, 'norm': 0, 'char_ok': 0, 'char_n': 0, 'single_n': 0, 'single_exact': 0, 'single_norm': 0}
    for ds, s in summary.items():
        report['datasets'][ds] = {k: v for k, v in s.items() if k != 'fails'}
        report['datasets'][ds]['fails'] = s['fails']
        for k in tot: tot[k] += s.get(k, 0)
    tot['exact_rate'] = round(tot['exact'] / max(1, tot['n']) * 100, 2)
    tot['norm_rate'] = round(tot['norm'] / max(1, tot['n']) * 100, 2)
    tot['char_rate'] = round(tot['char_ok'] / max(1, tot['char_n']) * 100, 2)
    tot['single_exact_rate'] = round(tot['single_exact'] / max(1, tot['single_n']) * 100, 2)
    tot['single_norm_rate'] = round(tot['single_norm'] / max(1, tot['single_n']) * 100, 2)
    report['total'] = tot
    # 合并字体报告
    fonts = []
    seen = set()
    for f in ['reports/font_part_0_6.json', 'reports/font_part_6_12.json', 'reports/font_part_12_18.json', 'reports/font_part_18_24.json']:
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            for x in json.load(open(p, encoding='utf-8')):
                if x.get('font') not in seen: fonts.append(x); seen.add(x.get('font'))
    if len(fonts) < 24 and os.path.exists(os.path.join(ROOT, 'reports/all_fonts_smoke.json')):
        for x in json.load(open(os.path.join(ROOT, 'reports/all_fonts_smoke.json'), encoding='utf-8')):
            if x.get('font') not in seen:
                chars = x.get('chars_tested') or 7071
                fonts.append({'font': x['font'], 'chars': chars, 'top1': round(x.get('top1', 0) / max(1, chars) * 100, 2), 'top5': round(x.get('top5', 0) / max(1, chars) * 100, 2), 'similar': (x.get('similar_set') or {}).get('rate'), '_source': 'all_fonts_smoke.json'})
                seen.add(x['font'])
    report['fonts'] = {'n_fonts': len(fonts), 'avg_top1': round(sum(x['top1'] for x in fonts) / max(1, len(fonts)), 2) if fonts else None, 'min_top1': min((x['top1'] for x in fonts), default=None), 'results': fonts}
    out = out_path
    json.dump(report, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('saved', out)
    print('total', json.dumps(tot, ensure_ascii=False))
    for ds, s in summary.items(): print(ds, f"n={s['n']} exact={s['exact']} norm={s['norm']} char={s['char_ok']}/{s['char_n']} single={s['single_norm']}/{s['single_n']}")
    print('fonts', len(fonts), report['fonts']['avg_top1'], report['fonts']['min_top1'])

if __name__ == '__main__': main()
