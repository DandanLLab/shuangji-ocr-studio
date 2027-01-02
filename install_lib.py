#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shuangji OCR Studio - library installer (pip + npm) and package builder.

Examples:
  python3 install_lib.py python                      # pip install . (full wheel)
  python3 install_lib.py python --python-mode editable
  python3 install_lib.py python --python-mode wheel --out dist
  python3 install_lib.py python --python-mode user|target|venv|pypi
  python3 install_lib.py js --js-mode global|local|tarball|github|yarn|pnpm|npx|pack|publish
  python3 install_lib.py both                        # Python + Node.js library
  python3 install_lib.py pack --out dist             # build complete .whl + .tgz
  python3 install_lib.py status                      # runtime + native library info

All modes first ensure the Rust native library/binary exists (unless --skip-native-build).
Generated packages include the complete runtime and native backend, so installed libraries can
start and call the native backend directly (Python: native_backend=True; Node: nativeBackend: true;
CLI: shuangji-backend).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent


def log(msg: str) -> None:
    print(msg, flush=True)


def run(cmd, cwd=None, env=None, dry: bool = False) -> int:
    log("$ " + " ".join(str(x) for x in cmd) + (("  (cwd=%s)" % cwd) if cwd else ""))
    if dry:
        return 0
    proc = subprocess.run([str(x) for x in cmd], cwd=str(cwd) if cwd else None, env=env)
    return proc.returncode


def _native_files(root: pathlib.Path):
    names = ("libshuangji_backend_native.so", "libshuangji_backend_native.dylib", "shuangji_backend_native.dll")
    bins = ("shuangji-backend-native", "shuangji-backend-native.exe")
    bindir = root / "backend_native" / "bin"
    lib = next((bindir / n for n in names if (bindir / n).is_file()), None)
    binary = next((bindir / n for n in bins if (bindir / n).is_file()), None)
    return lib, binary


def ensure_native(root: pathlib.Path, args) -> bool:
    lib, binary = _native_files(root)
    if lib and binary:
        log("Native backend: %s | %s" % (lib, binary))
        return True
    if getattr(args, "skip_native_build", False):
        log("ERROR: native backend missing under %s/backend_native/bin (skipped build)" % root)
        return False
    log("Native backend missing; building with tools/native_setup.py --build ...")
    rc = run([sys.executable, root / "tools" / "native_setup.py", "--build"], cwd=root, dry=args.dry_run)
    if rc != 0:
        log("ERROR: native backend build failed")
        return False
    lib, binary = _native_files(root)
    if not lib and not args.dry_run:
        log("ERROR: native library still missing after build")
        return False
    return True


def build_packages(root: pathlib.Path, args, pip_only=False, npm_only=False) -> int:
    out = pathlib.Path(args.out).expanduser().resolve() if args.out else (root / "dist")
    cmd = [sys.executable, root / "tools" / "build_packages.py", "--root", str(root), "--out", str(out)]
    if pip_only:
        cmd.append("--pip-only")
    if npm_only:
        cmd.append("--npm-only")
    if args.skip_native_build:
        cmd.append("--skip-native-build")
    return run(cmd, cwd=root, dry=args.dry_run)


