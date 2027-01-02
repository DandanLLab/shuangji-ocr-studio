# 霜迹 OCR 工坊 · Skills 总入口（任何 AI 修改前必读）

本文件是 `shuangji-ocr-studio` 的技能总索引。**开始任何修改、训练、评估、打包前，必须先完整阅读以下三个 Skill 文件与对应说明文档：**

1. `.skills/shuangji-ocr-studio/SKILL.md` —— 项目总则、离线前端架构、模块职责、唯一大模型与自动决策 v2、相似结果/裁决、常见句子校对、字体库、全量加载、框选兼容与浏览器存储。
2. `.skills/shuangji-model-training/SKILL.md` —— 模型训练流程（字形原型、权重、字体码表、小模型合并大模型）。
3. `.skills/shuangji-benchmark-eval/SKILL.md` —— 评估与基准测试（每次改动必跑冒烟与基准，不通过不交付）。

## 随包说明文档（均为必读参考）
- `模块职责说明.md`：每个目录/文件/前端模块/后端接口/数据集/工具负责什么。
- `使用说明.md`：完整操作步骤（打标、相似结果裁决、校对建议、字体库、训练、后端）。
- `基准测试与评估说明.md`：自检项、命令行基准、决策算法 v2 顺序、最近结果。
- `字体数据集制作说明.md`：项目/系统/公开字体 → 字体数据集、cmap 优先、无码表手动校正、同名校验、后端全量扫描。
- `数据集制作与分类指南.md`、`目录分类说明.md`：数据集分类与独立模块约定（含常见句子校对数据集）。
- `离线训练与开源模型转换.md`：离线训练与第三方模型转换。
- `docs/轻量推理接口与调用说明.md`：双轨 API v1.1.0（全量 43 方法 + 轻量 API；浏览器 SDK / Node / CLI / Python / 9 参数 / postMessage 协议）。
- `docs/安装与库调用说明.md`：npm 包 `shuangji-ocr-studio` 与 pip 包 `shuangji-ocr` 的全部安装方式、数据/模型目录、任意目录训练、ddddocr/ONNX/LLM 辅助训练、运行时定位与防重复检测。

## 强制基准门禁（2027-01-01，每次训练/改模型后必跑）
- `python3 tools/mandatory_gate.py`：跑 `model/mandatory_benchmark.json`（843 条 = 通用数据集 universal 全部 820 条 + 易错/踩坑专项 25 条，去重）。**通用数据集任意一条识别失败即强制基准不通过**，易错专项任意失败同样不通过；退出码 1，结果写 `reports/mandatory_benchmark_result.json`，并写 `web/mandatory_gate_status.js` 让前端弹出失败提示。其他追加数据集不做强制门禁。
- 训练包装：`python3 tools/train_then_gate.py -- <训练命令...>`（训完自动跑强制基准）；新增踩坑样本后 `python3 tools/build_mandatory_manifest.py` 重建清单。

## API v1.1.0 双轨接口与可安装库（2027-01-02，引擎 V38.3，模型权重/主判定规则未变）

- **双轨 API**：全量 API（`tier:'full'`，43 个与完整前端同能力核心方法 + `runtimeInfo/dataPaths/ensureDataDirs/importDatasetFile/exportDatasetsToFile`）与轻量 API（`tier:'light'`，只有推理 + `status/capabilities` + 运行时信息）。9 个识别参数（`threshold/denoise/sliceCount/simThreshold/maxArea/cleanTraj/cleanIsolated/skipClean/keepGlyph`）全端统一校验、返回 `{text,slices,detail,summary,options,engine,ms,apiMs}`。
- **三端入口**：浏览器全量 `web/shuangji_full_api.js`（UMD `ShuangjiFull`，`hasDirect()` 以 `__shuangjiFullEngine` 区分宿主页 SDK 与引擎）、轻量 `web/shuangji_ocr_api.js`（UMD `ShuangjiOCR`，v1.1.0）；Node `api/shuangji_full.mjs`/`api/shuangji_ocr.mjs`(+CLI)；Python `shuangji_ocr/`（`ShuangjiOCR`/`ShuangjiFull`/`create_ocr`/`create_full`，`shuangji-ocr` CLI）。JSON-Lines 桥 `api/shuangji_bridge.mjs`（light 仅推理、full 透传；`runtimeInfo` 在模型加载前可用）。
- **安装成库**：
  - npm `package.json` `shuangji-ocr-studio@1.1.0`：支持 `npm install shuangji-ocr-studio` / `github:DandanLLab/shuangji-ocr-studio` / 本地目录 / tarball / `-g` / `npx` / yarn / pnpm；exports `.`（light）、`./full`、`./bridge`、`./runtime`、`./browser`、`./browser/full`；bin `shuangji-ocr`、`shuangji-train`（`tools/train_cli.mjs`）。`files` 打包 `api/ tools/ web/ model/ shuangji_ocr/ docs/`，排除 `model/big_model.json`、`model/opensource/**`、`*.bak*`、`__pycache__`；实测 `npm pack` 约 318MB tarball / 解压约 502MB，离线安装包消费端导入轻量/全量均识别「雪」avg 0.965。
  - pip `pyproject.toml` + `setup.py` `shuangji-ocr@1.1.0`：`pip install .`/`-e .`/`pip wheel`/`--target`；`setup.py` 构建时生成 `shuangji_ocr/_install_config.py`（写入本机运行时根），wheel 约 34KB（只含 `shuangji_ocr/`，不复制模型）；console scripts `shuangji-ocr`、`shuangji-train`；实测从 `/tmp` 导入轻量/全量均识别「雪」。
