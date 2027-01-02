#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build and verify complete Shuangji libraries: pip wheel + npm tarball.

Both packages include the full offline runtime and native backend:
  - backend/ (Python backend + ctypes bridge to Rust cdylib)
  - backend_native/bin/ (libshuangji_backend_native + shuangji-backend-native)
  - api/ web/ model/ tools/ config.json

Usage:
  python3 tools/build_packages.py [--out dist] [--pip-only|--npm-only] [--skip-native-build]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

ROOT_DEFAULT = pathlib.Path(__file__).resolve().parent.parent
LIB_NAMES = ("libshuangji_backend_native.so", "libshuangji_backend_native.dylib", "shuangji_backend_native.dll")
BIN_NAMES = ("shuangji-backend-native", "shuangji-backend-native.exe")


def log(msg: str) -> None:
    print(msg, flush=True)


def run(cmd, cwd=None) -> int:
    log("$ " + " ".join(str(x) for x in cmd))
    return subprocess.run([str(x) for x in cmd], cwd=str(cwd) if cwd else None).returncode


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_native(root: pathlib.Path, skip_build: bool) -> bool:
    bindir = root / "backend_native" / "bin"
    lib = next((bindir / n for n in LIB_NAMES if (bindir / n).is_file()), None)
    binary = next((bindir / n for n in BIN_NAMES if (bindir / n).is_file()), None)
    if lib and binary:
        return True
    if skip_build:
        log("ERROR: native backend missing in %s" % bindir)
        return False
    log("Native backend missing; building with tools/native_setup.py --build ...")
    if run([sys.executable, root / "tools" / "native_setup.py", "--build"], cwd=root) != 0:
        return False
    return any((bindir / n).is_file() for n in LIB_NAMES) and any((bindir / n).is_file() for n in BIN_NAMES)


def _required_rel() -> list:
    return [
        "api/shuangji_bridge.mjs",
        "api/shuangji_native.mjs",
        "api/shuangji_backend_cli.mjs",
        "api/shuangji_index.mjs",
        "web/app.js",
        "model/line_block_context.json",
        "tools/headless_app.mjs",
        "tools/native_setup.py",
        "backend/server.py",
        "backend/native_runtime.py",
        "config.json",
    ]


def _bad_path(rel: str) -> str:
    low = rel.replace("\\", "/")
    if low == "backend/runtime_auth.json" or low.endswith("/backend/runtime_auth.json"):
        return "contains local runtime_auth.json"
    if "__pycache__" in low or low.endswith(".pyc") or low.endswith(".pyo"):
        return "contains python cache"
    if "/backend_native/target/" in low or low.startswith("backend_native/target/"):
        return "contains Rust target cache"
    if "/model/opensource/" in low or low.startswith("model/opensource/"):
        return "contains third_party opensource weights"
    if low.endswith("/model/big_model.json") or low == "model/big_model.json":
        return "contains uncompressed big_model.json"
    if ".bak" in low or ".before" in low:
        return "contains backup file"
    return ""


def verify_wheel(whl: pathlib.Path) -> dict:
    prefix = "shuangji_ocr/_runtime_bundle/"
    with zipfile.ZipFile(whl) as z:
        names = z.namelist()
        sizes = {n: z.getinfo(n).file_size for n in names}
    missing = [r for r in _required_rel() if prefix + r not in names]
    has_lib = any(prefix + "backend_native/bin/" + n in names for n in LIB_NAMES)
    has_bin = any(prefix + "backend_native/bin/" + n in names for n in BIN_NAMES)
    if not has_lib:
        missing.append("backend_native/bin/" + "|".join(LIB_NAMES))
    if not has_bin:
        missing.append("backend_native/bin/" + "|".join(BIN_NAMES))
    if "shuangji_ocr/_install_config.py" not in names:
        missing.append("shuangji_ocr/_install_config.py")
    bad = [(n, _bad_path(n)) for n in names if _bad_path(n)]
    return {
        "file": str(whl), "size": whl.stat().st_size, "sha256": sha256_file(whl),
        "files": len(names), "unpackedSize": sum(sizes.values()),
        "bundleFiles": sum(1 for n in names if n.startswith(prefix)),
        "missing": missing, "bad": bad[:20], "badCount": len(bad),
        "ok": not missing and not bad,
    }


