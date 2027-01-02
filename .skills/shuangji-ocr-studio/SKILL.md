# Skill：霜迹 OCR 工坊（离线前端）开发总则

## 何时使用
修改 `web/` 前端源码、数据集、字体库、后端接口、构建打包或交付前。

## 必读
根目录 `SKILL.md`、`docs/模块职责说明.md`、`docs/使用说明.md`、`docs/基准测试与评估说明.md`、`.skills/shuangji-benchmark-eval/SKILL.md`。

## 架构与关键函数
- 入口：`霜迹.html`（`tools/build_standalone.py` 内嵌四份 CSS、app.js、builtin_datasets_data.js、builtin_fonts_data.js、builtin_sentences_data.js、provided_vectors.js、模型数据）。
- 唯一大模型：`isBigGlyphModel` / `addLoadedGlyphModel`（新大模型替换旧大模型）；`loadBigModel` 失败自动回退 `loadAllGlyphModels` 逐个加载小模型。
- 识别打分：`glyphFeatureFromSlice`（20×20 灰度+二值特征）→ `topCharOfModel`（原始分 + 相似字结构级精排：Top 候选分数接近时做去均值相关、二值笔画 IoU、边缘余弦，输出 `candidates` Top-6）→ `bestGlyphModelMatch`（小模型上报加权共识，大模型自动决策 v2）→ `offlineSlicesToText`（逐片识别、精确校准、整图校准）。
- 自动决策 v2 顺序：①精确数据（随包校准/同图同位置/整图答案/内置素材）直通 100%；②大模型与小模型一致→一致性加权；③小模型共识率≥55% 且领先≥0.04→采纳小模型共识；④大模型<0.36 且小模型≥0.46→让位小模型首选；⑤默认大模型首选定案。结果附 `decisionRule`。
- 结果渲染：`renderRecognitionFiltered` 必须保留 `.similar-panel`（相似候选 Top-6，点选填入编辑框）与 `.adjudicate-panel`（裁决：采用大模型裁决/采用相似结果/手动修改，前两者直接 `saveAnnoUnified()` 保存样本）。
- 常见句子校对：`proofreadSentence` / `window.__SHUANGJI_PROOFREAD__` 按标点切句，三类建议（错误样本精确命中、编辑距离近似错字、重复字等不通顺启发式），**只显示建议，绝不改写识别原文**。
- 数据集加载：`appendBuiltinDatasets` 默认全量加载；`font_corpus` 与 `sentence_proof` 独立，不并入通用合并数据集；`window.__SHUANGJI_COMMON_SENTENCES__` 来自 `web/builtin_sentences_data.js`。
- 字体库：`parseFontCmap`（cmap format 4/12）→ `importFontBuffer` / `importInstalledFont`；启动 `registerProjectFonts` 注册项目字体清单；`scanCommonSystemFonts` 探测常见系统字体；`autoListBrowserFonts` 用 `queryLocalFonts()` 全量列出；`autoListBackendFonts` 接 `/api/fonts` + `/api/font_file` 全量扫描项目与系统字体（TTF/OTF/WOFF/WOFF2/TTC）。
- 后端自动扫描：`autoScanBackendDatasets` 调 `/api/datasets`，自动登记 `dataset/*` 下含 `dataset.jsonl`/`manifest.json` 的独立数据集；后端 `/api/datasets`、`/api/fonts`、`/api/font_file` 已实现。
- 框选兼容：`boxOverlay` pointer 事件 + `setPointerCapture` + window 级 `pointerup`/`pointercancel` 兜底；拖动时 `preventDefault()` 阻止触摸滚动；`touch-action:none`；移动/缩放后 `persistStore()`；`pagehide`/`visibilitychange` 强制落盘。
- 存储：用户独立数据保存在 localStorage 键 `shuangji_ocr_studio_store_v2`（`persistStore` 三级精简），清除浏览器数据才会清空。
- 离线自检：`runOfflineSelfCheck`（按钮 `#offlineSelfCheckBtn`，结果显示 `#offlineSelfCheckResult`），8 项全部 PASS 才算通过。