- **运行时定位与防重复**：`api/shuangji_runtime.mjs` + `shuangji_ocr/_runtime.py` 顺序 `SHUANGJI_ROOT` → 包根/包父目录 → 注册表 `~/.shuangji-ocr/runtime.json` → cwd 祖先/node_modules → pip `_install_config.py` → 全局 npm；`runtimeInfo()` 返回 `ok/source/root/packageRoot/alreadyInstalled/installedCopies/reuseExisting/dataPaths`，检测到已有安装直接复用不重复下载/复制。`dataPaths()`：`SHUANGJI_DATA_DIR`/`SHUANGJI_HOME` → `~/.shuangji-ocr/{datasets,models,exports,cache}`；仓库开发模式未设环境变量仍用 `dataset/` 与 `model/`（`tools/training_paths.py` 同口径）。
- **任意目录训练**：`shuangji-train paths|ddddocr|convert|quick|quick-js|llm`（npm bin 或 pip console script，任意 cwd，`--data-dir` 或 `SHUANGJI_DATA_DIR` 写数据集到 `datasets/`、模型到 `models/`）。后端离线教师：ddddocr、ONNX/PaddleOCR/ddddocr 桥、tesseract 命令行、**LLM/VLM 大语言模型辅助训练**（`tools/llm_train_helper.py`：prompt/generate-text/label-images/convert-labels/synthesize，OpenAI 兼容 `/v1/chat/completions`，`OPENAI_API_KEY`/`OPENAI_BASE_URL`，无 Key/`--offline` 内置语料或离线请求 JSONL）。**这些仅训练辅助、不参与前端运行时；前端没有 ddddocr/ONNX 教师；Tesseract.js 教师默认关闭且仅浏览器显式开启时反哺训练**。实测：`ddddocr` 2 图 → 2 字模型；LLM 离线语料 10 条 + 请求 JSONL 2 条 + 合成 3 字 → 模型。
- **必跑自测（改 API/包/文档后）**：`node tools/ocr_api_selftest.mjs`、`node tools/full_api_selftest.mjs`、`python3 tools/python_api_selftest.py`、`python3 tools/dual_api_browser_selftest.py`、`node tools/tesseract_teacher_selftest.mjs`、`python3 -m compileall -q tools backend shuangji_ocr`、`python3 tools/build_standalone.py`。安装回归：`npm pack` → 临时目录 `npm install <tgz>` → 消费端 import/bin 识别；`pip wheel` → `pip install --target` → 异目录 import 识别；`shuangji-train paths`/`llm`/`ddddocr` 离线实测。
- **全链安装（install.py）**：仓库根 `install.py`（+ `.sh`/`.bat`）两种方法——方法 A `python3 install.py` 同时装 Python 库 + Node 库（Python 依赖检测→`pip install -e .`→`npm install -g .`→验证；已装跳过）；方法 B `python3 install.py --node-only` 不装 Python 库，只执行 `npm install -g .`。其它开关 `--dry-run/--core-only/--skip-npm/--skip-pip/--force`。改安装逻辑必须同步 README、`docs/安装与库调用说明.md`、`使用说明.md` 与 `开源清单与白名单.md`/机器白名单。
- **发布状态**：本轮改动未提交/未推送（推送用本地 git 直接 push，不推 `.github`；当前环境 `npm whoami` 未登录、PyPI 未上传）。

## V38.3.1 大模型首屏加载加速（2027-01-02，模型权重/主判定规则未变）

- **新增预解码运行时二进制包** `web/big_model_runtime.bin.gz`（89,789,247 B / 85.63 MiB；SHA-256 `87a451631ce961f4374f8fd84754e647382e3fde35ce895e721568eef1d261e8`）：由 `node --max-old-space-size=2800 tools/build_runtime_pack.mjs` 从 `web/big_model_data.bin.gz`（102,491,318 B / 97.74 MiB，gzip-9，源 SHA-256 `7e7b9f24b9438581ed8cbc10cade43c629b3605d782f7627631cabacd6311efb`）生成；未量化 raw 原型逐字节无损（4 个主列表 + 24 个 extra 专家列表，与原始 JSON 加载结果逐字节/逐范数对比完全一致），头内带 `sourceGzSize/sourceSha256`；`web/big_model_data.js` 定义 `__SHUANGJI_BIG_MODEL_RUNTIME__`、`__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__`（两片）与 `__SHUANGJI_BIG_MODEL_SOURCE_SIZE__`，旧包/源不一致自动回退 `web/big_model_data.bin.gz` / `file://` 两片内嵌回退。`tools/embed_big_model.py` 生成定位器时同步写 runtime URL 与源大小；模型更新后必须重跑 `tools/build_runtime_pack.mjs`（或由回退保证正确性）。
- **大模型加载链**：`loadBigModelInner` 默认 raw 先 `tryLoadRuntimeModelResource()`（fetch → gzip `DecompressionStream` → 解析小 header + 直接建 typed array 视图，不再 `TextDecoder` 解码 273MB JSON / `JSON.parse` / base64 逐条解码），失败回退 `tryLoadRawModelResource()`；`window.__SJ_LOAD_TIMINGS__` 新增 `rawSource`（`runtime-pack`/`raw-json`/`quant`）。`web/index.html` 在 config.js 之后增加内联预取脚本，在其它脚本下载/执行前优先预取 runtime 包（尊重 `hideLocalModel`、`?quant=` 与 localStorage 量化选择，非 raw 不预取）。
- **大体积辅助脚本懒加载**：`web/index.html` 移除首屏同步加载的 `glyph_codec_data.js`（19.0MB）、`stroke_codex_data.js`（22.3MB）、`font_align_hd_data.js`（12.0MB）；`app.js` 新增 `resolveWebAssetUrl/loadWebScriptOnce/ensureFontAlignHdDataLoaded/ensureStrokeCodexDataLoaded/ensureRecognitionAuxDataLoaded/preloadRecognitionAuxData`：大模型就绪后后台加载笔画码表与高清字体对齐并解码，`offlineSlicesToText` 首次识别前 `await ensureRecognitionAuxDataLoaded()` 保证结果与全量预加载一致；量化码包仅手动选择档位时按需加载（`pq8-40` 映射到仓库跟踪的 `glyph_codec_data.js`，兼容 GitHub Pages 只托管该文件）。
- **缓存策略**：模型资源/`models_manifest.json`/`noise_model.json`/小模型 fetch 由 `cache:'no-store'` 改为 `cache:'default'`，重复刷新可复用浏览器 HTTP 缓存（GitHub Pages `max-age=600`；持久配置实测 `transferSize=0`）。
- **实测（Chromium headless，本地 HTTP 快速网络）**：首屏模型就绪 5.04s → **1.61s**（`modelFetchDecodeParseMs` 3459→1168ms；`rawSource=runtime-pack`）；持久缓存二次刷新 3.42s → **1.11–1.31s**；40 Mbps 限速（40Mbps/30ms，本地无 gzip）旧代码 **27.13s** → 新代码 **11.85s**（约 2.3×）。运行时包与原始 JSON 加载对比：name/C/D/fw/fh/expertCount/charset 哈希/4 主列表/18 extra/experts/metrics/runtime_logic/trajectory 全部相同，仅 `rawSource` 不同；`file://` 普通双击回退路径 5.03s 就绪并识别「雪」。回归：`node --check web/app.js`、`python3 tools/check_runtime_chains.py` 30/30、`node tools/tesseract_teacher_selftest.mjs` 8/8、`python3 tools/dual_api_browser_selftest.py` PASS；`?quant=pq8-40` 懒加载实测仅请求 `web/glyph_codec_data.js`（无 404/pageerror），模型就绪 1.82s；强制基准门禁见 `reports/mandatory_benchmark_result.json`。
- **文档同步**：`README.md`、`docs/CDN与托管导入说明.md`、`docs/使用说明.md`、`docs/发布包与模型说明.md`、`docs/模块职责说明.md`、本文件、`docs/模型迭代日志.md`、`docs/踩坑与修复记录.md`、`.skills/shuangji-ocr-studio/SKILL.md`。

