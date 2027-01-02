"""霜迹 OCR 工坊 · Python 库入口（V38.6 / API v1.1.0）

两个层级（与浏览器 SDK / Node API 一一对应，同一套引擎与参数）：
  - 轻量库 ShuangjiOCR：只有推理（recognize / recognize_file / recognize_pixels / recognize_batch / status / capabilities）。
  - 全量库 ShuangjiFull：与完整前端同能力（推理 + 模型/量化 + 参数模板 + 数据集 + 训练 + 教师开关 + 后端联动）。

用法（在仓库根目录或设置 PYTHONPATH / SHUANGJI_ROOT）：
  from shuangji_ocr import ShuangjiOCR, create_ocr, ShuangjiFull, create_full
  ocr = create_ocr()                       # 默认 raw 未量化大模型，纯本地离线推理
  ocr = create_ocr(native_backend=True)    # 自动启动包内后端并经原生库加速（默认安装自带原生库）
  r = ocr.recognize('图片.png', threshold=128)
  print(r['text'], r['summary'], r['detail'])
  ocr.close()

  full = create_full()
  print(full.capabilities()['methods'])
  full.load_image_file('图片.png', name='测试图')
  full.save_recognition_as_samples('识别文字')
  full.close()

依赖：Python 3.8+ 与仓库内 Node.js ≥ 18 引擎（api/shuangji_bridge.mjs）；不联网、不加载 Tesseract 教师模型。
"""
from .ocr import ShuangjiOCR, create_ocr
from .full import ShuangjiFull, create_full
from ._bridge import ShuangjiError
from ._runtime import runtime_info, register_runtime_root, data_paths
from ._native_backend import native_backend_info, start_native_backend

__version__ = "1.1.0"
__all__ = ["ShuangjiOCR", "create_ocr", "ShuangjiFull", "create_full", "ShuangjiError", "runtime_info", "register_runtime_root", "data_paths", "native_backend_info", "start_native_backend", "__version__"]
