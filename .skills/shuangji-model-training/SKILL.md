# Skill：霜迹模型训练（字形原型 / 权重 / 字体 / 大模型合并）

## 何时使用
训练或更新霜迹专属模型、导入开源权重、把字体文件做成字形原型模型、合并大模型、制作新数据集时。

## 必读
根目录 `SKILL.md`、`模块职责说明.md`、`离线训练与开源模型转换.md`、`数据集制作与分类指南.md`、`字体数据集制作说明.md`、`基准测试与评估说明.md`。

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
4. **合并大模型（全项目只允许一个）**：`python3 tools/combine_models.py` / `python3 tools/auto_merge_models.py` 或页面「同步/合并大模型」；`python3 tools/embed_big_model.py` 生成 `web/big_model_data.js`。加载新大模型时前端自动替换旧大模型；小模型保留为候选上报者。
5. **构建单文件**：`python3 tools/build_standalone.py` 生成 `霜迹.html`。
6. **训练后必须**：跑基准测试（见 benchmark Skill），全部通过后重新 zip 打包。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`一键启动整合包.py/.sh/.bat` 自动环境检测（缺失依赖自动 pip 安装，`一键环境检测.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `懒人包说明.md`。

## V35 字体×笔画高清对齐（2027-01-01）
- 新增高清字体×笔画对齐基准：`tools/build_font_stroke_align_hd.py` 生成 `model/font_stroke_align_hd.bin(.gz)`、`web/font_align_hd_data.js`、`web/font_align_hd.js`、`reports/font_align_hd_report.json`：12 开源字体家族 × 7165 码点 × 32×32 骨架（1024 bit/字，gzip 懒解码，按 Unicode 码点索引）；构建/对齐/锚点约束见 `.skills/shuangji-font-stroke-align/SKILL.md`。
- 精排修复：`protoFor` 原型选择改 `if (!bestP || sc > bestRaw)`（4 处），候选不再因原型分等于当前 raw 被跳过；refined 原始项改用组合分 `raw`（灰+二值+记忆库）；`recognitionCfg()` 顶层 `refineCandidateCount` / `refineTriggerRatio` 补回退读取（默认仍 8 / 0.86）。
- 对应脚本：`tools/dbg_refine.mjs` 看 `__SJ_LAST_REFINE_DEBUG__`；`tools/dbg_align_hd.mjs` 做高清骨架锚点诊断；`tools/build_font_stroke_align.py` 为 20×20 旧版实验表（保留但不加载）。
- V35 追加（SJS3 高清笔画库 + FSC1 字体耦合）：`python3 tools/build_stroke_codex.py` 生成 SJS3（RDP eps=3.0、≤16 点/笔、8bit/256 格、2,665,668 B）；`python3 tools/couple_font_stroke.py` 用 12 字体家族 32×32 骨架与 SJS3 笔画渲染做 F1 对齐并生成 `model/font_stroke_coupling.bin`（每字 14B：12 家族分 + 最佳家族 + 修复 flags；80 缺失字回退字体字形修复，平均最佳 F1 0.9252）；改字体/码表后按 `build_stroke_codex.py` →（字体有变）`build_font_stroke_align_hd.py` → `couple_font_stroke.py` → `check_stroke_langs.mjs` → 基准顺序重跑。