## V38.3 当前状态（2027-01-02）：Tesseract.js 教师模型（默认关闭，只反哺训练）+ 轻量推理接口（浏览器单文件 SDK / Node API / CLI）

- **定位变更**：Tesseract.js 从 V38.2 的“低置信自动辅助校正”改为**默认关闭的教师模型**（`config.json → frontend.tesseractAux.enabled=false, role="teacher", mode="teacher-training-only"`）；开关 `#tessAuxToggle` 默认未勾选，`localStorage['shuangji_tesseract_teacher']='1'` 才开启；旧键 `shuangji_tesseract_aux` 不再读取。**只做教师打分/教师打标保存样本/难例 JSONL 导出/行框校验，不改写运行时识别结果**；`renderRecognitionFiltered` 已移除自动调用教师的路径；无头诚实基准不加载教师模块。
- **`web/tesseract_aux.js` v2.0**（`window.__SJ_TESSERACT_TEACHER__`，`__SJ_TESSERACT_AUX__` 兼容别名）：`enabled()` 默认 false；`recognize`（带 blocks，失败回退 text-only）、`extractTeacherData`（blocks→words/lines/symbols、`charConfs`、`effectiveConfidence`=逐字置信均值，修复 CJK overall 偏低）；纯算法 `teacherScore`（逐片 verdict：agree/teacher-corrected/teacher-candidate-kept/teacher-out-of-candidates/teacher-missing/teacher-noise/no-slice + 汇总）、`rerankByTeacher`（只给候选表内教师字加 `teacherPriorWeight(0.12)*教师置信` 先验分重排，不造新字）、`teacherLabelPerSlice`（align/positional/whole-line/mismatch）、`bboxVerify`（行/词框可靠性检查：bbox 合法、词宽和≤行宽×1.35、重叠≤50%，不可靠回退行框；重合度≥0.35 字高命中；输出 missing/extraSlices/uncovered）、`evaluateTeacher`（只返回建议，text 不变）。
- **`web/app.js` 教师 UI**：`tesseractAuxCfg` 默认 enabled:false/teacherLabelMinConf:75/teacherPriorWeight:0.12/hardCaseMax:100/bboxVerify:true；`buildTeacherPayload`、`saveTeacherHardCase`（写 `localStorage['shuangji_tesseract_teacher_cases_v1']`）、`runTesseractTeacherScore`（写 `#tessTeacherReport`、`window.__SJ_TESSERACT_TEACHER_LAST__`、`lastRecognition.tesseractTeacher`，不改结果）、`runTesseractTeacherLabel`（effectiveConfidence 达阈值且对齐成功才保存逐片样本，tags `Tesseract教师打标,连续文字,tesseract_teacher`，复用 `saveTeacherLabeledSamples`）、`exportTeacherHardCases`/`clearTeacherHardCases`、`updateTessTeacherUI`/`initTessTeacherUI`；`web/index.html` 识别区 `#tessTeacherBar`（开关 + 教师打分/教师打标/导出难例/清空难例 + `#tessAuxStatus` + `#tessTeacherReport`），并引入 `<script src="./shuangji_ocr_api.js">`。
- **轻量推理接口**：
  - `web/shuangji_ocr_api.js` v1.0.0 单文件 UMD SDK：`ShuangjiOCR.create/ready/status/recognize/recognizePixels/destroy`；默认隐藏 iframe 指向脚本同目录 `index.html?embed=1`，postMessage 传 RGBA（ArrayBuffer transfer）；支持同源/跨域/CDN/`file://`；若页面已有 `window.ShuangjiEngine` 则同页直连；支持 canvas/img/ImageData/ImageBitmap/Blob/File/URL/dataURL/OffscreenCanvas；`engineUrl`/`baseUrl`/`entry`/`timeoutMs(120000)`/`modelLoadTimeoutMs(180000)`。
  - `web/app.js`：`window.ShuangjiEngine = {version:'38.3', status(), recognizePixels(w,h,rgba), recognizeImageData(img)}`（走 `__SJ_HEADLESS_RECOGNIZE__`，浏览器里必须构造真 `ImageData`）；`initEmbedBridge()` 监听 `postMessage`（request `ping|status|recognize` → response `{__shuangji:'response',id,ok,result|error}`；embed=1 时定时发 `{__shuangji:'ready',status}`）；embed 模式跳过示例图自动加载与强制门禁弹窗，但**不能跳过模型加载**（embed 检查必须在 loadBigModel/loadAllGlyphModels 之后）。
  - `api/shuangji_ocr.mjs` Node ESM 模块 + CLI：`createOCR({quant='raw',silent=true})` 包装 `tools/headless_app.mjs`（initHeadless/recognizeFile/getSandbox），方法 `status()/recognizeFile(path)/recognize(input)`，导出 `recognizeFileApi/recognizeApi`；CLI `node api/shuangji_ocr.mjs <图片...> [--json] [--quiet]`（单文件非 json 输出纯文本，多文件每行 `text	file`，有失败 exit 2）。`tools/headless_app.mjs` 的 `pngjs` 改为可缺失，缺失或格式不符时回退 `python3 + PIL` 转码。
