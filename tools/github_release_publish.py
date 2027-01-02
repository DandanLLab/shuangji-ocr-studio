#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub Release 自动同步工具（幂等、可重复运行）。

用途（GitHub Actions 发布工作流与本地手动发布共用）：
  1. 解析当前版本应更新的滚动标签：v<版本>-<序号>（优先复用已有最大序号，否则 v<版本>-1）；
  2. 创建或原地更新 Release（标题、说明、最新标记），不因标签/Release 已存在而失败；
  3. 删除旧资产并覆盖上传本次构建产物（源码 zip、npm tgz、Python wheel、manifest 等）。

只依赖 Python 标准库；凭证读取 GH_TOKEN / GITHUB_TOKEN 环境变量。
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def read_version(explicit=''):
    ver = (explicit or '').strip()
    if not ver:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, os.path.join(root, 'tools'))
        from release_version import resolve_release_version
        ver = resolve_release_version(root)
    ver = re.sub(r'^[Vv]', '', ver).strip()
    if not ver:
        raise SystemExit('无法从 docs/模型迭代日志.md 解析发布版本号')
    return ver


def get_repo(explicit=''):
    repo = (explicit or os.environ.get('GITHUB_REPOSITORY') or 'DandanLLab/shuangji-ocr-studio').strip()
    if '/' not in repo:
        raise SystemExit('invalid repo: %s' % repo)
    return repo


def get_token(required=True):
    tok = (os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or '').strip()
    if required and not tok:
        raise SystemExit('GH_TOKEN / GITHUB_TOKEN 未设置')
    return tok


def api_request(method, url, token, payload=None, ok=(200, 201, 204)):
    data = None
    headers = {
        'Authorization': 'Bearer ' + token,
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'shuangji-release-publisher',
        'X-GitHub-Api-Version': '2022-11-28',
    }
    if payload is not None:
        data = json.dumps(payload).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            body = raw.decode('utf-8', 'replace')
            try:
                parsed = json.loads(body) if body else None
            except Exception:
                parsed = body
            return r.status, parsed
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')
        if e.code in ok:
            try:
                return e.code, json.loads(body) if body else None
            except Exception:
                return e.code, body
        return e.code, body
    except Exception as e:
        return 0, str(e)


def list_releases(repo, token):
    out = []
    for page in range(1, 6):
        url = 'https://api.github.com/repos/%s/releases?per_page=100&page=%d' % (repo, page)
        st, data = api_request('GET', url, token)
        if st != 200:
            raise SystemExit('读取 Release 列表失败: HTTP %s %s' % (st, str(data)[:300]))
        if not isinstance(data, list):
            raise SystemExit('Release 列表响应异常: %s' % str(data)[:300])
        out.extend(data)
        if len(data) < 100:
            break
    return out


def resolve_rolling_tag(repo, token, ver):
    """返回当前版本已有的最大序号标签；没有则返回 v<版本>-1。"""
    pat = re.compile(r'^v' + re.escape(ver) + r'-(\d+)$')
    best_n = 0
    best_tag = ''
    for rel in list_releases(repo, token):
        tag = str(rel.get('tag_name') or '')
        m = pat.match(tag)
        if m:
            n = int(m.group(1))
            if n > best_n:
                best_n, best_tag = n, tag
    return best_tag or ('v%s-1' % ver)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def upload_asset(repo, token, release_id, path):
    name = os.path.basename(path)
    size = os.path.getsize(path)
    q = urllib.parse.urlencode({'name': name})
    path_url = '/repos/%s/releases/%d/assets?%s' % (repo, release_id, q)
    conn = http.client.HTTPSConnection('uploads.github.com', timeout=900)
    try:
        conn.putrequest('POST', path_url)
        conn.putheader('Authorization', 'Bearer ' + token)
        conn.putheader('Accept', 'application/vnd.github+json')
        conn.putheader('User-Agent', 'shuangji-release-publisher')
        conn.putheader('Content-Type', 'application/octet-stream')
        conn.putheader('Content-Length', str(size))
        conn.endheaders()
        sent = 0
        last = time.time()
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                conn.send(chunk)
                sent += len(chunk)
                if time.time() - last > 20:
                    print('  uploading %s %.1f/%.1f MiB' % (name, sent / 1048576.0, size / 1048576.0), flush=True)
                    last = time.time()
        resp = conn.getresponse()
        body = resp.read().decode('utf-8', 'replace')
        if resp.status not in (200, 201):
            raise RuntimeError('上传 %s 失败: HTTP %s %s' % (name, resp.status, body[:500]))
        js = json.loads(body) if body else {}
        print('  uploaded %s (%d bytes) id=%s' % (name, size, js.get('id')), flush=True)
        return js
    finally:
        conn.close()


