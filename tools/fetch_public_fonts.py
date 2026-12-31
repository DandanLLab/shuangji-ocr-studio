#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载公开开源/免费字体到 dataset/fonts/public/，供前端「导入字体文件」使用。
用法：
  python3 tools/fetch_public_fonts.py --url "https://example.com/MiSans-Regular.ttf"
  python3 tools/fetch_public_fonts.py --list fonts.txt   （每行 字体URL 或 文件名<TAB>URL）
只下载正常字体文件（.ttf/.otf/.woff/.woff2），下载后校验字体结构（sfnt 魔数 / wOFF），异常文件自动跳过。"""
import os, sys, argparse, urllib.request, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'dataset', 'fonts', 'public')
def valid_font(data):
    if len(data) < 1000: return False
    return data[:4] in (b'\x00\x01\x00\x00', b'OTTO', b'ttcf', b'true', b'wOFF', b'wOF2')
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--url'); ap.add_argument('--name'); ap.add_argument('--list'); a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    jobs = []
    if a.url: jobs.append((a.name or os.path.basename(a.url.split('?')[0]) or ('font.ttf'), a.url))
    if a.list:
        for line in open(a.list, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#'): continue
            if '\t' in line: nm, url = line.split('\t', 1)
            else: nm, url = os.path.basename(line.split('?')[0]), line
            jobs.append((nm, url))
    if not jobs:
        print('未提供字体 URL：用 --url 或 --list（示例：MiSans、Noto Sans、思源黑体、HarmonyOS Sans 的官方/开源发布直链）'); return
    for name, url in jobs:
        if not name.lower().endswith(('.ttf', '.otf', '.woff', '.woff2')): name += '.ttf'
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=60).read()
            if not valid_font(data): print('跳过（不是正常字体/文件异常）：', url); continue
            open(os.path.join(OUT, name), 'wb').write(data)
            print('已下载：', name, len(data), '字节 →', os.path.join(OUT, name))
        except Exception as e:
            print('下载失败：', url, e)
if __name__ == '__main__': main()
