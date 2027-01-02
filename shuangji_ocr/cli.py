"""霜迹 OCR 工坊 · Python 库命令行入口（pip 安装后可用 `shuangji-ocr` 或 `python -m shuangji_ocr`）。"""
from __future__ import annotations
import argparse
import json
import sys
from typing import Any, List, Optional

from . import __version__
from .ocr import create_ocr
from ._bridge import ShuangjiError
from ._runtime import runtime_info
from ._native_backend import native_backend_info


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="shuangji-ocr",
        description="霜迹 OCR 工坊 Python 库命令行（轻量推理；全量 API 请在 Python 中 from shuangji_ocr import ShuangjiFull / create_full）",
    )
    p.add_argument("files", nargs="*", help="图片文件路径（支持多张）")
    p.add_argument("--json", "-j", action="store_true", help="输出完整 JSON（单图为对象、多图为数组）")
    p.add_argument("--quant", default="raw", help="量化档位：raw（默认）或 pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20")
    p.add_argument("--threshold", type=int, default=None, help="二值化阈值 0..255（默认 128）")
    p.add_argument("--denoise", type=int, default=None, help="邻域去噪强度 0..8（默认 0）")
    p.add_argument("--slice-count", dest="sliceCount", type=int, default=None, help="强制切片数量 0..12（0=自动）")
    p.add_argument("--sim-threshold", dest="simThreshold", type=float, default=None, help="相似度阈值 0.35..0.90（默认 0.62）")
    p.add_argument("--max-area", dest="maxArea", type=int, default=None, help="最大噪点面积 4..200（默认 70）")
    for key, flag in (("cleanTraj", "clean-traj"), ("cleanIsolated", "clean-isolated"), ("skipClean", "skip-clean"), ("keepGlyph", "keep-glyph")):
        p.add_argument("--" + flag, dest=key, action="store_true", default=None, help="启用 " + key)
        p.add_argument("--no-" + flag, dest=key, action="store_false", help="关闭 " + key)
    p.add_argument("--native-backend", action="store_true", help="自动启动本机原生后端并启用原生加速")
    p.add_argument("--native-provider", default=None, help="原生计算设备 auto/cpu/gpu/npu（配合 --native-backend）")
    p.add_argument("--runtime-info", action="store_true", help="输出运行时定位与已安装检测与原生库信息（JSON，不加载模型）")
    p.add_argument("--version", "-v", action="version", version="霜迹 Python 库 v%s（引擎 V38.3 / API v1.1.0）" % __version__)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.runtime_info:
        info: dict = {"python": runtime_info(), "nativeBackend": native_backend_info()}
        try:
            info["node"] = create_ocr(quant=args.quant).runtime_info()
        except Exception as e:
            info["nodeError"] = str(e)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info["python"].get("ok") else 2
    if not args.files:
        parser.print_help()
        return 1
    opts = {k: getattr(args, k) for k in ("threshold", "denoise", "sliceCount", "simThreshold", "maxArea", "cleanTraj", "cleanIsolated", "skipClean", "keepGlyph") if getattr(args, k) is not None}
    out = []
    try:
        ocr = create_ocr(quant=args.quant, default_options=opts, native_backend=args.native_backend, native_provider=args.native_provider)
    except ShuangjiError as e:
        print("ERROR: " + str(e), file=sys.stderr)
        return 2
    try:
        for f in args.files:
            try:
                r = ocr.recognize_file(f)
                rec = {"file": f, "ok": "error" not in r}
                rec.update(r)
                out.append(rec)
            except Exception as e:
                out.append({"file": f, "ok": False, "error": str(e)})
    finally:
        ocr.close()
    if args.json:
        print(json.dumps(out[0] if len(out) == 1 else out, ensure_ascii=False, indent=2))
    elif len(out) == 1:
        if out[0].get("ok"):
            print(out[0].get("text", ""))
        else:
            print("ERROR: " + str(out[0].get("error", "")), file=sys.stderr)
    else:
        for o in out:
            print((o.get("text", "") if o.get("ok") else "ERROR: " + str(o.get("error", ""))) + "\t" + str(o.get("file", "")))
    return 0 if all(o.get("ok") for o in out) else 2


if __name__ == "__main__":
    sys.exit(main())
