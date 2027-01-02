#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 OCR 工坊 · 原生后端（Rust）前置检查、自动安装与构建助手。

供安装器（install.py）、启动器（start.py）与环境检查（tools/env_check.py）共用：
- 自动探测 cargo/rustc（含 ~/.cargo/bin 默认位置）；
- 一键安装时若缺少 Rust 工具链，自动通过 rustup 静默安装（--profile minimal，不交互）；
- 自动检查 C 链接器（gcc/cc），Linux 缺少时尝试用系统包管理器补齐 build-essential；
- `cargo build --release` 自动拉取并编译 Cargo.toml 里的全部 crate 依赖（前置库自动安装）；
- 构建完成后把 `shuangji-backend-native` 可执行文件与 `libshuangji_backend_native.*` 动态库
  安装到 `backend_native/bin/`，供现有 Python 后端一键 ctypes 连接或独立启动；
- 可选构建 ShuangjiAccel 参考插件（不放入默认加载目录，避免 auto 模式误把 CPU 参考插件当成真实 GPU）。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

LIB_NAMES = ("libshuangji_backend_native.so", "libshuangji_backend_native.dylib", "shuangji_backend_native.dll")
BIN_NAMES = ("shuangji-backend-native", "shuangji-backend-native.exe")


def _cargo_bin_dir() -> pathlib.Path:
    cargo_home = os.environ.get("CARGO_HOME")
    return pathlib.Path(cargo_home).expanduser() / "bin" if cargo_home else pathlib.Path.home() / ".cargo" / "bin"


def cargo_env() -> dict:
    env = dict(os.environ)
    bindir = _cargo_bin_dir()
    if bindir.is_dir():
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    return env


def find_cargo() -> str | None:
    for cand in (_cargo_bin_dir() / "cargo", _cargo_bin_dir() / "cargo.exe"):
        if cand.is_file():
            return str(cand)
    found = shutil.which("cargo")
    if found:
        return found
    return None


def find_rustc() -> str | None:
    for cand in (_cargo_bin_dir() / "rustc", _cargo_bin_dir() / "rustc.exe"):
        if cand.is_file():
            return str(cand)
    found = shutil.which("rustc")
    if found:
        return found
    return None


def tool_versions() -> dict:
    out = {"cargo": "", "rustc": "", "cc": ""}
    env = cargo_env()
    for key, exe in (("cargo", find_cargo()), ("rustc", find_rustc()), ("cc", shutil.which("cc") or shutil.which("gcc"))):
        if not exe:
            continue
        try:
            r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, env=env)
            out[key] = (r.stdout or r.stderr or "").strip().splitlines()[0] if (r.stdout or r.stderr) else ""
        except Exception:
            out[key] = ""
    return out


def _run(cmd, cwd=None, env=None, timeout=None, dry_run=False, shell=False) -> int:
    printable = " ".join(str(x) for x in cmd) if not shell else str(cmd)
    print("  $ " + printable, flush=True)
    if dry_run:
        return 0
    try:
        return subprocess.run(
            cmd if not shell else cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            timeout=timeout,
            shell=shell,
        ).returncode
    except FileNotFoundError as exc:
        print(f"  Command not found: {exc}")
        return 127
    except subprocess.TimeoutExpired:
        print(f"  Command timed out after {timeout}s")
        return 124


def ensure_build_tools(dry_run: bool = False) -> bool:
    """Rust 链接需要系统 C 编译器/链接器；缺少时尝试自动安装。"""
    if shutil.which("cc") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cl"):
        return True
    if sys.platform.startswith("linux"):
        apt = shutil.which("apt-get")
        if apt:
            print("  No C linker/compiler found; installing build-essential via apt-get ...")
            if dry_run:
                print("  $ apt-get update && apt-get install -y build-essential")
                return True
            rc = subprocess.run(["sh", "-c", "apt-get update && apt-get install -y build-essential"], timeout=600).returncode
            return rc == 0
        if shutil.which("apk"):
            return _run(["apk", "add", "--no-cache", "build-base"], timeout=600, dry_run=dry_run) == 0
        if shutil.which("dnf"):
            return _run(["dnf", "install", "-y", "gcc", "glibc-devel"], timeout=600, dry_run=dry_run) == 0
    elif sys.platform == "darwin":
        xcode = shutil.which("xcode-select")
        if xcode:
            return _run([xcode, "-p"], dry_run=dry_run) == 0
    print("  Note: C compiler/linker not found; install build tools if cargo build fails.")
    return False


