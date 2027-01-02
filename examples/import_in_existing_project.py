"""霜迹 OCR 工坊 · 已有 Python 项目中的引入示例。

安装（任选其一，默认安装都自带完整运行时与原生库）：
  pip install .                                  # 从仓库源码安装（完整 wheel）
  pip install ./dist/shuangji_ocr-1.1.0-py3-none-any.whl
  pip install shuangji-ocr                      # 发布到 PyPI 后

已在仓库源码旁边直接运行（不安装）：
  PYTHONPATH=/path/to/shuangji-ocr-studio python import_in_existing_project.py 图片.png
  （源码树需先执行 python3 install.py --native-only 生成 backend_native/bin/）

native_backend=True 会自动启动本机回环后端，由打包内的 libshuangji_backend_native 加速；
不传 native_backend 则保持纯本地离线推理（不发起 /api 请求）。
"""
import os
import sys

# 在仓库源码目录里直接运行示例时，优先使用当前仓库的 shuangji_ocr（避免被其它 editable 安装抢占）
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.isdir(os.path.join(_REPO_ROOT, "shuangji_ocr")):
    sys.path.insert(0, _REPO_ROOT)

from shuangji_ocr import create_ocr, create_full, native_backend_info, runtime_info

print("runtime:", runtime_info().get("root"), runtime_info().get("source"))
print("native:", native_backend_info())

if len(sys.argv) < 2:
    _sample = os.path.join(_REPO_ROOT, "reports", "bench_manifest", "crops", "builtin_seed_00000.png")
    if os.path.isfile(_sample):
        image = _sample
    else:
        print("用法：python import_in_existing_project.py 图片.png")
        raise SystemExit(0)
else:
    image = sys.argv[1]

# 轻量推理（只有识别）
with create_ocr(quant="raw", native_backend=True) as ocr:
    r = ocr.recognize_file(image)
    print("轻量结果:", r.get("text"), (r.get("summary") or {}).get("avgScore"))
    print("原生加速:", ocr.backend_status().get("accelStats"))

# 全量 API（与浏览器前端同能力）
with create_full(quant="raw", native_backend=True) as full:
    caps = full.capabilities()
    methods = caps.get("methods") if isinstance(caps, dict) else None
    print("全量方法数:", len(methods) if isinstance(methods, (list, tuple)) else len(methods or {}))
