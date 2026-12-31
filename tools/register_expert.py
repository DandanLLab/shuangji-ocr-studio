#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""专家注册/提取/合并工具（按专家名隔离，只改对应专家，不影响其它专家）。
用法：
  python3 tools/register_expert.py list
  python3 tools/register_expert.py extract --name 长文本小字专家 --out model/experts/long_small.json
  python3 tools/register_expert.py add --file model/experts/long_small.json [--replace] [--embed]
  python3 tools/register_expert.py merge --dir model/experts [--embed]
add/merge 以 experts[].name 为唯一键做替换或追加；修改前自动备份 big_model.json，并校验 charset/centroid 一一对应。
"""
import os, sys, json, shutil, argparse, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIG = os.path.join(ROOT, 'model', 'big_model.json')

def load(): return json.load(open(BIG, encoding='utf-8'))
def extras(b): return b.setdefault('prototypes', {}).setdefault('extra', [])
def validate(e):
    cs, ct = e.get('charset', ''), e.get('centroid', [])
    if not cs or len(cs) != len(ct): raise SystemExit('专家无效：charset 与 centroid 数量不一致')
    if not isinstance(e.get('name'), str) or not e['name']: raise SystemExit('专家缺少 name')
def embed():
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'embed_big_model.py')], cwd=ROOT)
    if r.returncode: raise SystemExit('embed_big_model.py 执行失败')
def save(b, backup=True):
    if backup: shutil.copy2(BIG, BIG + '.bak')
    json.dump(b, open(BIG, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    ex = sub.add_parser('extract'); ex.add_argument('--name', required=True); ex.add_argument('--out', required=True)
    ad = sub.add_parser('add'); ad.add_argument('--file', required=True); ad.add_argument('--replace', action='store_true'); ad.add_argument('--embed', action='store_true')
    mg = sub.add_parser('merge'); mg.add_argument('--dir', required=True); mg.add_argument('--embed', action='store_true')
    a = ap.parse_args(); b = load()
    if a.cmd == 'list':
        for i, e in enumerate(extras(b)): print(i, e.get('name'), 'chars=', len(e.get('charset', '')), 'size=', e.get('size', ''))
        return
    if a.cmd == 'extract':
        for e in extras(b):
            if e.get('name') == a.name or str(e.get('name', '')).startswith(a.name):
                os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
                json.dump(e, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); print('已导出', e['name'], '->', a.out); return
        raise SystemExit('未找到专家：' + a.name)
    if a.cmd == 'add':
        e = json.load(open(a.file, encoding='utf-8')); validate(e); lst = extras(b)
        idx = next((i for i, x in enumerate(lst) if x.get('name') == e['name']), -1)
        if idx >= 0:
            if not a.replace: raise SystemExit('已存在同名专家，加 --replace 才替换（只换这个专家，不影响其它）')
            lst[idx] = e; print('已替换专家', e['name'])
        else: lst.append(e); print('已新增专家', e['name'])
        save(b); a_embed = a.embed
    if a.cmd == 'merge':
        a_embed = a.embed
        for fn in sorted(os.listdir(a.dir)):
            if not fn.endswith('.json'): continue
            e = json.load(open(os.path.join(a.dir, fn), encoding='utf-8')); validate(e); lst = extras(b)
            idx = next((i for i, x in enumerate(lst) if x.get('name') == e['name']), -1)
            if idx >= 0: lst[idx] = e; print('替换', e['name'])
            else: lst.append(e); print('新增', e['name'])
        save(b)
    print('专家数', len(extras(b)))
    if a_embed: embed()
if __name__ == '__main__': main()
