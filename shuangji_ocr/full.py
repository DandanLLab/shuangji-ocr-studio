"""霜迹 OCR 工坊 · 全量 Python API（与完整前端同能力，Node 引擎同源）。"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, Optional

from ._bridge import (
    NodeBridge,
    encode_image_input,
    is_pixel_dict,
    pixel_params,
)
from .ocr import ShuangjiOCR, _merge_opts

# Python snake_case 方法名 → 引擎 JS 方法名
FULL_METHOD_MAP = {
    "get_params": "getParams",
    "reset_params": "resetParams",
    "list_denoise_templates": "listDenoiseTemplates",
    "get_quant_config": "getQuantConfig",
    "list_models": "listModels",
    "reload_models": "reloadModels",
    "load_all_glyph_models": "loadAllGlyphModels",
    "get_last_recognition": "getLastRecognition",
    "get_current_image": "getCurrentImage",
    "list_datasets": "listDatasets",
    "get_active_dataset": "getActiveDataset",
    "dataset_counts": "datasetCounts",
    "train_active_dataset": "trainActiveDataset",
    "train_and_export_model": "trainAndExportModel",
    "get_teacher_config": "getTeacherConfig",
    "teacher_score": "teacherScore",
    "teacher_label": "teacherLabel",
    "get_teacher_hard_cases": "getTeacherHardCases",
    "get_teacher_hard_cases_jsonl": "getTeacherHardCasesJsonl",
    "clear_teacher_hard_cases": "clearTeacherHardCases",
    "get_backend_url": "getBackendUrl",
}


class ShuangjiFull(ShuangjiOCR):
    """霜迹全量库（Python）—— 与完整前端界面同能力（经 Node 引擎执行）。

    包含轻量推理全部方法，另提供：
      模型/量化：list_models / get_quant_config / switch_quant / reload_models / load_all_glyph_models
      参数/模板：get_params / set_params / reset_params / list_denoise_templates / apply_denoise_template
      图片/数据集：load_image / load_image_file / load_image_pixels / get_current_image / get_last_recognition /
                  list_datasets / get_active_dataset / set_active_dataset / list_samples / import_dataset_text /
                  export_datasets / dataset_counts / save_sample / save_recognition_as_samples / remove_sample
      训练：train_active_dataset / train_and_export_model / train_small_model
      教师：set_teacher_enabled / get_teacher_config / teacher_score / teacher_label / get_teacher_hard_cases /
            teacher_hard_cases_jsonl / clear_teacher_hard_cases（Node 无 Worker/WASM，教师模型仅浏览器前端可用；
            Python/Node 调用 teacher_score/teacher_label 会返回 {ok:false,error:...}）
      后端：get_backend_url / set_backend_url / backend_call

    注意：Python 全量库的数据集保存在当前 Node 桥进程内存中（localStorage 桩），需要持久化请调用
          export_datasets() 导出；依赖浏览器 Canvas 像素训练的 train_* 在 Python 下接口可用但特征提取降级，
          正式训练请在浏览器前端或使用服务端训练脚本。
    """

    tier = "full"

    def _api(self) -> NodeBridge:
        if self._bridge is None:
            self._prepare_backend()
            self._bridge = self._new_bridge()
        return self._bridge

    def _call(self, method: str, params: Any = None) -> Any:
        return self._api().request("full", method, params, timeout=self.timeout)

    def _call_js(self, method: str, params: Any) -> Any:
        return self._call(method, params)

    def _auto(self, js_method: str, *args: Any, **kwargs: Any) -> Any:
        if kwargs:
            if args and isinstance(args[-1], dict):
                merged = dict(args[-1]); merged.update(kwargs); params = list(args[:-1]) + [merged]
            elif args:
                params = list(args) + [kwargs]
            else:
                params = [kwargs]
        else:
            params = list(args)
        return self._call_js(js_method, params)

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        js = FULL_METHOD_MAP.get(name)
        if js:
            return lambda *a, **kw: self._auto(js, *a, **kw)
        raise AttributeError("ShuangjiFull 没有方法：%s" % name)

    # ---- 参数 / 模板 ----
    def capabilities(self) -> dict:
        return self._call_js("capabilities", [])

    def get_params(self) -> dict:
        return self._call_js("getParams", [])

    def set_params(self, partial: Optional[dict] = None, **kwargs: Any) -> dict:
        data: dict = {}
        if partial:
            data.update(partial)
        data.update(kwargs)
        return self._call_js("setParams", [data])

    def reset_params(self) -> dict:
        return self._call_js("resetParams", [])

    def apply_denoise_template(self, template_id: str) -> dict:
        return self._call_js("applyDenoiseTemplate", [template_id])

    def switch_quant(self, quant_id: str) -> dict:
        return self._call_js("switchQuant", [quant_id])

    # ---- 图片载入 ----
    def load_image_pixels(self, width: int, height: int, rgba: Any, options: Optional[dict] = None, **optkw: Any) -> dict:
        opts = _merge_opts(options, optkw)
        return self._call_js("loadImagePixels", [pixel_params(width, height, rgba, opts)])

    def load_image(self, image: Any, name: Optional[str] = None, **opts: Any) -> dict:
        o = dict(opts or {})
        if name:
            o["name"] = name
        if is_pixel_dict(image):
            data = image.get("data", image.get("rgba"))
            return self.load_image_pixels(int(image["width"]), int(image["height"]), data, o)
        arg = encode_image_input(image)
        return self._call_js("loadImage", [arg, o])

    def load_image_file(self, file: Any, name: Optional[str] = None) -> dict:
        path = str(Path(file).expanduser().resolve())
        o = {"name": name} if name else {}
        return self._call_js("loadImageFile", [path, o])

    # ---- 数据集 ----
    def set_active_dataset(self, dataset_id: str) -> dict:
        return self._call_js("setActiveDataset", [dataset_id])

    def list_samples(self, options: Optional[dict] = None, **kwargs: Any) -> dict:
        o = dict(options or {}); o.update(kwargs)
        return self._call_js("listSamples", [o])

    def import_dataset_text(self, text: str, file_name: Optional[str] = None) -> dict:
        return self._call_js("importDatasetText", [text, file_name or "api_import.json"])

    def export_datasets(self, level: int = 0) -> dict:
        return self._call_js("exportDatasets", [int(level)])

    def import_dataset_file(self, file: Any, file_name: Optional[str] = None) -> dict:
        """从任意路径 JSON/JSONL 数据集文件导入（Node 侧 importDatasetFile 同款）。"""
        p = Path(file).expanduser().resolve()
        return self._call_js("importDatasetText", [p.read_text(encoding="utf-8"), file_name or p.name])

    def export_datasets_to_file(self, level: int = 0, out_path: Optional[str] = None) -> dict:
        """导出数据集到文件；不传 out_path 时写到 data_paths()['exports']/datasets_export_level<level>.json。"""
        r = self._call_js("exportDatasets", [int(level)])
        if not isinstance(r, dict) or r.get("ok") is False:
            return r if isinstance(r, dict) else {"ok": False, "error": "exportDatasets 失败"}
        if out_path:
            out = Path(out_path).expanduser().resolve()
        else:
            out = Path(self.data_paths()["exports"]) / ("datasets_export_level%d.json" % int(r.get("level", level)))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(r.get("data"), ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "level": r.get("level", level), "file": str(out), "bytes": out.stat().st_size}

    def save_sample(self, spec: Optional[dict] = None, **kwargs: Any) -> dict:
        s = dict(spec or {}); s.update(kwargs)
        return self._call_js("saveSample", [s])

    def save_recognition_as_samples(self, text: Optional[str] = None, options: Optional[dict] = None, **kwargs: Any) -> dict:
        o = dict(options or {}); o.update(kwargs)
        return self._call_js("saveRecognitionAsSamples", [text, o])

    def remove_sample(self, sample_id: str, options: Optional[dict] = None) -> dict:
        return self._call_js("removeSample", [sample_id, options or {}])

    # ---- 训练 ----
    def train_small_model(self, options: Optional[dict] = None, **kwargs: Any) -> dict:
        o = dict(options or {}); o.update(kwargs)
        return self._call_js("trainSmallModel", [o])

    # ---- 教师 ----
    def set_teacher_enabled(self, on: bool) -> dict:
        return self._call_js("setTeacherEnabled", [bool(on)])

    # ---- 后端 ----
    def set_backend_url(self, url: str) -> dict:
        return self._call_js("setBackendUrl", [url])

    def backend_call(self, path: str, body: Any = None) -> dict:
        return self._call_js("backendCall", [path, body])


def create_full(quant: str = "raw", **kwargs: Any) -> ShuangjiFull:
    """创建全量库实例：ShuangjiFull(quant='raw', timeout=300, node=None, default_options={})。"""
    return ShuangjiFull(quant=quant, **kwargs)
