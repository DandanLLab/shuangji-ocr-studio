#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹文字识别工坊 · 一键启动整合包：启动后端 + 前端托管，自动打开浏览器并填好后端地址。
用法：python3 一键启动整合包.py [--port 8787] [--no-browser]
"""
import os, sys, time, socket, threading, webbrowser, argparse, subprocess, urllib.request, json, secrets, urllib.parse
ROOT = os.path.dirname(os.path.abspath(__file__))
def port_free(port, host='127.0.0.1'):
    with socket.socket() as s:
        return s.connect_ex((host, port)) != 0
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=None); ap.add_argument('--host', default='127.0.0.1'); ap.add_argument('--no-browser', action='store_true'); ap.add_argument('--skip-env-check', action='store_true'); a = ap.parse_args()
    if not a.skip_env_check:
        try:
            sys.path.insert(0, os.path.join(ROOT, 'tools')); from env_check import run as env_run
            env_run(auto_install=True)
        except Exception as _e: print('环境检测跳过：', _e)
    try:
        _c = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('backend', {})
    except Exception: _c = {}
    port = int(a.port or _c.get('port') or 8787)
    if not port_free(port):
        # 端口被占用：若就是本服务则直接打开；否则换下一个端口
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/api/health' % port, timeout=1).read(); print('检测到后端已启动，直接打开前端…'); url = 'http://127.0.0.1:%d/' % port
            if not a.no_browser: webbrowser.open(url)
            print(url); return
        except Exception:
            for p in range(port + 1, port + 30):
                if port_free(p): port = p; break
    server = os.path.join(ROOT, 'backend', 'server.py')
    if not os.path.isfile(server): print('找不到 backend/server.py，请确认在项目根目录运行'); sys.exit(1)
    print('启动整合包（后端 + 前端）: http://127.0.0.1:%d/ 后端地址: http://127.0.0.1:%d' % (port, port))
    proc = subprocess.Popen([sys.executable, server, '--host', a.host, '--port', str(port)], cwd=ROOT)
    for _ in range(60):
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/api/health' % port, timeout=1).read()
            break
        except Exception:
            time.sleep(0.25)
    def _read_key():
        try:
            auth = (json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('backend') or {}).get('auth') or {}
            if not auth.get('enabled'): return ''
            if str(auth.get('apiKey') or '').strip(): return str(auth['apiKey']).strip()
            rf = os.path.join(ROOT, auth.get('runtimeFile') or 'backend/runtime_auth.json')
            if os.path.isfile(rf): return str(json.load(open(rf, encoding='utf-8')).get('apiKey') or '')
        except Exception: pass
        return ''
    api_key = _read_key()
    url = 'http://127.0.0.1:%d/?backend=http://127.0.0.1:%d' % (port, port)
    if api_key: url += '&key=' + urllib.parse.quote(api_key, safe='')
    print('前端地址：', url, '（后端地址与随机 API Key 已自动填入，页面打开后会清空隐藏 key 后缀）')
    if not a.no_browser:
        try:
            opened = webbrowser.open_new_tab(url)
            print('已自动打开浏览器并填入后端地址与 API Key：', '成功' if opened else '未检测到桌面浏览器，请手动打开上面的地址')
        except Exception as e:
            print('自动打开浏览器失败，请手动打开上面的地址：', e)
    try: proc.wait()
    except KeyboardInterrupt: proc.terminate()
if __name__ == '__main__':
    main()