def install_python(root: pathlib.Path, args) -> int:
    mode = args.python_mode or "local"
    pip = [sys.executable, "-m", "pip", "install"]
    if args.index:
        pip += ["-i", args.index]
    if args.force:
        pip.append("--force-reinstall")
    pkg_spec = args.package_spec or "shuangji-ocr"
    if mode == "editable":
        if not ensure_native(root, args):
            return 1
        return run(pip + ["--no-build-isolation", "-e", str(root)], cwd=root, dry=args.dry_run)
    if mode == "local":
        if not ensure_native(root, args):
            return 1
        return run(pip + ["--no-build-isolation", str(root)], cwd=root, dry=args.dry_run)
    if mode == "user":
        if not ensure_native(root, args):
            return 1
        return run(pip + ["--no-build-isolation", "--user", str(root)], cwd=root, dry=args.dry_run)
    if mode == "target":
        if not args.target_dir:
            log("ERROR: --target-dir is required for --python-mode target")
            return 2
        if not ensure_native(root, args):
            return 1
        return run(pip + ["--no-build-isolation", "--target", str(pathlib.Path(args.target_dir).expanduser().resolve()), str(root)], cwd=root, dry=args.dry_run)
    if mode == "venv":
        vdir = pathlib.Path(args.target_dir or (root / ".venv")).expanduser().resolve()
        if not ensure_native(root, args):
            return 1
        if not args.dry_run and not (vdir / "bin" / "python").exists() and not (vdir / "Scripts" / "python.exe").exists():
            rc = run([sys.executable, "-m", "venv", str(vdir)], cwd=root, dry=args.dry_run)
            if rc != 0:
                return rc
        vpy = vdir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        cmd = [str(vpy), "-m", "pip", "install", "--no-build-isolation"]
        if args.force:
            cmd.append("--force-reinstall")
        cmd.append(str(root))
        rc = run(cmd, cwd=root, dry=args.dry_run)
        if rc == 0:
            log("Activate with: %s" % (vdir / ("Scripts/activate.bat" if os.name == "nt" else "bin/activate")))
        return rc
    if mode == "wheel":
        if build_packages(root, args, pip_only=True) != 0:
            return 1
        out = pathlib.Path(args.out or (root / "dist")).expanduser().resolve()
        wheels = sorted(out.glob("shuangji_ocr-*.whl"))
        if not wheels:
            log("ERROR: wheel not found under %s" % out)
            return 2
        cmd = pip + ["--no-index", "--find-links", str(out)]
        if args.no_deps:
            cmd.append("--no-deps")
        cmd.append(pkg_spec)
        if args.force and "--force-reinstall" not in cmd:
            cmd.append("--force-reinstall")
        return run(cmd, cwd=root, dry=args.dry_run)
    if mode == "pypi":
        cmd = pip + ([pkg_spec] if not args.no_deps else ["--no-deps", pkg_spec])
        return run(cmd, cwd=root, dry=args.dry_run)
    log("ERROR: unknown --python-mode: %s" % mode)
    return 2


def _npm_bin():
    return os.environ.get("SHUANGJI_NPM") or shutil.which("npm") or "npm"


def install_js(root: pathlib.Path, args) -> int:
    mode = args.js_mode or ("local" if args.project_dir else "global")
    npm = _npm_bin()
    project = pathlib.Path(args.project_dir).expanduser().resolve() if args.project_dir else root
    common = ["--no-audit", "--no-fund", "--ignore-scripts"]
    pkg_spec = args.package_spec or "shuangji-ocr-studio"
    registry = ["--registry", args.registry] if args.registry else []

    if mode == "local":
        if not ensure_native(root, args):
            return 1
        target = str(root) if project == root else str(root)
        return run([npm, "install"] + common + registry + [target], cwd=project, dry=args.dry_run)
    if mode == "global":
        if not ensure_native(root, args):
            return 1
        return run([npm, "install", "-g"] + common + registry + [str(root)], cwd=root, dry=args.dry_run)
    if mode == "tarball":
        if build_packages(root, args, npm_only=True) != 0:
            return 1
        out = pathlib.Path(args.out or (root / "dist")).expanduser().resolve()
        tgzs = sorted(out.glob("shuangji-ocr-studio-*.tgz"))
        if not tgzs:
            log("ERROR: npm tarball not found under %s" % out)
            return 2
        cmd = [npm, "install"] + (["-g"] if args.global_install or not args.project_dir else []) + common + registry + [str(tgzs[-1])]
        return run(cmd, cwd=project if args.project_dir else root, dry=args.dry_run)
    if mode == "github":
        spec = "github:DandanLLab/shuangji-ocr-studio" if not args.package_spec else args.package_spec
        cmd = [npm, "install"] + (["-g"] if args.global_install else []) + common + registry + [spec]
        return run(cmd, cwd=project, dry=args.dry_run)
    if mode == "yarn":
        if not ensure_native(root, args):
            return 1
        yarn = os.environ.get("SHUANGJI_YARN") or shutil.which("yarn") or "yarn"
        return run([yarn, "add", str(root)], cwd=project, dry=args.dry_run)
    if mode == "pnpm":
        if not ensure_native(root, args):
            return 1
        pnpm = os.environ.get("SHUANGJI_PNPM") or shutil.which("pnpm") or "pnpm"
        return run([pnpm, "add", str(root)], cwd=project, dry=args.dry_run)
    if mode == "npx":
        spec = str(root) if not args.package_spec else args.package_spec
        return run(["npx", "--yes", "--package", spec, "shuangji-ocr", "--version"], cwd=project, dry=args.dry_run)
    if mode == "pack":
        return build_packages(root, args, npm_only=True)
    if mode == "publish":
        if not ensure_native(root, args):
            return 1
        return run([npm, "publish"] + registry, cwd=root, dry=args.dry_run)
    log("ERROR: unknown --js-mode: %s" % mode)
    return 2


