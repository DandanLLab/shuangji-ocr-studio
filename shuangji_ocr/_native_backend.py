"""霜迹 OCR 工坊 · Python 侧原生后端启动与探测（纯标准库）。

pip 安装的完整 wheel 内含 api/web/model/tools/backend/backend_native；
本模块在首次需要原生加速时启动本机后端：
  - 首选 Python 后端 backend/server.py，经 ctypes 进程内加载 libshuangji_backend_native；
  - 无 Python 服务脚本时回退到原生独立服务二进制 shuangji-backend-native。
仅监听 127.0.0.1，临时 API Key 只存在子进程内存与环境变量中。
"""
from __future__ import annotations

import json
import os
import pathlib
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from typing import Any, Dict, Optional

LIB_NAMES = ("libshuangji_backend_native.so", "libshuangji_backend_native.dylib", "shuangji_backend_native.dll")
BIN_NAMES = ("shuangji-backend-native", "shuangji-backend-native.exe")


def _first_file(paths) -> str:
    for p in paths:
        try:
            if p and pathlib.Path(p).is_file():
                return str(pathlib.Path(p))
        except Exception:
            pass
    return ""


def _runtime_root(root: Optional[str] = None) -> str:
    if root:
        return str(pathlib.Path(root).expanduser().resolve())
    from ._runtime import find_runtime_root
    hit, _source = find_runtime_root()
    return str(hit) if hit else ""


def native_backend_info(root: Optional[str] = None) -> Dict[str, Any]:
    base = _runtime_root(root)
    if not base:
        return {"ok": False, "root": "", "error": "找不到霜迹运行时目录（请设置 SHUANGJI_ROOT 或安装完整包）"}
    lib = _first_file([
        os.environ.get("SHUANGJI_NATIVE_LIB", ""),
        *[pathlib.Path(base) / "backend_native" / "bin" / n for n in LIB_NAMES],
        *[pathlib.Path(base) / "backend_native" / "target" / "release" / n for n in LIB_NAMES[:2]],
    ])
    binary = _first_file([pathlib.Path(base) / "backend_native" / "bin" / n for n in BIN_NAMES])
    server = _first_file([pathlib.Path(base) / "backend" / "server.py"])
    runtime = _first_file([pathlib.Path(base) / "backend" / "native_runtime.py"])
    config = _first_file([pathlib.Path(base) / "config.json"])
    ok = bool((lib or binary) and (server or binary))
    return {
        "ok": ok, "root": base, "library": lib, "binary": binary,
        "pythonServer": server, "nativeRuntime": runtime, "config": config,
        "platform": sys.platform + "-" + os.uname().machine if hasattr(os, "uname") else sys.platform,
        "engine": "python-ctypes-native-lib" if (lib and server) else ("native-standalone" if binary else ""),
        "error": "" if ok else "未找到原生库或原生服务二进制（backend_native/bin/）",
    }


def _free_port(host: str = "127.0.0.1") -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, 0))
        return int(s.getsockname()[1])
    finally:
        try:
            s.close()
        except Exception:
            pass


class NativeBackendHandle:
    def __init__(self, proc: subprocess.Popen, url: str, key: str, engine: str, info: Dict[str, Any], logs: deque):
        self.proc = proc
        self.url = url
        self.key = key
        self.engine = engine
        self.root = info.get("root", "")
        self.library = info.get("library", "")
        self.binary = info.get("binary", "")
        self.pid = proc.pid
        self.health: Dict[str, Any] = {}
        self._logs = logs
        self._stopped = False

    def logs(self):
        return list(self._logs)

    def info(self):
        return native_backend_info(self.root)

    def stop(self):
        if self._stopped:
            return
        self._stopped = True
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=1.5)
                except Exception:
                    self.proc.kill()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop()


def _read_logs(stream, logs: deque):
    try:
        for line in iter(stream.readline, ""):
            line = line.strip()
            if line:
                logs.append(line)
    except Exception:
        pass


def _health_ok(engine: str, payload: Any) -> bool:
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        return False
    if engine == "python":
        nb = payload.get("native_backend") or {}
        return bool(nb.get("available") is True)
    return bool(
        "native" in str(payload.get("service", ""))
        or payload.get("runtime") == "native"
        or payload.get("model_loaded") is True
        or payload.get("engine") == "native-rust-sjrp-v1"
    )


