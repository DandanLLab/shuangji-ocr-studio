#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成根目录轻量入口 霜迹.html：直接引用 web/ 下的 CSS/JS/模型数据，不再内联成几十 MB 单文件。
资源路径相对于根目录，双击 霜迹.html 或通过 HTTP 访问都能直接加载全部内容。"""
import os, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, 'web')

def main():
    html = open(os.path.join(WEB, 'index.html'), encoding='utf-8').read()
    # 样式改为相对根目录的 web/css/...
    html = re.sub(r'href="\./css/([^"]+)"', lambda m: 'href="./web/css/' + m.group(1) + '"', html)
    # 静态资源（如 favicon）从 web/ 提升到根目录时同步改写相对路径
    html = html.replace('href="../docs/', 'href="./docs/')
    # 脚本由启动引导按序加载：根目录 霜迹.html 的脚本基路径改为 ./web/，并补齐提供的向量、常见句、字体库数据脚本
    base_old = "window.__SJ_SCRIPT_BASE__ = window.__SJ_SCRIPT_BASE__ || './';"
    base_new = "window.__SJ_SCRIPT_BASE__ = window.__SJ_SCRIPT_BASE__ || './web/';"
    if base_old in html:
        html = html.replace(base_old, base_new)
    else:
        def fix_script(m):
            src = m.group(1)
            if src.startswith('./'):
                return '<script src="./web/' + src[2:] + '"></script>'
            return m.group(0)
        html = re.sub(r'<script\s+src="([^"]+)"\s*></script>', fix_script, html)
    extra_old = "window.__SJ_EXTRA_SCRIPTS__ = window.__SJ_EXTRA_SCRIPTS__ || [];"
    extra_new = "window.__SJ_EXTRA_SCRIPTS__ = window.__SJ_EXTRA_SCRIPTS__ || ['provided_vectors.js','builtin_sentences_data.js','builtin_fonts_data.js'];"
    if extra_old in html:
        html = html.replace(extra_old, extra_new)
    else:
        extra = []
        if './web/provided_vectors.js' not in html:
            extra.append('<script src="./web/provided_vectors.js"></script>')
        if './web/builtin_sentences_data.js' not in html:
            extra.append('<script src="./web/builtin_sentences_data.js"></script>')
        if './web/builtin_fonts_data.js' not in html:
            extra.append('<script src="./web/builtin_fonts_data.js"></script>')
        if extra:
            html = html.replace('<script src="./web/app.js"></script>', '\n'.join(extra) + '\n  <script src="./web/app.js"></script>')
    out = os.path.join(ROOT, '霜迹.html')
    open(out, 'w', encoding='utf-8').write(html)
    print('已生成根目录轻量入口', out, round(os.path.getsize(out) / 1024, 1), 'KB（外部引用 web/）')
if __name__ == '__main__':
    main()
