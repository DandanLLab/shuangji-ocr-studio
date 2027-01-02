#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练整行/整块上下文编码模型（离线、非基准语料）。

产出：
- model/line_block_context.json
- web/line_block_context_data.js

模型同时保留 unigram 与行内汉字 bigram；bigram 表用「排序 key 的 delta varint + base64」压缩编码，
前端 web/line_block_context.js 可无损解码，用于整行/整块逐字候选重排的影子评估。
只读取非基准语料：README、使用说明/架构/对照文档、常见句 text 字段、context_corpus 文本。
不读取 dataset/universal、builtin_seed、imported_*、验证码答案等基准标注。
"""
import os, json, glob, base64, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SRC_FILES = [
    'README.md',
    'docs/使用说明.md',
    'docs/架构与设计思路.md',
    'docs/Tesseract.js融合说明.md',
    'docs/专家模型说明.md',
    'docs/模块职责说明.md',
    'docs/开源项目与模型转换.md',
    'docs/数据集制作与分类指南.md',
    'docs/按需分片加载与快速寻片说明.md',
    'docs/发布包与模型说明.md',
    'docs/安装与库调用说明.md',
    'docs/基准测试与评估说明.md',
    'docs/整行整块上下文编码与后端加速说明.md',
    'docs/字根拆解与五笔编码说明.md',
    'docs/独立模型文件推理说明.md',
    'docs/发布工作流与自动标签.md',
    'docs/Gitee镜像与上游同步说明.md',
    'docs/CDN与托管导入说明.md',
    'docs/SKILL.md',
]
CORPUS_GLOBS = [
    'dataset/context_corpus/*.txt',
]
COMMON_SENTENCES = 'dataset/common_sentences/dataset.jsonl'


def is_han(ch):
    o = ord(ch)
    return (0x4e00 <= o <= 0x9fff) or (0x3400 <= o <= 0x4dbf)


def add_text(text, uni, bi, stats):
    for raw_line in str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw_line.strip('\ufeff')
        if not line.strip():
            continue
        stats['line_count'] += 1
        prev = None
        for ch in line:
            if is_han(ch):
                uni[ch] += 1
                stats['han_total'] += 1
                if prev is not None:
                    bi[(prev, ch)] += 1
                    stats['bigram_total'] += 1
                prev = ch
            else:
                prev = None


def read_sources():
    texts = []
    used = []
    for rel in SRC_FILES:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            try:
                texts.append(open(p, encoding='utf-8', errors='ignore').read())
                used.append(rel)
            except Exception:
                pass
    for pat in CORPUS_GLOBS:
        for p in sorted(glob.glob(os.path.join(ROOT, pat))):
            try:
                texts.append(open(p, encoding='utf-8', errors='ignore').read())
                used.append(os.path.relpath(p, ROOT))
            except Exception:
                pass
    p = os.path.join(ROOT, COMMON_SENTENCES)
    if os.path.isfile(p):
        try:
            for line in open(p, encoding='utf-8', errors='ignore'):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if isinstance(obj, dict) and isinstance(obj.get('text'), str):
                    texts.append(obj['text'])
            used.append(COMMON_SENTENCES)
        except Exception:
            pass
    return texts, used


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def main():
    uni = collections.Counter()
    bi = collections.Counter()
    stats = {'line_count': 0, 'block_count': 0, 'han_total': 0, 'bigram_total': 0}
    texts, used = read_sources()
    for t in texts:
        # 整块按空行/换行计数：本模型只用行内 bigram，块边界用于前端分组编码
        stats['block_count'] += len([x for x in t.replace('\r\n', '\n').split('\n\n') if x.strip()])
        add_text(t, uni, bi, stats)

    chars = ''.join(sorted(uni))
    idx = {c: i for i, c in enumerate(chars)}
    n = len(chars)
    pairs = []
    for (a, b), cnt in bi.items():
        pairs.append((idx[a] * n + idx[b], cnt))
    pairs.sort()
    buf = bytearray()
    prev_key = 0
    for key, cnt in pairs:
        buf += varint(key - prev_key)
        buf += varint(cnt)
        prev_key = key
    b64 = base64.b64encode(bytes(buf)).decode('ascii')

    obj = {
        'format': 'snow-line-block-context',
        'version': '1.0',
        'name': '离线整行/整块上下文编码模型（包内非基准语料 · 行内 bigram）',
        'charset': chars,
        'counts': [uni[c] for c in chars],
        'total': sum(uni.values()),
        'line_count': stats['line_count'],
        'block_count': stats['block_count'],
        'bigram_count': len(pairs),
        'bigram_encoding': 'delta-varint-base64',
        'bigrams_b64': b64,
        'bigrams_bytes': len(buf),
        'sources': used,
    }
    os.makedirs(os.path.join(ROOT, 'model'), exist_ok=True)
    out_json = os.path.join(ROOT, 'model', 'line_block_context.json')
    json.dump(obj, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    out_js = os.path.join(ROOT, 'web', 'line_block_context_data.js')
    open(out_js, 'w', encoding='utf-8').write(
        'window.__SHUANGJI_LINE_BLOCK_CONTEXT__ = ' + json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + ';\n'
    )
    print('line-block context chars', n, 'lines', stats['line_count'], 'bigrams', len(pairs),
          'bytes', len(buf), 'json', os.path.getsize(out_json), 'js', os.path.getsize(out_js))


if __name__ == '__main__':
    main()