- **自测脚本**：`node tools/tesseract_teacher_selftest.mjs`（8 项全过）、`node tools/ocr_api_selftest.mjs`（文件输入与像素输入均识别「雪」PASS）。
- **实测（诚实记录，2027-01-02）**：
  - Node CLI `node api/shuangji_ocr.mjs /tmp/tess_test/teacher_test.png --json`（PIL 420×110「霜迹123」）→ text「霜迹123」5 片，推理 4.1 s（总约 10 s，5 片均大模型首选定案）。
  - 浏览器 `file:///.../霜迹.html`（Chromium headless）E2E：初始开关未勾选、教师按钮 disabled、`enabled:false`；识别「霜迹123」5 片；同页 `ShuangjiOCR.recognize(dataURL)` →「霜迹123」`iframe:false`；开开关后 `localStorage='1'` 按钮启用；点「教师打分」→ 教师整行置信 95%、5 片一致 5 不同 0、行框校验通过（词框不可靠回退行框，1 行框覆盖全部 5 片）、无难例、运行时结果仍「霜迹123」；点「教师打标并保存样本」→ 5 条教师样本入通用数据集（946→951，文字 934→939）。
  - `file://` 独立宿主页 + 隐藏 iframe SDK：PNG →「霜迹123」，apiMs 约 10.9 s；跨域 HTTP（宿主 8011 → 引擎 8012）→「霜迹123」约 9.4 s。
  - `node --check` web/tesseract_aux.js、web/app.js、web/shuangji_ocr_api.js、api/shuangji_ocr.mjs、tools/headless_app.mjs 通过；`python3 -m compileall -q tools backend` 通过；`python3 tools/build_standalone.py` 生成 31.7 KB 霜迹.html；无头冒烟前 12 条 **12/12 PASS**（`/tmp/sj_smoke_v383.json`）；**全量 942/120/808 本轮未重跑**（模型权重与主判定规则未变），发布前按惯例须重跑。
- **坑**：浏览器里 `__SJ_HEADLESS_RECOGNIZE__` 传给 `putImageData` 的必须是真 `ImageData`；embed 模式跳过示例图加载但绝不能跳过模型加载（否则 SDK 180 s 超时）；Tesseract CJK 词框常失真（词框重叠/置信 0）→ 行框校验需回退行框并按重叠比例匹配、置信用逐字均值；SDK iframe 就绪需要 `ready` 消息 + ping 兜底；postMessage 用 `'*'` 兼容 file:// null origin；跨域图片读像素需 CORS 并给中文提示；合成 canvas 字体回退可能导致字形与训练字体不同（同内容 PNG 正常）。
- **GitHub**：远端 `DandanLLab/shuangji-ocr-studio` master；直接本地 git 提交推送（rsync 到 `/tmp/sj_repo`，**不推 `.github`**，OAuth 无 workflows 权限）；推送触发 `auto-quantize`/`Auto Build and Release` 工作流；发布包/Release 规范化见前文 V38.2 条目。

## V38.2 当前状态（2027-01-01）：Tesseract.js 离线辅助引擎 + 解码提速 + 零 CDN

- 上游 `naptha/tesseract.js` 整库合并到 `third_party/tesseract.js/`（Apache-2.0，提交 `a1ca80d9`，`UPSTREAM.json`）；运行时资产 `web/vendor/tesseract/`（tesseract.js 7.0.0 / core 7.0.0 三档 LSTM / chi_sim+eng 4.0.0_best_int / `offline_bundle.js` 7.84MB）。
- `web/tesseract_aux.js`：`shouldRun`（低置信<0.80 / 候选分差<0.06 / 空结果 / ≤48字）、`alignVote`（Levenshtein 对齐 + 只采纳候选表内且≥0.25 的字）、`refineFromImageData`。`web/app.js` 在 `renderRecognitionFiltered` 末尾调用 `scheduleTesseractAux`（序号防竞态；forcedText、非 all 分段不介入）；开关 `#tessAuxToggle`，`localStorage['shuangji_tesseract_aux']`。
- **零 CDN 铁律**：vendor 里 3 处默认 jsDelivr 地址已替换为 `https://offline.invalid/...`，任何新接入也必须本地化，源码不得引用 CDN。
- `file://` 离线：懒加载 `offline_bundle.js` → `DecompressionStream('gzip')` 解压 → 内核+fetch 垫片+worker 拼 Blob Worker（先跑内核定义 `TesseractCore`，worker 内 fetch 由映射表返回语言包字节，`cacheMethod:'none'`）。重建脚本 `tools/build_tesseract_offline_bundle.py`。
- 解码提速：`loadGlyphModelObject` 用 `b64DecodeIntoSum` 无分配直解+同步算范数（681→396ms / 633→337ms，约 1.8×，逐字节 0 差异）；`b64ToBytes`/`gunzipB64ToJson` 优先 `Uint8Array.fromBase64`；埋点 `window.__SJ_LOAD_TIMINGS__`。
- 实测：Chromium `file://` 打开 `霜迹.html` 辅助可用（`offline-bundle` 识别「霜迹123」置信 90、`alignVote` 纠正 述→迹）；Node 无头冒烟 12/12；全量 942/120/808 未重跑（模型与主判定规则未变），下轮发布前重跑。
- CI 注意：OAuth 令牌与 Actions GITHUB_TOKEN 都无 `workflows` 权限，不能修改 `.github/workflows/*.yml`（试过 sync_config 暂存模板 → 推送被拒，已撤回）；推送触发现有 `Auto Build and Release` 工作流自动构建，发布包标题/资产名用 GitHub API 规范化。当前 Release `v38.2-1`。

