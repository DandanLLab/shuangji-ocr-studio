"""霜迹 OCR 工坊 · Python 运行时根目录定位与已安装检测（不安装、不复制，只检测并复用）。"""
from __future__ import annotations
import json
import os
import pathlib
import subprocess
from typing import Any, Dict, List, Optional, Tuple

PACKAGE_VERSION = "1.1.0"


def _registry_paths() -> List[pathlib.Path]:
    home = pathlib.Path.home()
    return [home / ".shuangji-ocr" / "runtime.json", home / ".config" / "shuangji-ocr" / "runtime.json"]


def is_runtime_root(p: Any) -> bool:
    if not p:
        return False
    try:
        d = pathlib.Path(p).expanduser().resolve()
    except Exception:
        return False
    return (
        (d / "api" / "shuangji_bridge.mjs").is_file()
        and (d / "web" / "app.js").is_file()
        and (d / "tools" / "headless_app.mjs").is_file()
        and (
            (d / "web" / "big_model_data.bin.gz").is_file()
            or (d / "web" / "big_model_data_fallback.js").is_file()
            or (d / "model" / "big_model.json").is_file()
        )
    )


def bundled_runtime_root() -> Optional[pathlib.Path]:
    """pip 完整 wheel 内置的运行时目录（shuangji_ocr/_runtime_bundle）。"""
    d = pathlib.Path(__file__).resolve().parent / "_runtime_bundle"
    return d.resolve() if is_runtime_root(d) else None


def _installed_config_root() -> Optional[pathlib.Path]:
    try:
        from . import _install_config  # type: ignore
        r = getattr(_install_config, "RUNTIME_ROOT", None)
        if r and is_runtime_root(r):
            return pathlib.Path(r).resolve()
    except Exception:
        pass
    return None


def read_runtime_registry() -> Optional[Dict[str, Any]]:
    for f in _registry_paths():
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            root = j.get("root")
            if root and is_runtime_root(root):
                return {"root": str(pathlib.Path(root).resolve()), "file": str(f), "raw": j}
        except Exception:
            continue
    return None


def register_runtime_root(root: Any = None) -> Dict[str, Any]:
    """登记已有运行时目录到共享登记文件（与 npm 共用，供其它安装复用、避免重复安装）。"""
    if root is None:
        hit = find_runtime_root()
        root = hit[0] if hit else None
    if not root or not is_runtime_root(root):
        return {"ok": False, "error": "不是有效的霜迹运行时目录：%s" % (root,)}
    p = pathlib.Path(root).resolve()
    payload = {
        "package": "shuangji-ocr-studio", "version": PACKAGE_VERSION,
        "root": str(p), "updatedAt": __import__("datetime").datetime.utcnow().isoformat() + "Z",
    }
    last_err = None
    for f in _registry_paths():
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "root": str(p), "file": str(f)}
        except Exception as e:
            last_err = e
    return {"ok": False, "root": str(p), "error": "无法写入运行时登记文件：%s" % last_err}


def _npm_global_dirs() -> List[pathlib.Path]:
    out: List[pathlib.Path] = []
    npm = os.environ.get("SHUANGJI_NPM", "npm")
    try:
        r = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout.strip():
            out.append(pathlib.Path(r.stdout.strip()))
    except Exception:
        pass
    home = pathlib.Path.home()
    out += [home / ".npm-global" / "lib" / "node_modules", pathlib.Path("/usr/local/lib/node_modules"), pathlib.Path("/usr/lib/node_modules")]
    return out


