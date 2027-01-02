# Skill：霜迹模型训练（字形原型 / 权重 / 字体 / 大模型合并）

## 何时使用
训练或更新霜迹专属模型、导入开源权重、把字体文件做成字形原型模型、合并大模型、制作新数据集时。

## 必读
根目录 `SKILL.md`、`docs/模块职责说明.md`、`docs/离线训练与开源模型转换.md`、`docs/数据集制作与分类指南.md`、`docs/字体数据集制作说明.md`、`docs/基准测试与评估说明.md`。

## 强制基准门禁（每次训练后必跑，不得跳过）
- 任何训练 / 微调 / 合并 / 量化 / 改识别逻辑之后，**必须**运行 `python3 tools/mandatory_gate.py`；也可用包装器 `python3 tools/train_then_gate.py -- <训练命令...>` 训完自动跑门禁。退出码非 0 即强制基准不通过，禁止合并/发布。
- 清单：`model/mandatory_benchmark.json`（843 条 = **通用数据集 universal 全部 820 条** + **易错/踩坑专项 25 条**，25 条 = 21 条弱项 + 最后 4 条验证码，去重后与通用合集 843 条）。新增踩坑样本时把记录加入 `reports/error21_manifest.json` / `reports/last4_manifest.json`（或扩充 `tools/build_mandatory_manifest.py`）后运行 `python3 tools/build_mandatory_manifest.py` 重建。
- 判定：**通用数据集任意一条识别失败 → 强制基准不通过**；通用优先；易错专项任意一条失败同样不通过；其他追加数据集（imported_llm_synth / captcha 全量等）不作为强制门禁，只做可选基准。不通过时 `reports/mandatory_benchmark_result.json` 的 `passed=false`，同时写 `web/mandatory_gate_status.js`，前端加载后会弹出「强制基准不通过」提示。
- 通过标准：`passed=true` 且报告 `universal.ok=820/820`、`pitfall.ok=25/25`；通过后记录报告路径，再进入打包/发布。

## 模型格式
- 离线唯一原生格式：`snow-glyph-prototype-model`（20×20 字形原型，`charset` + `prototypes.centroid`，支持多组原型）。
- 第三方 ONNX/PyTorch/Paddle 等原生模型：需后端转发或用 `tools/convert_opensource.py` / `tools/convert_weights_matrix.py` 转成本包格式；不开后端时不可直接调用。

## 训练流程
1. **准备数据集**：每个数据集独立放在 `dataset/<名称>/`，含 `dataset.jsonl`（每行含图片、bbox、标签）或 `manifest.json`；用 `node tools/verify_dataset.mjs` 校验。常见句子校对数据集用 `python3 tools/build_common_sentences.py` 生成；字体清单用 `python3 tools/build_font_dataset.py`。
2. **训练小模型（按需选一）**：
   - `python3 tools/quick_train.py` / `node tools/quick_train.mjs`：快速字形原型；
   - `python3 tools/train_model_weights.py`：权重矩阵模型；
   - `python3 tools/train_common_glyph.py`：7165 字通用字形；
   - `python3 tools/train_captcha_model.py`：验证码模型；
   - `python3 tools/train_harmonyos_fonts.py`：字体字形；
   - `python3 tools/train_noise_model.py`：噪点模型；
   - 页面「训练小模型」「训练权重」「大模型辅助训练」。
3. **字体转数据集**：页面「导入字体文件」→ 优先解析 cmap（format 4/12）→ 逐字渲染 20×20 原型 → 生成小模型 + `font_corpus` 独立数据集；无码表回退通用字表，手动框选校正后导出 `<字体名>_cmap_dataset.json`，要求字体文件名与字体名一致；系统已安装字体可渲染为数据集，后端 `/api/fonts` 全量扫描项目与系统字体。
4. **合并大模型（全项目只允许一个）**：`python3 tools/combine_models.py` / `python3 tools/auto_merge_models.py` 或页面「同步/合并大模型」；`python3 tools/embed_big_model.py` 生成 `web/big_model_data.js`。加载新大模型时前端自动替换旧大模型；小模型保留为候选上报者。 `tools/embed_big_model.py` 同时把 `model/runtime_logic.json`（规则包：短语纠偏/保护字/几何专家/校准）写入内嵌大模型 `runtime_logic` 字段。
5. **构建单文件**：`python3 tools/build_standalone.py` 生成 `霜迹.html`。
6. **训练后必须**：跑基准测试（见 benchmark Skill），全部通过后重新 zip 打包。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`start.py / start.sh / start.bat` 自动环境检测（缺失依赖自动 pip 安装，`tools/env_check.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `docs/使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `docs/懒人包说明.md`。

