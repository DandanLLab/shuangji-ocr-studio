#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shuangji OCR Studio - full-chain installer (Python + Node.js).

Installs the whole toolchain with one command and skips anything already
installed:
  1) Core Python dependencies: Pillow, numpy, fonttools.
  2) Optional training teachers: ddddocr, onnxruntime (skip with --core-only).
  3) Python package: pip install -e . (shuangji_ocr, shuangji-ocr, shuangji-train).
  4) npm package: npm install -g . (global shuangji-ocr / shuangji-train).
  5) Rust native backend: auto-install Rust toolchain via rustup if missing, add C linker
     build tools when missing, then `cargo build --release` (Cargo.lock + crates downloaded
     automatically) and install `shuangji-backend-native` + `libshuangji_backend_native.*`
     into `backend_native/bin/`; verify with a native self-test.
  6) Verify runtime paths and data directories.

Methods:
  Method A (full chain):
      python3 install.py
  Method B (Node.js only):
      python3 install.py --node-only

Options:
  --root DIR      Repository root (default: this script's directory)
  --dry-run       Print commands without changing the environment
  --core-only     Skip ddddocr / onnxruntime training teachers
  --skip-deps     Skip Python dependency checks/install
  --skip-pip      Skip installing the local Python package
  --skip-npm      Skip installing the global npm package
  --node-only     Alias of --skip-pip --skip-deps --skip-native; install npm package only
  --skip-native   Skip Rust native backend prerequisite check/build
  --native-only   Install/build only the Rust native backend (implies --skip-deps --skip-pip --skip-npm)
  --no-auto-install-rust  Do not auto-install Rust via rustup when missing
  --force         Reinstall packages even when already installed
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
CORE = [
    ("Pillow", "PIL", "Pillow>=9.0"),
    ("numpy", "numpy", "numpy>=1.20"),
    ("fonttools", "fontTools", "fonttools>=4.0"),
]
TRAIN_TEACHERS = [
    ("ddddocr", "ddddocr", "ddddocr"),
    ("onnxruntime", "onnxruntime", "onnxruntime"),
]


def _pip_version(dist: str) -> str | None:
    """Use pip show so local egg-info directories are not mistaken for installed dists."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "show", dist],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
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


def run(cmd: list, cwd=None, dry: bool = False, env=None) -> int:
    print("  $ " + " ".join(str(part) for part in cmd))
    if dry:
        return 0
    proc = subprocess.run(
        [str(part) for part in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
    )
    return proc.returncode


def pip_install(specs: list[str], dry: bool = False) -> int:
    if not specs:
        return 0
    base = [sys.executable, "-m", "pip", "install"]
    if os.environ.get("SHUANGJI_PIP_INDEX"):
        base += ["-i", os.environ["SHUANGJI_PIP_INDEX"]]
    rc = run(base + list(specs), dry=dry)
    if rc != 0 and not dry:
        print("  Normal install failed (permissions or restricted environment); retrying with --user ...")
        rc = run(base + ["--user"] + list(specs))
    return rc


def npm_global_install_state():
    """Return (npm_path, installed_package_json_or_None, version_or_None)."""
    npm = shutil.which("npm")
    if not npm:
        return None, None, None
    try:
        result = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=30)
        global_root = result.stdout.strip()
    except Exception:
        global_root = ""
    if not global_root:
        return None, None, None
    package_json = pathlib.Path(global_root) / "shuangji-ocr-studio" / "package.json"
    version = None
    if package_json.is_file():
        try:
            version = json.loads(package_json.read_text(encoding="utf-8")).get("version")
        except Exception:
            version = None
    return npm, (str(package_json) if package_json.is_file() else None), version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Shuangji OCR Studio full-chain installer (Python + Node.js, skips installed packages)."
    )
    parser.add_argument("--root", default=str(ROOT), help="Repository root (default: script directory)")
    parser.add_argument("--dry-run", action="store_true", help="Print commands only; do not install")
    parser.add_argument("--core-only", action="store_true", help="Skip ddddocr / onnxruntime training teachers")
    parser.add_argument("--skip-deps", action="store_true", help="Skip Python dependency checks/install")
    parser.add_argument("--skip-pip", action="store_true", help="Skip local Python package installation")
    parser.add_argument("--skip-npm", action="store_true", help="Skip global npm package installation")
    parser.add_argument(
        "--node-only",
        action="store_true",
        help="Install only the npm package (implies --skip-pip --skip-deps --skip-native)",
    )
    parser.add_argument("--skip-native", action="store_true", help="Skip Rust native backend prerequisite check/build")
    parser.add_argument(
        "--native-only",
        action="store_true",
        help="Install/build only the Rust native backend (implies --skip-deps --skip-pip --skip-npm)",
    )
    parser.add_argument("--no-auto-install-rust", action="store_true", help="Do not auto-install Rust via rustup when missing")
    parser.add_argument("--force", action="store_true", help="Reinstall packages even if already installed")
    args = parser.parse_args(argv)

    if args.node_only:
        args.skip_pip = True
        args.skip_deps = True
        args.skip_npm = False
        args.skip_native = True
    if args.native_only:
        args.skip_pip = True
        args.skip_deps = True
        args.skip_npm = True
        args.skip_native = False

    root = pathlib.Path(args.root).expanduser().resolve()
    if not (root / "package.json").is_file() or not (root / "shuangji_ocr" / "__init__.py").is_file():
        print(
            f"Error: {root} is not a Shuangji repository root (missing package.json or shuangji_ocr/__init__.py).",
            file=sys.stderr,
        )
        return 2

    mode = (
        "Method B: Node.js (npm) package only"
        if args.node_only
        else ("Native backend only (Rust)" if args.native_only else "Method A: Python + Node.js + Rust native backend (full chain)")
    )
    node_ver = "not found"
    npm_ver = "not found"
    node_bin = shutil.which("node")
    npm_bin = shutil.which("npm")
    if node_bin:
        node_ver = subprocess.run([node_bin, "--version"], capture_output=True, text=True).stdout.strip()
    if npm_bin:
        npm_ver = subprocess.run([npm_bin, "--version"], capture_output=True, text=True).stdout.strip()

    print(f"Shuangji full-chain installer - {mode}")
    print(f"Repository: {root}")
    print(f"Python {sys.version.split()[0]} ({sys.executable}); Node {node_ver}; npm {npm_ver}")
    failed: list[str] = []

    if not args.skip_deps:
        teacher_note = "" if args.core_only else " + ddddocr / onnxruntime"
        print(f"\n[1/5] Python dependencies (Pillow / numpy / fonttools{teacher_note})")
        missing: list[str] = []
        for dist, mod, spec in CORE:
            version = _pip_version(dist)
            if version or _has_module(mod):
                print(f"  Already installed, skipping: {dist} {version or ''}".rstrip())
            else:
                missing.append(spec)
        if missing:
            if pip_install(missing, args.dry_run) != 0:
                failed.append("core Python dependencies install failed")
        else:
            print("  Core dependencies are already satisfied.")
        if not args.core_only:
            missing_teachers: list[str] = []
            for dist, mod, spec in TRAIN_TEACHERS:
                version = _pip_version(dist)
                if version or _has_module(mod):
                    print(f"  Already installed, skipping teacher: {dist} {version or ''}".rstrip())
                else:
                    missing_teachers.append(spec)
            if missing_teachers:
                if pip_install(missing_teachers, args.dry_run) != 0:
                    print(
                        "  Note: optional teachers failed to install (network/permissions). "
                        "Offline inference and the core library still work: " + ", ".join(missing_teachers)
                    )
            else:
                print("  Optional training teachers are already satisfied.")
        else:
            print("  Optional training teachers skipped (--core-only).")
    else:
        print("\n[1/5] Python dependencies skipped (--skip-deps).")

    if not args.skip_pip:
        print("\n[2/5] Local Python package (pip install -e ., lightweight wrapper only)")
        current = None if args.force else _pip_version("shuangji-ocr")
        if current:
            print(f"  Already installed, skipping: shuangji-ocr {current} (use --force to reinstall)")
        else:
            attempts = [
                [sys.executable, "-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", str(root)],
                [sys.executable, "-m", "pip", "install", "--user", "--no-build-isolation", "--no-deps", "-e", str(root)],
                [sys.executable, "-m", "pip", "install", "--user", "--no-build-isolation", "--no-deps", str(root)],
            ]
            rc = 1
            for index, cmd in enumerate(attempts):
                if index > 0 and not args.dry_run:
                    print(f"  Previous attempt failed; trying fallback: {' '.join(cmd[-2:])}")
                rc = run(cmd, cwd=root, dry=args.dry_run)
                if rc == 0:
                    break
            if rc != 0:
                failed.append("local Python package install failed")
        print("  Data/models default to ~/.shuangji-ocr/{datasets,models,exports,cache},")
        print("  or set SHUANGJI_DATA_DIR=/any/dir; commands: shuangji-train paths / shuangji-ocr --runtime-info")
    else:
        print("\n[2/5] Local Python package skipped (--skip-pip).")

    if not args.skip_npm:
        print("\n[3/5] Global npm package (npm install -g .)")
        npm, package_json, version = npm_global_install_state()
        if not npm:
            print("  Node.js/npm not found. Install Node.js >= 18 or pass --skip-npm to install Python only.")
            failed.append("npm not found")
        elif package_json and version and not args.force:
            print(f"  Already installed, skipping: shuangji-ocr-studio {version} ({package_json}; use --force to reinstall)")
        else:
            rc = run(
                [npm, "install", "-g", "--ignore-scripts", "--no-audit", "--no-fund", str(root)],
                cwd=root,
                dry=args.dry_run,
            )
            if rc != 0:
                failed.append("global npm package install failed")
    else:
        print("\n[3/5] Global npm package skipped (--skip-npm).")

    if not args.skip_native:
        print("\n[4/5] Rust native backend library (CPU/GPU/NPU plugin ABI)")
        try:
            tools_dir = str(ROOT / "tools")
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            import native_setup
            versions = native_setup.tool_versions()
            if versions.get("cargo"):
                print(f"  Rust toolchain: {versions.get('cargo')} / {versions.get('rustc')}")
            else:
                print("  Rust toolchain not found; auto-installing prerequisites if allowed ...")
            res = native_setup.build_native(
                root=root,
                dry_run=args.dry_run,
                auto_install_rust=not args.no_auto_install_rust,
                jobs=2 if (os.cpu_count() or 2) <= 2 else None,
            )
            if res.get("ok") and not args.dry_run:
                versions = native_setup.tool_versions()
                print(f"  Native library: {res.get('lib')}")
                print(f"  Native binary : {res.get('binary')}")
                if versions.get("cargo"):
                    print(f"  Toolchain     : {versions.get('cargo')}")
                sample = root / "reports" / "bench_manifest" / "crops" / "builtin_seed_00000.png"
                if res.get("binary_ready") and sample.is_file():
                    try:
                        vr = subprocess.run(
                            [res["binary"], "--self-test", str(sample), "--root", str(root), "--provider", "cpu"],
                            capture_output=True, text=True, timeout=90,
                        )
                        if vr.returncode == 0:
                            payload = json.loads(vr.stdout)
                            print(
                                "  Native self-test: OK  top1=%s score=%s elapsed=%sms provider=%s"
                                % (payload.get("text"), round(float(payload.get("top_score") or 0), 4), round(float(payload.get("elapsed_ms") or 0), 1), payload.get("provider"))
                            )
                        else:
                            print("  Native self-test failed: " + ((vr.stderr or vr.stdout or "").strip()[:240]))
                            failed.append("native backend self-test failed")
                    except Exception as exc:
                        print(f"  Native self-test skipped: {exc}")
            elif res.get("ok") and args.dry_run:
                print("  (--dry-run: native build commands printed only)")
            else:
                print("  Native backend build failed: " + str(res.get("error") or "unknown error"))
                failed.append("Rust native backend prerequisite/build failed")
        except Exception as exc:
            print(f"  Native backend step failed: {exc}")
            failed.append("Rust native backend step failed: " + str(exc))
    else:
        print("\n[4/5] Rust native backend skipped (--skip-native / --node-only).")

    print("\n[5/5] Verifying runtime paths, data directories, and installed commands")
    if args.dry_run:
        print("  (--dry-run: verification skipped)")
    else:
        env = dict(os.environ)
        env["SHUANGJI_ROOT"] = env.get("SHUANGJI_ROOT") or str(root)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "shuangji_ocr", "--runtime-info"],
                cwd="/tmp",
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode == 0:
                info = json.loads(result.stdout)
                node_info = info.get("node") or info
                data_paths = node_info.get("dataPaths") or {}
                print(
                    "  Python package: OK  source=%s  runtimeRoot=%s"
                    % ((info.get("pythonRuntime") or info).get("source"), node_info.get("root"))
                )
                print(
                    "  Data directory: %s (datasets=%s, models=%s)"
                    % (data_paths.get("root"), data_paths.get("datasets"), data_paths.get("models"))
                )
            elif args.skip_pip:
                print("  Python package: skipped by --node-only / --skip-pip.")
            else:
                print("  Note: `python -m shuangji_ocr --runtime-info` failed: " + (result.stderr or result.stdout).strip()[:200])
        except Exception as exc:
            print(f"  Note: Python package verification skipped: {exc}")

        try:
            npm, package_json, _ = npm_global_install_state()
            if npm:
                prefix = subprocess.run([npm, "prefix", "-g"], capture_output=True, text=True, timeout=30).stdout.strip()
                for bin_name in ("shuangji-ocr", "shuangji-train"):
                    candidate = pathlib.Path(prefix) / "bin" / (bin_name + (".cmd" if os.name == "nt" else ""))
                    if candidate.exists():
                        try:
                            vr = subprocess.run([str(candidate), "--version"], capture_output=True, text=True, timeout=30)
                            output = (vr.stdout or vr.stderr).strip()
                            print(
                                f"  npm bin: {bin_name} found, "
                                f"{output.splitlines()[-1] if output else 'exit %s' % vr.returncode}"
                            )
                        except Exception:
                            print(f"  npm bin: {bin_name} found")
                    else:
                        print(f"  npm bin: {bin_name} not found (check npm prefix -g/bin)")
        except Exception as exc:
            print(f"  Note: npm verification skipped: {exc}")

    if failed:
        print("\nFailed: " + "; ".join(failed))
    else:
        print("\nDone: full-chain installation passed (already installed items were skipped).")
        print("Next: open 霜迹.html directly, or run `shuangji-train paths` / `shuangji-ocr image.png`.")
        print("Install and training docs: docs/安装与库调用说明.md")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
