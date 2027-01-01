#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线上下文模型：从包内非基准说明/演示句/UI 文案统计汉字 unigram 先验，输出 model/context_model.json 与 web/context_model.js。
仅用于候选分数接近时的先验重排，不查表、不自动改写原文、不读取测试标注。"""
import os, json, collections, glob
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = ['README.md','docs/使用说明.md','web/app.js','dataset/common_sentences/dataset.jsonl'] + glob.glob('dataset/**/*.md', recursive=True) + glob.glob('dataset/context_corpus/*.txt')
def main():
    s = ''
    for rel in SRC:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            try: s += open(p, encoding='utf-8', errors='ignore').read()
            except Exception: pass
    cnt = collections.Counter(c for c in s if '\u4e00' <= c <= '\u9fff')
    chars = ''.join(sorted(cnt)); counts = [cnt[c] for c in chars]
    obj = {'format':'snow-context-unigram','version':'1.0','name':'离线上下文模型 · 汉字先验（包内语料）','chars':chars,'counts':counts,'total':sum(counts),'weight':0}
    os.makedirs(os.path.join(ROOT,'model'), exist_ok=True)
    json.dump(obj, open(os.path.join(ROOT,'model','context_model.json'),'w',encoding='utf-8'), ensure_ascii=False, separators=(',',':'))
    open(os.path.join(ROOT,'web','context_model.js'),'w',encoding='utf-8').write('window.__SHUANGJI_CONTEXT_MODEL__ = ' + json.dumps(obj, ensure_ascii=False, separators=(',',':')) + ';\n')
    print('context unigram chars', len(chars), 'total', sum(counts), '-> model/context_model.json, web/context_model.js')
if __name__ == '__main__': main()