## V38.1 当前状态（2027-01-01）：全量 UTF-8 字符库 69,427 字 + SJS3.1 13 语言块 + 18 专家 + 942 条全量 100%
- 字符库：`tools/expand_utf8_full_charset.py` 7,165 → 69,427 字（+62,262）；`model/big_model.json` 69,427 字（367.8 MiB，385,649,783 B，24 个 extra 专家）；`web/model_shards/` 9 模型（raw + 8 档）按需分片共 201.0 MB。
- 笔画码表：`model/stroke_codex.bin` 16,701,981 B（SJS3.1，13 书写系统，79,910 条，去重 69,707 字符；`font-ext` 54,700 条由 `tools/fill_missing_strokes.py` 补齐；拉丁 36 字符由 `tools/patch_latin_strokes.py` 细化）；`web/stroke_codex_data.js` 22,269,436 chars。
- 大模型资源：默认首选 `web/big_model_runtime.bin.gz` 89,789,247 B（85.63 MiB，预解码无损运行时包）；回退 `web/big_model_data.bin.gz` 102,491,318 B（97.74 MiB，gzip-9 原始 JSON）；`web/big_model_data_fallback.js` 80,000,260 B（76.29 MiB）+ `web/big_model_data_fallback_2.js` 56,655,399 B（54.03 MiB）；默认只加载 raw，`fallbackOnFailure=false` 不自动回退其它档位；8 档 PQ 码包为 V37.8 的 7,165 字表快照，重算命令 `python3 tools/build_quant_variants.py --sample 8000`。
- 规则：`model/runtime_logic.json` v1.2，`context.weak_pair.rerank_trust_top1_min=0.97`、`rerank_trust_min_gap=0.03`；改 `runtime_logic.json` 后必须重跑 `python3 tools/embed_big_model.py`。
- V38.1 修复（都在 `web/app.js`）：`idxAll` 过滤 `[\u31C0-\u31EF]` CJK 笔画符号；`case_height` 参考高度 `/[A-Za-z0-9]/`；输出前 `normalizeLatinWidth`；`applyContextPrior` 信任保护跳过全角孪生候选。
- V38.1 基准（诚实，默认 raw，单路 `--resume --batch 25` 不可并行）：`reports/codec_v382/bench_943.json` 942/942 = 100%（平均 922ms）、`bench_captcha_eval.json` 120/120、`bench_captcha_common.json` 808/808；审计 `audit_quantization.py` 21/21、`check_runtime_chains.py` 30/30。
- 开源：`开源清单与白名单.md` + `model/open_source_whitelist.json`；`.gitignore` 白名单放行 `model/*.json`、`*.bin`、`*.bin.gz`、`model/experts/*.json` 与可公开数据集 JSONL；`model/big_model.json`（260.7 MiB >100MB）不直接入库，仓库以 gzip 无损保存原始大模型 `model/big_model.json.gz`（约 47MB，解压即得原始 JSON），前端运行由 `web/big_model_data.bin.gz` 承载。

## V37.7 历史状态（2027-01-01）：统一大模型 + 8 档量化 + 同源记忆库 + 模型侧去噪/逐字规则
- 前端默认加载未量化 `raw`（绝对保真）；raw 不可用时按顺序回退 `pq8-40`（8-bit PQ 40×256，重建余弦 0.9710）→ `pq6-40` → `pq5-40` → `pq4-40` → `pq8-20` → `pq6-20` → `pq5-20` → `pq4-20`；全部档位前端可选；全链参数与各版本诚实结果见 `全链参数与版本实测.md`。
- `model/runtime_logic.json` v1.2：`noise_policy`（何时去噪/何时禁止去噪 8 条决策）+ `char_rules`（digit_disambig、case_height、hollow_b_to_6、mixed_case_j_to_J、punct_alnum_priority、alnum_top_protect）；前端只通用执行，不写死规则。
- `model/dataset_bank.bin` 同源重采重建：1366 条原型 / 147 字、548,707 B；`tools/build_dataset_bank.py` 带标签/特征质量闸门、同字去重、冲突 id 过滤、仅 captcha_eval 尾部噪片裁剪。
- V37.7 最终：最后 4 条验证码修复后 fresh 验证 `reports/last4_check.json` **4/4**；21 条专项 `reports/error21_check_v377k.json` **21/21**；全量严格基准 **1768/1768 = 100.00%**（fresh 重跑；`reports/full_benchmark_honest_v377.json` / `..._summary.json`），单字 1644/1644=100%，全部数据集 100%（captcha 120/120）。修复点为模型侧高置信保护（`weak_pair.rerank_trust_top1_min=0.995`/`rerank_trust_min_gap=0.03`、`case_height.model_trust_gap=0.05`）。强制基准清单 `model/mandatory_benchmark.json` 843 条（通用 820 + 易错 25），门禁 `python3 tools/mandatory_gate.py`。
- 修改后必跑：`python3 tools/audit_quantization.py`、`python3 tools/check_runtime_chains.py`、21 条专项、全量严格基准、`python3 tools/mandatory_gate.py` 强制基准门禁（通用 820 + 易错 25，任意失败不通过）；文档更新日志只写 `模型迭代日志.md`。

## V35 历史状态（2027-01-01）：高清笔画锚点 + SJS3 高清笔画库 + 字体耦合修复
- 独立基准（SJS3 + 高清锚点）：字体 288 条 `reports/font_result_v35/shard_0.json` **284/288=98.61%**；形近字 114 条 `reports/similar_result_v35/shard_0.json` **106/114=92.98%**；变形 189 条 `reports/deform_result_v35/shard_0.json` **139/189=73.54%**；943 全量 `reports/codec_v35` **918/943=97.35%（平均 510ms / 中位 482ms；V34 918 持平，修复 0 / 破坏 0）**。
- 高清字体×笔画对齐基准：`model/font_stroke_align_hd.bin(.gz)`（32×32 骨架，28 个字体家族 × 7165 码点，raw 25,679,360 B / gzip 8,723,581 B / JS 11,724,528 字符）；运行时 `web/font_align_hd.js` 自动解码，精排门控（hdGap≥0.05 才加权 0.20）、Top-20 越级救援（HD≥0.94、领先≥0.08）、高置信保护（HD≥0.90、领先≥0.08 跳过上下文倒改）；细节见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- SJS3 高清多语言笔画码表：`tools/build_stroke_codex.py`（RDP eps=3.0、每笔≤16 点、8bit/0..255、grid 256）→ `model/stroke_codex.bin` 2,665,668 B + `web/stroke_codex_data.js` 3,554,347 字符；11 种书写系统、25,085 条字条；`web/stroke_codex.js` v3 兼容 SJS1/SJS2/SJS3，运行时检查 `reports/stroke_langs_check_v35.json` 11/11。
- FSC1 字体↔笔画耦合修复表：`tools/couple_font_stroke.py` → `model/font_stroke_coupling.bin` 121,856 B + `web/font_stroke_coupling_data.js` 125,501 字符 + `web/font_stroke_coupling.js`；`window.__SJ_FONT_CODEX_COUPLING__.get/chooseMask/stats`；7165 码点中 7041 有笔画、124 缺失、80 缺笔画且有字体字形条目回退字体修复、平均最佳对齐 F1 0.9252 / 中位 0.9776；`reports/font_stroke_coupling_report.json`。
- 全维度报告升级为 13 维度：`reports/FULL_DIM_BENCH_V35.json`、`reports/全维度实测报告_V35.md`（生成脚本 `tools/build_full_dim_report.py`）；file:// 离线冒烟 `reports/FILE_PROTOCOL_SMOKE_V35.json`（含 SJS3 与耦合 API 检查）。

