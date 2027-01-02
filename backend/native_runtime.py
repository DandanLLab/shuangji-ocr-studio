#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹 OCR 工坊 · 现有 Python 后端与原生库（Rust cdylib）的桥接层。

现有 `backend/server.py` 或任何 Python 后端都可以通过本模块直接加载
`libshuangji_backend_native.so`，用 `shuangji_native_call` 统一转发原生路由：
  /api/health、/api/state、/api/load_models、/api/providers、
  /api/native_accel/status、/api/native_accel/providers、/api/native_accel/score、
  /api/model_file_predict、/api/predict_multi、/api/predict_batch、
  /api/feature_predict_batch（前端特征批量原生打分）、/api/context/*（整行/整块上下文编码与候选重排）

桥接层只做 JSON 编解码和 ctypes 调用，推理/打分全部在原生库里完成，不经过 Python 解释层。
"""
from __future__ import annotations

import ctypes
import json
import os
import pathlib
import threading
from typing import Any, Optional

ROOT = pathlib.Path(__file__).resolve().parent.parent

_LIB_NAMES = (
    "libshuangji_backend_native.so",
    "libshuangji_backend_native.dylib",
    "shuangji_backend_native.dll",
)

_CACHE_LOCK = threading.Lock()
_SINGLETON: Optional["NativeRuntime"] = None
_SINGLETON_ERROR: str = ""


def _candidate_libs(root: pathlib.Path | None = None) -> list[pathlib.Path]:
    base = pathlib.Path(root or os.environ.get("SHUANGJI_ROOT") or ROOT).resolve()
    env_lib = os.environ.get("SHUANGJI_NATIVE_LIB", "").strip()
    out: list[pathlib.Path] = []
    if env_lib:
        out.append(pathlib.Path(env_lib))
    for sub in (
        base / "backend_native" / "bin",
        base / "backend_native" / "target" / "release",
        base / "backend_native" / "target" / "debug",
    ):
        for name in _LIB_NAMES:
            out.append(sub / name)
    seen: set[str] = set()
    unique: list[pathlib.Path] = []
    for p in out:
        k = str(p)
        if k not in seen:
            seen.add(k)
            unique.append(p)
    return unique


def find_native_lib(root: pathlib.Path | None = None) -> Optional[pathlib.Path]:
    for p in _candidate_libs(root):
        if p.is_file():
            return p
    return None


class NativeRuntime:
    """一个已加载的原生库句柄（持有解压后的运行时大模型，可被多线程复用）。"""

    def __init__(self, handle: int, lib: ctypes.CDLL, lib_path: pathlib.Path):
        self._handle = ctypes.c_void_p(handle)
        self._lib = lib
        self.lib_path = str(lib_path)
        self._lock = threading.RLock()
        self._closed = False

    def _read_and_free(self, ptr: Any) -> str:
        if not ptr:
            return ""
        try:
            return ctypes.string_at(ptr).decode("utf-8", errors="replace")
        finally:
            try:
                self._lib.shuangji_native_free_string(ptr)
            except Exception:
                pass

    def last_error(self) -> str:
        try:
            return self._read_and_free(self._lib.shuangji_native_last_error())
        except Exception:
            return ""

    def call(self, endpoint: str, method: str = "GET", body: Optional[dict] = None) -> dict:
        """转发到原生库的统一路由分发器，返回原生 JSON 响应体（失败抛 RuntimeError）。"""
        if self._closed:
            raise RuntimeError("native runtime 已关闭")
        payload = "" if body is None else json.dumps(body, ensure_ascii=False)
        with self._lock:
            raw_ptr = self._lib.shuangji_native_call(
                self._handle,
                str(method).encode("utf-8"),
                str(endpoint).encode("utf-8"),
                payload.encode("utf-8") if payload else None,
            )
            raw = self._read_and_free(raw_ptr) or "{}"
        try:
            env = json.loads(raw)
        except Exception as exc:
            raise RuntimeError(f"原生库返回非 JSON：{raw[:200]}") from exc
        if not env.get("ok"):
            status = env.get("status", 500)
            raise RuntimeError(f"native {status}: {env.get('error') or raw[:200]}")
        return env.get("body") if isinstance(env.get("body"), dict) else env

    def get(self, endpoint: str) -> dict:
        return self.call(endpoint, "GET")

    def post(self, endpoint: str, body: Optional[dict] = None) -> dict:
        return self.call(endpoint, "POST", body or {})

    def close(self) -> None:
        if self._closed:
            return
        with self._lock:
            try:
                self._lib.shuangji_native_destroy(self._handle)
            finally:
                self._closed = True
                self._handle = ctypes.c_void_p(0)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def _load_lib(path: pathlib.Path) -> ctypes.CDLL:
    lib = ctypes.CDLL(str(path))
    lib.shuangji_native_version.restype = ctypes.c_char_p
    lib.shuangji_native_version.argtypes = []
    lib.shuangji_native_create.restype = ctypes.c_void_p
    lib.shuangji_native_create.argtypes = [ctypes.c_char_p]
    lib.shuangji_native_destroy.restype = None
    lib.shuangji_native_destroy.argtypes = [ctypes.c_void_p]
    lib.shuangji_native_call.restype = ctypes.c_void_p
    lib.shuangji_native_call.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.shuangji_native_last_error.restype = ctypes.c_void_p
    lib.shuangji_native_last_error.argtypes = []
    lib.shuangji_native_free_string.restype = None
    lib.shuangji_native_free_string.argtypes = [ctypes.c_void_p]
    return lib


def create_native_runtime(
    root: pathlib.Path | str | None = None,
    model: pathlib.Path | str | None = None,
    provider: str | None = None,
    plugin: str | None = None,
    api_key: str | None = None,
) -> NativeRuntime:
    """创建独立原生库句柄；找不到库或加载失败时抛出 RuntimeError。"""
    base = pathlib.Path(root or os.environ.get("SHUANGJI_ROOT") or ROOT).resolve()
    lib_path = find_native_lib(base)
    if not lib_path:
        raise RuntimeError(
            "未找到原生库 " + "/".join(_LIB_NAMES) + "；请先运行 install.py / start.py 构建 native 后端"
        )
    lib = _load_lib(lib_path)
    cfg: dict[str, Any] = {"root": str(base)}
    if model:
        cfg["model"] = str(model)
    if provider:
        cfg["provider"] = provider
    if plugin:
        cfg["plugin"] = plugin
    if api_key:
        cfg["api_key"] = api_key
    payload = json.dumps(cfg, ensure_ascii=False).encode("utf-8")
    handle = lib.shuangji_native_create(payload)
    if not handle:
        # 用临时 NativeRuntime 读 last_error
        tmp = NativeRuntime.__new__(NativeRuntime)
        tmp._lib = lib
        tmp._handle = ctypes.c_void_p(0)
        tmp._closed = False
        msg = tmp.last_error()
        raise RuntimeError(f"原生库加载失败：{msg or '未知错误'}")
    return NativeRuntime(handle, lib, lib_path)


def native_backend_enabled() -> bool:
    """是否启用现有后端联动原生库：环境变量优先，其次 config.json backend.native.enabled（默认 true）。"""
    env = os.environ.get("SHUANGJI_NATIVE_BACKEND", "").strip().lower()
    if env in ("0", "false", "no", "off", "disable", "disabled"):
        return False
    if env in ("1", "true", "yes", "on", "enable", "enabled"):
        return True
    try:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        native = (cfg.get("backend") or {}).get("native") or {}
        return bool(native.get("enabled", True))
    except Exception:
        return True


def get_native_runtime(force: bool = False) -> Optional[NativeRuntime]:
    """进程内单例句柄；未启用或不可用时返回 None，不抛异常。"""
    global _SINGLETON, _SINGLETON_ERROR
    if not native_backend_enabled():
        _SINGLETON_ERROR = "disabled by config/env"
        return None
    with _CACHE_LOCK:
        if _SINGLETON is not None and not force:
            return _SINGLETON
        if _SINGLETON is not None and force:
            try:
                _SINGLETON.close()
            except Exception:
                pass
            _SINGLETON = None
        try:
            cfg = {}
            try:
                cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
            except Exception:
                pass
            native = (cfg.get("backend") or {}).get("native") or {}
            provider = os.environ.get("SHUANGJI_ACCEL_PROVIDER") or native.get("provider") or "auto"
            plugin = os.environ.get("SHUANGJI_ACCEL_LIB") or native.get("plugin") or None
            model = os.environ.get("SHUANGJI_NATIVE_MODEL") or native.get("model") or None
            _SINGLETON = create_native_runtime(
                root=ROOT, model=model, provider=provider, plugin=plugin, api_key=None
            )
            _SINGLETON_ERROR = ""
            return _SINGLETON
        except Exception as exc:
            _SINGLETON_ERROR = str(exc)
            return None


def native_runtime_error() -> str:
    return _SINGLETON_ERROR


def native_runtime_info() -> dict:
    lib_path = find_native_lib(ROOT)
    return {
        "enabled": native_backend_enabled(),
        "available": _SINGLETON is not None,
        "lib": str(lib_path) if lib_path else "",
        "error": _SINGLETON_ERROR,
    }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="霜迹原生库桥接自检")
    ap.add_argument("--endpoint", default="/api/health")
    ap.add_argument("--method", default="GET")
    ap.add_argument("--body", default="")
    ap.add_argument("--create", action="store_true", help="只创建独立句柄并打印版本/健康信息")
    a = ap.parse_args()
    lib_path = find_native_lib()
    if not lib_path:
        print(json.dumps({"ok": False, "error": "native library not found", "searched": [str(p) for p in _candidate_libs()]}, ensure_ascii=False))
        raise SystemExit(1)
    if a.create:
        rt = create_native_runtime()
        v = ctypes.CDLL(str(lib_path)).shuangji_native_version
        v.restype = ctypes.c_char_p
        out = {"ok": True, "lib": str(lib_path), "version": v().decode("utf-8", errors="replace"), "health": rt.get("/api/health")}
        rt.close()
    else:
        rt = get_native_runtime()
        if not rt:
            print(json.dumps({"ok": False, "error": native_runtime_error(), "info": native_runtime_info()}, ensure_ascii=False))
            raise SystemExit(1)
        body = json.loads(a.body) if a.body.strip() else None
        out = rt.call(a.endpoint, a.method, body)
    print(json.dumps(out, ensure_ascii=False, indent=1))
