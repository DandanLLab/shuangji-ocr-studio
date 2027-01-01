#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全轨迹覆盖审计：字符笔画轨迹、全字表、全部数据集、全部专家、全部字体家族轨迹覆盖。

输出 reports/trajectory_coverage_audit.json，任何缺口即 ok=false。
"""
import os, sys, json, glob, struct, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend'))
import stroke_trajectory as st

def main():
    codex = st.get_codex(); allc = codex.all_chars()
    bm = json.load(open('model/big_model.json', encoding='utf-8'))
    big_cs = bm.get('charset') or ''
    miss_big = [c for c in big_cs if c not in allc]

    # 全部数据集标签（jsonl / json 数据集元数据）
    labels = set(); datasets = []
    for fp in sorted(glob.glob('dataset/**/*.jsonl', recursive=True) + glob.glob('dataset/**/dataset.json')) :
        if os.path.basename(fp) in ('dataset.json',):
            continue
        ds_labels = set(); n = 0
        try:
            for line in open(fp, encoding='utf-8'):
                line = line.strip()
                if not line: continue
                try: r = json.loads(line)
                except Exception: continue
                if not isinstance(r, dict): continue
                n += 1
                for k in ('label', 'text', 'char'):
                    v = r.get(k)
                    if isinstance(v, str): ds_labels.update(v)
        except Exception:
            continue
        if n == 0: continue
        miss_ds = [c for c in ds_labels if c not in allc]
        labels |= ds_labels
        datasets.append({'path': fp, 'records': n, 'label_chars': len(ds_labels), 'missing': len(miss_ds)})
    miss_labels = [c for c in labels if c not in allc]

    # 大模型 17 专家 + 独立专家文件
    experts = []; extra_ok = 0
    for e in (bm.get('prototypes') or {}).get('extra') or []:
        cs = e.get('charset') or ''
        miss = [c for c in cs if c not in allc]
        ok = bool(cs) and not miss
        if ok: extra_ok += 1
        experts.append({'name': e.get('name'), 'charset': len(cs), 'missing': len(miss),
                        'expert_type': e.get('expert_type') or 'merged_font_or_dataset', 'ok': ok})
    standalone = []
    for fp in sorted(glob.glob('model/experts/*.json')):
        try: d = json.load(open(fp, encoding='utf-8'))
        except Exception: continue
        cs = d.get('charset') or ''
        miss = [c for c in cs if c not in allc]
        ok = bool(cs) and not miss
        standalone.append({'file': os.path.basename(fp), 'name': d.get('name'), 'charset': len(cs), 'missing': len(miss),
                           'expert_type': d.get('expert_type') or 'standalone', 'ok': ok})
        experts.append({'name': d.get('name'), 'charset': len(cs), 'missing': len(miss),
                        'expert_type': d.get('expert_type') or 'standalone_expert', 'ok': ok, 'file': os.path.basename(fp)})

    # 手绘笔画包
    hand = {'chars': 0, 'missing': 0, 'strokes': 0, 'ok': True, 'unresolved': []}
    try:
        s = open('web/handdrawn_stroke_data.js', encoding='utf-8').read()
        d = json.loads(s[s.index('{'):s.rindex('}') + 1])
        hcs = d.get('charset') or ''
        hmiss = [c for c in hcs if c not in allc]
        hand = {'chars': len(hcs), 'missing': len(hmiss), 'strokes': len(d.get('strokes') or {}),
                'unresolved': d.get('unresolved') or [], 'ok': not hmiss and len(hcs) >= 100}
    except Exception as e:
        hand = {'chars': 0, 'missing': 0, 'strokes': 0, 'error': str(e), 'ok': False}

    # 28 字体家族高清轨迹位图覆盖（直接校验原始 bin 每个 128B 掩码非全零）
    fh = json.load(open('reports/font_align_hd_report.json', encoding='utf-8'))
    raw = open('model/font_stroke_align_hd.bin', 'rb').read()
    C = int(fh.get('charset_size') or 0); fams = fh.get('families') or []
    per = C * 128
    fam_chars = (json.load(open('model/big_model.json', encoding='utf-8')).get('charset') or '')
    font_cov = []
    for fi, f in enumerate(fams):
        base = fi * per; zero = 0; nonzero = 0
        for ci in range(C):
            seg = raw[base + ci * 128: base + (ci + 1) * 128]
            if any(seg): nonzero += 1
            else: zero += 1
        font_cov.append({'id': f.get('id'), 'name': f.get('name'), 'coverage': nonzero, 'zero': zero,
                         'report_coverage': f.get('coverage'), 'ok': False})
        font_cov[-1]['ok'] = (zero == 0 and nonzero == C)
    min_font_cov = min([x['coverage'] for x in font_cov] or [0])
    font_missing_total = sum(x['zero'] for x in font_cov)

    # 耦合表 FSC1 覆盖
    fsc_ok = False; fsc_detail = ''
    try:
        r = open('model/font_stroke_coupling.bin', 'rb').read()
        n = struct.unpack('<I', r[4:8])[0]; h = json.loads(r[8:8 + n].decode('utf-8'))
        F = h.get('families'); Fn = F if isinstance(F, int) else len(F or [])
        body = r[8 + n:]
        fsc_ok = len(body) == C * (Fn + 2) and (h.get('bytes_per_char') == Fn + 2)
        fsc_detail = f'F={Fn} bytes_per_char={h.get("bytes_per_char")} body={len(body)} chars={C}'
    except Exception as e:
        fsc_detail = str(e)

    # 数据集记忆库字符覆盖
    bank = {'chars': 0, 'missing': 0, 'ok': False}
    try:
        r = open('model/dataset_bank.bin', 'rb').read(); n = struct.unpack('<I', r[4:8])[0]
        h = json.loads(r[8:8 + n].decode('utf-8'))
        bcs = set(h.get('chars') or '')
        bmiss = [c for c in bcs if c not in allc]
        bank = {'chars': len(bcs), 'missing': len(bmiss), 'ok': not bmiss and len(bcs) > 0}
    except Exception as e:
        bank['error'] = str(e)

    # 大模型/专家内轨迹模型与噪点模型
    traj_model = bm.get('trajectory_model') or {}; noise_model = bm.get('noise_model') or {}

    # 全字表笔锋/粗细参考画像覆盖（w 均宽%、cv 粗细变化%、tip 起收笔锋%、maxr 顿笔峰值%、len 轨迹密度%）
    brush = {'charset': len(big_cs), 'covered': 0, 'missing': 0, 'missing_chars': '', 'ok': False, 'note': ''}
    try:
        bd = json.load(open('model/stroke_brush_profiles.json', encoding='utf-8'))
        prof = bd.get('profiles') or {}
        bmiss = [c for c in big_cs if c not in prof]
        badfmt = [c for c in big_cs if c in prof and (not isinstance(prof[c], list) or len(prof[c]) < 5)]
        bcovered = len(big_cs) - len(bmiss)
        brush = {'charset': len(big_cs), 'covered': bcovered, 'missing': len(bmiss), 'missing_chars': ''.join(bmiss),
                 'bad_format': len(badfmt), 'fallback_default': int(bd.get('fallback_default') or 0),
                 'json_bytes': os.path.getsize('model/stroke_brush_profiles.json'),
                 'normalization': bd.get('normalization'), 'ok': not bmiss and not badfmt}
    except Exception as e:
        brush['error'] = str(e)

    # 全字体家族 × 全字表 逐笔/码点笔锋画像 FBP1 覆盖
    font_brush = {'families': 0, 'charset': 0, 'cells': 0, 'max_cells': 0, 'ok': False, 'error': ''}
    try:
        fb_raw = open('model/font_brush_profiles.bin', 'rb').read()
        fb_magic = fb_raw[:4]
        fb_hlen = int.from_bytes(fb_raw[4:8], 'little')
        fb_h = json.loads(fb_raw[8:8 + fb_hlen].decode('utf-8'))
        fb_data = fb_raw[8 + fb_hlen:]
        fb_fams = fb_h.get('families') or []
        fb_C = int(fb_h.get('charset_size') or 0); fb_bpc = int(fb_h.get('bytes_per_char') or 20)
        fb_cells = 0; fb_bad = 0
        for f in fb_fams:
            n = int(f.get('charset_size') or fb_C)
            if int(f.get('bytes') or 0) != n * fb_bpc: fb_bad += 1
            off = int(f.get('data_start') or 0); seg = fb_data[off:off + n * fb_bpc]
            for ci in range(0, len(seg), fb_bpc):
                if ci < len(seg) and seg[ci] > 0: fb_cells += 1
        font_brush = {'magic': fb_magic.decode('ascii', 'replace'), 'families': len(fb_fams), 'charset': fb_C,
                      'cells': fb_cells, 'max_cells': len(fb_fams) * fb_C, 'bad_family': fb_bad,
                      'file_bytes': len(fb_raw), 'ok': fb_magic == b'FBP1' and len(fb_fams) == 28 and fb_bad == 0 and fb_cells > 0}
    except Exception as e:
        font_brush['error'] = str(e)

    # 全字体家族 × 全字表 骨架笔画折线 FST1 覆盖
    font_strokes = {'families': 0, 'charset': 0, 'covered': 0, 'max_cells': 0, 'ok': False, 'error': ''}
    try:
        import gzip as _gz
        if os.path.exists('model/font_stroke_trajectories.bin'):
            fs_raw = open('model/font_stroke_trajectories.bin', 'rb').read()
        else:
            fs_raw = _gz.open('model/font_stroke_trajectories.bin.gz', 'rb').read()
        if fs_raw[:4] == b'FST1':
            fs_hlen, fs_olen = int.from_bytes(fs_raw[4:8], 'little'), int.from_bytes(fs_raw[8:12], 'little')
            fs_h = json.loads(fs_raw[12:12 + fs_hlen].decode('utf-8'))
            fs_fams = fs_h.get('families') or []
            cov = sum(int(f.get('covered') or 0) for f in fs_fams); C2 = int(fs_h.get('charset_size') or 0)
            font_strokes = {'magic': 'FST1', 'families': len(fs_fams), 'charset': C2, 'covered': cov,
                            'max_cells': len(fs_fams) * C2, 'file_bytes': len(fs_raw),
                            'ok': len(fs_fams) == 28 and cov >= len(fs_fams) * C2 * 0.95}
    except Exception as e:
        font_strokes['error'] = str(e)

    ok_all = (not miss_big and not miss_labels and extra_ok == len((bm.get('prototypes') or {}).get('extra') or [])
              and len(experts) >= 17 and all(e['ok'] for e in experts)
              and hand.get('ok') and font_missing_total == 0 and len(font_cov) == 28
              and all(x['ok'] for x in font_cov) and fsc_ok and bank.get('ok')
              and bool(traj_model.get('patterns')) and bool(noise_model.get('labels')) and brush.get('ok')
              and font_brush.get('ok') and font_strokes.get('ok'))
    out = {
        'format': 'shuangji-trajectory-coverage-audit', 'ok': bool(ok_all),
        'codex': {'version': codex.version, 'rdp_eps': codex.rdp_eps, 'max_points_per_stroke': codex.max_points,
                  'languages': len(codex.order), 'entries': sum(codex.maps[x]['n'] for x in codex.order),
                  'unique_chars': len(allc)},
        'big_model': {'charset': len(big_cs), 'covered': len(big_cs) - len(miss_big), 'missing': len(miss_big),
                      'missing_chars': ''.join(miss_big), 'ok': not miss_big},
        'datasets': {'files': len(datasets), 'label_chars': len(labels), 'covered': len(labels) - len(miss_labels),
                     'missing': len(miss_labels), 'missing_chars': ''.join(miss_labels), 'ok': not miss_labels,
                     'detail': datasets},
        'experts': {'total': len(experts), 'covered': sum(1 for e in experts if e['ok']),
                    'embedded_extra': len((bm.get('prototypes') or {}).get('extra') or []),
                    'standalone_files': len(standalone),
                    'all_covered': all(e['ok'] for e in experts), 'detail': experts},
        'handdrawn': hand,
        'font_align': {'families': len(font_cov), 'charset': C, 'min_coverage': min_font_cov,
                       'missing_slots': font_missing_total, 'ok': font_missing_total == 0 and all(x['ok'] for x in font_cov),
                       'detail': font_cov},
        'font_stroke_coupling': {'ok': fsc_ok, 'detail': fsc_detail},
        'dataset_bank': bank,
        'trajectory_model': {'name': traj_model.get('name'), 'patterns': len(traj_model.get('patterns') or []),
                             'ok': bool(traj_model.get('patterns'))},
        'noise_model': {'name': noise_model.get('name'), 'labels': len(noise_model.get('labels') or []),
                        'ok': bool(noise_model.get('labels'))},
        'brush_profiles': brush,
        'font_brush_profiles': font_brush,
        'font_stroke_trajectories': font_strokes,
    }
    os.makedirs('reports', exist_ok=True)
    json.dump(out, open('reports/trajectory_coverage_audit.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('TRAJECTORY_COVERAGE', 'ok=', out['ok'])
    print(' codex chars', len(allc), 'big', out['big_model']['covered'], '/', len(big_cs), 'datasets', out['datasets']['covered'], '/', len(labels), 'files', len(datasets))
    print(' experts', out['experts']['covered'], '/', out['experts']['total'], 'standalone', len(standalone), 'handdrawn', hand.get('chars'), 'ok', hand.get('ok'))
    print(' fonts', len(font_cov), 'min_cov', min_font_cov, '/', C, 'missing_slots', font_missing_total, 'fsc', fsc_ok)
    print(' traj_model', out['trajectory_model'], 'noise', out['noise_model'])
    print(' brush_profiles', brush.get('covered'), '/', len(big_cs), 'ok', brush.get('ok'))
    print(' font_brush', font_brush.get('cells'), '/', font_brush.get('max_cells'), 'ok', font_brush.get('ok'), 'font_strokes', font_strokes.get('covered'), '/', font_strokes.get('max_cells'), 'ok', font_strokes.get('ok'))
    sys.exit(0 if ok_all else 1)

if __name__ == '__main__':
    main()