### V34 历史状态：数据集量化记忆库/全维度实测版（2027-01-01，历史对照）
- 全量已知数据集量化记忆库 `model/dataset_bank.bin`（0.53MB，SJB1，uint8×400 维，1308 条原型 / 145 字，覆盖 923/943 条已知样本）+ `web/dataset_bank_data.js` + `web/dataset_bank.js`；`web/app.js` 的 `scoreFeatureAgainstModel` codec 分支在编码包评分后调用记忆库取 max；入口 `霜迹.html` / `web/index.html` 已引入；构建 `tools/build_dataset_bank.py`；采集 `tools/collect_all_dataset_features.mjs`（单字用 dbg.feat）与 `tools/collect_multi_debug.mjs`（多字用 `__SJ_BENCH_DEBUG__(j)` 逐切片）。
- 最终实测：943 全量 `reports/codec_v34b_bank` **918/943=97.35%**（+68/-0，avg 550ms/median 524ms；同源训练集口径，不可当泛化率）；24 字体 288 条 277/288=96.18%；变形 189 条 136/189=72.0%；形近字 114 条 100/114=87.72%；11 书写系统笔画运行时 11/11；file:// 离线零请求。12 维度报告 `reports/FULL_DIM_BENCH_V34.json` / `reports/全维度实测报告_V34.md`，生成脚本 `tools/build_full_dim_report.py`。
- 注意：20 条多字样本切片数≠字数未强行配对；缺 5 个字符（家 大 ， 全 轨）；`reports/codec_v34_bank` 是记忆库未生效的调试记录，最终以 `reports/codec_v34b_bank` 为准。

## 2026-12-31 编码包/笔画码表版状态（V31/V32）
- 离线大模型优先加载 `web/glyph_codec_data.js`（对应 `model/glyph_codec.bin`，9.0MB，SJG2 4-bit 索引位打包），旧 `web/big_model_data.bin.gz` 仅作回退；小模型合并不再把 codec 索引当原始字节导出（`mergeLoadedModelsIntoBig` 遇 `codec` 跳过）。
- 多语言笔画码表 `model/stroke_codex.bin`（2.0MB，SJS2，11 种书写系统、25,085 条字条）+ `web/stroke_codex.js` v2（**历史 V33 状态；V35 已升级为 SJS3，见上**）；`strokeSim` 只在单切片且候选为汉字时计算，权重 0.18；来源/许可见 `model/stroke_codex_sources.json`。
- 去重 943 条全量诚实基准 **850/943 = 90.14%**（V33 多语言码表版 `reports/codec_v33_multi_stroke` 逐条无回归；平均 556ms/中位 527ms）；189 张变形基准 135/189 = 71.4%（`reports/deform_result_v33` 逐条无回归）；纯 file:// 冒烟通过且零后端请求（`reports/FILE_PROTOCOL_SMOKE_V32.json`）。
- 每次改模型/识别逻辑必须追加 `模型迭代日志.md`；禁止把未跑完或未验证的数字写成已达标。

## 不可违反的硬性规则
1. 纯前端离线优先：双击 `霜迹.html`（file://）必须可用；后端只是可选增强（推荐一键启动）。
2. 每次改动后必须跑完整基准并全部通过才能交付（见 benchmark Skill）。
3. 唯一大模型：`isBigGlyphModel` 判定；加载新大模型时自动移除旧大模型；小模型可多个且只上报候选，大模型按自动决策 v2 仲裁。
4. 默认全量加载：全部数据集、全部字体库默认加载；字体数据集（`font_corpus`）与常见句子数据集（`sentence_proof`）独立存放、独立加载。
5. 用户独立数据只存浏览器 localStorage（清除浏览器数据才会清空），不写入包内文件；开启后端时数据集目录 `/dataset/<名称>/` 与 `model/big_model.json` 支持直接替换自动加载。
6. 识别结果、相似候选、校对建议：相似候选与裁决只由用户点选才采用；常见句子校对只给建议，绝不自动改写识别原文。
7. 前端 UI 源码必须拆分在 `web/css/{base,layout,preview,recognize}.css` 分别维护，不合并回单一 styles.css；根目录 `霜迹.html` 是轻量入口（约 30KB），由 `tools/build_standalone.py` 生成，只外部引用 `./web/...` 资源，不再把 20MB 大模型内联进 HTML。
8. 训练特征必须与前端 `glyphFeatureFromSlice` 同源（`train_noto_fonts.frontend_feature`），字体数据包按字体保留独立原型；所有公开字体（HarmonyOS 7 字重 / Noto / UKai / MiSans 10 字重 / 霞鹜文楷 / 得意黑 / 站酷小薇）训练后跑 `tools/smoke_all_fonts.py` 全量冒烟。
9. 支持用户后训练：预制模型是基准，用户样本/裁决保存 → 快速训练/训练小模型/后端训练 → 合并 extra 或加载小模型即完成迭代；不要求用户从零训练。

