#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 OCR 工坊 · 一键安装全链（Python 入口）。

一条命令装齐整条链路，并自动检测已安装的库/包，已安装则跳过，不重复安装、不重复复制模型或数据：
  1) Python 核心依赖：Pillow、numpy、fonttools（缺哪个装哪个；pip 只加载对应库内容）
  2) Python 训练辅助教师（默认安装，--core-only 可跳过）：ddddocr、onnxruntime
  3) 本项目的 Python 库：`pip install -e .`（给出 `shuangji_ocr` 导入、`shuangji-ocr` / `shuangji-train` 命令）
  4) 本项目的 npm 包：`npm install -g .`（给出全局 `shuangji-ocr` / `shuangji-train` 命令与 Node 库入口）
  5) 验证运行时定位、数据目录与已安装检测（runtimeInfo / shuangji-train paths）

两种一键安装方法（先克隆仓库再在仓库根目录运行；任意目录可传 --root）：
  【方法 A · 同时安装 Python 库 + Node.js 库（全链）】
    python3 一键安装全链.py                 # 装 Python 依赖 + 霜迹 Python 库（pip install -e .）+ 霜迹 npm 包（npm install -g .）
  【方法 B · 不安装 Python 库，只安装 Node.js（npm）库】
    python3 一键安装全链.py --node-only     # 跳过全部 pip 步骤，只执行 npm install -g .（直接得到全局 shuangji-ocr/shuangji-train 与 Node 库入口）
    # 等价于：npm install -g .   或   npm install shuangji-ocr-studio / npm install github:DandanLLab/shuangji-ocr-studio
其它选项：
  --dry-run       # 只打印将执行的命令，不改环境
  --core-only     # 方法 A 下不安装 ddddocr/onnxruntime 两个训练教师
  --skip-npm      # 只装 Python 侧（依赖 + 霜迹 Python 库），不装 npm 包
  --skip-pip      # 跳过霜迹 Python 库（依赖检查仍执行）
  --force         # 已安装也重新安装我们的两个包