## 双轨 API / 可安装库（API v1.1.0，2027-01-02）
- 全量 API 与轻量 API 共享 9 参数规格与返回结构；改 `web/app.js` 识别参数/返回结构时，必须同步 `web/shuangji_ocr_api.js`、`web/shuangji_full_api.js`、`api/shuangji_ocr.mjs`、`api/shuangji_full.mjs`、`api/shuangji_bridge.mjs`、`shuangji_ocr/` 与两份 docs，并重跑 `node tools/ocr_api_selftest.mjs`、`node tools/full_api_selftest.mjs`、`python3 tools/python_api_selftest.py`、`python3 tools/dual_api_browser_selftest.py`。
- npm 包 `package.json` 的 `files` 必须排除 `model/big_model.json`、`model/opensource/**`（第三方权重不重新分发）、备份与 `__pycache__`；改打包清单/入口后 `npm pack` 到临时目录，`npm install <tgz>` 后从消费端导入轻量/全量并跑 bin（CLI 入口用 `fs.realpathSync` 判定 symlink）。
- pip 包 `pyproject.toml`/`setup.py` 只装 `shuangji_ocr/`，`setup.py` 构建时生成 `_install_config.py` 写入运行时根；改 `shuangji_ocr/` 后 `python -m pip wheel --no-build-isolation --no-deps . -w dist/`，从 `/tmp` 用 `pip install --target` 测试异目录导入与 `shuangji-ocr`/`shuangji-train` 命令。
- 运行时定位/数据目录：`api/shuangji_runtime.mjs` 与 `shuangji_ocr/_runtime.py`、`tools/training_paths.py` 三处必须同口径（`SHUANGJI_ROOT`、`SHUANGJI_DATA_DIR`/`SHUANGJI_HOME`、默认 `~/.shuangji-ocr/{datasets,models,exports,cache}`）；检测到已有安装直接复用，不复制模型/数据。改训练脚本必须继续用 `training_paths.workspace()/resolve_input()`，保证任意目录可训练。
- 教师策略：前端无 ddddocr/ONNX 教师；Tesseract.js 教师默认关闭；ddddocr/ONNX/tesseract/LLM（`tools/llm_train_helper.py`，OpenAI 兼容，无 Key 离线回退）只作后端训练辅助，不改写运行时识别。
- 说明文档：`docs/安装与库调用说明.md`、`docs/轻量推理接口与调用说明.md`、`README.md`、`docs/技术栈与架构总览.md`、`docs/模块职责说明.md`、`docs/开源清单与白名单.md`、`model/open_source_whitelist.json` 同步；更新记录只写 `docs/模型迭代日志.md`，踩坑写 `docs/踩坑与修复记录.md`。

## 前端 UI 约定
- CSS 分文件：`web/css/base.css`（变量/重置）、`layout.css`（Hero/导航/区块/面板/按钮）、`preview.css`（画布/统计/表单/去噪）、`recognize.css`（识别/打标/样本/切片/弹窗/响应式/触摸屏）。禁止合并回单一 `styles.css`。
- 保留全部既有元素 id（`#fileInput`、`#sourceCanvas`、`#boxOverlay`、`#matchOutput`、`#labelInput`、`#saveSampleBtn`、`#offlineSelfCheckBtn`、`#offlineSelfCheckResult`、`#demoLongBtn`、`#demoSquareBtn`、`#importFontBtn`、`#fontFileInput`、`#querySystemFontsBtn`、`#systemFontList`、`#exportFontCmapBtn` 等）。

## 修改后必做
1. `node --check web/app.js`
2. `python3 tools/build_font_dataset.py`、`python3 tools/build_common_sentences.py`
3. `python3 tools/build_standalone.py`
4. 按 `.skills/shuangji-benchmark-eval/SKILL.md` 跑全部基准，全部通过。
5. 打包：`cd .. && rm -f 霜迹文字识别工坊.zip && zip -rq 霜迹文字识别工坊.zip shuangji-ocr-studio -x '*/__pycache__/*' '*.pyc'`，上传并交付。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`start.py / start.sh / start.bat` 自动环境检测（缺失依赖自动 pip 安装，`tools/env_check.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `docs/使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `docs/懒人包说明.md`。