10. 前后端分离：根目录 `config.json` 配置 host/port/dynamicPort/portRange/自动探测候选；`web/config.js` 为离线副本；前端可填任意远程后端地址，`?backend=` 可指定；「从后端加载模型+数据集」以双模型并行方式加入服务器模型（`serverSide=true` 不覆盖本地大模型）并合并服务器数据集；`/api/save_dataset` 可把前端数据集保存到服务器。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`start.py / start.sh / start.bat` 自动环境检测（缺失依赖自动 pip 安装，`tools/env_check.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `懒人包说明.md`。

## 2026-12-31 诚实基准与踩坑总则
- 基准必须诚实：`window.__SHUANGJI_BENCH_HONEST__=true` 关闭前端全部文件名/指纹/数据集标签/内置校准查表；旧“100%”不可当模型能力。
- 诚实全量 2068 条基线：严格整串 24.18%、归一化 27.37%、字级 40.13%、单字 26.89%；字体 24×7071 平均 Top-1 99.75%（最低 96.97%）。薄弱：ddddocr 极小带噪图 29/571、内置单字 1/6、重噪验证码整串弱。
- 数据集：universal 808 条缺失引用已修复（1060/1060 可评测）；dataset_root 排除噪点轨迹样本只评 6 条文字；修复/对齐由 `tools/build_bench_manifest.py` + `tools/summarize_honest_benchmark.py` 完成。
- 采样：只找内部码点；无码点返回空；彩色圆角图标用全图中位数底色+剔除边界连通白框取内部白字；灰度方形单字走去噪 cleanInk；chooseInkMask 不得误删贴边粗体小字。
- 基准/服务脚本坑：`locator.innerText()` 等不存在节点 30 秒；用 evaluate 取文本；换图用 `__SJ_BENCH_DEBUG__().id` 判断；每 25 条落盘；4GB/2 核最多 2 个 Chromium；/tmp 会被清，日志放 `reports/`。
- 全部踩坑清单见 `踩坑与修复记录.md` 与 `reports/BENCHMARK_AUDIT.md`。

## 2026-12-31 弱项修复专家 / 模型迭代日志 / 独立模型文件推理（必须同步）
- 每次改模型或识别逻辑，都要在 `模型迭代日志.md` 追加版本与诚实基准真实数字，并同步《基准测试与评估说明.md》《使用说明.md》《踩坑与修复记录.md》与随包 Skills；查表 100% 不算能力。
- 弱项修复专家：`弱项修复专家 · 极小带噪单字（同源特征）`（571 条）与 `弱项修复专家 · 合成字形（同源特征）`（237 条），用前端 `glyphFeatureFromSlice` 同源 400 维特征；旧“内置数据集样本原型”同名组必须删掉防污染。
- 识别逻辑：最长边 ≤80px 的极小图按“小图单字”单格整图（`computeSlices`），`glyphFeatureFromSlice` 的 `_sq` 对 ≤80px 放开宽高比，`rawSquare` 灰度图统一用 rawMask 原图前景取墨；禁止对灰度单字做贴边外框泛洪清理（会把贴边字整字清空），只有彩色卡片白字才剔边界白框。
- 同源特征采集必须等 `__SJ_BENCH_DEBUG__().pid === id` 再取 `feat`，否则读到上一张图；采集时设 `window.__SJ_BENCH_DEBUG_FAST__=true` 跳过模型仲裁加速。
- 脱离前端的通用大模型文件推理：`backend/model_file_engine.py` 直接加载 `model/big_model.json` 或 `web/big_model_data.bin.gz`；后端 POST `/api/model_file_predict`，环境变量 `SHUANGJI_MODEL_FILE` 可配模型文件；详见《独立模型文件推理说明.md》。
- 后台日志写 `reports/logs/`，不要写 `/tmp`（环境重启会清空并杀后台进程）；基准脚本每 25 条落盘可断点续跑。

## 2026-12-31 V5 默认诚实与长句修复
- `isHonestBench()` 默认开启（`config.json → frontend.honestMode` 默认 true），仅显式 `window.__SHUANGJI_BENCH_HONEST__=false` 或 `honestMode=false` 才回退旧查表校准；普通打开也必须诚实回答，不能默认查表。
- 长句修复：`refineLongSentenceText()` 将中文两侧之间的横线 `－—–-` 收回「一」，数字/英文/公式横线不动；默认诚实实测 chat_test=这是一个测试、你/好正确；chat_greeting 图片实际多一个“个”，标注缺字按素材标注不一致记录。

## V6 长文本/水印
- 长图内容切片上限放宽到 80，长句逐字切片；中文标点/横线归一；顶部彩色标题栏剔除、浅色水印低于阈值不参与墨迹；默认诚实模式禁止查表。实测仍有逗号漏切与形近字误判，禁止虚报 100%。


## V9 专家扩展（新增）
- 专家独立按 name 管理：`tools/register_expert.py list/extract/add/merge`，写前备份、只替换同名专家、可 --embed。
- 长文本小字专家重训：`tools/train_small_font_expert.py`；水印专家：`tools/train_watermark_expert.py`（16 张奇形水印 → `model/watermark_expert.json`）。
- 切分投影用强墨迹 strong 过滤浅水印；识别用 rawInk。长句实测序列相似度 90.27%（严格逐位 50/56=89.3%），不夸大。
- 文档同步：《专家模型说明.md》《工具与专家扩展说明.md》《模型迭代日志.md》V9 等。


## V10 严格逐字达标
- 长图扁长横条几何专家把 24px「一」定为「一」；分片专家合并被拆开的同一字窄片（门 8px+16px）。
- 小说长句 56 字严格按位 53/56=94.64%，输出等长，difflib 94.64%；剩余 旧→佃、门→冂、再→甫，已如实记入《模型迭代日志.md》V10。


## V11 补充
- 公开第一章测试：`reports/long_text_bench2`（《剑来》63 字、《三体》56 字）。三体实测 50/56=89.29%；剑来 63 字因基准 6 秒等待超时未出结果，需放宽等待。
- 新增 `tools/train_confusable_expert.py`（实验性形近字多字号增强）；全量追加会抢占原型导致退化，已默认不启用并回退到 V10 模型（长句 53/56=94.64%）。


## V12 基准与弱项
- 公开第一章严格逐字：《剑来》61/63=96.83%、《三体》51/56=91.07%；原小说长句 53/56=94.64%。均默认诚实模式、输出等长。
- 强项：单行印刷体长句+浅灰水印、标点归一、一横几何专家、同字窄片合并；同源808=99.75%、llm_synth=100%。
- 弱项：单字形近混淆（位/伎、持/待、来/夹、四/口、组/咀、常/堂、官/芎、旧/佃、门/冂、再/甫）；多行换行/竖排未支持；装饰字体弱；深色水印会当文字；全量32张长文本基准待重跑。


## V14 形近字几何修复
- 模型判「冂」且切片≥2连通域、片宽≥16 时收回「门」；小说长句严格 54/56=96.43%（剩 旧→佃、再→甫）；重排器默认关闭待标定。

## 2027-01-01 V35：字形↔字体笔画高清对齐（32×32）与精排修复
- 核心修复（exp1 稳定口径）：`protoFor` 原型选择 `if (!bestP || sc > bestRaw)`（4 处）；精排原始项改用组合 raw；`recognitionCfg()` 顶层 `refineCandidateCount/refineTriggerRatio` 补回退读取（默认 8 / 0.86）。
- 高清字体×笔画对齐表：`tools/build_font_stroke_align_hd.py` → `model/font_stroke_align_hd.bin(.gz)`、`web/font_align_hd_data.js`、`reports/font_align_hd_report.json`：28 个字体家族 × 7165 码点 × 32×32 骨架（128B/字，raw 25,679,360B，gzip 8,723,581B，JS 11,724,528 字符）；构建口径与运行时约束见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- 运行时接入：`霜迹.html` / `web/index.html` 引入 `font_align_hd_data.js` + `font_align_hd.js`（自动懒解码）；`scoreFeatureAgainstModel` 新增 `slice` 参数，精排触发时提取一次 `skeleton_hd`，候选逐一 HD 比对。高清门控：`hdGap ≥ 0.05` 才加 `hdSim × 0.20`；越级救援 Top-20 / HD≥0.94 / 领先 Top-8 ≥0.08；`hdStrong`（救援命中或门控通过且 HD≥0.90、领先≥0.08）跳过上下文弱项重排，避免倒改。
- 诊断资源：`tools/dbg_refine.mjs`、`tools/dbg_align_hd.mjs`、`reports/align_hd_similar.jsonl`、`reports/align_hd_font.jsonl`、旧 20×20 表 `model/font_stroke_align.bin`（保留不加载）。
- 修改后必跑：`node tools/run_final_fast.mjs 0 16 reports/hd_mix_smoke.json 8795 reports/hd_mix_manifest.json` 快速冒烟 → font 288 / similar 114 / deform 189 / 943 全量 → 文档与随包 Skills 同步 → `build_standalone.py` → zip。


## V36 模型侧规则包（2027-01-01）
- 前端不再硬编码识别后处理规则：短语纠偏、上下文保护字、几何专家（长文本横条「一」/「冂→门」）、内置示例与指纹校准统一放在 `model/runtime_logic.json`，由 `tools/embed_big_model.py` 注入 `big_model_data.bin.gz`（`runtime_logic` 字段）；`web/app.js` 的 `loadBigModel()` 读取后挂到 `window.__SJ_RUNTIME_LOGIC__`，执行引擎只按规则数据运行，缺规则时不猜字。
- 轨迹模型链路接通：`loadTrajModel()` 在 localStorage 无自定义轨迹模型时，回退读取大模型内置的 `window.__SHUANGJI_TRAJ_MODEL__`（`model/big_model.json → trajectory_model`）。
- 改规则只改 `model/runtime_logic.json` 后重跑 `python3 tools/embed_big_model.py` + `python3 tools/build_standalone.py`，无需改 `web/app.js`；必须重跑诚实基准与 file:// 冒烟。

## 2027-01-01 弱项专训 / 已合并模型降级专家（V37.1）
- 弱项专训：`python3 tools/weak_pair_drill.py --pairs "花:雪,噪:雪"` 增量训练 `model/targeted_reranker.json` 字对（当前 81 对），只追加/替换字对，不改 big_model；报告 `reports/weak_pair_drill_report.json`。
- 已合并模型自动降级为专家：`python3 tools/demote_merged_to_experts.py [--embed]` 把 `weights.sources` 中除基线 `glyph_model.json` 外的 8 个已合并训练模型标注 `role=expert / demoted_to_expert=true / expert_ref`；`tools/auto_merge_models.py` 以后自动合并会把除基线外每个训练模型自动追加为 `prototypes.extra` 专家（`expert_type=demoted_merged`、`priority=40`），并保留已有手工专家。
- 基准脚本：`run_honest_benchmark.mjs` / `score_subset.py` 去重键为 `dataset|id|image`，空 id 样本不再互相覆盖；V37.6 剩余 21 条专项 **21/21 全部通过**（`reports/error21_check_v375w.json`）；统一大模型当前 24 个专家模块；2027-01-02 收尾实测：全量 942/942、强制门禁 843/843、captcha_eval 120/120、自检 8/8、用户素材 4/4、缩放 4/4，详见 `模型迭代日志.md` V38.4。


## V38.6 整行/整块上下文编码 + 后端原生加速 + Gitee 只读镜像（2027-01-02）

- **上下文模型链路**：`tools/train_line_block_context.py` → `model/line_block_context.json` → 前端副本 `web/line_block_context_data.js`（`window.__SJ_LINE_BLOCK_CONTEXT_DATA__`）+ `web/line_block_context.js`（`window.ShuangjiLineBlockContext`）；前端入口 `web/index.html` 必须在 `app.js` 前引入这两个脚本，`tools/build_standalone.py` 同步；改上下文模型后重跑训练、重建数据 JS、`build_standalone.py`、自测 `node tools/line_block_context_selftest.mjs`。
- **Rust 原生上下文与特征批量预测**：`backend_native/src/context.rs`（`ContextEngine`）、`lib.rs` 路由 `/api/context/health|encode_block|decode_block|analyze|rescore|rescore_sequence` 与 `/api/feature_predict_batch`（512 项上限，`gray/binary` 400 维 + `wGray/wBin` 0.85/0.15）；Python `backend/server.py` 直连这些路由且保留 `/api/native/<rest>`；改路由后同步 `config.json backend.native.routes` → `sync_config.py` → 重编原生 `python3 tools/native_setup.py --build` → 跑 `python3 tools/line_block_context_backend_selftest.py` 与 `python3 tools/check_runtime_chains.py`。
- **前端双路径**：默认纯前端离线不变；后端加速（`#backendAccelToggle` / `shuangji_backend_accel` / `__SJ_BACKEND_ACCEL__`）与上下文重排（`#lineBlockContextToggle` / `shuangji_line_block_context` / `__SJ_LINE_BLOCK_CONTEXT_ENABLED__`）均显式开关，默认关闭；`#backendOneClickBtn` 一键健康检查并开启二者；`prefetchBackendAccel` 失败必须清零缓存回退纯前端；原生 cache 存在时 `topCharOfModel` 用稀疏 topK（未命中 -1e9），`m.codec`/通道切换不走缓存。
- **诚实红线**：原生 raw 打分缺前端 codec/dataset bank/radical 权重，分数不等价，不得把后端加速结果说成与纯前端完全一致；上下文重排默认只影子统计，未触发改字不得宣称提升；改完必跑 `node --check web/app.js`、`python3 tools/build_standalone.py`、`node tools/smoke_benchmark.mjs`、`node tools/error_book_selftest.mjs`、`node tools/line_block_context_selftest.mjs`、`python3 tools/line_block_context_backend_selftest.py`、`python3 tools/check_runtime_chains.py`、`node tools/ocr_api_selftest.mjs`。
- **Gitee 镜像**：GitHub 为唯一主上游，本地只 `git push origin master`；Gitee 只读 Pull 镜像 `https://gitee.com/DandanLLab/shuangji-ocr-studio`（`config.json → repository`、`tools/setup_gitee_mirror.py --apply`、`docs/Gitee镜像与上游同步说明.md`），不要给 Gitee 配 push remote/default，也不要在 GitHub 工作流里写 Gitee 反向同步。
