# Skill：霜迹模型训练（字形原型 / 权重 / 字体 / 大模型合并）

## 何时使用

训练或更新霜迹专属模型、导入开源权重、把字体文件做成字形原型模型、合并大模型、制作新数据集时。

## 必读

`docs/SKILL.md`、`docs/模块职责说明.md`、`docs/开源项目与模型转换.md`、`docs/数据集制作与分类指南.md`、`docs/专家模型说明.md`、`docs/基准测试与评估说明.md`。

## 强制基准门禁（每次训练后必跑）

- 任何训练/微调/合并/量化/改识别逻辑之后必须运行 `python3 tools/mandatory_gate.py`（或用 `python3 tools/train_then_gate.py -- <训练命令...>` 训完自动跑）；退出码非 0 即不通过，禁止合并/发布。
- 清单 `model/mandatory_benchmark.json`：843 条 = 通用 universal 820 条 + 易错/踩坑专项 25 条（21 条弱项 + 最后 4 条验证码）。新增踩坑样本后运行 `python3 tools/build_mandatory_manifest.py` 重建。
- 通过标准：`passed=true`、`universal.ok=820/820`、`pitfall.ok=25/25`；失败写 `web/mandatory_gate_status.js` 供前端弹窗。

## 模型格式

- 离线唯一原生格式：`snow-glyph-prototype-model`（20×20 字形原型，`charset` + `prototypes.centroid`，支持多组原型）。
- 第三方 ONNX/PyTorch/Paddle 等原生模型：需后端转发，或用 `tools/convert_opensource.py` / `tools/convert_weights_matrix.py` 转成本包格式；不开后端时不可直接调用。**教师模型只做打分/打标/难例/训练辅助，不直接输出运行时识别结果**。

## 训练流程

1. **准备数据集**：每个数据集独立放 `dataset/<名称>/`，含 `dataset.jsonl`（图片、bbox、标签）或 `manifest.json`；用 `node tools/verify_dataset.mjs` 校验。常见句子校对用 `python3 tools/build_common_sentences.py` 生成；字体清单用 `python3 tools/build_font_dataset.py`。
2. **训练小模型（按需选一）**：
   - `python3 tools/quick_train.py` / `node tools/quick_train.mjs`：快速字形原型；
   - `python3 tools/train_model_weights.py`：权重矩阵模型；
   - `python3 tools/train_common_glyph.py`：通用字形；`tools/train_captcha_model.py`：验证码；
   - `python3 tools/train_harmonyos_fonts.py`、`tools/train_noto_fonts.py`、`tools/train_public_extra_fonts.py`：字体；
   - `python3 tools/train_noise_model.py`：噪点；`tools/train_small_font_expert.py`：小字长文本专家；`tools/train_watermark_expert.py`：水印专家；
   - 页面「训练小模型」「训练权重」「大模型辅助训练」。
3. **字体转数据集**：页面「导入字体文件」→ 优先解析 cmap（format 4/12）→ 逐字渲染 20×20 原型 → 生成小模型 + `font_corpus` 独立数据集；无码表回退通用字表，手动框选校正后导出 `<字体名>_cmap_dataset.json`；字体文件名须与字体名一致；系统字体可由浏览器 `queryLocalFonts()` 或后端 `/api/fonts` 扫描。
4. **专家与合并**：独立专家放 `model/experts/*.json`，用 `python3 tools/register_expert.py merge --dir model/experts --embed` 或 `add --file ... --replace --embed` 合并；通用合并用 `python3 tools/combine_models.py` / `tools/auto_merge_models.py`。全项目只允许一个统一大模型，加载新大模型时前端自动替换旧大模型；小模型仅上报候选。`python3 tools/embed_big_model.py` 同步把 `model/runtime_logic.json` 写入内嵌大模型 `runtime_logic` 字段。
5. **重建顺序（硬约束）**：
   `python3 tools/sync_config.py` → `python3 tools/embed_big_model.py` → `node --max-old-space-size=2800 tools/build_runtime_pack.mjs` → `python3 tools/build_model_shards.py --models all` → `python3 tools/build_quant_variants.py --sample 8000` → `python3 tools/build_standalone.py` → `python3 tools/audit_quantization.py` → `python3 tools/check_runtime_chains.py` → 强制门禁与回归。
   **全量基准运行期间禁止修改 `web/*`、`config.json`、`glyph_codec*`，避免分片混用新旧资源。**
6. **训练后必须**：按 benchmark Skill 跑门禁与冒烟，全部通过后才打包/发布；更新 `模型迭代日志.md`、`基准测试与评估说明.md`、`使用说明.md`、`踩坑与修复记录.md` 与随包 Skills。

## 细节入口（避免重复）

- 量化档位：8 档 PQ（`pq8-40` 默认量化最高保真，`pq6/5/4-40`、`pq8/6/5/4-20`）+ 未量化 `raw`（默认加载）；模型更新后必须用 `build_quant_variants.py --sample 8000` 重算全部档位。详见 `发布包与模型说明.md`。
- 字体×笔画高清对齐、SJS3 笔画码表、FSC1 字体耦合：构建/验证顺序见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- 数据集记忆库：`model/dataset_bank.bin` 必须按当前 `glyphFeatureFromSlice` 重采重建，禁止复用不同源旧库。
- 整行/整块上下文：`python3 tools/train_line_block_context.py` → `model/line_block_context.json` + `web/line_block_context_data.js`；改语料/阈值后重建数据 JS、`build_standalone.py`，跑 `node tools/line_block_context_selftest.mjs` 与 `python3 tools/line_block_context_backend_selftest.py`；默认保守阈值不得为提升改字数而放宽。
- 安装库与任意目录训练（`shuangji-train`）：`--data-dir DIR` 或 `SHUANGJI_DATA_DIR` 写 `DIR/datasets`、`DIR/models`（默认 `~/.shuangji-ocr`，仓库开发模式仍用 `dataset/`/`model/`）；脚本统一用 `tools/training_paths.py`。子命令：`ddddocr`、`convert`、`quick`/`quick-js`、`llm prompt|generate-text|label-images|convert-labels|synthesize`（OpenAI 兼容，无 Key/`--offline` 离线回退）。后端离线教师只做训练辅助，不参与运行时识别；改训练脚本后实测 `shuangji-train paths`、`llm prompt`、`llm generate-text --offline`、`llm synthesize` 与小样本 `ddddocr`，确认产物落在数据目录。
- 完整命令与专家清单见 `专家模型说明.md`；开源数据/权重转换见 `开源项目与模型转换.md`。