"""
from __future__ import annotations
import argparse
import importlib.metadata as md
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
CORE = [("Pillow", "PIL", "Pillow>=9.0"), ("numpy", "numpy", "numpy>=1.20"), ("fonttools", "fontTools", "fonttools>=4.0")]
TRAIN_TEACHERS = [("ddddocr", "ddddocr", "ddddocr"), ("onnxruntime", "onnxruntime", "onnxruntime")]
PKG_VERSION = "1.1.0"


def _pip_version(dist: str):
    """用 pip show 检测真正安装到环境里的发行版；避免仓库根目录里 pip wheel 生成的 egg-info 被 importlib.metadata 误判为“已安装”。"""
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "show", dist], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return None
        for line in r.stdout.splitlines():
            if line.lower().startswith("version:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return None


def _has_module(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


def run(cmd, cwd=None, dry=False, env=None):
    print("  $ " + " ".join(str(c) for c in cmd))
    if dry:
        return 0
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None, env=env)
    return p.returncode


def pip_install(specs, dry=False):
    if not specs:
        return 0
    base = [sys.executable, "-m", "pip", "install"]
    if os.environ.get("SHUANGJI_PIP_INDEX"):
        base += ["-i", os.environ["SHUANGJI_PIP_INDEX"]]
    rc = run(base + list(specs), dry=dry)
    if rc != 0 and not dry:
        print("  普通安装失败（可能无系统目录写权限/受限），尝试 --user 用户级安装 ...")
        rc = run(base + ["--user"] + list(specs))
    return rc


def npm_global_install_state():
    """返回 (npm_root_global, 已安装的 package.json 路径或 None, 版本或 None)。"""
    npm = shutil.which("npm")
    if not npm:
        return None, None, None
    try:
        r = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=30)
        groot = r.stdout.strip()
    except Exception:
        groot = ""
    if not groot:
        return None, None, None
    pj = pathlib.Path(groot) / "shuangji-ocr-studio" / "package.json"
    ver = None
    if pj.is_file():
        try:
            ver = json.loads(pj.read_text(encoding="utf-8")).get("version")
        except Exception:
            ver = None
    return npm, (str(pj) if pj.is_file() else None), ver


def main(argv=None):
    ap = argparse.ArgumentParser(description="霜迹 OCR 工坊一键安装全链（Python + Node；已装检测防重复）")
    ap.add_argument("--root", default=str(ROOT), help="霜迹仓库根目录（默认本脚本所在目录）")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划命令，不实际安装")
    ap.add_argument("--core-only", action="store_true", help="不安装 ddddocr / onnxruntime 训练辅助教师")
    ap.add_argument("--skip-deps", action="store_true", help="跳过 Python 依赖检查/安装")
    ap.add_argument("--skip-pip", action="store_true", help="跳过霜迹 Python 库安装（pip install -e .）")
    ap.add_argument("--skip-npm", action="store_true", help="跳过霜迹 npm 包安装（npm install -g .）")
    ap.add_argument("--node-only", action="store_true", help="方法 B：不安装任何 Python 库/依赖，只安装 Node.js npm 库（等价 --skip-pip --skip-deps，只执行 npm install -g .）")
    ap.add_argument("--force", action="store_true", help="已安装我们的包也强制重新安装")
    a = ap.parse_args(argv)
    if a.node_only:
        a.skip_pip = True
        a.skip_deps = True
        a.skip_npm = False
    root = pathlib.Path(a.root).expanduser().resolve()
    if not (root / "package.json").is_file() or not (root / "shuangji_ocr" / "__init__.py").is_file():
        print("错误：%s 不是霜迹仓库根目录（缺少 package.json 或 shuangji_ocr/__init__.py）" % root, file=sys.stderr)
        return 2
    if not (root / "package.json").is_file():
        return 2
    mode = "方法 B：不安装 Python 库，只安装 Node.js(npm) 库" if a.node_only else "方法 A：同时安装 Python 库 + Node.js 库（全链）"
    print("霜迹一键安装全链 · %s · 仓库：%s" % (mode, root))
    print("环境：Python %s（%s）；Node %s；npm %s" % (
        sys.version.split()[0], sys.executable,
        (subprocess.run([shutil.which("node") or "node", "--version"], capture_output=True, text=True).stdout.strip() if shutil.which("node") else "未检测到"),
        (subprocess.run([shutil.which("npm") or "npm", "--version"], capture_output=True, text=True).stdout.strip() if shutil.which("npm") else "未检测到"),
    ))
    failed = []

    # 1) Python 依赖 + 可选训练教师（已装跳过）
    if not a.skip_deps:
        print("\n[1/4] Python 依赖（Pillow / numpy / fonttools%s）" % ("" if a.core_only else " + ddddocr / onnxruntime"))
        missing = []
        for dist, mod, spec in CORE:
            ver = _pip_version(dist)
            if ver or _has_module(mod):
                print("  已安装，跳过：%s %s" % (dist, ver or ""))
            else:
                missing.append(spec)
        if missing:
            rc = pip_install(missing, a.dry_run)
            if rc != 0:
                failed.append("Python 核心依赖安装失败")
        else:
            print("  核心依赖已齐全")
        if not a.core_only:
            tmissing = []
            for dist, mod, spec in TRAIN_TEACHERS:
                ver = _pip_version(dist)
                if ver or _has_module(mod):
                    print("  已安装，跳过训练教师：%s %s" % (dist, ver or ""))
                else:
                    tmissing.append(spec)
            if tmissing:
                rc = pip_install(tmissing, a.dry_run)
                if rc != 0:
                    print("  提示：可选训练教师安装失败/网络受限（不影响离线推理与核心库）：%s" % ", ".join(tmissing))
        else:
            print("  已跳过可选训练教师（--core-only）")
    else:
        print("\n[1/4] 跳过 Python 依赖（--skip-deps）")

    # 2) 本项目 Python 库（pip install -e .）
    if not a.skip_pip:
        print("\n[2/4] 霜迹 Python 库（pip install -e .，只装 shuangji_ocr/ 薄封装，不复制模型/数据）")
        cur = None if a.force else _pip_version("shuangji-ocr")
        if cur:
            print("  已安装，跳过：shuangji-ocr %s（如需重装加 --force）" % cur)
        else:
            attempts = [
                [sys.executable, "-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", str(root)],
                [sys.executable, "-m", "pip", "install", "--user", "--no-build-isolation", "--no-deps", "-e", str(root)],
                [sys.executable, "-m", "pip", "install", "--user", "--no-build-isolation", "--no-deps", str(root)],
            ]
            rc = 1
            for i, cmd in enumerate(attempts):
                if i > 0 and not a.dry_run:
                    print("  上一次安装失败，尝试回退方式：%s" % (" ".join(cmd[-2:])))
                rc = run(cmd, cwd=root, dry=a.dry_run)
                if rc == 0:
                    break
            if rc != 0:
                failed.append("霜迹 Python 库安装失败")
        print("  说明：装库后训练数据/模型默认写 ~/.shuangji-ocr/{datasets,models,exports,cache}，")
        print("        或用 SHUANGJI_DATA_DIR=/任意目录 指定；任意目录可运行 shuangji-train paths / shuangji-ocr --runtime-info")
    else:
        print("\n[2/4] 跳过霜迹 Python 库安装（--skip-pip）")

    # 3) 本项目 npm 包（npm install -g .）
    if not a.skip_npm:
        print("\n[3/4] 霜迹 npm 包（npm install -g .，给出 shuangji-ocr / shuangji-train 全局命令与 Node 库入口）")
        npm, pj, ver = npm_global_install_state()
        if not npm:
            print("  未检测到 Node.js/npm：无法安装 npm 包；请先安装 Node.js ≥ 18（https://nodejs.org）后重跑，或加 --skip-npm 只装 Python 侧")
            failed.append("未检测到 npm")
        elif pj and ver and not a.force:
            print("  已安装，跳过：shuangji-ocr-studio %s（%s；如需重装加 --force）" % (ver, pj))
        else:
            rc = run([npm, "install", "-g", "--ignore-scripts", "--no-audit", "--no-fund", str(root)], cwd=root, dry=a.dry_run)
            if rc != 0:
                failed.append("霜迹 npm 包全局安装失败")
    else:
        print("\n[3/4] 跳过霜迹 npm 包安装（--skip-npm）")

    # 4) 验证
    print("\n[4/4] 验证运行时定位 / 数据目录 / 已安装检测")
    if a.dry_run:
        print("  （--dry-run 不执行验证）")
    else:
        env = dict(os.environ); env["SHUANGJI_ROOT"] = env.get("SHUANGJI_ROOT") or str(root)
        # 以 /tmp 为 cwd 验证“任意目录可用”
        try:
            r = subprocess.run([sys.executable, "-m", "shuangji_ocr", "--runtime-info"], cwd="/tmp", env=env, capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                info = json.loads(r.stdout)
                dp = (info.get("node") or info).get("dataPaths") or {}
                print("  Python 库：OK  source=%s  runtimeRoot=%s" % ((info.get("pythonRuntime") or info).get("source"), (info.get("node") or info).get("root")))
                print("  数据目录：%s（datasets=%s，models=%s）" % (dp.get("root"), dp.get("datasets"), dp.get("models")))
            elif a.skip_pip:
                print("  Python 库：方法 B 未安装 Python 库（--node-only / --skip-pip），跳过 Python 验证")
            else:
                print("  提示：`python -m shuangji_ocr --runtime-info` 未通过：" + (r.stderr or r.stdout).strip()[:200])
        except Exception as e:
            print("  提示：Python 库验证跳过：%s" % e)
        try:
            npm, pj, _ = npm_global_install_state()
            if npm:
                prefix = subprocess.run([npm, "prefix", "-g"], capture_output=True, text=True, timeout=30).stdout.strip()
                for binname in ("shuangji-ocr", "shuangji-train"):
                    cand = pathlib.Path(prefix) / "bin" / (binname + (".cmd" if os.name == "nt" else ""))
                    if cand.exists():
                        try:
                            vr = subprocess.run([str(cand), "--version"], capture_output=True, text=True, timeout=30)
                            print("  npm bin：%s 存在，%s" % (binname, (vr.stdout or vr.stderr).strip().splitlines()[-1] if (vr.stdout or vr.stderr).strip() else ("exit %s" % vr.returncode)))
                        except Exception:
                            print("  npm bin：%s 存在" % binname)
                    else:
                        print("  npm bin：%s 未找到（检查 npm prefix -g/bin）" % binname)
        except Exception as e:
            print("  提示：npm 验证跳过：%s" % e)

    print("\n完成：%s" % ("存在失败项：" + "；".join(failed) if failed else "全链安装通过（已安装项自动跳过，未重复安装）"))
    if not failed:
        print("下一步：双击 霜迹.html 直接使用；或运行 `shuangji-train paths`、`shuangji-ocr 图片.png`；安装与训练说明见 docs/安装与库调用说明.md")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
