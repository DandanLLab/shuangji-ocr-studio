# 04 · Python 库（全量 + 轻量）

> 本册从 [`../轻量推理接口与调用说明.md`](../轻量推理接口与调用说明.md) 拆出；安装与训练见 [`../安装与库调用说明.md`](../安装与库调用说明.md)。

## 6. Python 库：`shuangji_ocr/`（v1.1.0，全量 + 轻量）

Python 库通过持久 Node 桥 `api/shuangji_bridge.mjs` 调用同一份引擎：首次调用启动 `node api/shuangji_bridge.mjs --quant raw`（每行一个 JSON 请求/响应），之后同一实例复用进程与模型。

### 6.1 引入与依赖

```bash
# 推荐：pip 安装成库（任意 cwd 可用；只装 shuangji_ocr/，模型复用本机运行时）
pip install .                 # 或 pip install -e . / pip3 install . / python -m pip install .
pip install --target /path/to/lib .    # 或构建 wheel 后离线安装（详情见 安装与库调用说明.md）
```

```python
# 方式 A：pip 安装后直接引入（任意当前目录）
from shuangji_ocr import ShuangjiOCR, create_ocr, ShuangjiFull, create_full, runtime_info, data_paths, register_runtime_root

# 方式 B：在霜迹仓库根目录运行（shuangji_ocr/ 在仓库根目录），或把仓库根加入 PYTHONPATH / sys.path
# import sys; sys.path.insert(0, '/path/to/shuangji-ocr-studio')
# 运行时定位顺序：SHUANGJI_ROOT → 包父目录 → pip 构建写入的 _install_config.py → 注册表 → cwd 祖先/node_modules → 全局 npm 目录
```

- 依赖：Python 3.8+（实测 3.12）；Node.js ≥ 18（实测 22，可用环境变量 `SHUANGJI_NODE` 指定 node 路径）；仓库内 `api/shuangji_bridge.mjs`、`api/shuangji_full.mjs`、`web/`、`model/`。图片解码优先 Node 内 `pngjs`，失败自动回退 `python3 + PIL`；PIL.Image 输入在支持 Pillow 时可用（仅标准库时可传路径/bytes）。
- 线程模型：一个 Python 实例对应一个 Node 子进程 + 读线程 + 请求队列；调用线程阻塞等待响应（默认单次 `timeout=300` 秒，可调），`close()` 关闭 stdin 并结束子进程，也支持 `with` 上下文。
- 返回：与 JS 完全一致的 dict（`text/slices/detail/summary/options/engine/ms/apiMs` 或 `error`）；非法参数不会抛异常而是返回带 `error` 的 dict；传输/进程错误或轻量 API 调用非推理方法抛出 `shuangji_ocr.ShuangjiError`。

### 6.2 轻量库：`ShuangjiOCR` / `create_ocr`

```python
from shuangji_ocr import create_ocr

with create_ocr(quant='raw', default_options={'threshold': 128}) as ocr:
    caps = ocr.capabilities()                 # tier='light', recognizeOptions 9 项, recognizeDefaults
    r = ocr.recognize_file('reports/bench_manifest/crops/builtin_seed_00000.png', threshold=140)
    print(r['text'], r['summary']['avgScore'], r['options']['threshold'])  # 雪 0.965 140
    r2 = ocr.recognize('图片.png', {'simThreshold': 0.62})
    # PIL.Image / bytes / base64 / dataURL:
    # from PIL import Image
    # im = Image.open('图片.png').convert('RGBA')
    # r3 = ocr.recognize(im)
    # r4 = ocr.recognize_pixels(im.width, im.height, im.tobytes())
    batch = ocr.recognize_batch(['a.png', 'b.png'], {'threshold': 128})
    print([x['text'] for x in batch])
```

构造参数：`quant='raw'`、`timeout=300`（秒）、`node=None`、`default_options=None`；可选后端加速 `backend_url=None`、`backend_key=None`、`backend_accel=None`、`line_block_context=None`（传 `backend_url` 默认开启加速，失败自动回退本地）。方法：

| 方法 | 参数 | 说明 |
|---|---|---|
| `status()` / `ready()` | — | 返回引擎状态；`ready()` 等价确保加载完成并返回 `status()` |
| `capabilities()` | — | `tier:'light'`、`methods`（7 个推理方法）、`recognizeOptions[9]`、`recognizeDefaults`、`features`（仅 `inference:true`，其余 false） |
| `recognize(image, options=None, **optkw)` | 路径/bytes/PIL.Image/dataURL/`{'dataUrl'}`/`{'base64'}`/`{'width','height','data'}`；选项 dict 或关键字参数 | 识别单图，返回结果 dict |
| `recognize_file(file, options=None, **optkw)` | 路径 | 识别本地文件 |
| `recognize_pixels(width, height, rgba, options=None, **optkw)` | RGBA 8-bit bytes 或 base64 字符串 | 直接识别像素 |
| `recognize_batch(images, options=None, **optkw)` | 路径/bytes/PIL.Image/dataURL 列表 | 批量，返回等长结果列表（失败项带 `error/inputIndex`） |
| `close()` / `with` | — | 释放 Node 桥进程（不关闭会由 `__del__` 尽力回收） |
| `backend_status()` | — | 返回 `{url, hasKey, accel, lineBlockContext, accelStats, lineBlockStats}` |
| `set_backend(backend_url='', backend_key=None, backend_accel=None, line_block_context=None)` | 运行时配置/关闭后端原生加速（`backend_url=''` 关闭） |
| `ping()` | — | 桥健康检查 `{pong, loaded}` |