def install_rust(dry_run: bool = False, timeout: int = 1200) -> bool:
    """非交互安装 Rust 工具链（rustup --profile minimal）。"""
    if find_cargo() and find_rustc():
        return True
    print("  Rust toolchain not found; installing via rustup (minimal profile, non-interactive) ...")
    env = cargo_env()
    env.setdefault("CARGO_HOME", str(pathlib.Path.home() / ".cargo"))
    env.setdefault("RUSTUP_HOME", str(pathlib.Path.home() / ".rustup"))
    if os.name == "nt":
        # Windows：下载 rustup-init.exe 并静默安装
        ps = shutil.which("powershell") or shutil.which("pwsh")
        init = pathlib.Path(os.environ.get("TEMP", ".")) / "rustup-init.exe"
        url = "https://win.rustup.rs/x86_64"
        if ps:
            cmd = f"Invoke-WebRequest -Uri {url} -OutFile '{init}'; & '{init}' -y --profile minimal --no-modify-path"
            if dry_run:
                print("  $ " + cmd)
                return True
            rc = subprocess.run([ps, "-NoProfile", "-Command", cmd], env=env, timeout=timeout).returncode
            return rc == 0 and bool(find_cargo())
        print("  PowerShell not found; install Rust manually: https://rustup.rs/")
        return False
    curl = shutil.which("curl")
    wget = shutil.which("wget")
    if not curl and not wget:
        print("  Neither curl nor wget found; cannot auto-install rustup. Install curl then rerun installer.")
        return False
    installer = "https://sh.rustup.rs"
    if curl:
        cmd = f"curl --proto '=https' --tlsv1.2 -sSf {installer} | sh -s -- -y --profile minimal --default-toolchain stable"
    else:
        cmd = f"wget -qO- {installer} | sh -s -- -y --profile minimal --default-toolchain stable"
    print("  $ " + cmd)
    if dry_run:
        return True
    rc = subprocess.run(["sh", "-c", cmd], env=env, timeout=timeout).returncode
    if rc == 0 and find_cargo() and find_rustc():
        print("  Rust toolchain installed: " + (find_cargo() or ""))
        return True
    print("  Rust auto-install failed. Install manually: https://rustup.rs/")
    return False


def _src_artifacts(root: pathlib.Path) -> dict:
    rel = root / "backend_native" / "target" / "release"
    binary = next((rel / n for n in BIN_NAMES if (rel / n).is_file()), None)
    lib = next((rel / n for n in LIB_NAMES if (rel / n).is_file()), None)
    return {"binary": binary, "lib": lib}


def _bin_dir(root: pathlib.Path) -> pathlib.Path:
    return root / "backend_native" / "bin"


def install_artifacts_to_bin(root: pathlib.Path | None = None, dry_run: bool = False) -> dict:
    root = pathlib.Path(root or ROOT).resolve()
    src = _src_artifacts(root)
    dst_dir = _bin_dir(root)
    out = {"binary": None, "lib": None, "bin_dir": str(dst_dir)}
    if dry_run:
        print(f"  $ copy {src.get('binary') or 'shuangji-backend-native'} {src.get('lib') or 'libshuangji_backend_native.*'} -> {dst_dir}/")
        return out
    if not src["binary"] and not src["lib"]:
        return out
    dst_dir.mkdir(parents=True, exist_ok=True)
    if src["lib"]:
        dst = dst_dir / src["lib"].name
        shutil.copy2(src["lib"], dst)
        out["lib"] = str(dst)
    if src["binary"]:
        dst = dst_dir / src["binary"].name
        shutil.copy2(src["binary"], dst)
        try:
            os.chmod(dst, os.stat(dst).st_mode | 0o111)
        except Exception:
            pass
        out["binary"] = str(dst)
    # 顺带复制 Cargo.lock 作为可复现构建锁定（若存在）
    return out


def native_artifacts(root: pathlib.Path | None = None) -> dict:
    root = pathlib.Path(root or ROOT).resolve()
    bindir = _bin_dir(root)
    src = _src_artifacts(root)
    lib = next((bindir / n for n in LIB_NAMES if (bindir / n).is_file()), None) or src["lib"]
    binary = next((bindir / n for n in BIN_NAMES if (bindir / n).is_file()), None) or src["binary"]
    return {
        "root": str(root),
        "crate_dir": str(root / "backend_native"),
        "bin_dir": str(bindir),
        "lib": str(lib) if lib else "",
        "binary": str(binary) if binary else "",
        "lib_ready": bool(lib and pathlib.Path(lib).is_file()),
        "binary_ready": bool(binary and pathlib.Path(binary).is_file()),
        "cargo": find_cargo() or "",
        "rustc": find_rustc() or "",
    }


