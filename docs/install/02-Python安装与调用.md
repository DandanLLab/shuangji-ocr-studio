# 02 · Python 安装与调用（shuangji-ocr）

> 前置：Python ≥ 3.8（实测 3.12）、Node.js ≥ 18，以及本机可定位的霜迹运行时（克隆仓库或已安装的 npm 包）。本册只讲 Python 侧；npm 见 [`01-npm安装与调用.md`](01-npm安装与调用.md)。

## 1. 直接复制安装

### 方式 A · 从克隆仓库安装（普通安装）

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
pip install .
```

### 方式 B · 可编辑安装（开发时改 `shuangji_ocr/` 立即生效）

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
pip install -e .
```

### 方式 C · 离线 wheel（构建一次，拷到别的机器安装）

在源机器构建（仓库根目录）：

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
python3 -m pip wheel --no-build-isolation --no-deps . -w dist
```

把 `dist/shuangji_ocr-1.1.0-py3-none-any.whl` 拷到目标机器后安装：

```bash
pip install --no-index --find-links ./dist shuangji-ocr
```

### 方式 D · 只安装到指定目录 / 虚拟环境（不污染系统 Python）

安装到指定目录：

```bash
pip install --target /path/to/lib .
```

安装到当前用户目录：

```bash
pip install --user .
```

安装到独立 venv：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

### 方式 E · 从公共 PyPI（发布后可用）

```bash
pip install shuangji-ocr
```

> 当前环境尚未上传 PyPI，公共 PyPI 安装需发布后可用；源码 / editable / wheel / `--target` 方式均已实测可用。

## 2. 包内容与运行时定位

- pip 包**只包含 `shuangji_ocr/`**（`__init__.py`、`ocr.py`、`full.py`、`_bridge.py`、`_runtime.py`、`cli.py`、`__main__.py`、`train.py` 与构建生成的 `_install_config.py`），**不复制/不下载模型与数据**。
- `pip install .` 时 `setup.py` 会写入 `shuangji_ocr/_install_config.py`，把当前仓库绝对路径写为 `RUNTIME_ROOT`；装到 `site-packages` / `--target` 后从任意 cwd 运行都能定位 Node 运行时。
- 移动仓库后：重新 `pip install .` 刷新路径，或设置环境变量 `SHUANGJI_ROOT=/新路径`，或调用 `register_runtime_root('/新路径')`。
- `Pillow`、`ddddocr`、`onnxruntime` 是可选训练依赖；`pip` 只检测已装状态，不会重复安装，我们也不会自动安装第三方库。
- 安装后提供两个命令：`shuangji-ocr`（推理 CLI）与 `shuangji-train`（任意目录训练）。

## 3. Python 导入与调用

```python
from shuangji_ocr import ShuangjiOCR, ShuangjiFull, runtime_info, data_paths, register_runtime_root

print(runtime_info())   # python + node 两段：ok / root / source / alreadyInstalled / dataPaths
print(data_paths())     # root / datasets / models / exports / cache

ocr = ShuangjiOCR()     # 轻量：只有推理
try:
    r = ocr.recognize_file("图片.png", threshold=140)
    print(r["text"], r["summary"].get("avgScore"))
finally:
    ocr.close()

full = ShuangjiFull()   # 全量：与前端同能力
try:
    print(len(full.list_datasets()["datasets"]))   # 9
    print(len(full.list_models()["models"]))       # 1
    print(full.runtime_info()["node"]["dataPaths"]["models"])
finally:
    full.close()
```

## 4. 命令行

```bash
shuangji-ocr --version
shuangji-ocr --runtime-info
shuangji-ocr 图片.png --json
python -m shuangji_ocr 图片.png --threshold 140 --quant pq8-40
shuangji-train paths
shuangji-train llm prompt
shuangji-train --data-dir ./my-ocr-data llm generate-text --count 20 --offline
```

`shuangji-ocr` CLI 参数与 Node CLI 一致：`--json/--quant/--threshold/--denoise/--slice-count/--sim-threshold/--max-area/--clean-traj/--clean-isolated/--skip-clean/--keep-glyph/--runtime-info/--version`。

完整 Python 方法表与返回结构见 [`../api/04-Python库.md`](../api/04-Python库.md)。
