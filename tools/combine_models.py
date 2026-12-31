#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把多个训练好的小字形模型合并成一个大模型文件（大模型默认加载）。
规则：按优先级合并字符集，字形原型取最先出现的模型（默认通用全量模型优先），其余小模型只补充缺失字符；合并后只保留 centroid 原型，体积更小、网页匹配更快。
用法：python3 tools/combine_models.py --out model/big_model.json
"""
import os, json, argparse, datetime, base64
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
DEFAULT_SOURCES = [
    'glyph_model.json',
    'captcha_model.json',
    'imported_ddddocr_teacher_model.json',
    'imported_llm_synth_model.json',
    'imported_llm_synth_weights_model.json',
]
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model-dir', default=os.path.join(ROOT, 'model'))
    ap.add_argument('--sources', nargs='*', default=DEFAULT_SOURCES)
    ap.add_argument('--out', default=os.path.join(ROOT, 'model', 'big_model.json'))
    args = ap.parse_args()
    # 自动扫描 model/ 下所有小模型：默认按优先级排前面，其余未列出的 glyph 小模型（如 small_model_*.json）自动追加
    all_sources = list(args.sources)
    for fn in sorted(os.listdir(args.model_dir)):
        if not fn.endswith('.json') or fn in ('big_model.json', 'models_manifest.json', 'metrics.json', 'noise_model.json', 'noise_trajectory_model.json'): continue
        if fn in all_sources or fn.startswith('glyph_model_'): continue
        all_sources.append(fn)
    charset = []; centroid = []; seen = set(); src_stats = []
    for fn in all_sources:
        p = os.path.join(args.model_dir, fn)
        if not os.path.isfile(p): continue
        obj = json.load(open(p, encoding='utf-8'))
        if obj.get('format') != 'snow-glyph-prototype-model': continue
        if fn == 'big_model.json': continue
        chars = list(obj.get('charset', ''))
        cents = (obj.get('prototypes') or {}).get('centroid') or []
        added = 0
        for i, ch in enumerate(chars):
            if ch in seen or i >= len(cents): continue
            seen.add(ch); charset.append(ch); centroid.append(cents[i]); added += 1
        src_stats.append({'file': fn, 'name': obj.get('name', fn), 'chars': len(chars), 'added': added})
    if not charset: raise SystemExit('没有可合并的模型文件')
    big = {
        'format': 'snow-glyph-prototype-model', 'version': '1.0',
        'name': '大模型 · 全部小模型合并字形库',
        'feature': {'width': 20, 'height': 20},
        'charset': ''.join(charset),
        'prototypes': {'centroid': centroid},
        'weights': {'type': 'merged-small-models', 'sources': src_stats, 'labels': len(charset)},
        'metrics': {'val_top1_group': None},
        'created_at': datetime.date.today().isoformat(),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    json.dump(big, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('已合并生成', args.out, '字符数', len(charset), '大小', round(os.path.getsize(args.out) / 1048576, 2), 'MB')
    if os.path.abspath(args.out) == os.path.abspath(os.path.join(ROOT, 'model', 'big_model.json')):
        import subprocess
        subprocess.run([sys.executable, os.path.join(HERE, 'embed_big_model.py')], check=False)
    for st in src_stats: print(' -', st['file'], '字符', st['chars'], '新增', st['added'])
if __name__ == '__main__':
    main()
