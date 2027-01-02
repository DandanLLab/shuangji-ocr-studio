#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字型库覆盖矩阵审计：统计大模型原型/专家覆盖、字体 cmap 覆盖、笔画来源、字根分解现状。
输出 reports/font_library_coverage_audit.json 与 reports/font_library_coverage_audit.md
只读审计，不修改模型与前端。
"""
import base64, json, os, struct, sys, datetime
from collections import Counter, OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load_glyph_header():
    raw = open('model/glyph_codec.bin', 'rb').read(2_000_000)
    if raw[:4] != b'SJG2':
        raise RuntimeError('glyph_codec.bin magic 不是 SJG2')
    hlen = struct.unpack('<I', raw[4:8])[0]
    return json.loads(raw[8:8 + hlen].decode('utf-8'))


def load_font_cmap(path, index=0):
    from fontTools.ttLib import TTFont, TTCollection
    try:
        if path.lower().endswith('.ttc'):
            coll = TTCollection(path, lazy=True)
            try:
                f = coll.fonts[index] if 0 <= index < len(coll.fonts) else coll.fonts[0]
                cm = f.getBestCmap() or {}
                return set(cm.keys())
            finally:
                try: coll.close()
                except Exception: pass
        f = TTFont(path, lazy=True)
        try:
            cm = f.getBestCmap()
            if not cm:
                cps = set()
                for t in f['cmap'].tables:
                    try: cps.update(t.cmap.keys())
                    except Exception: pass
                return cps
            return set(cm.keys())
        finally:
            try: f.close()
            except Exception: pass
    except Exception as e:
        return None


def main():
    h = load_glyph_header()
    charset = list(h.get('charset', ''))
    n = len(charset)
    gidx = {ch: i for i, ch in enumerate(charset)}
    core = set(json.load(open('model/glyph_model.json', encoding='utf-8')).get('charset', ''))
    core_idx = [i for i, ch in enumerate(charset) if ch in core]
    ext_idx = [i for i, ch in enumerate(charset) if ch not in core]

    # 1) 大模型原型与专家覆盖
    lists = h.get('lists', [])
    base_lists = [l for l in lists if l.get('kind') == 'base']
    extra_lists = [l for l in lists if l.get('kind') == 'extra']
    extra_counts = [0] * n
    extra_vectors = 0
    per_list = []
    for l in extra_lists:
        C = int(l.get('C', 0)); extra_vectors += C
        idxb = l.get('idxs')
        if idxb:
            raw = base64.b64decode(idxb)
            import array
            arr = array.array('i'); arr.frombytes(raw)
            seen = set()
            for ix in arr:
                if 0 <= ix < n and ix not in seen:
                    extra_counts[ix] += 1; seen.add(ix)
        per_list.append({'name': l.get('name'), 'kind': l.get('kind'), 'C': C,
                         'unique_chars': (len(set(array.array('i', base64.b64decode(idxb)))) if idxb else None)})
    extra_hist = Counter(extra_counts)
    base_vectors = sum(int(l.get('C', 0)) for l in base_lists)

    # 2) 笔画码表按字符来源（按前端 resolve 顺序：header.languages 顺序首次命中）
    sc_raw = open('model/stroke_codex.bin', 'rb').read(400_000)
    sc_hlen = struct.unpack('<I', sc_raw[4:8])[0]
    sc_h = json.loads(sc_raw[8:8 + sc_hlen].decode('utf-8'))
    real_langs = {'zh-Hans', 'zh-Hant', 'ja', 'ja-Kana', 'ko', 'ko-Jamo', 'zh-Bopomofo', 'latin', 'greek', 'cyrillic', 'symbols'}
    source_by_char = {}
    lang_counts_all = OrderedDict()
    lang_counts_big = OrderedDict()
    for lang in sc_h.get('languages', []):
        lid = lang.get('id'); chars = lang.get('chars', '')
        lang_counts_all[lid] = len(chars)
        chars_big = [ch for ch in chars if ch in gidx]
        lang_counts_big[lid] = len(chars_big)
        for ch in chars:
            if ch not in source_by_char:
                source_by_char[ch] = lid
    sc_cov = Counter()
    sc_missing = []
    for i, ch in enumerate(charset):
        lid = source_by_char.get(ch)
        if not lid:
            sc_missing.append(ch); sc_cov['missing'] += 1
        elif lid in real_langs:
            sc_cov['real_stroke_order'] += 1
        else:
            sc_cov['font_skeleton_fallback'] += 1
    sc_lang_big = OrderedDict()
    for i, ch in enumerate(charset):
        lid = source_by_char.get(ch) or 'missing'
        sc_lang_big[lid] = sc_lang_big.get(lid, 0) + 1

    # 3) 字体 cmap 覆盖：20 项目 TTF + 29 训练字体家族
    pf = json.load(open('dataset/fonts/project_fonts.json', encoding='utf-8'))
    project_fonts = []
    proj_cov = [0] * n
    for f in pf.get('fonts', []):
        p = f.get('file')
        cps = load_font_cmap(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
        rec = {'name': f.get('name'), 'path': p, 'exists': cps is not None,
               'cmap_total': len(cps) if cps else 0}
        if cps:
            cov = [1 if ord(ch) in cps else 0 for ch in charset]
            rec['big_covered'] = sum(cov)
            rec['core_covered'] = sum(cov[i] for i in core_idx)
            rec['ext_covered'] = sum(cov[i] for i in ext_idx)
            for i, v in enumerate(cov):
                proj_cov[i] += v
        project_fonts.append(rec)

    fm = json.load(open('dataset/glyph_sets/font_manifest.json', encoding='utf-8'))
    # 字体家族按 name 去重（同一 TTC 不同 index 是不同字族，保留 manifest 条目）
    train_fonts = []
    train_cov = [0] * n
    for f in fm.get('fonts', []):
        p = f.get('path'); idx = int(f.get('index', 0) or 0)
        cps = load_font_cmap(p, idx) if p and os.path.exists(p) else None
        rec = {'id': f.get('id'), 'name': f.get('name'), 'group': f.get('group'),
               'path': p, 'exists': cps is not None, 'cmap_total': len(cps) if cps else 0}
        if cps:
            cov = [1 if ord(ch) in cps else 0 for ch in charset]
            rec['big_covered'] = sum(cov)
            rec['core_covered'] = sum(cov[i] for i in core_idx)
            rec['ext_covered'] = sum(cov[i] for i in ext_idx)
            for i, v in enumerate(cov):
                train_cov[i] += v
        train_fonts.append(rec)

    # 覆盖分布
    proj_hist = Counter(proj_cov); train_hist = Counter(train_cov)
    ext_any_proj = sum(1 for i in ext_idx if proj_cov[i] > 0)
    ext_any_train = sum(1 for i in ext_idx if train_cov[i] > 0)
    ext_ge4_train = sum(1 for i in ext_idx if train_cov[i] >= 4)

    # 4) 部首/字根现状
    rad = {}.fromkeys([]) if False else json.load(open('model/experts/radical_expert.json', encoding='utf-8'))
    rad_chars = rad.get('geom_profiles', {})
    radical_chars = len(rad_chars) if isinstance(rad_chars, (dict, list)) else 0

    # 5) 笔画轨迹/高清字模摘要
    def jload(p):
        try: return json.load(open(p, encoding='utf-8'))
        except Exception: return {}
    fsd = jload('reports/font_stroke_dataset_report.json')
    hd = jload('reports/font_align_hd_report.json')
    fsc = jload('reports/font_stroke_coupling_report.json')

    out = {
        'format': 'shuangji-font-library-coverage-audit',
        'created': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'charset': {
            'big_model_chars': n,
            'core_chars': len(core), 'core_in_big': len(core_idx),
            'extended_chars': len(ext_idx),
            'big_model_feature': '20x20 / 400 bytes/prototype',
        },
        'glyph_codec': {
            'vectors_total': int(h.get('n_vectors', 0)),
            'base_lists': [{'name': l.get('name'), 'C': l.get('C')} for l in base_lists],
            'base_vectors': base_vectors,
            'extra_lists_count': len(extra_lists),
            'extra_vectors': extra_vectors,
            'extra_chars_covered': sum(1 for c in extra_counts if c > 0),
            'extra_coverage_histogram': {str(k): v for k, v in sorted(extra_hist.items())},
            'chars_without_extra': extra_hist.get(0, 0),
            'list_details': per_list,
        },
        'stroke_codex': {
            'entries_total_from_header': sc_h.get('total_chars'),
            'languages_from_header': lang_counts_all,
            'languages_covering_big_charset': sc_lang_big,
            'big_charset_coverage': dict(sc_cov),
            'missing_in_big_charset': len(sc_missing),
            'missing_sample': ''.join(sc_missing[:80]),
            'real_stroke_order_entries_total': sum(lang_counts_all.get(k, 0) for k in real_langs),
            'fallback_entries_total': sum(v for k, v in lang_counts_all.items() if k not in real_langs),
        },
        'fonts': {
            'project_fonts_count': len(project_fonts), 'project_fonts': project_fonts,
            'project_cov_histogram': {str(k): v for k, v in sorted(proj_hist.items()) if k in (0, 1, 2, 3) or k >= 16},
            'project_cov_summary': {
                'any_font': sum(1 for v in proj_cov if v > 0),
                'core_any': sum(1 for i in core_idx if proj_cov[i] > 0),
                'ext_any': ext_any_proj,
                'ext_zero': len(ext_idx) - ext_any_proj,
                'ext_ge4': sum(1 for i in ext_idx if proj_cov[i] >= 4),
            },
            'train_fonts_count': len(train_fonts), 'train_fonts': train_fonts,
            'train_cov_summary': {
                'any_font': sum(1 for v in train_cov if v > 0),
                'core_any': sum(1 for i in core_idx if train_cov[i] > 0),
                'ext_any': ext_any_train,
                'ext_zero': len(ext_idx) - ext_any_train,
                'ext_ge4': ext_ge4_train,
                'core_ge20': sum(1 for i in core_idx if train_cov[i] >= 20),
            },
        },
        'stroke_trajectory': {
            'families': fsd.get('families'), 'charset_size': fsd.get('charset_size'),
            'covered_family_chars': fsd.get('covered_family_chars'), 'max_possible': fsd.get('max_possible'),
            'strokes': fsd.get('strokes'), 'points': fsd.get('points'),
            'gzip_bytes': fsd.get('gzip_bytes'),
            'hd_resolution': hd.get('resolution'), 'hd_families': len(hd.get('families') or []) if isinstance(hd.get('families'), list) else hd.get('families'),
            'coupling_codex_covered': fsc.get('codex_charset_covered'), 'coupling_codex_missing': fsc.get('codex_missing'),
            'coupling_mean_best_score': fsc.get('mean_best_score'), 'coupling_repaired': fsc.get('repaired_count'),
        },
        'radical_decomposition': {
            'radical_expert_unique_base_chars': radical_chars,
            'radical_expert_prototypes': (len(rad.get('centroid') or []) if isinstance(rad.get('centroid'), list) else None),
            'has_full_ids_decomposition': False,
            'note': 'radical_expert 是 405 个部首/特殊字符的多字体多字号原型专家，不是全字 IDS 部件分解表。',
        },
    }
    os.makedirs('reports', exist_ok=True)
    with open('reports/font_library_coverage_audit.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    # Markdown 摘要
    lines = []
    lines.append('# 霜迹字型库覆盖矩阵审计（只读）')
    lines.append('')
    lines.append('- 生成时间：' + out['created'])
    lines.append(f"- 大模型字符表：{n} 字（核心 {len(core)} 字，扩展 {len(ext_idx)} 字）；共同特征 20×20 / 400 字节/原型")
    lines.append(f"- glyph_codec 原型向量：{out['glyph_codec']['vectors_total']}（基础 {base_vectors} + 专家 {extra_vectors}，{len(extra_lists)} 组专家）")
    lines.append(f"- 带专家额外原型的字符：{out['glyph_codec']['extra_chars_covered']} / {n}；无任何专家额外原型的字符：{out['glyph_codec']['chars_without_extra']}")
    lines.append('')
    lines.append('## 1. 大模型原型覆盖')
    lines.append('')
    lines.append('- 基础列表：' + '、'.join(f"{l['name']} {l['C']}" for l in out['glyph_codec']['base_lists']))
    lines.append('- 专家列表（前 10 大）：')
    for l in sorted(per_list, key=lambda x: -x['C'])[:10]:
        lines.append(f"  - {l['name']}：{l['C']} 个原型，覆盖 {l['unique_chars']} 字")
    lines.append('')
    lines.append('## 2. 笔画码表来源（69,427 大字表）')
    lines.append('')
    lines.append(f"- 真实笔顺中线条目：{sc_cov['real_stroke_order']} 字；字体骨架兜底：{sc_cov['font_skeleton_fallback']} 字；缺失：{sc_cov['missing']} 字")
    lines.append('- 按语言块覆盖：' + '，'.join(f'{k} {v}' for k, v in sc_lang_big.items()))
    lines.append('')
    lines.append('## 3. 字体 cmap 覆盖')
    lines.append('')
    lines.append(f"- 项目字体：{len(project_fonts)} 个 TTF；可用 {sum(1 for x in project_fonts if x.get('exists'))} 个")
    lines.append(f"- 训练字体清单：{len(train_fonts)} 个字体条目；可用 {sum(1 for x in train_fonts if x.get('exists'))} 个")
    lines.append('')
    lines.append('| 字集 | 字体数 | 项目字体覆盖 | 训练字体覆盖 |')
    lines.append('|---|---|---|---|')
    lines.append(f"| 核心 7,165 字 | 任一字库有字 | {out['fonts']['project_cov_summary']['core_any']} | {out['fonts']['train_cov_summary']['core_any']} |")
    lines.append(f"| 扩展 62,262 字 | 任一字库有字 | {out['fonts']['project_cov_summary']['ext_any']} | {out['fonts']['train_cov_summary']['ext_any']} |")
    lines.append(f"| 扩展 62,262 字 | 4 个及以上字体有字 | {out['fonts']['project_cov_summary']['ext_ge4']} | {out['fonts']['train_cov_summary']['ext_ge4']} |")
    lines.append(f"| 扩展 62,262 字 | 0 个字体有字 | {out['fonts']['project_cov_summary']['ext_zero']} | {out['fonts']['train_cov_summary']['ext_zero']} |")
    lines.append('')
    lines.append('## 4. 笔画轨迹 / 高清字模 / 字根')
    lines.append('')
    lines.append(f"- 字体笔画轨迹：{fsd.get('families')} 字体家族 × {fsd.get('charset_size')} 字，覆盖 {fsd.get('covered_family_chars')}/{fsd.get('max_possible')} 字形；{fsd.get('strokes')} 笔画 / {fsd.get('points')} 点；gzip {fsd.get('gzip_bytes')} B")
    lines.append(f"- 高清字模：{hd.get('resolution')}×{hd.get('resolution')}，{len(hd.get('families') or [])} 个字体家族（仅 7,165 核心字）")
    lines.append(f"- 耦合修复：码表覆盖 {fsc.get('codex_charset_covered')} 字，缺 {fsc.get('codex_missing')}；平均最佳 F1 {fsc.get('mean_best_score')}；修复 {fsc.get('repaired_count')} 字")
    lines.append(f"- 部首专家：{radical_chars} 个部首/特殊字符，{out['radical_decomposition']['radical_expert_prototypes']} 个原型；无全字 IDS 分解表")
    lines.append('')
    lines.append('## 5. 结论')
    lines.append('')
    lines.append('- 已有：69,427 字主原型 + 3 风格原型 + 21 组专家，共 526,820 条原型；核心 7,165 字有 29 字体家族的系统训练与 28 家族笔画轨迹。')
    lines.append(f"- 缺口 1：扩展 62,262 字里，项目字体有 cmap 覆盖的 {out['fonts']['project_cov_summary']['ext_any']} 字，训练字体覆盖 {out['fonts']['train_cov_summary']['ext_any']} 字，但 ≥4 字体的只有 {out['fonts']['train_cov_summary']['ext_ge4']} 字。")
    lines.append(f"- 缺口 2：扩展字的真实笔顺仍少；69,427 字中真实笔顺中线 {sc_cov['real_stroke_order']} 字，其余 {sc_cov['font_skeleton_fallback']} 字为字体骨架兜底。")
    lines.append('- 缺口 3：全字根/部件分解表尚未建立；现有 radical_expert 只覆盖 405 个部首字符。')
    lines.append('- 缺口 4：前端字体导入仍限 8,000 字（cmap format 12 解析限 12,000），且缺少面向用户的相似字/字根检索页。')
    lines.append('')
    open('reports/font_library_coverage_audit.md', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')

    print('AUDIT_OK', 'chars', n, 'vectors', out['glyph_codec']['vectors_total'],
          'extra_chars', out['glyph_codec']['extra_chars_covered'],
          'sc_real', sc_cov['real_stroke_order'], 'sc_fb', sc_cov['font_skeleton_fallback'], 'sc_missing', sc_cov['missing'])
    print('project_fonts_ok', sum(1 for x in project_fonts if x.get('exists')), '/', len(project_fonts),
          'train_fonts_ok', sum(1 for x in train_fonts if x.get('exists')), '/', len(train_fonts))
    print('core_any', out['fonts']['train_cov_summary']['core_any'], 'ext_any', out['fonts']['train_cov_summary']['ext_any'],
          'ext_ge4', out['fonts']['train_cov_summary']['ext_ge4'], 'ext_zero', out['fonts']['train_cov_summary']['ext_zero'])
    print('project_ext_any', out['fonts']['project_cov_summary']['ext_any'], 'project_ext_zero', out['fonts']['project_cov_summary']['ext_zero'])


if __name__ == '__main__':
    main()