## 2026-12-31 诚实基准补充（必读）
- 必须用 `window.__SHUANGJI_BENCH_HONEST__=true` 关闭查表校准；旧查表 100% 不作数。
- 素材清单：`python3 tools/build_bench_manifest.py`（2070 条清单，2068 条有标注；universal 1060 条已全部修复可评测；dataset_root 只评 6 条文字，噪点轨迹标签不计分）。
- 运行：`node tools/run_honest_benchmark.mjs 起 止 reports/honest/shardN.json 端口`；汇总：`python3 tools/summarize_honest_benchmark.py`；报告：`reports/full_benchmark_honest.json`。
- 结果提取只取 `.result-text`，空串即空；换图先确认 `__SJ_BENCH_DEBUG__().id` 改变；每 25 条落盘可续跑；4GB/2 核最多 2 个 Chromium；日志/分片放 `reports/` 不放 `/tmp`。
- 当前基线：2068 条严格 24.18%、归一化 27.37%、字级 40.13%、单字 26.89%；字体 24×7071 平均 Top-1 99.75%。未解决薄弱项：极小带噪图/内置单字/重噪验证码，需同源重训或后端教师，禁止虚报全对。

## 2026-12-31 弱项修复专家 / 模型迭代日志 / 独立模型文件推理（必须同步）
- 每次改模型或识别逻辑，都要在 `docs/模型迭代日志.md` 追加版本与诚实基准真实数字，并同步《docs/基准测试与评估说明.md》《docs/使用说明.md》《docs/踩坑与修复记录.md》与随包 Skills；查表 100% 不算能力。
- 弱项修复专家：`弱项修复专家 · 极小带噪单字（同源特征）`（571 条）与 `弱项修复专家 · 合成字形（同源特征）`（237 条），用前端 `glyphFeatureFromSlice` 同源 400 维特征；旧“内置数据集样本原型”同名组必须删掉防污染。
- 识别逻辑：最长边 ≤80px 的极小图按“小图单字”单格整图（`computeSlices`），`glyphFeatureFromSlice` 的 `_sq` 对 ≤80px 放开宽高比，`rawSquare` 灰度图统一用 rawMask 原图前景取墨；禁止对灰度单字做贴边外框泛洪清理（会把贴边字整字清空），只有彩色卡片白字才剔边界白框。
- 同源特征采集必须等 `__SJ_BENCH_DEBUG__().pid === id` 再取 `feat`，否则读到上一张图；采集时设 `window.__SJ_BENCH_DEBUG_FAST__=true` 跳过模型仲裁加速。
- 脱离前端的通用大模型文件推理：`backend/model_file_engine.py` 直接加载 `model/big_model.json` 或 `web/big_model_data.bin.gz`；后端 POST `/api/model_file_predict`，环境变量 `SHUANGJI_MODEL_FILE` 可配模型文件；详见《docs/独立模型文件推理说明.md》。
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
- 文档同步：《docs/专家模型说明.md》《docs/工具与专家扩展说明.md》《docs/模型迭代日志.md》V9 等。


## V10 严格逐字达标
- 长图扁长横条几何专家把 24px「一」定为「一」；分片专家合并被拆开的同一字窄片（门 8px+16px）。
- 小说长句 56 字严格按位 53/56=94.64%，输出等长，difflib 94.64%；剩余 旧→佃、门→冂、再→甫，已如实记入《docs/模型迭代日志.md》V10。


## V11 补充
- 公开第一章测试：`reports/long_text_bench2`（《剑来》63 字、《三体》56 字）。三体实测 50/56=89.29%；剑来 63 字因基准 6 秒等待超时未出结果，需放宽等待。
- 新增 `tools/train_confusable_expert.py`（实验性形近字多字号增强）；全量追加会抢占原型导致退化，已默认不启用并回退到 V10 模型（长句 53/56=94.64%）。


## V12 基准与弱项
- 公开第一章严格逐字：《剑来》61/63=96.83%、《三体》51/56=91.07%；原小说长句 53/56=94.64%。均默认诚实模式、输出等长。
- 强项：单行印刷体长句+浅灰水印、标点归一、一横几何专家、同字窄片合并；同源808=99.75%、llm_synth=100%。
- 弱项：单字形近混淆（位/伎、持/待、来/夹、四/口、组/咀、常/堂、官/芎、旧/佃、门/冂、再/甫）；多行换行/竖排未支持；装饰字体弱；深色水印会当文字；全量32张长文本基准待重跑。


## V14 形近字几何修复
- 模型判「冂」且切片≥2连通域、片宽≥16 时收回「门」；小说长句严格 54/56=96.43%（剩 旧→佃、再→甫）；重排器默认关闭待标定。

