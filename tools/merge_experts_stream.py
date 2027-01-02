#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""低内存把专家 JSON 追加进 model/big_model.json 的 prototypes.extra 数组。
不 json.load 整个大模型：mmap 定位 extra 数组边界后流式拼接，适合 4GB 内存环境。
用法：python3 tools/merge_experts_stream.py model/experts/a.json model/experts/b.json ...
"""
import json
import mmap
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIG = os.path.join(ROOT, 'model', 'big_model.json')


def find_extra_bounds(mm):
    proto = mm.find(b'"prototypes":{')
    if proto < 0:
        raise SystemExit('未找到 prototypes')
    start_marker = mm.find(b'"extra":[', proto)
    if start_marker < 0:
        raise SystemExit('未找到 prototypes.extra')
    start = start_marker + len(b'"extra":[')
    depth = 1
    in_str = False
    pos = start
    n = len(mm)
    while pos < n:
        b = mm[pos]
        if in_str:
            j = mm.find(b'"', pos)
            if j < 0:
                break
            k = j - 1
            bs = 0
            while k >= start and mm[k] == 92:
                bs += 1
                k -= 1
            if bs % 2 == 0:
                in_str = False
                pos = j + 1
            else:
                pos = j + 1
            continue
        if b == 34:
            in_str = True
            pos += 1
            continue
        if b in (91, 123):
            depth += 1
        elif b in (93, 125):
            depth -= 1
            if depth == 0 and b == 93:
                return start, pos
        pos += 1
    raise SystemExit('extra 数组边界扫描失败')


def existing_names(blob):
    names = []
    for raw in re.findall(rb'"name"\s*:\s*"((?:\\.|[^"\\])*)"', blob):
        try:
            names.append(json.loads(b'"' + raw + b'"'))
        except Exception:
            pass
    return names


def validate_expert(exp, path):
    if not isinstance(exp, dict):
        raise SystemExit(f'{path}: 不是 JSON 对象')
    name = exp.get('name')
    cs = exp.get('charset', '')
    ct = exp.get('centroid', [])
    if not isinstance(name, str) or not name:
        raise SystemExit(f'{path}: 缺少 name')
    if not isinstance(cs, str) or not cs:
        raise SystemExit(f'{path}: 缺少 charset')
    if len(cs) != len(ct):
        raise SystemExit(f'{path}: charset({len(cs)}) != centroid({len(ct)})')
    return name


def main():
    files = sys.argv[1:]
    if not files:
        raise SystemExit('用法：python3 tools/merge_experts_stream.py expert1.json [expert2.json ...]')
    t0 = time.time()
    if not os.path.isfile(BIG):
        raise SystemExit('缺少 ' + BIG)
    experts = []
    names_to_add = []
    for path in files:
        with open(path, encoding='utf-8') as fh:
            exp = json.load(fh)
        name = validate_expert(exp, path)
        names_to_add.append(name)
        if len(set(names_to_add)) != len(names_to_add):
            raise SystemExit('待合并专家中有重名：' + name)
        experts.append((path, name, exp))

    with open(BIG, 'rb') as fh:
        mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        start, end = find_extra_bounds(mm)
        blob = mm[start:end]
        old_names = existing_names(blob)
        old_top = set(n for n in old_names if isinstance(n, str))
        conflicts = [n for n in names_to_add if n in old_top]
        if conflicts:
            raise SystemExit('大模型中已存在同名专家（本脚本只追加，不覆盖）：' + ' | '.join(conflicts))
        last = end - 1
        while last >= start and mm[last] in b' \t\r\n':
            last -= 1
        empty = last < start or mm[last] == 91
        backup = BIG + '.pre_full_experts.bak'
        if not os.path.exists(backup):
            print('备份', backup, flush=True)
            shutil.copy2(BIG, backup)
        tmp = BIG + '.stream.tmp'
        with open(tmp, 'wb') as out:
            # 保留原数组全部旧专家（mm[:end] 包含 '[' 到最后一个旧元素），再追加新专家
            out.write(mm[:end])
            if not empty:
                out.write(b',')
            for idx, (path, name, exp) in enumerate(experts):
                if idx:
                    out.write(b',')
                raw = json.dumps(exp, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                out.write(raw)
                print(f'追加专家[{idx}] {name} chars={len(exp.get("charset", ""))} bytes={len(raw)} from {path}', flush=True)
            out.write(mm[end:])
        mm.close()
    os.replace(tmp, BIG)
    print(f'完成：{BIG} 大小 {os.path.getsize(BIG)/1048576:.2f} MB，新增 {len(experts)} 个专家，耗时 {time.time()-t0:.1f}s')


if __name__ == '__main__':
    main()