def verify_npm(tgz: pathlib.Path) -> dict:
    prefix = "package/"
    entries = []
    with tarfile.open(tgz, "r:gz") as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            rel = m.name[len(prefix):] if m.name.startswith(prefix) else m.name
            entries.append((rel, m.size, m.mode))
    names = [x[0] for x in entries]
    size_by_name = {x[0]: x[1] for x in entries}
    mode_by_name = {x[0]: x[2] for x in entries}
    missing = [r for r in _required_rel() if r not in names]
    if not any("backend_native/bin/" + n in names for n in LIB_NAMES):
        missing.append("backend_native/bin/" + "|".join(LIB_NAMES))
    if not any("backend_native/bin/" + n in names for n in BIN_NAMES):
        missing.append("backend_native/bin/" + "|".join(BIN_NAMES))
    bad = [(n, _bad_path(n)) for n in names if _bad_path(n)]
    exe_targets = ["backend_native/bin/" + n for n in BIN_NAMES if "backend_native/bin/" + n in mode_by_name]
    exe_targets += [n for n in ("api/shuangji_ocr.mjs", "api/shuangji_backend_cli.mjs", "tools/train_cli.mjs") if n in mode_by_name]
    for n in exe_targets:
        if sys.platform != "win32" and not (mode_by_name.get(n, 0) & 0o111):
            bad.append((n, "entrypoint/binary is not executable in tarball"))
    return {
        "file": str(tgz), "size": tgz.stat().st_size, "sha256": sha256_file(tgz),
        "files": len(entries), "unpackedSize": sum(size_by_name.values()),
        "missing": missing, "bad": bad[:20], "badCount": len(bad),
        "ok": not missing and not bad,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build complete Shuangji pip wheel + npm tarball")
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--out", default="")
    ap.add_argument("--pip-only", action="store_true")
    ap.add_argument("--npm-only", action="store_true")
    ap.add_argument("--skip-native-build", action="store_true")
    args = ap.parse_args(argv)
    root = pathlib.Path(args.root).expanduser().resolve()
    out = pathlib.Path(args.out).expanduser().resolve() if args.out else (root / "dist")
    out.mkdir(parents=True, exist_ok=True)
    do_pip = not args.npm_only
    do_npm = not args.pip_only
    if not ensure_native(root, args.skip_native_build):
        return 1
    result = {"ok": True, "root": str(root), "out": str(out), "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S")}
    manifest = out / "packages_manifest.json"
    if manifest.is_file():
        try:
            old = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        # Partial builds keep the previously verified artifact entry for the untouched package.
        for key in ("pip", "npm"):
            if key in old and not (do_pip if key == "pip" else do_npm):
                prev_file = pathlib.Path(old[key].get("file", ""))
                if prev_file.is_file():
                    result[key] = old[key]
                    log("keep existing %s entry: %s" % (key, prev_file.name))
    if do_pip:
        for old in out.glob("shuangji_ocr-*.whl"):
            old.unlink()
        log("\n[1/2] Building complete Python wheel (bundles runtime + native backend) ...")
        rc = run([sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps", "--no-cache-dir", "-w", str(out), str(root)], cwd=root)
        if rc != 0:
            log("ERROR: pip wheel failed")
            return rc
        wheels = sorted(out.glob("shuangji_ocr-*.whl"))
        if not wheels:
            log("ERROR: wheel not produced")
            return 2
        vr = verify_wheel(wheels[-1])
        result["pip"] = vr
        result["ok"] = result["ok"] and vr["ok"]
    if do_npm:
        for old in out.glob("shuangji-ocr-studio-*.tgz"):
            old.unlink()
        npm = os.environ.get("SHUANGJI_NPM") or shutil.which("npm") or "npm"
        log("\n[2/2] Building complete npm tarball (bundles runtime + native backend) ...")
        rc = run([npm, "pack", "--pack-destination", str(out)], cwd=root)
        if rc != 0:
            log("ERROR: npm pack failed")
            return rc
        tgzs = sorted(out.glob("shuangji-ocr-studio-*.tgz"))
        if not tgzs:
            log("ERROR: npm tarball not produced")
            return 2
        vr = verify_npm(tgzs[-1])
        result["npm"] = vr
        result["ok"] = result["ok"] and vr["ok"]
    result["ok"] = all(result[k].get("ok") for k in ("pip", "npm") if k in result) and any(k in result for k in ("pip", "npm"))
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log("\n=== Package verification ===")
    for key in ("pip", "npm"):
        if key in result:
            v = result[key]
            log("%s: ok=%s file=%s size=%.1f MiB files=%d" % (key, v["ok"], pathlib.Path(v["file"]).name, v["size"] / 1048576.0, v["files"]))
            if v.get("missing"):
                log("  missing: " + ", ".join(v["missing"]))
            if v.get("bad"):
                log("  bad: " + ", ".join("%s (%s)" % x for x in v["bad"][:10]))
    log("manifest: " + str(manifest))
    return 0 if result["ok"] else 1



if __name__ == "__main__":
    sys.exit(main())
