#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把所有内置/导入数据集里的噪点样本 + 噪点轨迹块合并成「通用噪点数据集（全部合并）」，写回 web/builtin_datasets_data.js。"""
import os, json, base64
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, 'web', 'builtin_datasets_data.js')
def load_bundle():
    s = open(WEB, encoding='utf-8').read()
    a = s.index('['); b = s.rindex(']')
    return json.loads(s[a:b+1]), s[:a], s[b+1:]
def main():
    arr, pre, post = load_bundle()
    samples = []
    seen = set()
    imgs = {}
    def add(sm, img=None, src=''):
        if not sm: return
        key = (sm.get('imageId'), sm.get('x'), sm.get('y'), sm.get('w'), sm.get('h'), sm.get('kind'), sm.get('label'))
        if key in seen: return
        seen.add(key)
        n = dict(sm); n['_mergedFrom'] = src
        samples.append(n)
        if img and img.get('id') and img['id'] not in imgs: imgs[img['id']] = img
    for d in arr:
        dname = d.get('name', '')
        imap = {i['id']: i for i in d.get('images', []) if i.get('id')}
        for sm in d.get('samples', []):
            if sm.get('kind') == 'noise':
                add(sm, imap.get(sm.get('imageId')), dname)
    # 噪点轨迹块展开为噪点样本（落到内置长图 / 方形单字图上）
    seed_imgs = {}
    for d in arr:
        for i in d.get('images', []):
            if i.get('id') in ('img-seed-long', 'img-seed-square'): seed_imgs[i['id']] = i
    tp = os.path.join(ROOT, 'dataset', 'noise_trajectories.jsonl')
    if os.path.isfile(tp):
        for line in open(tp, encoding='utf-8'):
            line = line.strip()
            if not line: continue
            r = json.loads(line); w = r.get('w') or 0; h = r.get('h') or 0
            target = None
            for iid, im in seed_imgs.items():
                if im.get('width') == w and im.get('height') == h: target = im
            if not target: continue
            for k, b in enumerate(r.get('blocks') or []):
                labs = ['噪点轨迹 1','噪点轨迹 2','噪点轨迹 3','噪点轨迹 4','噪点轨迹 5','噪点轨迹 6','噪点轨迹 7','噪点轨迹 8'] if w > h else ['角落雪花噪点 1','角落雪花噪点 2','角落雪花噪点 3','角落雪花噪点 4']
                add({'id': 'un_%s_b%d' % (r.get('id','t')[-8:], k), 'imageId': target['id'], 'x': round(b['x']*w), 'y': round(b['y']*h), 'w': max(1, round(b['w']*w)), 'h': max(1, round(b['h']*h)),
                     'label': labs[k % len(labs)], 'kind': 'noise', 'tags': '噪点,轨迹,通用噪点合并', 'note': '由噪点轨迹数据集块合并'}, target, '噪点轨迹数据集')
    if not samples:
        print('没有噪点样本'); return
    ds = {
        'id': 'ds-universal-noise', 'category': 'noise_trajectory', 'categoryName': '噪点与去噪轨迹数据集',
        'name': '通用噪点数据集（全部合并）（内置）',
        'description': '默认加载：全部内置/导入噪点样本与噪点轨迹块合并，共 %d 条；与大模型噪点原型一起参与相似度匹配。' % len(samples),
        'images': list(imgs.values()), 'samples': [{k: v for k, v in s.items() if k != '_mergedFrom'} for s in samples]
    }
    arr = [d for d in arr if d.get('id') != 'ds-universal-noise']
    arr.append(ds)
    out = pre + json.dumps(arr, ensure_ascii=False, separators=(',', ':')) + post
    open(WEB, 'w', encoding='utf-8').write(out)
    print('通用噪点数据集已合并：', len(samples), '条噪点样本，', len(imgs), '张图')
if __name__ == '__main__':
    main()
