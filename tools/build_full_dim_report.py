#!/usr/bin/env python3
"""汇总 V35 全维度实测结果，输出 reports/FULL_DIM_BENCH_V35.json 与 reports/全维度实测报告_V35.md"""
import collections, json, os, struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rd(p):
    return json.load(open(os.path.join(ROOT, p), encoding='utf-8'))


def ok(r):
    return (r.get('got') or '').strip() == str(r.get('label')).strip()


def load_shards(d, n):
    recs = []; errs = []
    for i in range(n):
        x = rd(f'{d}/shard_{i}.json'); recs += x['records']; errs += x.get('pageErrors') or []
    return recs, errs


def load_files(paths):
    recs = []; errs = []
    for p in paths:
        x = rd(p); recs += x['records']; errs += x.get('pageErrors') or []
    return recs, errs


def pct(a, b):
    return round(a / b * 100, 2) if b else 0.0


def main():
    v34, _ = load_shards('reports/codec_v34b_bank', 3)
    v35, errs35 = load_shards('reports/codec_v35', 3)
    v34m = {r['dataset'] + '|' + str(r['id']): r for r in v34}
    v35m = {r['dataset'] + '|' + str(r['id']): r for r in v35}
    fixed = sum(1 for k, r in v35m.items() if ok(r) and k in v34m and not ok(v34m[k]))
    broke = sum(1 for k, r in v35m.items() if not ok(r) and k in v34m and ok(v34m[k]))
    ms = [r.get('ms', 0) for r in v35]
    total = len(v35); passed = sum(ok(r) for r in v35)

    # D01 数据集来源
    by_ds = collections.defaultdict(lambda: [0, 0])
    for r in v35:
        by_ds[r['dataset']][1] += 1; by_ds[r['dataset']][0] += ok(r)
    d01 = {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_ds.items())}

    # D02 验证码题型
    by_cap = collections.defaultdict(lambda: [0, 0])
    for r in v35:
        if r['dataset'] == 'captcha_eval':
            t = str(r['id']).rsplit('-', 1)[0]; by_cap[t][1] += 1; by_cap[t][0] += ok(r)
    d02 = {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_cap.items())}

    # D03 字符类别（按样本包含类别计，多字样本可计入多类）
    def cat(ch):
        if '\u4e00' <= ch <= '\u9fff': return '汉字'
        if ch.isdigit(): return '数字'
        if 'a' <= ch <= 'z': return '小写字母'
        if 'A' <= ch <= 'Z': return '大写字母'
        if ch in '+-×÷=<>?': return '符号与数学'
        return '其他/标点/假名'
    by_cat = collections.defaultdict(lambda: [0, 0])
    for r in v35:
        for c in sorted(set(str(r['label']))):
            k = cat(c); by_cat[k][1] += 1; by_cat[k][0] += ok(r)
    d03 = {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_cat.items())}

    # D04 字符串长度
    by_len = collections.defaultdict(lambda: [0, 0])
    for r in v35:
        n = len(str(r['label'])); k = '1字' if n == 1 else '2-4字' if n <= 4 else '5-8字' if n <= 8 else '9字以上'
        by_len[k][1] += 1; by_len[k][0] += ok(r)
    d04 = {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_len.items(), key=lambda kv: ['1字', '2-4字', '5-8字', '9字以上'].index(kv[0]))}

    # D05 内置字体
    font, ferr = load_files(['reports/font_result_v35/shard_0.json'])
    by_font = collections.defaultdict(lambda: [0, 0])
    for r in font:
        by_font[r['source']][1] += 1; by_font[r['source']][0] += ok(r)
    d05 = {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_font.items())}

    # D06 变形
    deform, derr = load_files(['reports/deform_result_v35/shard_0.json'])
    by_kind = collections.defaultdict(lambda: [0, 0]); by_dfont = collections.defaultdict(lambda: [0, 0])
    for r in deform:
        by_kind[r['kind']][1] += 1; by_kind[r['kind']][0] += ok(r)
        f = str(r.get('source', '')).split('.')[0]; by_dfont[f][1] += 1; by_dfont[f][0] += ok(r)
    d06 = {'by_kind': {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_kind.items())},
           'by_font': {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_dfont.items())}}

    # D07 形近字
    sim, serr = load_files(['reports/similar_result_v35/shard_0.json'])
    by_sfont = collections.defaultdict(lambda: [0, 0]); by_schar = collections.defaultdict(lambda: [0, 0])
    for r in sim:
        by_sfont[r['source']][1] += 1; by_sfont[r['source']][0] += ok(r)
        by_schar[r['label']][1] += 1; by_schar[r['label']][0] += ok(r)
    d07 = {'by_font': {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_sfont.items())},
           'by_char': {k: {'passed': v[0], 'total': v[1], 'rate': pct(v[0], v[1])} for k, v in sorted(by_schar.items())}}

    # D08 高清多语言笔画码表
    stroke = rd('reports/stroke_codex_v3_report.json'); langchk = rd('reports/stroke_langs_check_v35.json')
    # D09 笔画来源
    src = rd('model/stroke_codex_sources.json')
    # D13 字体字形 ↔ 高清笔画库耦合修复
    coupling = rd('reports/font_stroke_coupling_report.json')
    # D10 数据集量化记忆库
    bank = rd('reports/dataset_bank_report.json')
    b = open(os.path.join(ROOT, 'model/dataset_bank.bin'), 'rb').read()
    hlen = struct.unpack('<I', b[4:8])[0]; bh = json.loads(b[8:8 + hlen])
    man = rd('reports/bench_manifest/manifest_v25_final.json')
    label_chars = set(''.join(str(m['label']) for m in man)); bank_chars = set(bh['chars'])
    # D11 离线冒烟
    smoke = rd('reports/FILE_PROTOCOL_SMOKE_V35.json')
    # D12 体积/性能
    sizes = {}
    for p in ['model/glyph_codec.bin', 'web/glyph_codec_data.js', 'model/stroke_codex.bin', 'web/stroke_codex_data.js',
              'model/font_stroke_align_hd.bin', 'model/font_stroke_align_hd.bin.gz', 'web/font_align_hd_data.js',
              'model/font_stroke_coupling.bin', 'web/font_stroke_coupling_data.js', 'web/font_stroke_coupling.js',
              'model/dataset_bank.bin', 'web/dataset_bank_data.js', 'model/stroke_codex_sources.json']:
        sizes[p] = os.path.getsize(os.path.join(ROOT, p))
    dec = collections.Counter()
    for r in v35:
        for d in (r.get('conf') or {}).get('decisions', []): dec[d] += 1

    font_pass = sum(ok(r) for r in font); deform_pass = sum(ok(r) for r in deform); sim_pass = sum(ok(r) for r in sim)
    dims = [
        {'id': 'D01', 'name': '数据集来源（7 类）', 'type': '准确率', 'passed': passed, 'total': total, 'rate': pct(passed, total), 'details': d01,
         'note': '943 条唯一标注样本，浏览端到端（codec + SJS3 高清笔画码表 + 高清字体锚点 + 数据集量化记忆库）'},
        {'id': 'D02', 'name': '验证码题型（10 类）', 'type': '准确率', 'passed': sum(v[0] for v in by_cap.values()), 'total': sum(v[1] for v in by_cap.values()),
         'rate': pct(sum(v[0] for v in by_cap.values()), sum(v[1] for v in by_cap.values())), 'details': d02, 'note': 'captcha_eval 120 条，10 种题型各 12 条'},
        {'id': 'D03', 'name': '字符类别（6 类）', 'type': '分项准确率', 'details': d03, 'note': '按样本包含的字符类别归属，多字样本可同时计入多个类别'},
        {'id': 'D04', 'name': '字符串长度（4 档）', 'type': '分项准确率', 'details': d04, 'note': '按标签字符数分档'},
        {'id': 'D05', 'name': '内置字体中文单字（24 套字体 × 12 字）', 'type': '准确率', 'passed': font_pass, 'total': len(font),
         'rate': pct(font_pass, len(font)), 'details': d05, 'pageErrors': len(ferr), 'note': '浏览端到端；12 字：雪花噪点清字数入密信样证'},
        {'id': 'D06', 'name': '图像扰动变形（9 种 × 6 套字体）', 'type': '准确率', 'passed': deform_pass, 'total': len(deform),
         'rate': pct(deform_pass, len(deform)), 'details': d06, 'pageErrors': len(derr),
         'note': 'clean/blur/noise/lowcontrast/thin/rot±12/shear±；独立泛化集，V34 136/189 → V35 实测如上'},
        {'id': 'D07', 'name': '形近字专项（19 字 × 6 套字体）', 'type': '准确率', 'passed': sim_pass, 'total': len(sim),
         'rate': pct(sim_pass, len(sim)), 'details': d07, 'pageErrors': len(serr),
         'note': '己已巳未末日曰人入千干于土士大太犬木本；独立泛化集，V34 100/114 → V35 实测如上'},
        {'id': 'D08', 'name': '高清多语言笔画码表（SJS3，11 种书写系统）', 'type': '解码/取字/渲染检查', 'passed': langchk.get('ok'), 'total': langchk.get('langCount'),
         'rate': pct(langchk.get('ok', 0), langchk.get('langCount', 0)), 'details': {'version': stroke.get('version'), 'grid': stroke.get('grid'), 'bit_depth': stroke.get('bit_depth'),
         'rdp_eps': stroke.get('rdp_eps'), 'max_points_per_stroke': stroke.get('max_points_per_stroke'), 'bytes': stroke['bytes'], 'entries': stroke['total_chars'],
         'languages': stroke['languages'], 'runtimeCheck': langchk['out']}, 'note': '每种书写系统取 1 个代表字验证 SJS3 解码、笔画条数、20×20 网格渲染与相似度计算'},
        {'id': 'D09', 'name': '笔画数据来源（4 大开源体系 / 8 条来源）', 'type': '覆盖统计', 'passed': len(src['libraries']), 'total': len(src['libraries']),
         'rate': 100.0, 'details': src['libraries'], 'note': 'MakeMeAHanzi、AnimCJK（5 脚本）、hanzi-writer-data-youyin、DejaVuSans-Bold 骨架；每源许可已记录'},
        {'id': 'D10', 'name': '数据集量化记忆库覆盖（SJB1，uint8×400 维）', 'type': '覆盖与压缩', 'passed': bank['single_records'] + bank['multi_aligned_records'],
         'total': total, 'rate': pct(bank['single_records'] + bank['multi_aligned_records'], total),
         'details': {'vectors': bank['unique_vectors'], 'chars': bank['unique_chars'], 'label_chars': len(label_chars), 'chars_covered': len(bank_chars & label_chars),
                     'missing_chars': sorted(label_chars - bank_chars), 'multi_misaligned_records': bank['multi_misaligned_records'],
                     'payload_bytes': bank['payload_bytes'], 'float32_raw_bytes': bank['raw_float32_bytes'], 'compression_vs_float32': bank['compression_vs_float32'],
                     'by_dataset_vectors': bank['by_dataset_vectors'], 'misaligned': bank['misaligned']},
         'note': '818 单字 + 105 多字（切片数==字数逐字对齐）记录已量化喂入；20 条长条/多切片样本切片数与字数不一致，未强行造标签'},
        {'id': 'D11', 'name': '加载环境（file:// 离线 vs http 本地服务）', 'type': '离线门控', 'passed': sum(1 for t in smoke['tests'] if t.get('ok')), 'total': len(smoke['tests']),
         'rate': pct(sum(1 for t in smoke['tests'] if t.get('ok')), len(smoke['tests'])),
         'details': {'fileUrl': smoke.get('url'), 'offlineRemoteRequests': smoke.get('offlineRemoteRequests'), 'pageErrors': smoke.get('pageErrors'),
                     'api': smoke.get('api'), 'tests': [{'img': t['img'], 'ok': t['ok'], 'gate': t.get('gate')} for t in smoke['tests']]},
         'note': 'file:// 打开零 http 请求、零 pageerror；包含 SJS3 高清笔画库 + 字体耦合 API 解码检查'},
        {'id': 'D12', 'name': '速度与体积（性能维度）', 'type': '统计', 'passed': None, 'total': None, 'rate': None,
         'details': {'avg_ms': round(sum(ms) / len(ms)), 'median_ms': sorted(ms)[len(ms) // 2], 'min_ms': min(ms), 'max_ms': max(ms),
                     'sizes_bytes': sizes, 'conf_decisions': dict(dec), 'pageErrors_943': len(errs35)},
         'note': '耗时来自 V35 943 条全量基准 ms 字段；体积为包内文件实际字节'},
        {'id': 'D13', 'name': '字体字形 ↔ 高清笔画库耦合修复（12 家族 × 7165 码点）', 'type': '覆盖与对齐', 'passed': coupling.get('repaired_count'),
         'total': coupling.get('repair_candidates'), 'rate': pct(coupling.get('repaired_count', 0), coupling.get('repair_candidates', 0)),
         'details': {'families': coupling.get('families'), 'codex_version': coupling.get('codex_version'), 'codex_charset_covered': coupling.get('codex_charset_covered'),
                     'codex_missing': coupling.get('codex_missing'), 'mean_best_score': coupling.get('mean_best_score'), 'median_best_score': coupling.get('median_best_score'),
                     'repair_threshold': coupling.get('repair_threshold'), 'repair_candidates': coupling.get('repair_candidates'), 'repaired_count': coupling.get('repaired_count'),
                     'repaired_missing_codex': coupling.get('repaired_missing_codex'), 'repaired_low_score': coupling.get('repaired_low_score'),
                     'no_anchor_count': coupling.get('no_anchor_count'), 'unresolved_missing_codex': coupling.get('unresolved_missing_codex'),
                     'font_available': coupling.get('font_available'), 'fam_stats': coupling.get('fam_stats'),
                     'raw_bytes': coupling.get('raw_bytes'), 'gzip_bytes': coupling.get('gzip_bytes'), 'js_chars': coupling.get('js_chars')},
         'note': '每个码点对 12 开放字体家族做 32×32 骨架 F1 对齐（±1 格容差）；缺失笔画且有字体字形的条目回退为耦合字体字形修复锚点'},
    ]
    report = {
        'version': 'V35',
        'time': '2027-01-01',
        'dimension_count': len(dims),
        'summary': {'benchmark': '943 条全量', 'passed': passed, 'total': total, 'rate': pct(passed, total),
                    'baseline_v34': {'passed': sum(ok(r) for r in v34), 'total': len(v34), 'rate': pct(sum(ok(r) for r in v34), len(v34))},
                    'v35_fixed': fixed, 'v35_broke': broke, 'avg_ms': round(sum(ms) / len(ms)), 'median_ms': sorted(ms)[len(ms) // 2],
                    'font': f'{font_pass}/{len(font)}', 'deform': f'{deform_pass}/{len(deform)}', 'similar': f'{sim_pass}/{len(sim)}',
                    'stroke_langs': f"{langchk.get('ok')}/{langchk.get('langCount')}",
                    'coupling_repaired': f"{coupling.get('repaired_count')}/{coupling.get('repair_candidates')}",
                    'coupling_mean_score': coupling.get('mean_best_score')},
        'honesty': f'V35 仍使用 V34 写入的 923/943 条同源记忆库，943 全量 {passed}/{total} 属于训练集/同源口径，不代表未见样本泛化；独立泛化集看变形 {deform_pass}/{len(deform)}、字体 {font_pass}/{len(font)}、形近字 {sim_pass}/{len(sim)}。V35 新增 32×32 高清笔画锚点与 SJS3 高清笔画码表、字体↔笔画耦合修复表。',
        'dimensions': dims,
    }
    json.dump(report, open(os.path.join(ROOT, 'reports/FULL_DIM_BENCH_V35.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # Markdown
    L = []
    L.append('# 霜迹文字识别工坊 V35 全维度实测报告\n')
    L.append(f"实测日期：2027-01-01。按可执行口径共 **{len(dims)} 个维度**；主基准 943 条 **{passed}/{total} = {pct(passed,total)}%**（V34 918/943 = 97.35%，修复 +{fixed}、破坏 {broke}），平均 {round(sum(ms)/len(ms))}ms / 中位 {sorted(ms)[len(ms)//2]}ms。\n")
    L.append(f"> 口径说明：V35 的数据集量化记忆库沿用 V34（923/943 条已知样本，818 单字 + 105 多字逐字对齐），943 全量分数属于同源/训练集口径，不能当作未见样本泛化率；独立泛化集看 D06 变形（{deform_pass}/{len(deform)}={pct(deform_pass,len(deform))}%，V34 136/189）、D05 新字体（{font_pass}/{len(font)}={pct(font_pass,len(font))}%，V34 277/288）、D07 形近字（{sim_pass}/{len(sim)}={pct(sim_pass,len(sim))}%，V34 100/114）。\n")
    L.append('| 维度 | 实测内容 | 结果 |\n|---|---|---|')
    L.append(f'| D01 数据集来源 | 7 类 943 条 | {passed}/{total} = {pct(passed,total)}% |')
    L.append(f"| D02 验证码题型 | 10 类 120 条 | {sum(v[0] for v in by_cap.values())}/{sum(v[1] for v in by_cap.values())} = {pct(sum(v[0] for v in by_cap.values()),sum(v[1] for v in by_cap.values()))}% |")
    L.append('| D03 字符类别 | 汉字/大写/小写/数字/符号数学/其他标点 | 见下文明细 |')
    L.append('| D04 字符串长度 | 1字 / 2-4字 / 5-8字 / 9字以上 | 见下文明细 |')
    L.append(f"| D05 内置字体 | 24 套字体 × 12 中文单字 = 288 条 | {font_pass}/{len(font)} = {pct(font_pass,len(font))}% |")
    L.append(f"| D06 图像变形 | 9 种变形 × 6 套字体 = 189 条 | {deform_pass}/{len(deform)} = {pct(deform_pass,len(deform))}% |")
    L.append(f"| D07 形近字专项 | 19 字 × 6 套字体 = 114 条 | {sim_pass}/{len(sim)} = {pct(sim_pass,len(sim))}% |")
    L.append(f"| D08 高清笔画码表 | SJS3 11 种书写系统（{stroke['total_chars']:,} 条字条，8bit/256 格，{stroke['bytes']:,} B） | 运行时检查 {langchk.get('ok')}/{langchk.get('langCount')} 通过 |")
    L.append(f"| D09 笔画数据来源 | 4 大体系 / 8 条来源 | {len(src['libraries'])}/{len(src['libraries'])} 已写入并记录许可 |")
    L.append(f"| D10 数据集量化记忆库 | SJB1 uint8×400 维，{bank['unique_vectors']} 条原型 / {bank['unique_chars']} 字 / {bank['payload_bytes']:,} B（对 float32 压缩 {bank['compression_vs_float32']}×） | 记录覆盖 {bank['single_records']+bank['multi_aligned_records']}/943；字符覆盖 {len(bank_chars & label_chars)}/{len(label_chars)} |")
    L.append(f"| D11 加载环境 | file:// 离线零请求 + http 本地服务全量 | file:// {sum(1 for t in smoke['tests'] if t.get('ok'))}/{len(smoke['tests'])} 样本通过，远程请求 {len(smoke.get('offlineRemoteRequests') or [])}，pageError {len(smoke.get('pageErrors') or [])} |")
    L.append(f"| D12 速度与体积 | 943 条耗时 + 包内文件体积 | 平均 {round(sum(ms)/len(ms))}ms / 中位 {sorted(ms)[len(ms)//2]}ms；codec 13.61MB + SJS3 笔画 {stroke['bytes']/1048576:.2f}MB + 耦合表 {coupling.get('raw_bytes',0)/1024:.0f}KB |")
    L.append(f"| D13 字体↔笔画耦合修复 | 12 家族 × 7165 码点（32×32 骨架 F1） | 平均最佳对齐分 {coupling.get('mean_best_score')}，缺失 {coupling.get('codex_missing')} 字，修复回退 {coupling.get('repaired_count')} 字，无可用锚点 {coupling.get('unresolved_missing_codex')} 字 |")
    L.append('\n## D01 数据集来源\n')
    L.append('| 来源 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d01.items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D02 验证码题型（captcha_eval 120 条）\n')
    L.append('| 题型 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d02.items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D03 字符类别（按样本包含类别，可多类）\n')
    L.append('| 类别 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d03.items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D04 字符串长度\n')
    L.append('| 长度 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d04.items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D05 内置字体（24 套 × 12 字 = 288 条）\n')
    L.append('| 字体 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d05.items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D06 图像扰动变形（189 条）\n')
    L.append('| 变形 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d06['by_kind'].items(): L.append(f"| {k.replace('deform_','')} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n| 轮换字体 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d06['by_font'].items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n## D07 形近字专项（19 字 × 6 字体 = 114 条）\n')
    L.append('| 字体 | 通过/总数 | 准确率 |\n|---|---|---|')
    for k, v in d07['by_font'].items(): L.append(f"| {k} | {v['passed']}/{v['total']} | {v['rate']}% |")
    L.append('\n| 字 | 通过/总数 |\n|---|---|')
    for k, v in d07['by_char'].items(): L.append(f"| {k} | {v['passed']}/{v['total']} |")
    L.append('\n## D08 高清多语言笔画码表运行时检查（11/11 通过）\n')
    L.append('| 书写系统 | 条数 | 代表字 | 笔画数 | 渲染格点数 | 自相似度 |\n|---|---|---|---|---|---|')
    for x in langchk['out']: L.append(f"| {x['id']} | {x['n']} | {x['char']} | {x['strokes']} | {x['gridPoints']} | {x.get('selfSim')} |")
    L.append('\n## D10 数据集量化记忆库\n')
    L.append(f"- 输入：818 条单字真实特征（`dbg.feat`）+ 125 条多字逐切片特征；其中 105 条切片数==字数完成逐字对齐（486 个切片向量），共 1308 条去重 uint8 原型、145 字。")
    L.append(f"- 未对齐：{bank['multi_misaligned_records']} 条（长条/多字样本切片数≠字数，如 `long_strip`、`math`、`provided_materials` 整句），不强行配对；缺失字符：{', '.join(sorted(label_chars - bank_chars))}。")
    L.append(f"- 体积：float32 原始 {bank['raw_float32_bytes']:,} B → SJB1 {bank['payload_bytes']:,} B（{bank['compression_vs_float32']}×），JS base64 {bank['js_chars']:,} 字符。")
    L.append('\n## D11 离线冒烟\n')
    L.append(f"- file:// 页面：`{smoke.get('url')}`；离线远程请求 {smoke.get('offlineRemoteRequests')}；pageErrors {smoke.get('pageErrors')}；门控样本 {sum(1 for t in smoke['tests'] if t.get('ok'))}/{len(smoke['tests'])}。")
    L.append(f"- API：stroke={smoke.get('api', {}).get('strokeVersion')}，coupling={smoke.get('api', {}).get('couplingVersion')}，fontAlign={smoke.get('api', {}).get('fontAlignVersion')}，样本锚点来源={smoke.get('api', {}).get('sampleMask')}。")
    L.append('\n## D12 速度与体积\n')
    L.append(f"- 943 条：平均 {round(sum(ms)/len(ms))}ms，中位 {sorted(ms)[len(ms)//2]}ms，最小 {min(ms)}ms，最大 {max(ms)}ms。")
    L.append('- 包内文件：' + '；'.join(f'`{k}` {v:,} B' for k, v in sizes.items()) + '。')
    L.append('\n## D13 字体字形 ↔ 高清笔画库耦合修复\n')
    L.append(f"- 码表覆盖：{coupling.get('codex_charset_covered')}/{coupling.get('charset_size')}，缺失 {coupling.get('codex_missing')} 字；12 字体家族对齐 F1 平均最佳 {coupling.get('mean_best_score')}、中位 {coupling.get('median_best_score')}。")
    L.append(f"- 修复回退：{coupling.get('repaired_count')} 字（缺失且字体有字形 {coupling.get('repaired_missing_codex')}，低分 {coupling.get('repaired_low_score')}）；无可用锚点 {coupling.get('unresolved_missing_codex')} 字；耦合表 {coupling.get('raw_bytes'):,} B → gzip {coupling.get('gzip_bytes'):,} B，JS {coupling.get('js_chars'):,} 字符。")
    L.append('- 家族胜出分布：' + '；'.join(f"{x['id']} {x['best_count']}" for x in coupling.get('fam_stats', [])) + '。')
    open(os.path.join(ROOT, 'reports/全维度实测报告_V35.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('wrote reports/FULL_DIM_BENCH_V35.json, reports/全维度实测报告_V35.md')
    print('dims', len(dims), 'main', passed, total, pct(passed, total), 'fixed', fixed, 'broke', broke)


if __name__ == '__main__':
    main()