## V35 字体×笔画高清对齐（2027-01-01）
- 新增高清字体×笔画对齐基准：`tools/build_font_stroke_align_hd.py` 生成 `model/font_stroke_align_hd.bin(.gz)`、`web/font_align_hd_data.js`、`web/font_align_hd.js`、`reports/font_align_hd_report.json`：28 个字体家族 × 7165 码点 × 32×32 骨架（1024 bit/字，gzip 懒解码，按 Unicode 码点索引）；构建/对齐/锚点约束见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- 精排修复：`protoFor` 原型选择改 `if (!bestP || sc > bestRaw)`（4 处），候选不再因原型分等于当前 raw 被跳过；refined 原始项改用组合分 `raw`（灰+二值+记忆库）；`recognitionCfg()` 顶层 `refineCandidateCount` / `refineTriggerRatio` 补回退读取（默认仍 8 / 0.86）。
- 对应脚本：`tools/dbg_refine.mjs` 看 `__SJ_LAST_REFINE_DEBUG__`；`tools/dbg_align_hd.mjs` 做高清骨架锚点诊断；`tools/build_font_stroke_align.py` 为 20×20 旧版实验表（保留但不加载）。
- V35 追加（SJS3 高清笔画库 + FSC1 字体耦合）：`python3 tools/build_stroke_codex.py` 生成 SJS3（RDP eps=3.0、≤16 点/笔、8bit/256 格、2,665,668 B）；`python3 tools/couple_font_stroke.py` 用 28 字体家族 32×32 骨架与 SJS3 笔画渲染做 F1 对齐并生成 `model/font_stroke_coupling.bin`（每字 `F+2`=30B：28 家族分 + 最佳家族 + 修复 flags；80 缺失字回退字体字形修复，平均最佳 F1 0.9257）；改字体/码表后按 `build_stroke_codex.py` →（字体有变）`build_font_stroke_align_hd.py` → `couple_font_stroke.py` → `check_stroke_langs.mjs` → 基准顺序重跑。


## V37.4 错误字集画笔专项与运行时规则增量（2027-01-01）
- 新增 `tools/build_error_brush_specialist.py`：为 V37 剩余失败样本的正确字/混淆字自绘压力笔锋（69 字、203 笔、2 个手绘变体 l/n），输出 `model/experts/error_brush_specialist.json` 与 `web/error_brush_specialist_data.js`（独立画笔参考包，不改 big_model 已合并权重）；加载顺序在 `font_align_hd_data.js` 之后。
- `model/runtime_logic.json → post_rules.captcha_artifacts` 新增验证码伪标点/算术题尾噪清理参数（`strip_outer_punct_ascii` / `strip_inner_quotes_ascii` / `math_tail`）；`web/app.js → refineLongSentenceText()` 只读模型规则执行，不在前端写死规则。改 runtime_logic 后必须重跑 `python3 tools/build_quant_variants.py --sample 8000`（一次重建全部 8 档量化 + 默认 `pq8-40` 的 `model/glyph_codec.bin` / `web/glyph_codec_data.js` / `model/quant_variants_manifest.json`），再 `python3 tools/sync_config.py`。
- 单切片拉丁大小写同形打平归一：`applyContextPrior()` 对 `single_slice_case_tiebreak` 默认启用，仅在单切片、同字母大小写候选分差 ≤0.03 时取小写标签（匹配导入单字数据集约定）；`topCharOfModel()` 计算 `bestNonHanRaw`，非汉字与汉字原始 top 打平时记录 `topRawHan=false`。
- 已回退项：曾加“拉丁/数字首选加保护禁止翻汉字 + 封闭孔数 ≤1 门控”，导致 `c_00012_2.png`（标注射）被判成 `n` 回归，且 JS 侧用 `originalImageData` 的孔数统计与 Python 阈值结果不一致，已整体撤回，不留调试字段。
- 基准：V37.6 的 21 条专项 **21/21 全部通过**（`reports/error21_check_v375w.json`）；全量基准以 `reports/full_benchmark_honest_v375.json` 为准。新训练脚本：`tools/train_alnum_bold_expert.py`（62 字粗体专家，priority 47）与 `tools/train_alnum_captcha_expert.py`（5 字库×4 风格 20 原型/字、55 字 1,100 原型验证码风格专家，priority 48）；改 big_model 后按 `build_quant_variants.py --sample 8000` → `embed_big_model.py` → `build_standalone.py` 重建。


