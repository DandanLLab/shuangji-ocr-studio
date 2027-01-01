#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从包内全部数据集构建基准清单：修复 universal 路径后全量纳入；dataset_root 排除噪点样本；缺失文件记录到 missing.json"""
import json, os
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = 'reports/bench_manifest'; os.makedirs(OUT + '/crops', exist_ok=True)
items = []; missing = []
def add(ds, id, img, label, kind='chars', src='', source_id=''):
    items.append({'dataset': ds, 'id': id, 'image': os.path.abspath(img), 'label': label, 'kind': kind, 'source': src, 'source_id': source_id})
def crop_to(ds, rec, img_path, idx):
    b = rec.get('bbox'); im = Image.open(img_path)
    if not b or (b[2] >= im.width * .96 and b[3] >= im.height * .96): return img_path
    x, y, w, h = map(int, b[:4]); x = max(0, x); y = max(0, y); w = min(w, im.width - x); h = min(h, im.height - y)
    if w <= 0 or h <= 0: return img_path
    p = os.path.join(OUT, 'crops', f'{ds}_{idx:05d}.png'); im.crop((x, y, x + w, y + h)).convert('RGB').save(p); return p
def resolve(ds, rel):
    for base in [os.path.join('dataset', ds), 'dataset']:
        p = os.path.normpath(os.path.join(base, rel))
        if os.path.exists(p): return p
    return None
# builtin_seed
for i, l in enumerate(open('dataset/builtin_seed/dataset.jsonl', encoding='utf-8')):
    r = json.loads(l); img = resolve('builtin_seed', r['image'])
    add('builtin_seed', r.get('id', str(i)), crop_to('builtin_seed', r, img, i), r['label'], src=img, source_id=r.get('source', ''))
# dataset_root: only text samples (exclude noise trajectory labels)
for i, l in enumerate(open('dataset/dataset.jsonl', encoding='utf-8')):
    r = json.loads(l); lab = r.get('label') or r.get('text')
    if not lab or (r.get('type') and r.get('type') != 'text'): continue
    if str(lab).startswith('噪点轨迹'): continue
    img = resolve('', r['image']); p = crop_to('dataset_root', r, img, i) if r.get('bbox') else img
    add('dataset_root', r.get('id', str(i)), p, lab, src=img, source_id=r.get('id', ''))
# 权威验证码标注：captcha.jsonl 为修正后的唯一标注来源；universal 中复用同图的旧行（含冲突旧标）不再重复计入
cap_authoritative = {}
for l in open('dataset/captcha/captcha.jsonl', encoding='utf-8'):
    r = json.loads(l); cap_authoritative[os.path.normpath(os.path.join(ROOT, r['image']))] = r['label']
dedup = {'universal_captcha_duplicates': 0, 'captcha_bench_random_duplicates': 0}
# universal (all 1060 after repair; skip missing with record; skip captcha image duplicates)
for i, l in enumerate(open('dataset/universal/dataset.jsonl', encoding='utf-8')):
    r = json.loads(l); img = resolve('universal', r['image'])
    if not img: missing.append({'dataset': 'universal', 'id': r.get('source', str(i)), 'image': r['image'], 'label': r.get('label'), 'reason': 'image file missing'}); continue
    if os.path.normpath(os.path.join(ROOT, img)) in cap_authoritative:
        dedup['universal_captcha_duplicates'] += 1; continue
    add('universal', r.get('source', str(i)), crop_to('universal', r, img, i), r['label'], src=img, source_id=r.get('source', ''))
# imported datasets
for ds in ['imported_ddddocr_teacher', 'imported_llm_synth']:
    for i, l in enumerate(open(f'dataset/{ds}/dataset.jsonl', encoding='utf-8')):
        r = json.loads(l); lab = r.get('text') or r.get('label')
        if not lab: continue
        img = resolve(ds, r.get('crop') or r['image'])
        if not img: img = crop_to(ds, r, resolve(ds, r['image']), i)
        add(ds, r.get('id', str(i)), img, lab, src=resolve(ds, r['image']), source_id=r.get('id', ''))
# captcha whole：captcha 是权威全集；captcha_bench_random 与 captcha 是同一批 60 张图，仅用于单独验证码基准，不再在总量里重复计分
for ds in ['captcha']:
    for i, l in enumerate(open(f'dataset/{ds}/captcha.jsonl', encoding='utf-8')):
        r = json.loads(l); img = os.path.join(ROOT, r['image'])
        add(ds, r.get('id', str(i)), img, r['label'], kind='whole', src=img, source_id=r.get('id', ''))
for l in open('dataset/captcha_bench_random/captcha.jsonl', encoding='utf-8'):
    dedup['captcha_bench_random_duplicates'] += 1
json.dump(dedup, open(OUT + '/dedup_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
# provided materials
seen = set()
for l in open('dataset/provided_materials/dataset.jsonl', encoding='utf-8'):
    r = json.loads(l); seen.add(os.path.basename(r['image'])); add('provided_materials', r['id'], r['image'], r['label'], kind='whole', source_id=r['id'])
for fn, lab in [('chat_greeting.png', '大家好，这个是一个测试'), ('chat_test.png', '这是一个测试'), ('icon_ni.png', '你'), ('icon_hao.png', '好')]:
    if fn not in seen or fn == 'icon_hao.png':
        p = 'dataset/provided_materials/images/' + fn
        if os.path.exists(p): add('provided_materials', 'provided_' + fn, p, lab, kind='crop_square' if fn.startswith('icon') else 'whole')
for fn, lab, kind in [('c3JH80Tnx0.png', '大家好，这个是一个测试', 'whole'), ('jzAhq74SsE.png', '这是一个测试', 'whole'), ('pThqKPRUqV.png', '你', 'crop_square'), ('BmGu6R6R8A.png', '好', 'crop_square'), ('zUMQshbmgM.png', '', 'screenshot'), ('K4Z2cNGI1v.png', '', 'screenshot')]:
    p = 'reports/user_assets/' + fn
    if os.path.exists(p): add('user_uploaded', fn, p, lab, kind=kind, source_id=fn)
json.dump(items, open(OUT + '/manifest.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(missing, open(OUT + '/missing.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
from collections import Counter
print(Counter(x['dataset'] for x in items), 'total', len(items), 'missing', len(missing), 'dedup', dedup)
