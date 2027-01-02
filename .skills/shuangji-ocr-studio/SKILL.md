# Skill：霜迹 OCR 工坊（离线前端）开发总则

## 何时使用

修改 `web/` 前端源码、数据集、字体库、后端接口、构建打包或交付前。

## 必读

`docs/SKILL.md`、`docs/模块职责说明.md`、`docs/使用说明.md`、`docs/基准测试与评估说明.md`、`.skills/shuangji-benchmark-eval/SKILL.md`。

## 架构与关键函数

- **入口**：根目录 `霜迹.html` 约 30KB 轻量入口，由 `tools/build_standalone.py` 生成，外部引用 `web/`；源码入口 `web/index.html`。
- **唯一大模型**：`isBigGlyphModel` / `addLoadedGlyphModel`（新大模型替换旧大模型）；`loadBigModel` 失败回退 `loadAllGlyphModels` 逐个加载小模型。
- **识别打分**：`glyphFeatureFromSlice`（20×20 灰度+二值特征）→ `topCharOfModel`（原始分 + 相似字结构级精排，输出 `candidates` Top-6）→ `bestGlyphModelMatch`（小模型上报加权共识，大模型自动决策 v2）→ `offlineSlicesToText`（逐片识别、整图校准）。
- **自动决策 v2**：①精确校准（仅非诚实模式允许查表）直通；②大模型与小模型一致→一致性加权；③小模型共识率≥55% 且领先≥0.04→采纳小模型共识；④大模型<0.36 且小模型≥0.46→让位小模型首选；⑤默认大模型首选定案。诚实模式默认开启（`config.json → frontend.honestMode=true`），禁用文件名/图像指纹/数据集标签查表。
- **结果渲染**：`renderRecognitionFiltered` 保留 `.similar-panel`（相似候选 Top-6，点选填入）与 `.adjudicate-panel`（裁决：采用大模型裁决/采用相似结果/手动修改）。
- **校对**：`proofreadSentence` / `window.__SHUANGJI_PROOFREAD__` 只显示建议，绝不改识别原文；错题本（`window.__SHUANGJI_ERROR_BOOK__`）自动收集低置信/教师分歧/教师失败切片，人工确认才入库。
- **数据集加载**：`appendBuiltinDatasets` 默认全量加载；`font_corpus` 与 `sentence_proof` 独立，不并入通用合并数据集；`window.__SHUANGJI_COMMON_SENTENCES__` 来自 `web/builtin_sentences_data.js`。
- **字体库**：`parseFontCmap`（cmap format 4/12）→ `importFontBuffer` / `importInstalledFont`；`registerProjectFonts` 注册项目字体；`scanCommonSystemFonts` 探测系统字体；`autoListBrowserFonts` 用 `queryLocalFonts()`；`autoListBackendFonts` 接 `/api/fonts` + `/api/font_file`（TTF/OTF/WOFF/WOFF2/TTC）；后端 `autoScanBackendDatasets` 调 `/api/datasets`。
- **框选兼容**：`boxOverlay` pointer 事件 + `setPointerCapture` + window 级 `pointerup`/`pointercancel` 兜底；拖动 `preventDefault()`、`touch-action:none`；变化后 `persistStore()`；`pagehide`/`visibilitychange` 落盘。
- **存储**：用户独立数据存 `localStorage['shuangji_ocr_studio_store_v2']`（`persistStore` 三级精简），不写入包内文件。
- **离线自检**：`runOfflineSelfCheck`（`#offlineSelfCheckBtn` / `#offlineSelfCheckResult`）8 项全过才算通过。
- **后端加速与上下文**：`#backendOneClickBtn` 一键连接并启用；`prefetchBackendAccel` 64 片分批请求 `/api/native/feature_predict_batch`（失败回退 `/api/feature_predict_batch` 再回退纯前端）；`window.ShuangjiLineBlockContext`（`web/line_block_context.js`）做整行/整块上下文重排；详见 `docs/整行整块上下文编码与后端加速说明.md`。
- **教师模型**：Tesseract.js 教师默认关闭（`web/tesseract_aux.js` v2.0），开机只通过显式开关做打分/打标/难例/行框校验；ddddocr/ONNX/LLM 教师仅后端训练辅助；**均不改写运行时识别结果**。

## 双轨 API / 可安装库 / 原生后端

- 全量 API（43 方法）与轻量 API（只推理）共享 9 个识别参数与返回结构；改 `web/app.js` 参数/返回结构时必须同步 `web/shuangji_ocr_api.js`、`web/shuangji_full_api.js`、`api/shuangji_ocr.mjs`、`api/shuangji_full.mjs`、`api/shuangji_bridge.mjs`、`shuangji_ocr/` 与 API 分册，并重跑 `tools/ocr_api_selftest.mjs`、`tools/full_api_selftest.mjs`、`tools/python_api_selftest.py`、`tools/dual_api_browser_selftest.py`。
- 浏览器 SDK / Node / Python 均可选接后端：传 `backendUrl/backendKey/backendAccel/lineBlockContext`（或 `backend:{url,key,accel,context}`）；不传后端参数保持纯本地离线，后端不可用自动回退。
- npm 包 `package.json` 的 `files` 排除 `model/big_model.json`、`model/opensource/**`、备份与 `__pycache__`；pip 包只装 `shuangji_ocr/`，`setup.py` 构建时生成 `_install_config.py`；运行时定位/数据目录三处（`api/shuangji_runtime.mjs`、`shuangji_ocr/_runtime.py`、`tools/training_paths.py`）必须同口径。
- 原生后端在 `backend_native/`（Rust，`/api/native/*`）；Python 后端 `backend/server.py` 负责鉴权、训练/合并、字体扫描、教师辅助、托管与代理，默认纯标准库；一键启动/安装脚本检测环境并按需安装 Python/Node 与原生构建前置。
- 说明文档同步：`docs/安装与库调用说明.md`、`docs/api/00-接口总览与分册导航.md`、`README.md`、`docs/架构与设计思路.md`、`docs/模块职责说明.md`、`docs/开源清单与白名单.md`；更新记录只写 `docs/模型迭代日志.md`，踩坑写 `docs/踩坑与修复记录.md`。

## 前端 UI 约定

- CSS 分文件：`web/css/base.css`、`layout.css`、`preview.css`、`recognize.css`；禁止合并回单一 `styles.css`。
- 保留全部既有元素 id（`#fileInput`、`#sourceCanvas`、`#boxOverlay`、`#matchOutput`、`#labelInput`、`#saveSampleBtn`、`#offlineSelfCheckBtn`、`#offlineSelfCheckResult`、`#demoLongBtn`、`#demoSquareBtn`、`#importFontBtn`、`#fontFileInput`、`#querySystemFontsBtn`、`#systemFontList`、`#exportFontCmapBtn`、`#backendOneClickBtn`、`#backendAccelToggle`、`#lineBlockContextToggle`、`#errorBookCard` 等）。

## 修改后必做

1. `node --check web/app.js`
2. 改了数据集/字体/句子数据：`python3 tools/build_font_dataset.py`、`python3 tools/build_common_sentences.py`
3. `python3 tools/build_standalone.py`
4. 按 `.skills/shuangji-benchmark-eval/SKILL.md` 跑冒烟、强制门禁 `python3 tools/mandatory_gate.py` 与回归，全部通过。
5. 仅 GitHub 主上游：本地 `git push origin master`；Gitee 由只读镜像自动同步，不向 Gitee 推送。