def show_status(root: pathlib.Path, args) -> int:
    info = {"root": str(root), "python": sys.executable, "node": shutil.which("node") or "", "npm": shutil.which("npm") or ""}
    lib, binary = _native_files(root)
    info["native"] = {"library": str(lib) if lib else "", "binary": str(binary) if binary else ""}
    log(json.dumps(info, ensure_ascii=False, indent=2))
    if shutil.which("node"):
        rc = run([shutil.which("node"), root / "api" / "shuangji_native.mjs", str(root)], cwd=root, dry=args.dry_run)
        return rc
    return 0 if lib or binary else 1



def print_python_hint() -> None:
    log("""
Python 引入方式（包内已自带 _runtime_bundle/backend_native/bin 原生库）：
  from shuangji_ocr import create_ocr, create_full, native_backend_info
  ocr = create_ocr(native_backend=True)   # 自动启动本机后端并走原生库加速
  print(ocr.recognize_file("图片.png")["text"])
  ocr.close()
  # 不传 native_backend=True 时保持纯本地离线推理（不启动后端）
""")


def print_js_hint() -> None:
    log("""
Node.js 引入方式（包内已自带 backend/ 与 backend_native/bin 原生库）：
  import { createOCR, createFull, nativeBackendInfo } from 'shuangji-ocr-studio';
  const ocr = await createOCR({ nativeBackend: true }); // 自动启动本机后端并走原生库加速
  console.log((await ocr.recognizeFile('图片.png')).text);
  ocr.close();
  // CommonJS: const { createOCR } = await import('shuangji-ocr-studio');
  // 浏览器: <script src="./node_modules/shuangji-ocr-studio/web/shuangji_ocr_api.js"></script>
  // 只启后端: npx shuangji-backend --port 8787
""")

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Shuangji OCR Studio library installer (pip + npm) and package builder")
    ap.add_argument("command", nargs="?", default="both", choices=["both", "python", "js", "pack", "status"], help="what to install/build (default: both)")
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: script directory)")
    ap.add_argument("--python-mode", default="local", choices=["local", "editable", "wheel", "user", "target", "venv", "pypi"])
    ap.add_argument("--js-mode", default=None, choices=["local", "global", "tarball", "github", "yarn", "pnpm", "npx", "pack", "publish"])
    ap.add_argument("--project-dir", default="", help="consumer project directory for npm/yarn/pnpm/local installs")
    ap.add_argument("--target-dir", default="", help="pip --target dir or Python venv dir")
    ap.add_argument("--out", default="", help="package output directory (default: <root>/dist)")
    ap.add_argument("--index", default="", help="pip index URL")
    ap.add_argument("--registry", default="", help="npm registry URL")
    ap.add_argument("--package-spec", default="", help="package name for pypi/npm/github/npx modes")
    ap.add_argument("--no-deps", action="store_true", help="pip: skip dependencies")
    ap.add_argument("--force", action="store_true", help="pip: reinstall even if present")
    ap.add_argument("--global-install", action="store_true", help="npm tarball/github: install globally")
    ap.add_argument("--skip-native-build", action="store_true", help="do not auto-build native backend when missing")
    ap.add_argument("--dry-run", action="store_true", help="print commands only")
    args = ap.parse_args(argv)
    root = pathlib.Path(args.root).expanduser().resolve()
    if not (root / "package.json").is_file() or not (root / "shuangji_ocr" / "__init__.py").is_file():
        log("ERROR: %s is not a Shuangji repository root" % root)
        return 2
    if args.command == "status":
        return show_status(root, args)
    if args.command == "pack":
        return build_packages(root, args)
    if args.command == "python":
        rc = install_python(root, args)
        if rc == 0 and not args.dry_run:
            print_python_hint()
        return rc
    if args.command == "js":
        rc = install_js(root, args)
        if rc == 0 and not args.dry_run:
            print_js_hint()
        return rc
    rc = install_python(root, args)
    if rc != 0:
        return rc
    rc = install_js(root, args)
    if rc == 0 and not args.dry_run:
        print_python_hint()
        print_js_hint()
    return rc


if __name__ == "__main__":
    sys.exit(main())