## V35 字体×笔画高清对齐（2027-01-01）
- 新增高清字体×笔画对齐基准：`tools/build_font_stroke_align_hd.py` 生成 `model/font_stroke_align_hd.bin(.gz)`、`web/font_align_hd_data.js`、`web/font_align_hd.js`、`reports/font_align_hd_report.json`：28 个字体家族 × 7165 码点 × 32×32 骨架（1024 bit/字，gzip 懒解码，按 Unicode 码点索引）；构建/对齐/锚点约束见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- 精排修复：`protoFor` 原型选择改 `if (!bestP || sc > bestRaw)`（4 处），候选不再因原型分等于当前 raw 被跳过；refined 原始项改用组合分 `raw`（灰+二值+记忆库）；`recognitionCfg()` 顶层 `refineCandidateCount` / `refineTriggerRatio` 补回退读取（默认仍 8 / 0.86）。
- 对应脚本：`tools/dbg_refine.mjs` 看 `__SJ_LAST_REFINE_DEBUG__`；`tools/dbg_align_hd.mjs` 做高清骨架锚点诊断；`tools/build_font_stroke_align.py` 为 20×20 旧版实验表（保留但不加载）。
- V35 追加（高清笔画库 + 字体耦合）：`model/stroke_codex.bin` 升级 SJS3（2,665,668 B，RDP eps=3.0 / 每笔≤16 点 / 8bit 0..255 grid 256，`web/stroke_codex.js` v3 兼容 SJS1/2/3）；新增 `model/font_stroke_coupling.bin`（FSC1；V37 已扩至 28 家族 236,768 B）+ `web/font_stroke_coupling.js` + `web/font_stroke_coupling_data.js`，入口在 `font_align_hd.js` 后引入，暴露 `window.__SJ_FONT_CODEX_COUPLING__.get/chooseMask/stats`（缺笔画时回退耦合字体字形修复锚点）。构建/验证顺序见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- V35 独立基准（最终 SJS3 + 耦合版）：font 284/288=98.61%、similar 106/114=92.98%、deform 139/189=73.54%（pageErrors 0；V34 136/189）；943 全量见 `reports/codec_v35`；离线冒烟 `reports/FILE_PROTOCOL_SMOKE_V35.json`；13 维度报告 `reports/FULL_DIM_BENCH_V35.json`。


## 2027-01-01 弱项专训 / 已合并模型降级专家（V37.1）
- 弱项专训：`python3 tools/weak_pair_drill.py --pairs "花:雪,噪:雪"` 增量训练 `model/targeted_reranker.json` 字对（当前 81 对），只追加/替换字对，不改 big_model；报告 `reports/weak_pair_drill_report.json`。
- 已合并模型自动降级为专家：`python3 tools/demote_merged_to_experts.py [--embed]` 把 `weights.sources` 中除基线 `glyph_model.json` 外的 8 个已合并训练模型标注 `role=expert / demoted_to_expert=true / expert_ref`；`tools/auto_merge_models.py` 以后自动合并会把除基线外每个训练模型自动追加为 `prototypes.extra` 专家（`expert_type=demoted_merged`、`priority=40`），并保留已有手工专家。
- 基准脚本：`run_honest_benchmark.mjs` / `score_subset.py` 去重键为 `dataset|id|image`，空 id 样本不再互相覆盖；V37.6 剩余 21 条专项 **21/21 全部通过**（`reports/error21_check_v375w.json`），全量基准以 `reports/full_benchmark_honest_v375.json` 为准；大模型当前 24 个专家模块；2027-01-02 收尾实测全量 942/942、强制门禁 843/843、自检 8/8、用户素材 4/4、缩放 4/4。

## V37.7 量化档位前端选择（2027-01-01）
- 前端通用大模型卡片新增「量化模型档位」：`#quantVariantSelect` + `#applyQuantBtn`，由 `config.json → frontend.quantModels` 驱动（默认 `raw` 未量化原始大模型，共 8 档 + `raw`）；`loadBigModel()` 默认先读预解码运行时包 `web/big_model_runtime.bin.gz`（不可用或源大小不一致时回退 `web/big_model_data.bin.gz` / `model/big_model.json` / file:// 两片内嵌回退 `big_model_data_fallback.js` + `_2.js`）；入口页提前预取；`stroke_codex_data.js`、`font_align_hd_data.js` 与量化码包按需/后台懒加载，首次识别前等待辅助数据就绪；raw 加载失败时直接报错、不自动回退其它量化档（`fallbackOnFailure=false`）；手动选择量化档位时才按需动态加载 `web/glyph_codec_data_<id>.js`（`pq8-40` 映射到仓库跟踪的 `web/glyph_codec_data.js`），选中值存 localStorage `shuangji_quant_model`，支持 `?quant=<id>`。
- 改 `config.json` 后必须 `python3 tools/sync_config.py`；改 `web/index.html`/`web/app.js`/`web/glyph_codec.js` 后必须 `python3 tools/build_standalone.py`，并跑 `tools/audit_quantization.py` 与 `tools/check_runtime_chains.py`；**全量基准运行期间禁止改 `web/*`、`config.json` 或编码包**。
- 量化构建/档位表/回退细节见 `.skills/shuangji-model-training/SKILL.md` 的 V37.5 节；量化资产说明见 `docs/发布包与模型说明.md` 第 2.2 节。

