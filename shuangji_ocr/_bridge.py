"""霜迹 OCR 工坊 · Python 访问 Node 持久桥的内部实现（标准库，无线程依赖）。"""
from __future__ import annotations
import base64
import io
import json
import os
import pathlib
import queue
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from ._runtime import find_runtime_root


class ShuangjiError(RuntimeError):
    """桥/引擎通信或参数错误。"""


def repo_root() -> pathlib.Path:
    root, _ = find_runtime_root()
    if root is None:
        raise ShuangjiError(
            "找不到霜迹运行时（api/shuangji_bridge.mjs、web/app.js、tools/headless_app.mjs 与模型资源）："
            "请设置环境变量 SHUANGJI_ROOT 指向霜迹仓库/已安装的 npm 包根目录，"
            "或在霜迹仓库根目录执行 pip install -e . / npm install；已有安装会被检测并复用，不会重复安装。"
        )
    return root


def bridge_script() -> pathlib.Path:
    p = repo_root() / "api" / "shuangji_bridge.mjs"
    if not p.is_file():
        raise ShuangjiError(
            "找不到 Node 桥脚本：%s（请设置 SHUANGJI_ROOT 指向霜迹仓库根目录）" % p
        )
    return p


def find_node(node: Optional[str] = None) -> str:
    return node or os.environ.get("SHUANGJI_NODE") or "node"


def image_to_bytes(image: Any) -> Tuple[bytes, str]:
    """把常见图片输入转成 (bytes, filename_hint)。"""
    if isinstance(image, (bytes, bytearray, memoryview)):
        return bytes(image), "image.png"
    # PIL.Image.Image（不强制依赖 PIL：只 duck typing）
    if hasattr(image, "save") and hasattr(image, "mode") and hasattr(image, "size"):
        buf = io.BytesIO()
        try:
            image.convert("RGBA").save(buf, format="PNG")
        except Exception:
            image.save(buf, format="PNG")
        return buf.getvalue(), "pil_image.png"
    raise TypeError(
        "不支持的图片输入：支持文件路径(str/Path)、bytes、PIL.Image；收到 %r" % type(image)
    )


def encode_image_input(image: Any) -> Any:
    """把图片输入编码为桥可 JSON 化的参数：路径字符串 / {'dataUrl':...} / {'filePath':...} / {'buffer_base64':...}。"""
    if isinstance(image, pathlib.Path):
        return str(image)
    if isinstance(image, str):
        return image
    if isinstance(image, (bytes, bytearray, memoryview)):
        raw, _ = image_to_bytes(image)
        b64 = base64.b64encode(raw).decode("ascii")
        return {"dataUrl": "data:image/png;base64," + b64}
    if hasattr(image, "save") and hasattr(image, "mode") and hasattr(image, "size"):
        raw, _ = image_to_bytes(image)
        b64 = base64.b64encode(raw).decode("ascii")
        return {"dataUrl": "data:image/png;base64," + b64}
    if isinstance(image, dict):
        # 像素对象 {width,height,data} 由上层单独处理；其余（dataUrl/base64/buffer/filePath）原样传给 Node
        return image
    raise TypeError(
        "不支持的图片输入：支持文件路径(str/Path)、bytes、PIL.Image、{'dataUrl':...}、{'base64':...}、{'filePath':...}；收到 %r"
        % type(image)
    )


def is_pixel_dict(image: Any) -> bool:
    return (
        isinstance(image, dict)
        and bool(image.get("width"))
        and bool(image.get("height"))
        and ("data" in image or "rgba" in image or "rgba_base64" in image)
    )


def pixel_params(width: int, height: int, rgba: Any, options: Optional[dict] = None) -> dict:
    if isinstance(rgba, str):
        b64 = rgba
    else:
        raw = bytes(rgba)
        if len(raw) < int(width) * int(height) * 4:
            raise ValueError(
                "RGBA 像素数据长度不足：需要 width*height*4=%d，收到 %d"
                % (int(width) * int(height) * 4, len(raw))
            )
        b64 = base64.b64encode(raw).decode("ascii")
    return {
        "width": int(width),
        "height": int(height),
        "rgba_base64": b64,
        "options": options or {},
    }


