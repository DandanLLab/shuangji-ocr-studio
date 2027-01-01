#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次构建全部可选量化档位（SJG2）：4/5/6/8-bit × PQ 20/40 子空间，共 8 档。

默认档 pq8-40 同步写 model/glyph_codec.bin + web/glyph_codec_data.js；
全部 8 档都生成前端按需加载的 web/glyph_codec_data_<id>.js（base64 内含完整 SJG2 码包），
元数据汇总到 model/quant_variants_manifest.json，供 config.json / UI / 审计使用。
"""
import argparse, json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABELS = {
    'pq4-20': '4-bit · PQ 20×16（超紧凑）',
    'pq4-40': '4-bit · PQ 40×16（超紧凑 · 最小体积）',
    'pq5-20': '5-bit · PQ 20×32（小体积）',
    'pq5-40': '5-bit · PQ 40×32（轻量均衡）',
    'pq6-20': '6-bit · PQ 20×64（均衡）',
    'pq6-40': '6-bit · PQ 40×64（均衡增强）',
    'pq8-20': '8-bit · PQ 20×256（高保真）',
    'pq8-40': '8-bit · PQ 40×256（默认 · 最高保真）',
}
PRESETS = [(4, 20), (4, 40), (5, 20), (5, 40), (6, 20), (6, 40), (8, 20), (8, 40)]
DEFAULT_ID = 'pq8-40'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sample', type=int, default=8000)
    ap.add_argument('--only', default='', help='只构建指定 id（逗号分隔）')
    args = ap.parse_args()
    only = set(x.strip() for x in args.only.split(',') if x.strip()) if args.only else None
    tmp = tempfile.mkdtemp(prefix='shuangji_quant_')
    metas = []
    old_manifest_p = os.path.join(ROOT, 'model/quant_variants_manifest.json')
    old = {}
    if os.path.isfile(old_manifest_p):
        try:
            old = {v['id']: v for v in json.load(open(old_manifest_p, encoding='utf-8')).get('variants', [])}
        except Exception:
            old = {}
    for bits, nsub in PRESETS:
        vid = f'pq{bits}-{nsub}'
        if only and vid not in only:
            if vid in old:
                metas.append(old[vid])
            continue
        label = LABELS[vid]
        bin_path = os.path.join(ROOT, 'model/glyph_codec.bin') if vid == DEFAULT_ID else os.path.join(tmp, f'glyph_codec_{vid}.bin')
        js_path = os.path.join(ROOT, 'web/glyph_codec_data.js') if vid == DEFAULT_ID else os.path.join(ROOT, f'web/glyph_codec_data_{vid}.js')
        meta_path = os.path.join(tmp, f'{vid}.json')
        cmd = [sys.executable, os.path.join(ROOT, 'tools/build_glyph_codec.py'),
               '--nsub', str(nsub), '--bits', str(bits), '--sample', str(args.sample),
               '--variant-id', vid, '--variant-label', label,
               '--out-bin', bin_path, '--out-js', js_path, '--meta-out', meta_path]
        print('BUILD', vid, ' '.join(cmd), flush=True)
        subprocess.run(cmd, check=True, cwd=ROOT)
        meta = json.load(open(meta_path, encoding='utf-8'))
        meta['file'] = os.path.relpath(js_path, ROOT)
        if vid == DEFAULT_ID:
            meta['bin'] = 'model/glyph_codec.bin'
        meta['desc'] = f"{bits}-bit 索引 · {nsub} 子空间 × {1 << bits if bits < 8 else 256} 码字 · 残差 {meta.get('residual_count', 0)} 条"
        per_id = os.path.join(ROOT, f'web/glyph_codec_data_{vid}.js')
        if vid == DEFAULT_ID and os.path.abspath(js_path) != os.path.abspath(per_id):
            shutil.copyfile(js_path, per_id)
        meta['file'] = os.path.relpath(per_id, ROOT)
        metas.append(meta)
    order = {f'pq{b}-{n}': i for i, (b, n) in enumerate(PRESETS)}
    metas.sort(key=lambda x: order.get(x['id'], 99))
    manifest = {
        'format': 'snow-quant-variants', 'version': '1.1', 'default_id': DEFAULT_ID,
        'note': '全部档位由同一份 model/big_model.json 构建；前端默认直接加载未量化通用大模型 raw（绝对保真，不自动回退），8 档 PQ 量化仅手动选择、按需加载，选中哪档只加载哪档。',
        'raw': {'id': 'raw', 'label': '未量化原始大模型（默认 · 绝对保真 · gzip 直读 / 内嵌原始回退）', 'desc': '跳过量化编码包，直接加载 web/big_model_data.bin.gz；file:// 时按开关读取内嵌原始大模型资源；不自动回退到量化档位或其他小模型', 'bits': 0},
        'variants': metas,
    }
    json.dump(manifest, open(old_manifest_p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    for m in metas:
        print('VARIANT', m['id'], m['bits'], 'bit', f"{m['nsub']}x{m['k']}", m['bytes'], 'B', 'cos', round(m['recon_cosine_mean'], 4))
    print('WROTE', old_manifest_p, len(metas), 'variants')


if __name__ == '__main__':
    main()
