#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐字根 ↔ 三版五笔编码对齐审计。

背景：字根序列来自 CHISE IDS 原子拆解；86/98/06 五笔码来自整字码表。
两者不是同一套拆分体系（五笔有自己的一级字根、合体字根、末笔识别码，
三版键位也有差异），因此不能仅凭字段并存就宣称「每个编码都对上字根」。
本脚本做可复现的对齐审计：
1. 从单字根键名汉字（xxxx）反推每版 25 个键名字根；
2. 用多字根汉字的编码前缀收集「字根→键位」证据，按版本分别给出
   key / support / total / ratio / verified（verified = total>=2 且 ratio>=0.9）；
3. 逐字检查前 1~3 个字根键位及 4 根字的末根键位是否与五笔码前缀一致，
   明确标出已验证 / 前缀不一致 / 字根键位证据不足 / 含 ◇ 未解析字根 / 无码；
4. 对比三版整字码差异，以及三版已证键位映射差异。
不修改识别逻辑，只服务查询页和审计。
"""
import argparse
import json
import re
import os
import time
from collections import Counter, defaultdict

VERSIONS = ('86', '98', '06')
FIELD = {'86': 'wubi86', '98': 'wubi98', '06': 'wubi06'}


def is_hd(r):
    return bool(re.match(r'^HD-\d+$', r or ''))


def derive_key_names(entries, ver):
    """单字根且四码全同的汉字是键名汉字：返回 root->letter 和 letter->roots。"""
    root_to_key = {}
    key_to_roots = defaultdict(list)
    for ch, e in entries.items():
        w = e.get(FIELD[ver]) or ''
        roots = e.get('roots') or []
        if len(roots) == 1 and not is_hd(roots[0]) and len(w) == 4 and len(set(w)) == 1:
            r = roots[0]
            root_to_key[r] = w[0]
            key_to_roots[w[0]].append(r)
    return root_to_key, key_to_roots


def collect_root_evidence(entries, ver):
    """收集字根出现在编码对应位置上的键位证据。"""
    ev = defaultdict(Counter)
    for ch, e in entries.items():
        w = e.get(FIELD[ver]) or ''
        roots = e.get('roots') or []
        k = len(roots)
        if k < 2 or not w or '◇' in roots or any(is_hd(r) for r in roots):
            continue
        for i in range(min(3, k)):
            if i < len(w):
                ev[roots[i]][w[i]] += 1
        if k >= 4 and len(w) >= 4:
            ev[roots[-1]][w[3]] += 1
    out = {}
    for r, c in ev.items():
        total = sum(c.values())
        letter, support = c.most_common(1)[0]
        ratio = round(support / total, 4) if total else 0.0
        out[r] = {
            'key': letter,
            'support': support,
            'total': total,
            'ratio': ratio,
            'verified': bool(total >= 2 and ratio >= 0.9),
            'top': [[l, n] for l, n in c.most_common(5)],
        }
    return out


def align_entries(entries, ver, root_map, key_names):
    """逐字对齐：仅验证字根对应键位，不把末笔识别码硬说成字根。"""
    status = Counter()
    mismatch = []
    unknown_roots = Counter()
    details = {}
    needed_indices = []
    for ch, e in entries.items():
        w = e.get(FIELD[ver]) or ''
        roots = e.get('roots') or []
        k = len(roots)
        if not w:
            st = 'no_code'
        elif '◇' in roots:
            st = 'unresolved_root'
        elif any(is_hd(r) for r in roots):
            st = 'handdrawn_root'
        elif k == 1:
            r = roots[0]
            if len(w) == 4 and len(set(w)) == 1:
                exp = key_names.get(r)
                if exp is None:
                    st = 'root_key_unknown'
                elif exp == w[0]:
                    st = 'keyname_verified'
                else:
                    st = 'keyname_mismatch'
            elif r in root_map and root_map[r]['verified']:
                st = 'prefix_verified' if w[0] == root_map[r]['key'] else 'prefix_mismatch'
            else:
                st = 'root_key_unknown'
        else:
            if k == 2:
                idxs = [0, 1]
            elif k == 3:
                idxs = [0, 1, 2]
            else:
                idxs = [0, 1, 2, k - 1]
            miss = [i for i in idxs if roots[i] not in root_map or not root_map[roots[i]]['verified']]
            if miss:
                st = 'root_key_unknown'
                for i in miss:
                    unknown_roots[roots[i]] += 1
            else:
                pred = ''.join(root_map[roots[i]]['key'] for i in idxs)
                got = w[:len(idxs)]
                if pred == got:
                    st = 'root_prefix_verified'
                else:
                    st = 'root_prefix_mismatch'
                    if len(mismatch) < 60:
                        mismatch.append({
                            'char': ch, 'roots': roots, 'wubi': w, 'predicted_prefix': pred,
                            'needed': [roots[i] for i in idxs],
                        })
        status[st] += 1
        details[ch] = {'status': st}
    return status, mismatch, unknown_roots, details


def version_diffs(entries):
    out = {}
    for a, b in (('86', '98'), ('86', '06'), ('98', '06')):
        both = 0
        diff = []
        for ch, e in entries.items():
            wa, wb = e.get(FIELD[a]) or '', e.get(FIELD[b]) or ''
            if not wa or not wb:
                continue
            both += 1
            if wa != wb:
                diff.append(ch)
        samples = [{
            'char': ch, 'roots': entries[ch].get('roots'),
            'a': entries[ch].get(FIELD[a]), 'b': entries[ch].get(FIELD[b]),
        } for ch in diff[:25]]
        out[f'{a}_vs_{b}'] = {
            'both_present': both,
            'different': len(diff),
            'different_pct': round(len(diff) / both * 100, 2) if both else 0.0,
            'samples': samples,
        }
    return out


def root_map_diffs(maps):
    out = {}
    for a, b in (('86', '98'), ('86', '06'), ('98', '06')):
        ma, mb = maps[a], maps[b]
        common = [r for r in ma if r in mb and ma[r]['verified'] and mb[r]['verified']]
        diff = [r for r in common if ma[r]['key'] != mb[r]['key']]
        diff.sort(key=lambda r: -(ma[r]['support'] + mb[r]['support']))
        out[f'{a}_vs_{b}'] = {
            'common_verified_roots': len(common),
            'key_different': len(diff),
            'samples': [{
                'root': r,
                'key_' + a: ma[r]['key'],
                'key_' + b: mb[r]['key'],
                'support_' + a: ma[r]['support'],
                'support_' + b: mb[r]['support'],
            } for r in diff[:40]],
        }
    return out


def compute(entries):
    key_names = {}
    key_to_roots = {}
    for ver in VERSIONS:
        km, kr = derive_key_names(entries, ver)
        key_names[ver] = km
        key_to_roots[ver] = kr

    root_maps = {}
    for ver in VERSIONS:
        ev = collect_root_evidence(entries, ver)
        # 键名汉字提供权威键位；若同时有统计证据，保留统计证据并确保 verified。
        for r, letter in key_names[ver].items():
            if r not in ev:
                ev[r] = {'key': letter, 'support': 1, 'total': 1, 'ratio': 1.0,
                         'verified': True, 'top': [[letter, 1]], 'source': 'keyname'}
            elif not ev[r]['verified'] and ev[r]['key'] == letter:
                ev[r]['key'] = letter
        root_maps[ver] = ev

    alignment = {}
    details = {}
    for ver in VERSIONS:
        st, mm, unk, det = align_entries(entries, ver, root_maps[ver], key_names[ver])
        details[ver] = det
        total = sum(st.values())
        alignment[ver] = {
            'total_cjk': total,
            'status_counts': dict(st),
            'status_pct': {k: round(v / total * 100, 2) for k, v in st.items()} if total else {},
            'verified_total': sum(v for k, v in st.items() if k.endswith('_verified')),
            'verified_pct': round(sum(v for k, v in st.items() if k.endswith('_verified')) / total * 100, 2) if total else 0.0,
            'mismatch_samples': mm,
            'missing_root_top': unk.most_common(25),
            'root_map_verified_roots': sum(1 for r in root_maps[ver].values() if r.get('verified')),
            'root_map_total_roots': len(root_maps[ver]),
        }

    vdiff = version_diffs(entries)
    rdiff = root_map_diffs(root_maps)

    # 精简版供前端展示：每个字根的 verified 键位及支持度。
    slim_maps = {}
    for ver in VERSIONS:
        slim_maps[ver] = {
            r: {'k': v['key'], 'n': v['support'], 't': v['total'], 'r': v['ratio'], 'v': 1 if v['verified'] else 0}
            for r, v in root_maps[ver].items()
        }
    timeline = {
        'format': 'shuangji-radical-wubi-mapping-audit-v1',
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'note': ('CHISE IDS 原子字根与五笔整字码不是同一套拆分；本审计只验证“字根→键位”前缀一致性，'
                 '不把末笔识别码当字根；verified 为统计验证（同字根在编码对应位置 >=2 次且一致率 >=90%），'
                 '不等于官方字根表逐字人工校对。'),
        'key_names': {ver: {
            'root_to_key': key_names[ver],
            'letter_to_roots': dict(key_to_roots[ver]),
        } for ver in VERSIONS},
        'alignment': alignment,
        'version_code_differences': vdiff,
        'version_root_map_differences': rdiff,
        'root_key_maps': root_maps,
        'slim_root_key_maps': slim_maps,
    }
    return timeline, details


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='model/radical_decomposition.json')
    ap.add_argument('--out', default='reports/radical_wubi_mapping_audit.json')
    ap.add_argument('--private-out', default='')
    ap.add_argument('--js-out', default='', help='merge audit summary+maps into data and write JS lookup data')
    ap.add_argument('--merge-data', action='store_true', help='merge audit fields back into --data')
    args = ap.parse_args()

    data = json.load(open(args.data, encoding='utf-8'))
    entries = data['entries']
    audit, details = compute(entries)

    # 精简摘要进入数据文件（详细样例留报告）。
    merged = {
        'format': audit['format'],
        'generated_at': audit['generated_at'],
        'note': audit['note'],
        'key_name_letters': {ver: {
            'root_to_key': audit['key_names'][ver]['root_to_key'],
        } for ver in VERSIONS},
        'alignment': {ver: {k: v for k, v in audit['alignment'][ver].items()
                            if k not in ('mismatch_samples', 'missing_root_top')} for ver in VERSIONS},
        'version_code_differences': {k: {kk: vv for kk, vv in v.items() if kk != 'samples'}
                                     for k, v in audit['version_code_differences'].items()},
        'version_root_map_differences': {k: {kk: vv for kk, vv in v.items() if kk != 'samples'}
                                         for k, v in audit['version_root_map_differences'].items()},
        'root_key_maps': audit['slim_root_key_maps'],
    }
    if args.merge_data:
        data['wubi_mapping_audit'] = merged
        with open(args.data, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        if args.js_out:
            os.makedirs(os.path.dirname(args.js_out), exist_ok=True)
            with open(args.js_out, 'w', encoding='utf-8') as f:
                f.write('/* 霜迹全量字根拆解数据（由 tools/build_radical_decomposition.py 生成，经 audit_radical_wubi_mapping.py 合并映射审计；按需加载，不进主首屏） */\n')
                f.write('window.__SJ_RADICAL_DECOMPOSITION__=')
                json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
                f.write(';\n')

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(audit, f, ensure_ascii=False, indent=1)
    if args.private_out:
        os.makedirs(os.path.dirname(args.private_out), exist_ok=True)
        with open(args.private_out, 'w', encoding='utf-8') as f:
            json.dump(audit, f, ensure_ascii=False, indent=1)

    print(json.dumps({
        'key_names': {v: len(audit['key_names'][v]['root_to_key']) for v in VERSIONS},
        'alignment': {v: {
            'verified_pct': audit['alignment'][v]['verified_pct'],
            'counts': audit['alignment'][v]['status_counts'],
        } for v in VERSIONS},
        'code_diffs': {k: [v['different'], v['different_pct']] for k, v in audit['version_code_differences'].items()},
        'root_map_diffs': {k: [v['key_different'], v['common_verified_roots']] for k, v in audit['version_root_map_differences'].items()},
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
