#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成根目录轻量入口 霜迹.html：直接引用 web/ 下的 CSS/JS/模型数据，不再内联成几十 MB 单文件。
资源路径相对于根目录，双击 霜迹.html 或通过 HTTP 访问都能直接加载全部内容。"""
import os, re, json, hashlib, datetime, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, 'web')


def compute_frontend_version(root):
    """计算前端缓存版本：前端核心文件 + 前端所引用的大模型元数据（分片清单/索引）任一变化都会改变版本，
    浏览器端发现版本变化才清理并重新下载缓存；否则刷新页面直接复用本地缓存。"""
    web = os.path.join(root, 'web')
    files = []
    for name in ('index.html','app.js','model_shards.js','shuangji_ocr_api.js','shuangji_full_api.js',
                 'config.js','big_model_data.js','line_block_context.js','line_block_context_data.js',
                 'glyph_codec.js','context_model.js','targeted_reranker.js','custom_model_adapters.js',
                 'tesseract_aux.js','mandatory_gate_status.js','stroke_codex.js','stroke_brush_data.js',
                 'dataset_bank.js','dataset_bank_data.js','error_brush_specialist_data.js',
                 'handdrawn_stroke_data.js','font_align_hd.js','font_stroke_coupling.js',
                 'font_stroke_coupling_data.js','builtin_datasets_data.js','font_align_hd_data.js','stroke_codex_data.js'):
        fp = os.path.join(web, name)
        if os.path.isfile(fp): files.append(fp)
    for sub in ('css', 'model_shards'):
        base = os.path.join(web, sub)
        if not os.path.isdir(base): continue
        for dp, dn, fn in os.walk(base):
            for f in sorted(fn):
                if sub == 'css' and f.endswith('.css'): files.append(os.path.join(dp, f))
                elif sub == 'model_shards' and (f == 'manifest.json' or f == 'index.json'): files.append(os.path.join(dp, f))
    h = hashlib.sha256(); model_h = hashlib.sha256()
    for fp in sorted(files):
        rel = os.path.relpath(fp, root).replace(os.sep, '/')
        with open(fp, 'rb') as f: data = f.read()
        h.update(rel.encode('utf-8')); h.update(b'\0'); h.update(hashlib.sha256(data).digest())
        if rel.startswith('web/model_shards/') or rel == 'web/big_model_data.js':
            model_h.update(rel.encode('utf-8')); model_h.update(b'\0'); model_h.update(hashlib.sha256(data).digest())
    # 分片二进制如有变化（同名文件大小/时间）也并入模型版本，索引改动已由 index.json 覆盖
    for dp, dn, fn in os.walk(os.path.join(web, 'model_shards')):
        for f in sorted(fn):
            if f.endswith('.gz') or f.endswith('.bin'):
                rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/')
                st = os.stat(os.path.join(dp, f))
                model_h.update(rel.encode('utf-8')); model_h.update(str(st.st_size).encode('utf-8'))
    info = {'schema': 'shuangji-frontend-cache-v1', 'version': h.hexdigest()[:16], 'modelVersion': model_h.hexdigest()[:16],
            'built': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'files': len(files)}
    # 模型分片 CDN：固定到当前提交，避免 CDN 分支缓存漂移；前端优先用 CDN（jsDelivr 主/备用），失败自动回退同源站点
    commit = ''
    try:
        commit = subprocess.check_output(['git', '-C', root, 'rev-parse', 'HEAD'], stderr=subprocess.DEVNULL).decode('utf-8', 'ignore').strip()
        if not re.match(r'^[0-9a-f]{7,40}$', commit): commit = ''
    except Exception:
        commit = ''
    if commit:
        jd = 'https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@%s/web/model_shards/' % commit
        info['cdnCommit'] = commit
        raw_gh = 'https://raw.githubusercontent.com/DandanLLab/shuangji-ocr-studio/%s/web/model_shards/' % commit
        raw_rel = 'raw.githubusercontent.com/DandanLLab/shuangji-ocr-studio/%s/web/model_shards/' % commit
        info['cdnBases'] = [
            jd,
            jd.replace('https://cdn.jsdelivr.net/', 'https://fastly.jsdelivr.net/'),
            jd.replace('https://cdn.jsdelivr.net/', 'https://testingcf.jsdelivr.net/'),
            jd.replace('https://cdn.jsdelivr.net/', 'https://gcore.jsdelivr.net/'),
            raw_gh,
            'https://github.com/DandanLLab/shuangji-ocr-studio/raw/%s/web/model_shards/' % commit,
            # 常见 GitHub 加速镜像（浏览器端全链路测速后按最快优先使用，失败自动跳过）
            'https://ghproxy.imciel.com/https://' + raw_rel,
            'https://gh-proxy.com/https://' + raw_rel,
            'https://ghproxy.net/https://' + raw_rel,
            'https://ghfast.top/https://' + raw_rel,
            'https://ghproxy.cc/https://' + raw_rel,
            'https://mirror.ghproxy.com/https://' + raw_rel,
            'https://gh.llkk.cc/https://' + raw_rel,
            'https://hub.gitmirror.com/https://' + raw_rel,
            'https://ghp.ci/https://' + raw_rel,
            'https://github.moeyy.xyz/https://' + raw_rel,
            'https://gh-proxy.net/https://' + raw_rel,
            'https://cdn.statically.io/gh/DandanLLab/shuangji-ocr-studio/%s/web/model_shards/' % commit,
            'https://raw.githack.com/DandanLLab/shuangji-ocr-studio/%s/web/model_shards/' % commit,
            'https://gitclone.com/github.com/DandanLLab/shuangji-ocr-studio/raw/%s/web/model_shards/' % commit,
            # Gitee 只读镜像：raw 直链无 CORS，走 Gitee API contents（返回 base64 JSON，代码内自动解码）
            'https://gitee.com/api/v5/repos/DandanLLab/shuangji-ocr-studio/contents/web/model_shards/',
        ]
    return info

def write_frontend_version(root):
    info = compute_frontend_version(root)
    out = os.path.join(root, 'web', 'sj_frontend_version.json')
    with open(out, 'w', encoding='utf-8') as f: json.dump(info, f, ensure_ascii=False, indent=1)
    return info

def main():
    html = open(os.path.join(WEB, 'index.html'), encoding='utf-8').read()
    # 根目录单文件 霜迹.html 禁止包含 CDN：整段移除 web/index.html 中部署版专用的 CDN 配置块，
    # 根目录版本（本地双击/本地启动）只用本机资源，不开 CDN。
    html = re.sub(r'\s*/\*__SJ_CDN_BEGIN__\*/.*?/\*__SJ_CDN_END__\*/', '', html, flags=re.S)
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
    info = write_frontend_version(ROOT)
    print('已生成根目录轻量入口', out, round(os.path.getsize(out) / 1024, 1), 'KB（外部引用 web/）')
    print('前端缓存版本', info['version'], '模型版本', info['modelVersion'], 'built', info['built'])
if __name__ == '__main__':
    main()
