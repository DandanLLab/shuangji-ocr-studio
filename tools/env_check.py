#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 · 一键环境检测：检查 Python / pip / 后端必需与可选依赖 / 目录 / 端口；缺失时自动安装所需环境。"""
import os, sys, subprocess, importlib.util, argparse, socket, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED_MODULES = [('PIL', 'Pillow>=9.0'), ('numpy', 'numpy>=1.20'), ('fontTools', 'fonttools>=4.0')]
OPTIONAL_MODULES = [('onnxruntime', 'onnxruntime（后端ONNX教师，体积大，可选）'), ('ddddocr', 'ddddocr（教师蒸馏，可选）')]
PY_MODULES_STDLIB = ['http.server', 'json', 'urllib.parse', 'base64', 'subprocess']

def has_module(name): return has_mod(name)

def has_mod(name):
    try: return importlib.util.find_spec(name) is not None
    except Exception: return False

def pip_install(pkgs, timeout=300):
    cmd = [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', *pkgs]
    print('→ 执行安装：', ' '.join(cmd))
    try:
        r = subprocess.run(cmd, timeout=timeout)
        return r.returncode == 0
    except Exception as e:
        print('  安装失败：', e); return False

def check_port(port, host='127.0.0.1'):
    with socket.socket() as s:
        return s.connect_ex((host, port)) != 0

def run(auto_install=True):
    results = []
    ok_all = True
    def rec(name, ok, detail='', fatal=False):
        nonlocal ok_all
        results.append((name, ok, detail)); print(('✓' if ok else '×') + ' ' + name + (('：' + detail) if detail else ''))
        if fatal and not ok: ok_all = False
    v = sys.version_info
    rec('Python 版本', v >= (3, 8), '%d.%d.%d（需 ≥ 3.8）' % (v[0], v[1], v[2]), fatal=True)
    for m in PY_MODULES_STDLIB:
        if not has_mod(m): rec('标准库 ' + m, False, '缺失', fatal=True)
    # 目录结构
    for rel, fatal in [('backend/server.py', True), ('web/app.js', True), ('config.json', True), ('model/big_model.json', False), ('web/big_model_data.js', False)]:
        p = os.path.join(ROOT, rel)
        rec('文件 ' + rel, os.path.isfile(p), '存在' if os.path.isfile(p) else '缺失', fatal=fatal)
    # 依赖
    missing = []
    for mod, pkg in REQUIRED_MODULES:
        ok = has_mod(mod)
        rec('依赖 ' + mod, ok, '已安装' if ok else '未安装（' + pkg + '）')
        if not ok: missing.append(pkg)
    if missing and auto_install:
        if not has_module('pip'):
            print('· 未检测到 pip（便携版 Python 可能不自带）：跳过训练/测试依赖安装；离线前端识别与后端基础接口仍可用')
            missing = []
        else:
            print('检测到缺少训练/测试依赖，开始自动安装：', ', '.join(missing))
        if missing and pip_install(missing):
            for pkg in missing:
                mod = pkg.split('>=')[0].replace('Pillow','PIL')
                rec('自动安装 ' + pkg, has_mod(mod), '安装完成')
        else:
            rec('自动安装依赖', False, 'pip 安装失败，请检查网络后手动执行：pip install ' + ' '.join(missing), fatal=True)
    elif missing:
        rec('依赖完整（未自动安装）', False, '缺少：' + ', '.join(missing), fatal=True)
    for mod, desc in OPTIONAL_MODULES:
        if has_mod(mod): rec('可选依赖 ' + mod, True, '已安装')
        else: print('· 可选依赖 ' + mod + '：未安装（' + desc + '，不影响离线前端与后端基础功能）')
    # 后端端口
    try:
        cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8')).get('backend', {})
        port = int(cfg.get('port') or 8787)
    except Exception: port = 8787
    rec('默认后端端口 %d' % port, True, '可用' if check_port(port) else '被占用，启动时会自动在端口范围选择空闲端口')
    print('\n环境检测结果：' + ('全部通过，可启动 / 使用' if ok_all else '存在未通过项，请按上面提示处理'))
    return ok_all

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--check', action='store_true', help='只检测不自动安装'); a = ap.parse_args()
    sys.exit(0 if run(auto_install=not a.check) else 1)
