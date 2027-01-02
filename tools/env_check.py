#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shuangji OCR Studio - environment check.

Checks Python, pip, required/optional dependencies, project files, and the
default backend port. Missing required packages can be installed automatically.

Usage:
  python3 tools/env_check.py          # check and auto-install missing packages
  python3 tools/env_check.py --check  # check only, never install
"""
import argparse
import importlib.util
import json
import os
import socket
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED_MODULES = [
    ("PIL", "Pillow>=9.0"),
    ("numpy", "numpy>=1.20"),
    ("fontTools", "fonttools>=4.0"),
]
OPTIONAL_MODULES = [
    ("onnxruntime", "onnxruntime (optional ONNX teacher, large download)"),
    ("ddddocr", "ddddocr (optional teacher distillation)"),
]
STDLIB_MODULES = ["http.server", "json", "urllib.parse", "base64", "subprocess"]


def has_module(name):
    return has_mod(name)


def has_mod(name):
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def pip_install(packages, timeout=300):
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *packages]
    print("-> Running install:", " ".join(cmd))
    try:
        result = subprocess.run(cmd, timeout=timeout)
        return result.returncode == 0
    except Exception as exc:
        print(f"  Install failed: {exc}")
        return False


def check_port(port, host="127.0.0.1"):
    with socket.socket() as sock:
        return sock.connect_ex((host, port)) != 0


def run(auto_install=True):
    ok_all = True

    def record(name, ok, detail="", fatal=False):
        nonlocal ok_all
        status = "OK" if ok else "FAIL"
        suffix = (": " + detail) if detail else ""
        print(f"[{status}] {name}{suffix}")
        if fatal and not ok:
            ok_all = False

    version = sys.version_info
    record(
        "Python version",
        version >= (3, 8),
        f"{version[0]}.{version[1]}.{version[2]} (requires >= 3.8)",
        fatal=True,
    )

    for module in STDLIB_MODULES:
        if not has_mod(module):
            record("Standard library " + module, False, "missing", fatal=True)

    for rel, fatal in [
        ("backend/server.py", True),
        ("web/app.js", True),
        ("config.json", True),
        ("model/big_model.json", False),
        ("web/big_model_data.js", False),
    ]:
        path = os.path.join(ROOT, rel)
        exists = os.path.isfile(path)
        record("File " + rel, exists, "exists" if exists else "missing", fatal=fatal)

    missing = []
    for module, package in REQUIRED_MODULES:
        ok = has_mod(module)
        record("Dependency " + module, ok, "installed" if ok else f"not installed ({package})")
        if not ok:
            missing.append(package)

    if missing and auto_install:
        if not has_module("pip"):
            print("Note: pip not found (portable Python may not include it); skipping dependency install.")
            print("      Offline frontend recognition and basic backend APIs still work.")
            missing = []
        else:
            print("Missing training/test dependencies; installing:", ", ".join(missing))
        if missing and pip_install(missing):
            for package in missing:
                module = package.split(">=")[0].replace("Pillow", "PIL")
                record("Auto-installed " + package, has_mod(module), "installed")
        elif missing:
            record(
                "Auto-install dependencies",
                False,
                "pip install failed; run manually: pip install " + " ".join(missing),
                fatal=True,
            )
    elif missing:
        record("Dependency set", False, "missing: " + ", ".join(missing), fatal=True)

    for module, description in OPTIONAL_MODULES:
        if has_mod(module):
            record("Optional dependency " + module, True, "installed")
        else:
            print(f"Note: optional dependency {module} not installed ({description}); "
                  "offline frontend and basic backend still work.")

    # Rust 原生后端前置检查（缺失 Rust 时，auto_install 模式会自动调用 rustup 安装）
    try:
        tools_dir = os.path.join(ROOT, "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import native_setup
        versions = native_setup.tool_versions()
        has_cargo = bool(versions.get("cargo") and versions.get("rustc"))
        if not has_cargo and auto_install:
            print("Rust toolchain not found; trying automatic rustup installation (minimal profile) ...")
            native_setup.install_rust(dry_run=False)
            versions = native_setup.tool_versions()
            has_cargo = bool(versions.get("cargo") and versions.get("rustc"))
        record(
            "Rust toolchain (native backend)",
            has_cargo,
            (versions.get("cargo") or "cargo not found") + (" / " + versions.get("rustc") if versions.get("rustc") else ""),
        )
        art = native_setup.native_artifacts(ROOT)
        record(
            "Native backend library",
            bool(art.get("lib_ready")),
            art.get("lib") or "not built yet (run install.py or start.py to auto-build)",
        )
        if has_cargo and not art.get("lib_ready"):
            print("Note: native backend library can be built automatically by start.py or `python3 install.py --native-only`.")
    except Exception as exc:
        print(f"Note: native backend check skipped: {exc}")

    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as handle:
            cfg = json.load(handle).get("backend", {})
        port = int(cfg.get("port") or 8787)
    except Exception:
        port = 8787
    record(
        f"Default backend port {port}",
        True,
        "available" if check_port(port) else "in use; launcher will choose a free port automatically",
    )

    print("\nEnvironment check: " + ("PASS - ready to start." if ok_all else "FAILED - fix the items above."))
    return ok_all


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Shuangji OCR Studio environment check.")
    parser.add_argument("--check", action="store_true", help="Check only; do not auto-install")
    args = parser.parse_args()
    sys.exit(0 if run(auto_install=not args.check) else 1)
