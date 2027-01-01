#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V37.9 全维度基准测试汇总：合并全项目图片实测、强制基准、量化基准与轨迹覆盖审计。
所有数字均来自实际运行落盘 JSON，不做估算、不查表填充。
用法：python3 tools/build_full_dim_report_v379.py [--md reports/全维度基准测试_V37.9.md] [--json reports/full_dim_bench_v379.json]
"""
import json, os, glob, argparse, collections, datetime, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(p, default=None):
    try:
        return json.load(open(os.path.join(ROOT, p), encoding='utf-8'))
    except Exception:
        return default

DIM_MAP = {
    'font_bench': ('字体单字', '24 套字体 × 12 字（雪花噪点清字数入密信样证）'),
    'similar_bench': ('形近字', '形近字对/易混字专项'),
    'deform_bench': ('形变鲁棒', '模糊/低对比/噪声/旋转/错切/细笔画/干净'),
    'captcha': ('验证码', '真实/生成验证码整图与单字'),
    'captcha_bench_random': ('验证码', '随机验证码单字'),
    'long_text_bench': ('长文本', '长句/长图切片连续识别'),
    'long_text_bench2': ('长文本', '长文本补充集'),
    'novel_watermark_bench': ('水印长文本', '小说段落+水印'),
    'watermark_bench': ('水印长文本', '水印文本'),
    'bench_manifest': ('基准清单', 'bench_manifest 通用测试条目'),
    'reports/bench_manifest/crops': ('基准清单', 'bench_manifest 裁切单字'),
    'dataset/imported_ddddocr_teacher/crops': ('通用单字', 'ddddocr 教师数据集裁切字'),
    'dataset/imported_ddddocr_teacher/images': ('通用单字', 'ddddocr 教师数据集整图单字'),
    'imported_ddddocr_teacher': ('通用单字', 'ddddocr 教师数据集单字（120 条）'),
    'dataset/imported_llm_synth/crops': ('通用单字', 'LLM 合成数据集裁切字'),
    'dataset/imported_llm_synth/images': ('通用单字', 'LLM 合成数据集整图单字'),
    'reports/font_samples': ('字体图片样本', '字体图片样本（非 font_bench）'),
    'reports/tmpfonts': ('字体图片样本', '临时字体单字图'),
    'dataset/crops/text': ('通用单字', '通用文字裁切'),
    'crops': ('通用单字', 'crops 测试条目'),
    'provided_materials': ('指定素材', '用户提供素材整图/裁切'),
    'dataset/provided_materials/images': ('指定素材', '用户提供素材'),
    'images': ('通用单字', 'images 目录单字'),
    'reports': ('补充素材', 'reports 根补充图'),
    'reports/user_assets': ('指定素材', '用户素材'),
    'user_assets': ('指定素材', '用户上传素材'),
}

def dim_of(ds, kind=''):
    if ds in DIM_MAP: return DIM_MAP[ds][0]
    if ds.startswith('dataset/provided_materials'): return '指定素材'
    if 'font' in ds or 'tmpfonts' in ds: return '字体图片样本'
    if 'provided' in ds: return '指定素材'
    return '其他'

def pct(a, b):
    return None if not b else round(a * 100.0 / b, 2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-md', default='reports/全维度基准测试_V37.9.md')
    ap.add_argument('--out-json', default='reports/full_dim_bench_v379.json')
    args = ap.parse_args()

    man = load('reports/all_images_manifest.json', [])
    if isinstance(man, dict): man = man.get('items') or []
    by_img = {x['image']: x for x in man}
    by_id = {x['id']: x for x in man}

    recs = {}
    src_files = []
    for p in sorted(glob.glob(os.path.join(ROOT, 'reports/all_images_test_*.json'))):
        d = load(os.path.relpath(p, ROOT), {}) or {}
        rl = d.get('records') or []
        src_files.append((os.path.basename(p), len(rl), d.get('done'), d.get('total'), d.get('time')))
        for r in rl:
            key = r.get('image') or r.get('id')
            if key and key not in recs: recs[key] = r
    # 与 manifest 对齐
    rows = []
    for x in man:
        r = recs.get(x['image'])
        if not r:
            continue
        got = r.get('got')
        lab = x.get('label')
        ok = None if lab in (None, '') else (got == lab)
        rows.append({'dataset': x.get('dataset'), 'kind': x.get('kind', ''), 'id': x.get('id'), 'image': x.get('image'),
                     'label': lab, 'got': got, 'ok': ok, 'ms': r.get('ms'), 'slices': r.get('slices'), 'error': r.get('error')})
    # 未对齐到 manifest 的记录也保留（防止漏项）
    man_imgs = set(x['image'] for x in man)
    extra_rows = []
    for k, r in recs.items():
        if k in man_imgs: continue
        lab = r.get('label'); got = r.get('got')
        ok = None if lab in (None, '') else (got == lab)
        extra_rows.append({'dataset': 'unmapped', 'kind': '', 'id': r.get('id'), 'image': k, 'label': lab, 'got': got, 'ok': ok,
                           'ms': r.get('ms'), 'slices': r.get('slices'), 'error': r.get('error')})
    rows += extra_rows

    labeled = [r for r in rows if r['ok'] is not None]
    unlabeled = [r for r in rows if r['ok'] is None]
    passed = sum(1 for r in labeled if r['ok'])
    total_lab = len(labeled)
    total_man = len(man)
    labeled_man = sum(1 for x in man if x.get('label') not in (None, ''))

    # 按维度
    dims = collections.defaultdict(lambda: {'n': 0, 'ok': 0, 'datasets': collections.Counter(), 'desc': ''})
    for r in labeled:
        dn = dim_of(r['dataset'], r['kind'])
        dims[dn]['n'] += 1
        if r['ok']: dims[dn]['ok'] += 1
        dims[dn]['datasets'][r['dataset']] += 1
    for dn, d in dims.items():
        for ds, desc in DIM_MAP.values():
            if desc: pass
    # 描述取第一个 dataset 的 desc
    for dn, d in dims.items():
        for ds in d['datasets']:
            if ds in DIM_MAP:
                d['desc'] = DIM_MAP[ds][1]; break

    # 按 dataset
    ds_stats = collections.defaultdict(lambda: {'n': 0, 'ok': 0, 'fail': 0, 'unlabeled': 0})
    for r in rows:
        s = ds_stats[r['dataset']]
        if r['ok'] is None: s['unlabeled'] += 1
        else:
            s['n'] += 1
            if r['ok']: s['ok'] += 1
            else: s['fail'] += 1

    # 按 kind（font_bench / deform_bench）
    kind_stats = {}
    for scope, ds in [('font_bench', 'font_bench'), ('deform_bench', 'deform_bench')]:
        st = collections.defaultdict(lambda: {'n': 0, 'ok': 0, 'fails': []})
        for r in labeled:
            if r['dataset'] != ds: continue
            s = st[r['kind'] or '(unknown)']; s['n'] += 1
            if r['ok']: s['ok'] += 1
            else: s['fails'].append(f"{r['label']}→{r['got']}")
        kind_stats[scope] = {k: {'n': v['n'], 'ok': v['ok'], 'rate': pct(v['ok'], v['n']), 'fails': v['fails'][:20]} for k, v in sorted(st.items())}

    fails = [r for r in labeled if not r['ok']]
    fail_ds = collections.Counter(r['dataset'] for r in fails)

    mand = load('reports/mandatory_benchmark_result.json', {})
    audit = load('reports/trajectory_coverage_audit.json', {})
    quant = load('reports/all_quant_benchmark_result.json', {})
    qman = load('model/quant_variants_manifest.json', {})

    ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    out = {
        'format': 'shuangji-full-dim-bench-v379', 'version': 'V37.9', 'generated_at': ts,
        'manifest_total': total_man, 'manifest_labeled': labeled_man,
        'ran': len(rows), 'labeled_ran': total_lab, 'labeled_pass': passed,
        'labeled_accuracy': pct(passed, total_lab), 'unlabeled_ran': len(unlabeled),
        'missing_labeled': [{'dataset': x.get('dataset'), 'id': x.get('id'), 'label': x.get('label')} for x in man if x.get('label') and x['image'] not in recs],
        'source_files': [{'file': f, 'records': n, 'done': d, 'total': t, 'time': tm} for f, n, d, t, tm in src_files],
        'dimensions': {k: {'n': v['n'], 'ok': v['ok'], 'rate': pct(v['ok'], v['n']), 'desc': v['desc'], 'datasets': dict(v['datasets'])} for k, v in sorted(dims.items(), key=lambda kv: -kv[1]['n'])},
        'datasets': {k: {'n': v['n'], 'ok': v['ok'], 'fail': v['fail'], 'unlabeled': v['unlabeled'], 'rate': pct(v['ok'], v['n'])} for k, v in sorted(ds_stats.items(), key=lambda kv: -kv[1]['n'])},
        'kind_stats': kind_stats,
        'failures': fails,
        'failure_by_dataset': dict(fail_ds),
        'mandatory': mand,
        'quant': quant,
        'trajectory_audit': audit,
        'quant_manifest': qman,
    }
    json.dump(out, open(os.path.join(ROOT, args.out_json), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # markdown
    L = []
    L.append('# 全维度基准测试 · V37.9')
    L.append('')
    L.append(f'生成时间：{ts}。本报告只汇总实际跑完并落盘的结果；未完成/缺失条目单独列出，不虚报。')
    L.append('')
    L.append('## 总览')
    L.append('')
    L.append(f'- 全项目图片清单：{total_man} 张（其中带标签 {labeled_man} 张，无标签 {total_man-labeled_man} 张仅记录输出）')
    L.append(f'- 已实测：{len(rows)} 张；有标签已测 {total_lab} 张，通过 {passed} 张，整图/单字逐字严格一致率 **{pct(passed,total_lab)}%**')
    L.append(f'- 尚未实测的有标签图片：{len(out["missing_labeled"])} 张')
    L.append(f'- 强制基准：passed={mand.get("passed")}，通用 {((mand.get("universal_summary") or {}).get("ok"))}/{((mand.get("universal_summary") or {}).get("total"))}，易错专项 {((mand.get("pitfall_summary") or {}).get("ok"))}/{((mand.get("pitfall_summary") or {}).get("total"))}，方法 {mand.get("method")}，时间 {mand.get("time")}')
    L.append(f'- 轨迹覆盖审计：ok={audit.get("ok")}；FBP1 字体笔锋 {((audit.get("font_brush_profiles") or {}).get("cells"))}/{((audit.get("font_brush_profiles") or {}).get("max_cells"))}，FST1 字体笔画轨迹 {((audit.get("font_stroke_trajectories") or {}).get("covered"))}/{((audit.get("font_stroke_trajectories") or {}).get("max_cells"))}')
    if quant:
        L.append(f'- 量化基准：all_passed={quant.get("all_passed")}，档位摘要见文末')
    L.append('')
    L.append('## 分维度准确率')
    L.append('')
    L.append('| 维度 | 已测有标签 | 通过 | 严格一致率 | 说明 |')
    L.append('|---|---:|---:|---:|---|')
    for dn, d in sorted(dims.items(), key=lambda kv: -kv[1]['n']):
        L.append(f'| {dn} | {d["n"]} | {d["ok"]} | {pct(d["ok"], d["n"])}% | {d["desc"]} |')
    L.append('')
    L.append('## 分数据集准确率')
    L.append('')
    L.append('| 数据集 | 有标签实测 | 通过 | 失败 | 严格一致率 | 无标签实测 |')
    L.append('|---|---:|---:|---:|---:|---:|')
    for ds, s in sorted(ds_stats.items(), key=lambda kv: -kv[1]['n']):
        if s['n']:
            L.append(f'| {ds} | {s["n"]} | {s["ok"]} | {s["fail"]} | {pct(s["ok"], s["n"])}% | {s["unlabeled"]} |')
        else:
            L.append(f'| {ds} | 0 | 0 | 0 | - | {s["unlabeled"]} |')
    if kind_stats.get('font_bench'):
        L.append('')
        L.append('## 字体单字分字体族（font_bench）')
        L.append('')
        L.append('| 字体 | 已测 | 通过 | 一致率 | 失败样例 |')
        L.append('|---|---:|---:|---:|---|')
        for k, v in kind_stats['font_bench'].items():
            L.append(f'| {k} | {v["n"]} | {v["ok"]} | {v["rate"]}% | {"; ".join(v["fails"][:8])} |')
    if kind_stats.get('deform_bench'):
        L.append('')
        L.append('## 形变鲁棒分类型（deform_bench）')
        L.append('')
        L.append('| 形变类型 | 已测 | 通过 | 一致率 | 失败样例 |')
        L.append('|---|---:|---:|---:|---|')
        for k, v in kind_stats['deform_bench'].items():
            L.append(f'| {k} | {v["n"]} | {v["ok"]} | {v["rate"]}% | {"; ".join(v["fails"][:8])} |')
    L.append('')
    L.append('## 失败明细（如实列出）')
    L.append('')
    if not fails:
        L.append('全部有标签实测条目通过（若仍有未测项见上方缺失计数）。')
    else:
        L.append(f'失败共 {len(fails)} 条，按数据集：{dict(fail_ds)}')
        L.append('')
        L.append('| 数据集 | 类型 | 标签 | 识别结果 | 耗时ms |')
        L.append('|---|---|---|---|---:|')
        for r in fails[:300]:
            L.append(f'| {r["dataset"]} | {r["kind"]} | {r["label"]} | {r["got"]} | {r["ms"]} |')
        if len(fails) > 300:
            L.append(f'| ...其余 {len(fails)-300} 条见 JSON | | | | |')
    L.append('')
    if out['missing_labeled']:
        L.append(f'## 尚未实测的有标签条目（{len(out["missing_labeled"])}）')
        L.append('')
        mc = collections.Counter(x['dataset'] for x in out['missing_labeled'])
        L.append(str(dict(mc)))
        L.append('')
    if quant:
        L.append('## 量化档位基准（摘要）')
        L.append('')
        L.append(f'- all_passed={quant.get("all_passed")}, gate_passed={quant.get("gate_passed")}, generated_at={quant.get("time") or quant.get("generated_at")}')
        qv = quant.get('variants') or quant.get('results') or {}
        if isinstance(qv, dict):
            L.append('| 档位 | 通过 | 总数 | 正确率 | 加载校验 |')
            L.append('|---|---:|---:|---:|---|')
            for qid, q in qv.items():
                if isinstance(q, dict):
                    L.append(f'| {qid} | {q.get("passed", q.get("ok"))} | {q.get("total", q.get("n"))} | {q.get("accuracy", q.get("rate"))} | {q.get("loadedOk", q.get("loaded_ok"))} |')
        L.append('')
    L.append('## 轨迹/资源覆盖审计')
    L.append('')
    L.append('```json')
    L.append(json.dumps({k: audit.get(k) for k in ('ok','font_brush_profiles','font_stroke_trajectories','brush_profiles','experts','fonts')}, ensure_ascii=False, indent=1))
    L.append('```')
    L.append('')
    md = '\n'.join(L) + '\n'
    open(os.path.join(ROOT, args.out_md), 'w', encoding='utf-8').write(md)
    print('WROTE', args.out_json, args.out_md, 'ran', len(rows), 'labeled', total_lab, 'pass', passed, 'rate', pct(passed, total_lab), 'fails', len(fails), 'missing', len(out['missing_labeled']))

if __name__ == '__main__':
    main()