## V37.5 缺失字符集手绘笔画包
- `tools/build_handdrawn_missing_strokes.py`：对 7,165 已安装字符集中 SJS3 缺失的 124 字（全角字母数字/中文标点/符号），从本地开源字体检索并描摹骨架，生成 20×20 面积模板 + 压力笔锋手绘模板 + 笔迹折线；124/124 全部由 `LXGWWenKai-Regular.ttf`（OFL-1.1）覆盖，共 225 条追踪笔画。
- 产物：`model/experts/handdrawn_missing_stroke_expert.json`、`web/handdrawn_stroke_data.js`（`window.__SJ_HANDDRAWN_STROKE__`）、`reports/handdrawn_missing_stroke_report.json`；入口页 `web/index.html` / `霜迹.html` 已挂载。该包独立于 big_model 的 13 个 extra，不改变已量化权重；改字符集或缺失清单后重跑脚本并 `build_standalone.py`。


## V37.7 全部量化档位可选 + 默认高保真 pq8-40 + 数据集记忆库同源对齐（2027-01-01）
- **为什么量化档最高用 8-bit，前端默认仍选未量化 raw**：4-bit PQ 在少数单字近似打平时被量化误差翻转（如 `char_00011_3` 测 vs 漕/．差 0.0027）；同一份 big_model 下 `pq8-40`（8-bit 索引、PQ 40×256、残差 9,204 条）重建余弦 0.9710 / P05 0.9518，单字 测 回归 测，而 4-bit 档仍保留可选。
- **8 档全部可选 + 前端默认 raw、不可用时按顺序回退**：`tools/build_quant_variants.py --sample 8000` 由同一份 `model/big_model.json` 构建 `pq8-40`（量化最高保真/回退第 1 档）、`pq6-40`、`pq5-40`、`pq4-40`、`pq8-20`、`pq6-20`、`pq5-20`、`pq4-20`；每档输出 `web/glyph_codec_data_<id>.js`（`window.__SJ_QUANT_B64__[id]` 完整 SJG2 base64），默认档同步 `model/glyph_codec.bin` + `web/glyph_codec_data.js`；`model/quant_variants_manifest.json` 记录 id/label/bits/nsub/k/bytes/js_bytes/residual_count/recon_cosine_mean/p05/source_bytes/file，并附 `raw`（未量化 gzip 原始大模型）说明。
- **前端选择/动态加载**：`config.json → frontend.quantModels`（`defaultId=pq8-40`、`storageKey=shuangji_quant_model`、variants 8 档 + raw）→ `tools/sync_config.py` 同步 `web/config.js`；`web/index.html` 通用大模型卡片 `#quantVariantSelect` + `#applyQuantBtn`；`web/app.js` 的 `getQuantModelsConfig/getSelectedQuantId/findQuantVariant/ensureQuantCodecLoaded/initQuantVariantUI/updateQuantHint` 按选择动态加载同目录 `glyph_codec_data_<id>.js`（URL 从现有 `glyph_codec_data.js` 脚本推导，web/index.html 与根目录 `霜迹.html` 均可用）、localStorage/`?quant=` 记忆、`loadBigModel()` 解码 `__SJ_QUANT_B64__[id]`，raw 走原 gzip/内嵌回退；状态栏追加「量化档位 …（8-bit · PQ 40×256 · 重建余弦 0.9710）」或 raw 说明；`web/glyph_codec.js` decode 返回 `variantId/variantLabel/bitWidth/nVectors/reconCosineP05/residualCount/quantSample`。
- **数据集记忆库刷新（对齐当前特征管线）**：v37.6 改了切分/空心/核心包围盒等预处理后，旧 `model/dataset_bank.bin`（V34 采集的 400 维特征）与新特征不再同源；用 `tools/collect_all_dataset_features.mjs`（单字 818 条，manifest_v25_final）+ `tools/collect_multi_debug.mjs`（多字 125 条逐切片）+ `tools/build_dataset_bank.py` 重新采集构建，使 SJB1 记忆库与当前 `glyphFeatureFromSlice` 输出一致；该库仍属同源记忆，不等同未见样本泛化。
- **审计/检查同步**：`tools/audit_quantization.py` 逐档校验 SJG2 magic、variant_id、bits/nsub/k/bytes/n_vectors/JS 字典，并校验默认 `glyph_codec.bin` 与默认档 JS 解码字节一致 + raw 回退文件存在；`tools/check_runtime_chains.py` 增加 8 档 JS 存在性与前端选择器/按需加载代码检查；`tools/build_standalone.py` 重建根目录 `霜迹.html`。
- **改动顺序（硬约束）**：`build_quant_variants.py` → `sync_config.py` → `build_standalone.py` → `audit_quantization.py` → `check_runtime_chains.py` → 诚实基准全量/21 条专项；**全量基准运行期间禁止改 `web/*`、`config.json`、`glyph_codec*`，否则分片混用新旧资源**。