## V38.1 当前状态（2027-01-01）
- 全量 UTF-8 字符库 69,427 字（`tools/expand_utf8_full_charset.py`）；大模型 69,427 字（`model/big_model.json` 367.8 MiB，前端 raw `web/big_model_data.bin.gz` 102,491,318 B / 运行时包 89,789,247 B / 两片回退 JS 80,000,260 + 56,655,399 B）；24 个专家。
- 笔画代码表 SJS3.1：13 书写系统（`font-ext` 54,700 条，`fill_missing_strokes.py`）、79,910 条、去重 69,707 字符、`model/stroke_codex.bin` 16,701,981 B；拉丁 36 字符细化为 `tools/patch_latin_strokes.py`。
- `web/app.js` 本轮修复：`idxAll` 过滤 `[\u31C0-\u31EF]`；`case_height` 参考高度 `/[A-Za-z0-9]/`；输出前 `normalizeLatinWidth`；`applyContextPrior` 信任保护跳过全角孪生候选；`runtime_logic.json` `rerank_trust_top1_min=0.97` + 重跑 `embed_big_model.py`。
- 基准：`reports/codec_v382/bench_943.json` 942/942、`bench_captcha_eval.json` 120/120、`bench_captcha_common.json` 808/808；改代码后必须 fresh 重跑；单路 `--resume --batch 25`。
- 开源：`docs/开源清单与白名单.md` / `model/open_source_whitelist.json`；默认 raw 不自动回退（`fallbackOnFailure=false`），8 档 PQ 为 V37.8 7,165 字表快照。

## 2027-01-02 B2 错题本 · 主动学习（识别层/数据集）
- 新增 `#errorBookCard` 面板与 `localStorage['shuangji_error_book_v1']` 错题队列（上限 240，含缩略图/候选/教师建议/状态）。
- 自动采集：低置信（`tesseractAux.lowScoreThreshold` 默认 0.80）、候选分差小（`minGapThreshold` 默认 0.06）、教师逐片分歧、教师打标失败；基准调试模式（`__SJ_BENCH_DEBUG__`）跳过自动采集避免拖慢 942/843。
- 人工确认才写入当前数据集（`kind=text`、`_user=true`、标签 `错题本,主动学习,...`；同图精确 bbox，跨会话用切片缩略图独立小图），不自动改写识别原文；确认样本直接复用现有 `#trainQuickBtn`，支持导出 `snow-glyph-dataset` 已确认训练集 JSON 与导入错题队列 JSON/JSONL。
- 调试 `window.__SHUANGJI_ERROR_BOOK__`；自测 `node tools/error_book_selftest.mjs`（11/11）。新增独立评测集生成器 `tools/build_independent_eval_20270102.py`（40 张新分布短样本素材，见 `dataset/independent_eval_20270102/`）。



## V38.6 整行/整块上下文编码 + 后端原生加速 + Gitee 只读镜像（2027-01-02）