def _fetch_health(url: str, key: str, timeout: float = 1.5) -> Any:
    headers = {"Accept": "application/json"}
    if key:
        headers["X-API-Key"] = key
    try:
        req = urllib.request.Request(url.rstrip("/") + "/api/health", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status != 200:
                return None
            return json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def start_native_backend(root: Optional[str] = None, host: str = "127.0.0.1", port: int = 0,
                         provider: Optional[str] = None, key: Optional[str] = None,
                         engine: str = "auto", no_auth: bool = False,
                         timeout: float = 30.0, no_native: bool = False) -> NativeBackendHandle:
    info = native_backend_info(root)
    if not info.get("root"):
        raise RuntimeError(info.get("error") or "找不到运行时目录")
    if port in (0, None):
        port = _free_port(host)
    chosen_key = "" if no_auth else str(key or os.environ.get("SHUANGJI_BACKEND_KEY") or secrets.token_urlsafe(24))
    prov = str(provider or os.environ.get("SHUANGJI_ACCEL_PROVIDER") or "auto")
    eng = str(engine or "auto")
    if eng == "auto":
        eng = "python" if info.get("pythonServer") else "native"
    if eng == "python" and not info.get("pythonServer"):
        if info.get("binary"):
            eng = "native"
        else:
            raise RuntimeError("未找到 backend/server.py：" + str(info.get("root")))
    if eng == "native" and not info.get("binary"):
        raise RuntimeError(
            "未找到原生服务二进制 backend_native/bin/shuangji-backend-native（当前平台 %s；"
            "请先在源码仓库运行 python3 install.py --native-only 构建）" % info.get("platform")
        )
    env = dict(os.environ)
    env["SHUANGJI_ROOT"] = str(info["root"])
    env["SHUANGJI_NATIVE_BACKEND"] = "0" if no_native else "1"
    env["SHUANGJI_ACCEL_PROVIDER"] = prov
    if chosen_key:
        env["SHUANGJI_API_KEY"] = chosen_key
    else:
        env.pop("SHUANGJI_API_KEY", None)
    if no_auth:
        env["SHUANGJI_AUTH_DISABLED"] = "1"
    else:
        env.pop("SHUANGJI_AUTH_DISABLED", None)

    if eng == "python":
        cmd = [sys.executable, str(info["pythonServer"]), "--host", host, "--port", str(port)]
        if no_auth:
            cmd.append("--no-auth")
        else:
            cmd += ["--api-key", chosen_key]
    else:
        binary = str(info["binary"])
        try:
            if os.name != "nt" and not os.access(binary, os.X_OK):
                os.chmod(binary, 0o755)
        except Exception:
            pass
        cmd = [binary, "--host", host, "--port", str(port), "--root", str(info["root"]), "--provider", prov]
        if not no_auth and chosen_key:
            cmd += ["--api-key", chosen_key]

    logs: deque = deque(maxlen=80)
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(info["root"]),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("无法启动后端（找不到可执行文件）：%s" % exc) from exc
    for stream in (proc.stdout, proc.stderr):
        if stream is not None:
            threading.Thread(target=_read_logs, args=(stream, logs), daemon=True).start()

    url = "http://%s:%d" % (host, port)
    deadline = time.time() + float(timeout)
    health = None
    while time.time() < deadline:
        rc = proc.poll()
        if rc is not None:
            raise RuntimeError("原生后端提前退出（code=%s）：%s" % (rc, " | ".join(list(logs)[-6:])))
        health = _fetch_health(url, chosen_key, timeout=min(1.5, max(0.3, deadline - time.time())))
        if _health_ok(eng, health):
            break
        time.sleep(0.16)
    if not _health_ok(eng, health):
        try:
            proc.terminate()
            proc.wait(timeout=1.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        detail = " | ".join(list(logs)[-8:])
        if isinstance(health, dict) and eng == "python":
            nb = health.get("native_backend") or {}
            if nb.get("error"):
                detail = "native_backend.error=%s; %s" % (nb.get("error"), detail)
        raise RuntimeError("原生后端启动未就绪（engine=%s, %.0fs）：%s" % (eng, timeout, detail or "no output"))

    handle = NativeBackendHandle(proc, url, chosen_key, eng, info, logs)
    handle.health = health if isinstance(health, dict) else {}
    return handle