def find_runtime_root() -> Tuple[Optional[pathlib.Path], str]:
    """按顺序查找运行时根目录，返回 (path, source)；找不到返回 (None, '')。"""
    # 1) 环境变量
    env = os.environ.get("SHUANGJI_ROOT")
    if env and is_runtime_root(env):
        return pathlib.Path(env).expanduser().resolve(), "env.SHUANGJI_ROOT"
    # 2) 本包所在目录的上一级（仓库源码 / npm 包内含 shuangji_ocr/）
    pkg_parent = pathlib.Path(__file__).resolve().parent.parent
    if is_runtime_root(pkg_parent):
        return pkg_parent, "package"
    # 2.5) pip 完整 wheel 内置运行时（拷到别的机器也能独立运行）
    bundled = bundled_runtime_root()
    if bundled is not None:
        return bundled, "bundled"
    # 3) pip 构建时写入的源码根（同一台机器上 pip install . 后可直接用）
    ir = _installed_config_root()
    if ir:
        return ir, "pip-install-config"
    # 4) 共享登记文件（npm/Python 共用，避免重复安装）
    reg = read_runtime_registry()
    if reg:
        return pathlib.Path(reg["root"]), "registry:" + reg["file"]
    # 5) 当前目录及祖先（含 node_modules/shuangji-ocr-studio）
    cur = pathlib.Path.cwd().resolve()
    for _ in range(10):
        if is_runtime_root(cur):
            return cur, "cwd"
        for name in ("shuangji-ocr-studio", "shuangji-ocr"):
            cand = cur / "node_modules" / name
            if is_runtime_root(cand):
                return cand.resolve(), "node_modules"
        up = cur.parent
        if up == cur:
            break
        cur = up
    # 6) 全局 npm 安装（npm install -g 的库内含运行时）
    for g in _npm_global_dirs():
        cand = g / "shuangji-ocr-studio"
        if is_runtime_root(cand):
            return cand.resolve(), "global-npm"
    return None, ""


def data_paths(create: bool = False) -> Dict[str, Any]:
    """安装库模式的用户训练/数据目录（与 JS dataPaths() 一致）：
    <SHUANGJI_DATA_DIR 或 ~/.shuangji-ocr> 下 datasets/（训练数据集）、models/（训练/优化模型）、exports/、cache/。"""
    env = os.environ.get("SHUANGJI_DATA_DIR") or os.environ.get("SHUANGJI_HOME")
    root = pathlib.Path(env).expanduser().resolve() if env else (pathlib.Path.home() / ".shuangji-ocr")
    out = {
        "root": str(root),
        "datasets": str(root / "datasets"),
        "models": str(root / "models"),
        "exports": str(root / "exports"),
        "cache": str(root / "cache"),
        "note": "可用 SHUANGJI_DATA_DIR 指定到项目目录（如 ./shuangji-data）；前端 localStorage/仓库 dataset 与 model 为开发模式目录",
    }
    if create:
        for k in ("root", "datasets", "models", "exports", "cache"):
            try:
                pathlib.Path(out[k]).mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
    return out


def runtime_info() -> Dict[str, Any]:
    root, source = find_runtime_root()
    copies: List[str] = []
    seen = set()

    def add(p: Any) -> None:
        try:
            pp = pathlib.Path(p).resolve()
            if is_runtime_root(pp):
                s = str(pp)
                if s not in seen:
                    seen.add(s); copies.append(s)
        except Exception:
            pass

    add(pathlib.Path(__file__).resolve().parent.parent)
    add(bundled_runtime_root())
    if root:
        add(root)
    cur = pathlib.Path.cwd().resolve()
    for _ in range(10):
        add(cur / "node_modules" / "shuangji-ocr-studio")
        add(cur / "node_modules" / "shuangji-ocr")
        up = cur.parent
        if up == cur:
            break
        cur = up
    for g in _npm_global_dirs():
        add(g / "shuangji-ocr-studio")
    reg = read_runtime_registry()
    if reg:
        add(reg["root"])
    return {
        "package": "shuangji-ocr", "version": PACKAGE_VERSION, "apiVersion": "1.1.0", "engineVersion": "38.3",
        "pythonPackageRoot": str(pathlib.Path(__file__).resolve().parent.parent),
        "root": str(root) if root else "", "source": source, "ok": bool(root),
        "alreadyInstalled": len(copies) > 0, "installedCopies": copies,
        "reuseExisting": True, "dataPaths": data_paths(False),
        "note": "检测到已有安装/运行时直接复用，不重复安装或复制模型与数据；用户数据集/模型放 dataPaths 对应目录",
    }
