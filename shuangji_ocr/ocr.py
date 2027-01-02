"""霜迹 OCR 工坊 · 轻量 Python 推理 API（只有推理，不含教师/数据集/训练/模型管理）。"""
from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ._bridge import (
    NodeBridge,
    ShuangjiError,
    encode_image_input,
    is_pixel_dict,
    pixel_params,
)


def _merge_opts(options: Optional[dict], kwargs: dict) -> dict:
    out: dict = {}
    if options:
        out.update(options)
    if kwargs:
        out.update(kwargs)
    return out


class ShuangjiOCR:
    """霜迹 OCR 轻量推理库（Python）。

    与前端/Node 轻量 API 同一套引擎、同一套参数；只有推理能力：
      status / capabilities / recognize / recognize_file / recognize_pixels / recognize_batch

    参数（构造）：
      quant='raw'        量化档位：raw（默认绝对保真）或 pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20
      timeout=300        单次调用超时（秒）
      node=None          Node 可执行文件（默认 node，或环境变量 SHUANGJI_NODE）
      default_options    默认识别参数，如 {'threshold': 128, 'simThreshold': 0.62}
      backend_url=None   可选后端地址（如 http://127.0.0.1:8787）；传入后默认启用后端原生特征加速（失败自动回退本地）
      backend_key=None   后端 API Key（也读取环境变量 SHUANGJI_BACKEND_KEY）
      backend_accel=None 是否启用原生加速（None=按 backend_url 自动；False=只连接不加速）
      line_block_context=None 是否启用后端整行/整块上下文重排（默认 False）
      native_backend=False 自动启动本机原生后端（Python 后端 + ctypes 原生库）并启用原生加速
      native_provider=None 原生加速设备 auto/cpu/gpu/npu（native_backend=True 时可用）
    识别参数（recognize 的 options 或关键字参数）：
      threshold 0..255 / denoise 0..8 / sliceCount 0..12 / simThreshold 0.35..0.90 / maxArea 4..200
      cleanTraj / cleanIsolated / skipClean / keepGlyph（bool）

    依赖：Python 3.8+、Node.js ≥ 18；模型与数据在霜迹仓库内（设置 SHUANGJI_ROOT 可指向仓库根目录）。
    惰性启动：首次调用时启动 Node 桥并加载引擎（约 6 秒），之后同一实例复用。
    """

    engine_version = "38.3"
    api_version = "1.1.0"
    tier = "light"

    def __init__(
        self,
        quant: str = "raw",
        timeout: float = 300.0,
        node: Optional[str] = None,
        default_options: Optional[dict] = None,
        backend_url: Optional[str] = None,
        backend_key: Optional[str] = None,
        backend_accel: Optional[bool] = None,
        line_block_context: Optional[bool] = None,
        native_backend: bool = False,
        native_provider: Optional[str] = None,
        **_: Any,
    ):
        self.quant = quant or "raw"
        self.timeout = float(timeout)
        self.node = node
        self.default_options = dict(default_options or {})
        self.backend_url = backend_url
        self.backend_key = backend_key
        self.backend_accel = backend_accel
        self.line_block_context = line_block_context
        self.native_backend = bool(native_backend)
        self.native_provider = native_provider
        self._native_handle = None
        self._bridge: Optional[NodeBridge] = None

    # ---- 生命周期 ----
    def _prepare_backend(self) -> None:
        """native_backend=True 且未显式给 backend_url 时，自动启动本机原生后端。"""
        if self._native_handle is not None:
            return
        if not self.native_backend or self.backend_url:
            return
        from ._native_backend import start_native_backend
        handle = start_native_backend(provider=self.native_provider)
        self._native_handle = handle
        self.backend_url = handle.url
        self.backend_key = handle.key
        if self.backend_accel is None:
            self.backend_accel = True
        if self.line_block_context is None:
            self.line_block_context = True

    def _new_bridge(self) -> NodeBridge:
        return NodeBridge(
            quant=self.quant, node=self.node,
            backend_url=self.backend_url, backend_key=self.backend_key,
            backend_accel=self.backend_accel, line_block_context=self.line_block_context,
        )

    def _api(self) -> NodeBridge:
        if self._bridge is None:
            self._prepare_backend()
            self._bridge = self._new_bridge()
            if self.default_options:
                # 轻量引擎通过上层 defaultOptions 传参：走 status 前的 setParams 不可用（轻量无 setParams），
                # 因此默认参数在每次 recognize 时由 Python 端合并。
                pass
        return self._bridge

    def close(self) -> None:
        if self._bridge is not None:
            try:
                self._bridge.close()
            finally:
                self._bridge = None
        if self._native_handle is not None:
            try:
                self._native_handle.stop()
            finally:
                self._native_handle = None

    def __enter__(self) -> "ShuangjiOCR":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self):  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass

    def _call(self, method: str, params: Any = None) -> Any:
        return self._api().request("light", method, params, timeout=self.timeout)

    # ---- 基础 ----
    def ping(self) -> dict:
        return self._api().request("light", "ping", [], timeout=30)

    def ready(self) -> dict:
        """确保引擎加载完成，返回 status。"""
        return self.status()

    def status(self) -> dict:
        return self._call("status", [])

    def capabilities(self) -> dict:
        """返回引擎能力、全部识别参数规格（key/type/min/max/step/default/description）与输出字段。"""
        return self._call("capabilities", [])

    def backend_status(self) -> dict:
        """返回可选后端/原生加速状态与统计（未配置后端时 url 为空、accel 为 False）。"""
        return self._call("backendStatus", [])

    def set_backend(self, backend_url: str = "", backend_key: Optional[str] = None,
                    backend_accel: Optional[bool] = None, line_block_context: Optional[bool] = None) -> dict:
        """运行时配置后端原生加速（不传 backend_url 则关闭；传 URL 默认开启加速，失败自动回退本地）。"""
        opts = {"backendUrl": backend_url or ""}
        if backend_key is not None: opts["backendKey"] = backend_key
        if backend_accel is not None: opts["backendAccel"] = bool(backend_accel)
        if line_block_context is not None: opts["lineBlockContext"] = bool(line_block_context)
        return self._call("setBackend", [opts])

    def runtime_info(self) -> dict:
        """返回运行时定位与已安装检测信息（不加载模型；复用已有安装，不重复安装）。"""
        info = self._api().request("light", "runtimeInfo", [], timeout=30)
        try:
            from ._runtime import runtime_info as _pyinfo
            info = dict(info or {})
            info["pythonRuntime"] = _pyinfo()
        except Exception:
            pass
        return info

    def data_paths(self, create: bool = False) -> dict:
        """返回安装库模式的数据/模型目录（与 JS dataPaths() 一致）。"""
        from ._runtime import data_paths as _dp
        return _dp(create)

    # ---- 推理 ----
    def recognize(self, image: Any, options: Optional[dict] = None, **optkw: Any) -> dict:
        """识别一张图片（路径 / bytes / PIL.Image / dataURL / {'dataUrl'} / {'base64'} / {'width','height','data'}）。

        返回 dict：{text, slices, detail, summary, options, engine, ms, apiMs[, error]}；
        detail 每片含 label/score/confidence/rule/model/used/dstate/cell/candidates(Top5)。
        """
        opts = _merge_opts(self.default_options, _merge_opts(options, optkw))
        if is_pixel_dict(image):
            data = image.get("data", image.get("rgba"))
            return self.recognize_pixels(int(image["width"]), int(image["height"]), data, opts)
        arg = encode_image_input(image)
        return self._call("recognize", [arg, opts])

    def recognize_file(self, file: Any, options: Optional[dict] = None, **optkw: Any) -> dict:
        opts = _merge_opts(self.default_options, _merge_opts(options, optkw))
        path = str(Path(file).expanduser().resolve())
        return self._call("recognizeFile", [path, opts])

    def recognize_pixels(self, width: int, height: int, rgba: Any, options: Optional[dict] = None, **optkw: Any) -> dict:
        """识别 RGBA 8-bit 像素（bytes/bytearray 长度 = width*height*4，或 base64 字符串）。"""
        opts = _merge_opts(self.default_options, _merge_opts(options, optkw))
        return self._call("recognizePixels", [pixel_params(width, height, rgba, opts)])

    def recognize_batch(self, images: Iterable[Any], options: Optional[dict] = None, **optkw: Any) -> List[dict]:
        """批量识别；返回与输入等长的结果列表（单项失败时为 {error, text:'', ..., inputIndex}）。"""
        opts = _merge_opts(self.default_options, _merge_opts(options, optkw))
        converted = []
        for im in images:
            if is_pixel_dict(im):
                raise TypeError("recognize_batch 暂不支持像素字典项；请先把像素转成图片 bytes/PIL.Image，或逐张调用 recognize_pixels")
            converted.append(encode_image_input(im))
        return self._call("recognizeBatch", [converted, opts])


def create_ocr(quant: str = "raw", **kwargs: Any) -> ShuangjiOCR:
    """创建轻量推理库实例：ShuangjiOCR(quant='raw', timeout=300, node=None, default_options={})。"""
    return ShuangjiOCR(quant=quant, **kwargs)