## V38.1 训练/模型资产更新（2027-01-01）
- `tools/expand_utf8_full_charset.py` 扩字表到 69,427 字；`tools/train_common_charset_expert.py` 训练常见字符集专家（378 字 × 11 字体 × 3 风格 = 9,888 原型，第 18 个专家，priority 52），`tools/register_expert.py` 注册。
- `tools/fill_missing_strokes.py` 用 Unifont/FreeSerif/DejaVuSans 补 `font-ext` 54,700 条；`tools/patch_latin_strokes.py` 细化拉丁 36 字符；改完笔画码表重跑 `tools/build_stroke_codex.py` 兼容检查。
- `model/big_model.json` 69,427 字（24 专家）→ `tools/embed_big_model.py` 重建 `web/big_model_data.bin.gz`（gzip-9 97.74 MiB）+ 两片 fallback（80,000,260 + 56,655,399 B）→ `node --max-old-space-size=2800 tools/build_runtime_pack.mjs` 重建运行时包 → `python3 tools/build_model_shards.py --models raw` 增量更新分片（带 `.shard_build_cache.json`）；量化重算 `tools/build_quant_variants.py --sample 8000`（当前 8 档仍是 V37.8 7,165 字表快照）。
- 开源白名单：`docs/开源清单与白名单.md` + `model/open_source_whitelist.json`；自研 `model/*.json`、`*.bin(.gz)`、`model/experts/*.json` 全部入库（big_model.json 除外，超 100MB）。


## 安装库与任意目录训练（API v1.1.0，2027-01-02）
- `shuangji-train paths` 查看运行时根/数据目录/离线教师/LLM Key 配置；`--data-dir DIR` 或 `SHUANGJI_DATA_DIR` 统一写 `DIR/datasets` 与 `DIR/models`（不设时默认 `~/.shuangji-ocr`，仓库开发模式仍用 `dataset/`/`model/`）；训练脚本统一用 `tools/training_paths.py` 解析，支持任意 cwd。
- 子命令：`ddddocr --src ... --name ...`（ddddocr 离线教师打标→切字数据集+原型模型）、`convert --src ... --name ...`（开源数据集转本包）、`quick`/`quick-js`（字体/JSONL 字形快速训练）、`llm prompt|generate-text|label-images|convert-labels|synthesize`（LLM/VLM 辅助：OpenAI 兼容 `/v1/chat/completions`，`OPENAI_API_KEY`/`OPENAI_BASE_URL`；无 Key 或 `--offline` 用内置语料或导出离线请求 JSONL，不联网也能用）。
- 后端离线教师（ddddocr/ONNX/PIL/numpy/tesseract CLI/LLM）只做训练辅助，不参与前端运行时；前端不加载这些教师，Tesseract.js 教师默认关闭。改训练脚本/输出目录后要实测 `shuangji-train paths`、`llm prompt`、`llm generate-text --offline`、`llm synthesize`、`ddddocr`（至少小样本）并确认产物落在数据目录。


## 整行/整块上下文模型（V38.6，2027-01-02）
- 训练：`python3 tools/train_line_block_context.py` → `model/line_block_context.json`（`snow-line-block-context`，1202 字/1547 行/478 块/10656 bigram）并写出 `web/line_block_context_data.js`；修改语料或阈值后必须重建数据 JS、`python3 tools/build_standalone.py`、跑 `node tools/line_block_context_selftest.mjs` 与 `python3 tools/line_block_context_backend_selftest.py`。默认保守阈值不得为提升改字数而放宽。