def publish(args):
    repo = get_repo(args.repo)
    token = get_token(required=not args.dry_run)
    ver = read_version(args.version)
    tag = (args.tag or '').strip()
    if tag and not tag.startswith('v'):
        tag = 'v' + tag
    if not tag:
        tag = resolve_rolling_tag(repo, token, ver) if not args.dry_run else ('v%s-1' % ver)
    title = args.title or ('霜迹 OCR 工坊 V%s 发布包' % ver)
    notes = args.notes or ''
    if args.notes_file and os.path.exists(args.notes_file):
        notes = open(args.notes_file, encoding='utf-8').read()
    assets = [p for p in (args.assets or []) if os.path.isfile(p)]
    if not assets:
        raise SystemExit('没有可上传的发布资产')
    asset_names = [os.path.basename(p) for p in assets]
    for p in assets:
        print('asset %s (%d bytes sha256=%s)' % (os.path.basename(p), os.path.getsize(p), sha256_file(p)), flush=True)

    rel = None
    st, existing = api_request('GET', 'https://api.github.com/repos/%s/releases/tags/%s' % (repo, urllib.parse.quote(tag)), token)
    if st == 200 and isinstance(existing, dict):
        rel = existing
        print('release %s exists (id=%s) -> update in place' % (tag, rel.get('id')), flush=True)
    elif st == 404:
        print('release %s not found -> create' % tag, flush=True)
    else:
        raise SystemExit('查询 Release 失败: HTTP %s %s' % (st, str(existing)[:300]))

    if args.dry_run:
        if rel:
            old = [a.get('name') for a in rel.get('assets', [])]
            print('[dry-run] would edit release %s: title=%r, %d chars notes, delete %d old assets, upload %d assets'
                  % (tag, title, len(notes), len(old), len(assets)))
            print('[dry-run] old assets:', old)
            print('[dry-run] new assets:', asset_names)
            return 0

    if rel is None:
        payload = {
            'tag_name': tag,
            'target_commitish': args.target or 'master',
            'name': title,
            'body': notes,
            'draft': False,
            'prerelease': False,
            'make_latest': 'true',
        }
        st, rel = api_request('POST', 'https://api.github.com/repos/%s/releases' % repo, token, payload)
        if st not in (200, 201) or not isinstance(rel, dict):
            raise SystemExit('创建 Release 失败: HTTP %s %s' % (st, str(rel)[:500]))
        print('created release %s id=%s url=%s' % (tag, rel.get('id'), rel.get('html_url')), flush=True)
    else:
        patch_url = 'https://api.github.com/repos/%s/releases/%s' % (repo, rel.get('id'))
        payload = {'name': title, 'body': notes, 'draft': False, 'prerelease': False, 'make_latest': 'true'}
        st, updated = 0, ''
        for attempt in range(1, 5):
            st, updated = api_request('PATCH', patch_url, token, payload)
            if st == 200:
                break
            if st < 500 and st != 0:
                break
            print('  PATCH release attempt %d failed: HTTP %s, retrying...' % (attempt, st), flush=True)
            time.sleep(2 * attempt)
        if st != 200:
            # GitHub 偶发对组合字段返回 500：退化为逐字段更新
            all_ok = True
            for key, val in payload.items():
                st_k, body_k = 0, ''
                for attempt in range(1, 4):
                    st_k, body_k = api_request('PATCH', patch_url, token, {key: val})
                    if st_k == 200:
                        break
                    time.sleep(2 * attempt)
                if st_k != 200:
                    all_ok = False
                    print('  PATCH %s failed: HTTP %s %s' % (key, st_k, str(body_k)[:200]), flush=True)
            if not all_ok:
                raise SystemExit('更新 Release 失败: HTTP %s %s' % (st, str(updated)[:500]))
        print('updated release %s title/notes/latest' % tag, flush=True)

    rid = rel.get('id')
    # 删除旧资产，保证资产列表与本次构建完全一致（同名 clobber 由删除后重传实现）
    for a in list(rel.get('assets') or []):
        aid = a.get('id'); aname = a.get('name')
        if not aid:
            continue
        st, body = api_request('DELETE', 'https://api.github.com/repos/%s/releases/assets/%s' % (repo, aid), token, ok=(204, 200, 404))
        if st in (200, 204):
            print('  deleted old asset %s (id=%s)' % (aname, aid), flush=True)
        else:
            print('  warning: delete old asset %s failed: HTTP %s %s' % (aname, st, str(body)[:200]), flush=True)

    # 重新查询 release 以获取最新状态
    st, rel2 = api_request('GET', 'https://api.github.com/repos/%s/releases/%s' % (repo, rid), token)
    if st != 200:
        rel2 = rel
    for a in list(rel2.get('assets') or []):
        aid = a.get('id'); aname = a.get('name')
        if not aid:
            continue
        api_request('DELETE', 'https://api.github.com/repos/%s/releases/assets/%s' % (repo, aid), token, ok=(204, 200, 404))

    for p in assets:
        upload_asset(repo, token, rid, p)

    # 回读确认
    st, final = api_request('GET', 'https://api.github.com/repos/%s/releases/%s' % (repo, rid), token)
    if st == 200 and isinstance(final, dict):
        names = sorted([a.get('name') for a in final.get('assets', [])])
        print('release %s published: %d assets -> %s' % (tag, len(names), ', '.join(names)), flush=True)
        print('url: %s' % final.get('html_url'), flush=True)
    else:
        print('release %s published (verification GET failed HTTP %s)' % (tag, st), flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description='GitHub Release 自动同步（幂等）')
    ap.add_argument('--resolve-tag', action='store_true', help='只解析当前版本应复用的滚动标签并打印')
    ap.add_argument('--tag', default='', help='Release 标签；留空自动解析')
    ap.add_argument('--version', default='', help='版本号（默认从 docs/模型迭代日志.md 最新版本标题解析）')
    ap.add_argument('--title', default='', help='Release 标题')
    ap.add_argument('--notes', default='', help='Release 说明')
    ap.add_argument('--notes-file', default='', help='从文件读取 Release 说明')
    ap.add_argument('--assets', nargs='*', default=[], help='要上传的资产文件列表')
    ap.add_argument('--repo', default='', help='owner/repo（默认 GITHUB_REPOSITORY）')
    ap.add_argument('--target', default='master', help='创建 Release 时使用的目标分支/提交')
    ap.add_argument('--dry-run', action='store_true', help='只打印计划，不写入')
    a = ap.parse_args()
    ver = read_version(a.version)
    if a.resolve_tag:
        repo = get_repo(a.repo)
        token = get_token(required=not a.dry_run)
        if a.dry_run:
            print('v%s-1' % ver)
        else:
            print(resolve_rolling_tag(repo, token, ver))
        return 0
    return publish(a)


if __name__ == '__main__':
    sys.exit(main())