- **入口与脚本**：`web/index.html` 在 `app.js` 前引入 `line_block_context_data.js`、`line_block_context.js`；`tools/build_standalone.py` 内联这两份；改后 `node --check web/app.js web/line_block_context.js` 并重建 `霜迹.html`。上下文模型 `model/line_block_context.json` 由 `tools/train_line_block_context.py` 生成，前端数据副本 `web/line_block_context_data.js` 由训练脚本写出。
- **全客户端可选原生加速（2027-01-02 补齐）**：无头/CLI/SDK 默认纯本地；显式配置才透传 `/api/`。`tools/headless_app.mjs`：`fileFetch` 仅在 `backendUrlInput`/`localStorage shuangji_backend_url` 有值时用 Node 全局 `fetch` 转发 `/api/`（无值仍抛 `headless: backend disabled`）；导出 `configureBackend({backendUrl,backendKey,backendAccel,lineBlockContext})` / `getHeadlessBackendStatus()`。Node `createOCR/createFull` 接受 `backendUrl/backendKey/backendAccel/lineBlockContext`（或 `backend:{url,key,accel,context}`），`backendStatus()`、`setBackend()`；CLI `--backend/--api-key/--no-backend-accel/--line-block-context`，Key 可用 `SHUANGJI_BACKEND_KEY`；Python `ShuangjiOCR/ShuangjiFull` 构造参数 `backend_url/backend_key/backend_accel/line_block_context`、`backend_status()/set_backend()`，桥用环境变量传 Key。浏览器 SDK `create({...})` 把后端参数拼进隐藏 iframe 引擎 URL，引擎页支持 `?backend=&key=&backendAccel=1&lineBlockContext=1`，`ShuangjiEngine/ShuangjiFull.backendStatus()` 返回 `{url,accel,lineBlockContext,accelStats,lineBlockStats}`。服务器同源部署修复：默认猜测的 `defaultBackend` 不再提前写入 localStorage 阻断探测，候选首位加 `location.origin`；`backend.auth.enabled=true` 必须带 `?key=` 或填 Key。
- **前端开关与一键连接**：`#backendAccelToggle`（localStorage `shuangji_backend_accel`、覆盖变量 `window.__SJ_BACKEND_ACCEL__`）、`#lineBlockContextToggle`（`shuangji_line_block_context`、`__SJ_LINE_BLOCK_CONTEXT_ENABLED__`）、`#backendOneClickBtn`（健康检查→开启两开关→刷新状态）、`#backendAccelStatus`、`#lineBlockContextStatus`；均默认关闭。`prefetchBackendAccel` 64 片/批、topk≥32，优先 `/api/native/feature_predict_batch`，失败回退 `/api/feature_predict_batch`，请求失败清零缓存回退纯前端；命中缓存 `topCharOfModel` 用稀疏 topK（未命中 -1e9），`m.codec`/通道切换不走缓存。
- **上下文重排**：`applyContextPrior` 单片 analyze/rescore；`offlineSlicesToText` 用 `groupSlicesIntoLines` 做几何行前缀，序列级 `rescoreSequence` 两遍双向行内 bigram，几何/校准覆盖切片跳过；默认阈值 `minSupport=1,minDelta=0.35,scoreGapMax=0.08,trustTop1Min=0.995`，`enabled=false` 只影子统计；不要为了“有效果”放宽到负 delta（会出现来回翻转），不得虚报改字收益。
- **Rust 原生与路由**：`backend_native/src/context.rs`（`ContextEngine`）、`lib.rs` 路由 `/api/context/health|encode_block|decode_block|analyze|rescore_sequence|rescore` 与 `/api/feature_predict_batch`；`config.json backend.native.routes` 登记后 `tools/sync_config.py`；重编 `python3 tools/native_setup.py --build`；Python 后端 `server.py` 直连并保留 `/api/native/<rest>` 代理。自测：`node tools/line_block_context_selftest.mjs`（13/13）、`python3 tools/line_block_context_backend_selftest.py`（11/11）、`node tools/smoke_benchmark.mjs`、`node tools/error_book_selftest.mjs`、`node tools/ocr_api_selftest.mjs`、`python3 tools/check_runtime_chains.py`。
- **诚实边界**：原生 raw 打分缺前端 codec/dataset bank/radical 权重（同一「雪」纯前端 0.965 / 后端加速 0.801 但结果正确），不得说分数等价；上下文冒烟 `chat_greeting` 开关均输出「大家好，这个是一个测试」、序列重排统计 0（默认阈值保守，未虚报）。
- **Gitee 镜像**：GitHub 主上游、本地只推 `origin`；`config.json → repository` 与 `tools/setup_gitee_mirror.py --apply` 维护只读 `gitee` remote 与 `remote.pushDefault=origin`；Gitee 自动 Pull 同步需在 Gitee 网页「管理 → 仓库镜像管理」绑定 GitHub PAT（`repo` + `admin:repo_hook`），详见 `docs/Gitee镜像与上游同步说明.md`；Gitee 空间后缀与 GitHub 同名 `DandanLLab`。