关键字参数示例：`ocr.recognize_file(path, threshold=140, simThreshold=0.6, cleanTraj=False)`；`options` 与关键字参数合并后传入，未传项由引擎默认值补齐。轻量库调用 `listDatasets` 等非推理方法会被桥拒绝并抛出 `ShuangjiError`（“轻量 API 只提供推理方法…”）。

### 6.3 全量库：`ShuangjiFull` / `create_full`

`ShuangjiFull` 继承轻量库的识别方法与生命周期，但请求走桥的 `api:'full'`，并暴露完整方法（Python 侧 snake_case，可读性优先）：

```python
from shuangji_ocr import create_full

full = create_full(quant='raw')
print(len(full.capabilities()['methods']))       # 43
print(full.get_params()['threshold'])           # 128
print(full.set_params({'threshold': 140}))      # {ok: True, options: {...}}
print(full.get_params()['threshold'])           # 140
full.reset_params()
print(full.set_params(denoise=2)['ok'])         # 关键字参数也可
print(len(full.list_denoise_templates()))       # 4
print(len(full.get_quant_config()['variants'])) # 9
print(full.list_models()['count'])              # 1
r = full.recognize_file('图片.png', {'threshold': 128})
print(full.load_image_file('图片.png', name='测试图').get('ok'))  # True
print(full.list_datasets()['total'])            # 9
print(full.list_samples({'limit': 2, 'includeThumb': False})['total'])
print(full.save_sample({'label': '雪', 'x': 0, 'y': 0, 'w': 60, 'h': 60})['ok'])  # True
exp = full.export_datasets(0)                   # {'ok': True, 'level': 0, 'data': ...}
print(full.get_teacher_config()['enabled'])     # False（默认关闭）
# 可选后端原生加速：full = create_full(backend_url='http://127.0.0.1:8787', backend_key=key, line_block_context=True)
# print(full.backend_status()['accelStats']); full.set_backend('') 关闭
print(full.teacher_score('图片.png'))            # {'ok': False, 'error': 'Tesseract 教师模型仅在浏览器前端可用…'}
full.set_backend_url(''); full.close()
```

方法对照（Python snake_case → 引擎 JS camelCase；除显式包装外，未列出的剩余方法可由 `__getattr__` 按同一规则调用）：

| Python 方法 | 对应 JS 方法 | 参数 / 返回 |
|---|---|---|
| `status()` / `ready()` / `capabilities()` | 同名 | 状态；`capabilities()` 含 43 方法、9 参数规格、`fullFeatures` |
| `recognize / recognize_file / recognize_pixels / recognize_batch` | `recognize / recognizeFile / recognizePixels / recognizeBatch` | 同轻量库；支持 `options` 或关键字参数 |
| `get_params()` / `set_params(partial=None, **kw)` / `reset_params()` | `getParams / setParams / resetParams` | 参数读写；非法参数 `set_params` 返回 `{ok:False,error}` |
| `list_denoise_templates()` / `apply_denoise_template(id)` | `listDenoiseTemplates / applyDenoiseTemplate` | 去噪模板列表/应用 |
| `get_quant_config()` / `switch_quant(id)` / `list_models()` / `reload_models()` / `load_all_glyph_models()` | 对应 camelCase | 量化档位与模型管理 |
| `load_image(image, name=None, **opts)` / `load_image_file(file, name=None)` / `load_image_pixels(w, h, rgba, options=None, **kw)` | `loadImage / loadImageFile / loadImagePixels` | 载入当前图；返回 `{ok,width,height,name,slices}` |
| `get_current_image()` / `get_last_recognition()` | `getCurrentImage / getLastRecognition` | 当前图信息 / 上次 API 结果 |
| `list_datasets()` / `get_active_dataset()` / `set_active_dataset(id)` | 对应 camelCase | 数据集列表/当前/切换 |
| `list_samples(options=None, **kw)` / `dataset_counts()` | `listSamples / datasetCounts` | 样本分页/计数文本 |
| `import_dataset_text(text, file_name=None)` / `export_datasets(level=0)` | `importDatasetText / exportDatasets` | 导入 JSON/JSONL 文本；导出载荷（`level` 0..2） |
| `save_sample(spec=None, **kw)` / `save_recognition_as_samples(text=None, options=None, **kw)` / `remove_sample(id, options=None)` | 对应 camelCase | 保存框样本 / 按切片保存识别样本 / 删除样本 |
| `train_active_dataset()` / `train_and_export_model()` / `train_small_model(options=None, **kw)` | 对应 camelCase | 训练接口（Node Canvas 桩限制见 4 节） |
| `set_teacher_enabled(on)` / `get_teacher_config()` / `teacher_score()` / `teacher_label()` / `get_teacher_hard_cases()` / `get_teacher_hard_cases_jsonl()` / `clear_teacher_hard_cases()` | 对应 camelCase | 教师开关/配置/打分/打标/难例；教师打分打标在 Node/Python 返回 `{ok:false,error}`；`set_teacher_enabled(True)` 只会写配置，不会加载教师 |
| `get_backend_url()` / `set_backend_url(url)` / `backend_call(path, body=None)` | `getBackendUrl / setBackendUrl / backendCall` | 后端地址联动 |
| `close()` / `with` | — | 关闭 Node 桥进程 |

