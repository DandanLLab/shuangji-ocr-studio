# 02 · Python 安装与调用（shuangji-ocr）

> 前置：Python ≥ 3.8（实测 3.12）、Node.js ≥ 18。默认 `pip install .` / wheel 已内置完整运行时与原生库（`shuangji_ocr/_runtime_bundle/`，含 `backend/` 与 `backend_native/bin/`），可脱离源码仓库独立运行；`pip install -e .` 为薄封装，复用所在仓库运行时。本册只讲 Python 侧；npm 见 [`01-npm安装与调用.md`](01-npm安装与调用.md)。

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

### 方式 D2 · 直接安装库脚本

```bash
./install_pip.sh                              # pip install .（完整 wheel）
./install_pip.sh --python-mode editable       # 开发可编辑安装
./install_pip.sh --python-mode wheel --out dist
./install_pip.sh --python-mode venv --target-dir .venv
./install_lib.py python --python-mode user|target --target-dir /path/to/lib
```

### 方式 E · 从公共 PyPI（发布后可用）

```bash
pip install shuangji-ocr
```

> 当前环境尚未上传 PyPI，公共 PyPI 安装需发布后可用；源码 / editable / wheel / `--target` 方式均已实测可用。

## 2. 包内容与运行时定位

- **完整安装（`pip install .` / `pip install shuangji_ocr-*.whl`）**：wheel 内置 `shuangji_ocr/_runtime_bundle/`，包含 `api/`、`web/`、`model/`、`tools/`、`backend/`、`backend_native/bin/`（`libshuangji_backend_native.so` + `shuangji-backend-native`）与 `config.json`。运行时优先在 `_runtime_bundle` 定位，拷到没有源码仓库的机器也能直接推理并启动原生库。本轮实测 wheel 约 **880 MiB**（923.2 MB），1,285 个文件。
- **开发/薄安装（`pip install -e .` 或 `SHUANGJI_PIP_THIN=1`）**：只装 `shuangji_ocr/`，通过 `_install_config.py` / 包父目录复用仓库运行时；移动仓库后重装或设 `SHUANGJI_ROOT=/新路径`。
- `Pillow`、`ddddocr`、`onnxruntime` 是可选训练依赖；`pip` 只检测已装状态，不会重复安装，我们也不会自动安装第三方库。
- 安装后提供两个命令：`shuangji-ocr`（推理 CLI）与 `shuangji-train`（任意目录训练）。
- 原生库路径/启动器：`from shuangji_ocr import native_backend_info, start_native_backend`；`create_ocr(native_backend=True)` / `create_full(native_backend=True)` 自动启动内置原生后端。

## 3. 已在代码库中：Python 引入与调用

```python
from shuangji_ocr import create_ocr, create_full, native_backend_info, runtime_info

print(runtime_info())          # root/source=...，完整 wheel 为 source="bundled"
print(native_backend_info())   # root/library/binary，确认包内自带原生库

# 启用包内原生库加速：自动启动本机回环后端（ctypes 进程内加载 libshuangji_backend_native）
with create_ocr(quant="raw", native_backend=True) as ocr:
    r = ocr.recognize_file("图片.png", threshold=140)
    print(r["text"], r["summary"].get("avgScore"), ocr.backend_status()["accelStats"])

# 不传 native_backend=True 时保持纯本地离线推理（不启动后端、不发起 /api 请求）
with create_full(quant="raw", native_backend=True) as full:
    print(len(full.list_datasets()["datasets"]))
    print(len(full.list_models()["models"]))
```

- 已有仓库源码但不安装：`PYTHONPATH=/path/to/shuangji-ocr-studio`，并先执行 `python3 install.py --native-only` 生成 `backend_native/bin/`。
- 可运行示例：[`../../examples/import_in_existing_project.py`](../../examples/import_in_existing_project.py)。

## 4. 命令行

```bash
shuangji-ocr --version
shuangji-ocr --runtime-info
shuangji-ocr 图片.png --json
shuangji-ocr 图片.png --native-backend --json
python -m shuangji_ocr 图片.png --threshold 140 --quant pq8-40
shuangji-train paths
shuangji-train llm prompt
shuangji-train --data-dir ./my-ocr-data llm generate-text --count 20 --offline
```

`shuangji-ocr` CLI 参数与 Node CLI 一致：`--json/--quant/--threshold/--denoise/--slice-count/--sim-threshold/--max-area/--clean-traj/--clean-isolated/--skip-clean/--keep-glyph/--runtime-info/--version`。

完整 Python 方法表与返回结构见 [`../api/04-Python库.md`](../api/04-Python库.md)。