def build_native(
    root: pathlib.Path | str | None = None,
    dry_run: bool = False,
    auto_install_rust: bool = True,
    jobs: int | None = None,
    quiet: bool = False,
) -> dict:
    root = pathlib.Path(root or ROOT).resolve()
    crate = root / "backend_native"
    info = {"ok": False, "built": False, "dry_run": dry_run, "error": "", "log": ""}
    if not (crate / "Cargo.toml").is_file():
        info["error"] = f"Cargo.toml not found in {crate}"
        return info
    cargo = find_cargo()
    if not cargo or not find_rustc():
        if auto_install_rust:
            ok = install_rust(dry_run=dry_run)
            if not ok and not dry_run:
                info["error"] = "Rust toolchain not found and auto-install failed (install from https://rustup.rs/)"
                return info
            cargo = find_cargo() or cargo
        else:
            info["error"] = "Rust toolchain (cargo/rustc) not found; run install.py (auto-installs Rust) or pass --auto-install-rust"
            return info
    ensure_build_tools(dry_run=dry_run)
    env = cargo_env()
    if jobs:
        env["CARGO_BUILD_JOBS"] = str(jobs)
    cmd = [cargo or "cargo", "build", "--release"]
    print(f"  Building native backend: {' '.join(cmd)} (cwd={crate})", flush=True)
    if dry_run:
        print("  $ " + " ".join(cmd))
        info["ok"] = True
        info["dry_run"] = True
        info["cargo"] = cargo or ""
        return info
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=str(crate), env=env, capture_output=True, text=True, timeout=1800)
    except Exception as exc:
        info["error"] = f"cargo build failed to start: {exc}"
        return info
    info["log"] = (proc.stdout or "") + (proc.stderr or "")
    info["seconds"] = round(time.time() - t0, 2)
    if proc.returncode != 0:
        tail = "\n".join((info["log"] or "").splitlines()[-25:])
        info["error"] = f"cargo build --release failed (exit {proc.returncode}):\n{tail}"
        print(info["error"])
        return info
    if not quiet and info["log"]:
        # 只打印 cargo 关键行，避免刷屏
        for line in info["log"].splitlines():
            if line.startswith(("warning:", "error", "Finished", "Compiling shuangji")):
                print("  " + line)
    copied = install_artifacts_to_bin(root, dry_run=False)
    info["bin_dir"] = copied.get("bin_dir")
    info["lib"] = copied.get("lib") or ""
    info["binary"] = copied.get("binary") or ""
    info["lib_ready"] = bool(copied.get("lib") and pathlib.Path(copied["lib"]).is_file())
    info["binary_ready"] = bool(copied.get("binary") and pathlib.Path(copied["binary"]).is_file())
    info["ok"] = info["lib_ready"]
    if not info["ok"]:
        info["error"] = "cargo build succeeded but native shared library missing in backend_native/bin"
    return info


def ensure_native_built(
    root: pathlib.Path | str | None = None,
    auto_install_rust: bool = False,
    jobs: int | None = None,
    verbose: bool = True,
) -> dict:
    """启动器/服务启动前调用：已有产物直接用；缺失时尝试自动复制或构建（不阻塞/不抛异常）。"""
    root = pathlib.Path(root or ROOT).resolve()
    art = native_artifacts(root)
    if art["lib_ready"] and art["binary_ready"]:
        return {"ok": True, "built": False, "already": True, **art, "error": ""}
    src = _src_artifacts(root)
    if src["lib"] or src["binary"]:
        install_artifacts_to_bin(root, dry_run=False)
        art = native_artifacts(root)
        if art["lib_ready"] and art["binary_ready"]:
            return {"ok": True, "built": False, "already": True, **art, "error": ""}
    if find_cargo():
        if verbose:
            print("  Native backend library missing; building native backend automatically ...")
        res = build_native(root, dry_run=False, auto_install_rust=auto_install_rust, jobs=jobs, quiet=not verbose)
        art = native_artifacts(root)
        res.update({k: art[k] for k in ("lib", "binary", "lib_ready", "binary_ready", "crate_dir", "bin_dir")})
        return res
    return {
        "ok": False,
        "built": False,
        "error": "Rust toolchain (cargo) not found; run install.py to auto-install Rust prerequisites",
        **art,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Shuangji native backend setup helper")
    ap.add_argument("--status", action="store_true", help="Print prerequisites and native artifact paths as JSON")
    ap.add_argument("--build", action="store_true", help="Build native backend (cargo build --release) and install artifacts")
    ap.add_argument("--dry-run", action="store_true", help="Print commands without executing")
    ap.add_argument("--no-auto-install-rust", action="store_true", help="Do not auto-install Rust when missing")
    ap.add_argument("--jobs", type=int, default=None, help="CARGO_BUILD_JOBS")
    args = ap.parse_args(argv)
    if args.build:
        res = build_native(ROOT, dry_run=args.dry_run, auto_install_rust=not args.no_auto_install_rust, jobs=args.jobs)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 1
    print(json.dumps({"tool_versions": tool_versions(), "artifacts": native_artifacts(ROOT)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