- 全量库数据集在桥进程内存中，进程退出即消失；需保留请调用 `export_datasets()` 把返回的 `data` 写文件，下次 `import_dataset_text(json.dumps(data))` 导入。
- 教师模型：Python/Node 环境无 Worker/WASM，教师能力不可用；需要教师请用浏览器前端或浏览器全量 SDK。
- `capabilities()` 的 `runtime` 仍为 `node-full-api`（与 Node 全量同实现）；`tier:'full'`。
- 新增 Python 方法：`import_dataset_file(file, file_name=None)`、`export_datasets_to_file(level=0, out_path=None)`（默认写 `data_paths()['exports']`）、实例 `data_paths(create=False)`；`runtime_info()` 返回 `node` + `pythonRuntime` 两段（含 `alreadyInstalled/installedCopies/reuseExisting/dataPaths`）。

### 6.5 安装库后的训练入口：`shuangji-train`（任意目录）

```bash
shuangji-train paths                                  # 运行时根/数据目录/已装 ddddocr/onnxruntime/PIL/tesseract/LLM Key 状态
shuangji-train --data-dir ./my-data ddddocr --src ./图片 --name my_captcha [--limit N] [--no-web]
shuangji-train --data-dir ./my-data convert --src ./开源数据集.zip --name open_set [--format auto] [--mode both]
shuangji-train --data-dir ./my-data quick --text "常用字" --font-file /path/font.ttf --name my_font
shuangji-train --data-dir ./my-data quick-js train.jsonl --val val.jsonl --out ./my-data/models/model.json
shuangji-train llm prompt|generate-text|label-images|convert-labels|synthesize ...   # 透传 tools/llm_train_helper.py
```

- 不设置 `--data-dir` / `SHUANGJI_DATA_DIR` 时默认写入 `~/.shuangji-ocr/{datasets,models,exports,cache}`；设置 `SHUANGJI_DATA_DIR`（或 `SHUANGJI_HOME`）后写到 `<DATA_DIR>/datasets` 与 `<DATA_DIR>/models`，可在任意 cwd 运行；仓库开发模式未设置环境变量时仍写项目 `dataset/`、`model/`。
- 后端离线教师 ddddocr / ONNX / tesseract 与 LLM·VLM（OpenAI 兼容 `/v1/chat/completions`，无 Key/--offline 用内置语料）都只做**训练辅助**；前端不加载这些教师，Tesseract.js 教师默认关闭。完整说明与实测见 [`安装与库调用说明.md`](../安装与库调用说明.md)。

### 6.4 Node 桥协议（供其它语言直接复用）

```bash
node api/shuangji_bridge.mjs --quant raw
# 启动输出一行：{"event":"ready","ok":true,"apiVersion":"1.1.0","engineVersion":"38.3","quant":"raw"}
# 之后每行请求：
{"id":1,"api":"light","method":"recognizeFile","params":["图片.png",{"threshold":128}]}
{"id":2,"api":"full","method":"listDatasets","params":[]}
{"id":3,"api":"full","method":"recognizePixels","params":[{"width":170,"height":170,"rgba_base64":"...","options":{}}]}
{"id":4,"api":"light","method":"ping","params":[]}
# 每行响应：
{"id":1,"ok":true,"result":{...}}
{"id":1,"ok":false,"error":"..."}
```

- `api` 默认 `"light"`；`light` 仅允许 `status/capabilities/recognizeFile/recognize/recognizePixels/recognizeBatch`（另有 `ping`），其它方法报“轻量 API 只提供推理方法”。`full` 透传全部全量方法名（camelCase）。
- `recognizePixels` / `loadImagePixels` 的参数可直接传对象 `{width,height,rgba_base64,options}` 或数组 `[width,height,rgba_base64,options]`（base64 为 RGBA 原始字节）；其它方法按 JS 位置参数数组传入。
- 请求按行顺序串行执行；stdout 只输出协议 JSON（引擎日志被静默），stderr 关闭；stdin 关闭后进程退出。

---