class NodeBridge:
    """启动并管理 `node api/shuangji_bridge.mjs`，按行 JSON 同步调用。"""

    def __init__(self, quant: str = "raw", node: Optional[str] = None, startup_timeout: float = 30.0,
                 backend_url: Optional[str] = None, backend_key: Optional[str] = None,
                 backend_accel: Optional[bool] = None, line_block_context: Optional[bool] = None):
        self.quant = quant or "raw"
        self.node = find_node(node)
        self._lock = threading.Lock()
        self._pending: Dict[int, "queue.Queue[dict]"] = {}
        self._seq = 0
        self._closed = False
        self._reader_error: Optional[str] = None
        self._ready = threading.Event()
        cmd = [self.node, str(bridge_script()), "--quant", self.quant]
        if backend_url:
            cmd += ["--backend-url", str(backend_url)]
        if backend_accel is not None:
            cmd += ["--backend-accel", "1" if backend_accel else "0"]
        if line_block_context is not None:
            cmd += ["--line-block-context", "1" if line_block_context else "0"]
        env = os.environ.copy()
        if backend_key:
            env["SHUANGJI_BACKEND_KEY"] = str(backend_key)
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                cwd=str(repo_root()),
                env=env,
            )
        except FileNotFoundError as e:
            raise ShuangjiError(
                "找不到 Node.js（%s）：霜迹 Python 库通过 Node 引擎运行，需要 Node.js ≥ 18；可用 SHUANGJI_NODE 指定路径"
                % self.node
            ) from e
        self._reader = threading.Thread(target=self._read_loop, name="shuangji-bridge-reader", daemon=True)
        self._reader.start()
        if not self._ready.wait(startup_timeout):
            self.close()
            raise ShuangjiError("霜迹 Node 桥启动超时（%.0fs）" % startup_timeout)
        if self._reader_error:
            self.close()
            raise ShuangjiError(self._reader_error)

    def _read_loop(self) -> None:
        assert self._proc.stdout is not None
        try:
            for line in self._proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("event") == "ready":
                    self._ready.set()
                    continue
                rid = obj.get("id")
                q = self._pending.pop(rid, None) if rid is not None else None
                if q is not None:
                    q.put(obj)
        except Exception as e:  # pragma: no cover
            self._reader_error = "Node 桥读取线程异常：%s" % e
        finally:
            self._ready.set()
            err = self._reader_error or ("Node 桥进程已退出（code=%s）" % self._proc.poll())
            self._reader_error = self._reader_error or err
            for rid, q in list(self._pending.items()):
                self._pending.pop(rid, None)
                q.put({"id": rid, "ok": False, "error": err})

    def alive(self) -> bool:
        return (not self._closed) and self._proc.poll() is None

    def request(self, api: str, method: str, params: Any = None, timeout: float = 300.0) -> Any:
        if self._closed:
            raise ShuangjiError("连接已关闭")
        if not self.alive():
            raise ShuangjiError(self._reader_error or "Node 桥进程已退出")
        q: "queue.Queue[dict]" = queue.Queue(maxsize=1)
        with self._lock:
            self._seq += 1
            rid = self._seq
            self._pending[rid] = q
            msg = {"id": rid, "api": api, "method": method, "params": [] if params is None else params}
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
            except Exception as e:
                self._pending.pop(rid, None)
                raise ShuangjiError("写入 Node 桥失败：%s" % e) from e
        try:
            resp = q.get(timeout=timeout)
        except queue.Empty:
            with self._lock:
                self._pending.pop(rid, None)
            raise ShuangjiError("调用超时（%.0fs）：%s.%s" % (timeout, api, method))
        if not resp.get("ok"):
            raise ShuangjiError(str(resp.get("error") or "未知错误"))
        return resp.get("result")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
        except Exception:
            pass
        try:
            self._proc.wait(timeout=2)
        except Exception:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=1)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        for rid, q in list(self._pending.items()):
            self._pending.pop(rid, None)
            try:
                q.put({"id": rid, "ok": False, "error": "连接已关闭"})
            except Exception:
                pass

    def __del__(self):  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass
