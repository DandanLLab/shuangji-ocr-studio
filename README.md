# 霜迹 OCR 工坊 · 离线噪点文字识别与模型训练包

> 纯前端离线可用的中文/多语言噪点文字识别工坊：**统一大模型 + 18 个专家模块 + 8 档量化编码包 + 高清笔画/字体对齐 + 噪点/轨迹专家 + 同源记忆库** 全部在本地完成识别；双击 `霜迹.html` 即可使用，后端只是可选的训练与教师增强。
>
> V38.2 起内置 **Tesseract.js 离线辅助引擎**（Apache-2.0，整库源码在 `third_party/tesseract.js/`、本地 vendor 在 `web/vendor/tesseract/`）：只在低置信/候选接近/空结果时做双引擎一致性校验，零 CDN、`file://` 可用，主引擎仍是自研通用大模型。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
GitHub：[DandanLLab/shuangji-ocr-studio](https://github.com/DandanLLab/shuangji-ocr-studio)

> 仓库不接受 Issue / Pull Request / Discussions 提交，相关入口已关闭；问题请私下联系维护者。

## 一句话看懂

- **它做什么**：识别带雪花噪点、水印、干扰线、变形、倾斜、粘连的文字与验证码；按笔画/轨迹去噪（噪声/去噪轨迹可直接交给大模型 `/api/noise_trajectory_predict` 给出擦除/保留决策），支持长图、单字、整图、多语言与自定义字体训练。
- **怎么做到**：先切片与按决策表去噪，再把候选交给唯一统一大模型；大模型内部按专家路由——字形编码包、笔画码表（形状 + 上下左右位置/宽高/笔画长短几何 + 笔锋粗细三路并重）、字体高清对齐、字体↔笔画耦合、数据集记忆库、验证码/噪点/轨迹/英文数字专家——再做候选精排、几何约束与逐字规则。
- **核心特色**：离线 `file://` 零依赖可用；**诚实模式默认开启**，不靠文件名/答案查表冒充准确率；规则与阈值放在模型侧规则包，前端只做通用执行；**每次训练后强制基准门禁**，通用数据集任意一条失败即不通过。
- **辅助双引擎（解耦，V38.2）**：本地通用大模型仍是唯一仲裁；只有低置信（<0.80）/ 候选分差小（<0.06）/ 空结果时才懒加载内置 Tesseract.js（`file://` 用内嵌离线包 Blob Worker，不联网），做字符级 Levenshtein 对齐投票——只采纳「本来就在该切片候选表里」的保守校正，高置信切片、长文本、随包素材校准、非“全部”分段都不介入；识别区有「Tesseract.js 辅助优化」开关（默认开）。

## 我们 vs Tesseract.js：分别是什么、我们拿它干什么

> 一句话：**主识别永远是我们自己的「切片逐字白盒大模型」**；Tesseract.js 只是**内置在浏览器里的离线辅助引擎**，在少数不确定的切片上帮我们做「第二双眼睛」的一致性校验。详细对比见 [`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md)。

**两者是什么、区别在哪**

| 维度 | Tesseract.js（辅助引擎） | 霜迹 OCR 工坊（我们的主引擎） |
|---|---|---|
| 识别方式 | 整行/整块喂给预训练 LSTM 语言包，黑盒吐一串文本 + 整体置信度 | 先切片去噪，再逐字提特征匹配：统一大模型 69,427 字 + 18 个专家 + SJS3.1 笔画码表 + 字体/笔画对齐 |
| 可解释性 | 只有整行文本和整体置信度，拿不到单字候选分数 | 每个切片给出 Top-K 候选和分数，规则、笔锋、去噪轨迹全可回看 |
| 强项 | 印刷体整行、常见字体、自然语言上下文 | 雪花噪点、验证码、单字、形近字、水印、长图连续切片、多语言字符集 |
| 能否再训 | 依赖官方 `.traineddata` 语言包 | 自带数据集与训练工具，可继续训练专属模型/专家 |
| 离线与许可 | 官方默认从 CDN 拉资源；Apache-2.0 | 全量随仓库、纯 `file://` 离线；MIT（上游资产保留 Apache-2.0） |

**我们拿它干什么（当前已落地，仅此两项）**

1. **低置信切片的双引擎一致性校验（`alignVote`）**：当我们的某切片置信 <0.80、或 Top1 与次候选分差 <0.06、或整图 0 结果（且文本 ≤48 字）时，才懒加载 Tesseract.js 识别整行，把它的整串结果和我们的逐字结果做 Levenshtein 对齐；**只采纳「本来就在该切片候选表里（分数≥0.25）」的字**，绝不整段照抄它的文本；校正会写明「Tesseract.js 辅助优化：校正 N 处（第X片 旧→新）」。
2. **空结果兜底**：本地一片都没切出来 / 结果是空串时，用它的整行结果做兜底。

**我们不拿它干什么**：高置信切片、长文本（>48 字）、随包验证码素材的答案校准、非「全部」的分段查看都不介入；主判定、专家路由、去噪决策、诚实基准（无头基准完全不加载它）也都不经过它；关掉开关或加载失败时静默退回主引擎结果。后续才可能把它作为语言模型先验、行 bbox 校验或教师打标信号，目前尚未启用。

## 设计思路与巧思（为什么这么做）

> 完整版（每个取舍、原理、代价与边界）见 **[`架构与设计思路.md`](架构与设计思路.md)**，这里只列最关键的 7 个设计。

- **离线优先 + 多档量化**：127 MB 的原始大模型直接加载太重，所以用 SJG2 乘积量化 + 9,204 条关键字符残差，把同一份模型压成 4/5/6/8-bit × PQ 20/40 共 8 档 + 未量化 raw；默认**直接加载未量化通用大模型 `raw`**（绝对保真，gzip 无损直读），**不自动回退**到其他量化档位或小模型；全部 8 档量化（`pq8-40` 重建余弦 0.9710 → … → `pq4-20`）可在「量化模型档位」手动选择、按需加载，选中哪档就只加载哪档，失败直接提示。
- **唯一大模型 + 多专家路由**：只允许一个大模型做最终仲裁，多小模型只上报候选；18 个专家（字体/数据集/验证码/噪点/轨迹/笔画轨迹/英文数字粗体与风格/常见字符集）统一挂在同一个大模型里按字符竞争，训练好的独立模型自动降级为专家，避免互相覆盖。
- **模型侧规则包**：去噪决策（何时去噪/何时禁止去噪 8 条）、大小写/数字/形近/伪标点逐字规则、精排与 HD 门控阈值全部收敛到 `model/runtime_logic.json` v1.2，随大模型下发；改规则只需重打包模型资源，不必改前端逻辑。
- **高置信保护**：模型 Top-1 ≥0.995 且领先 ≥0.03 时跳过弱项字对重排；`case_height` 加模型分差信任阈值 0.05——模型很确定时不按高度硬翻大小写，专治“模型对 x/c/u，旧规则却改成 ×/C/U”的最后一公里问题。
- **笔画 × 字体三件套**：SJS3.1 细化笔画码表（13 书写系统含全字表字体骨架与扩展字表兜底 / 79,910 条，去重 69,707 字符，69,427 全字表与全部数据集标签 100% 覆盖）+ 32×32 字体骨架对齐（28 家族 × 7165 字）+ FSC1 字体↔笔画耦合；只在候选接近时门控加权/越级救援，缺笔画字回退字体锚点，不破坏高置信结果。
- **同源记忆库 + 防污染**：`dataset_bank.bin` 只收当前特征管线的同源向量（1,366 原型 / 147 字），入闸拒绝占位标签、低信息特征、切片错位、冲突 id；改特征管线必须重采重建，诚实区分“同源回归”与“未见泛化”。
- **外部引擎解耦接入（Tesseract.js）**：`naptha/tesseract.js` 整库合并到 `third_party/tesseract.js/`（Apache-2.0），运行资产本地化到 `web/vendor/tesseract/` 并替换掉 3 处默认 CDN 占位（源码零 CDN）；`web/tesseract_aux.js` 按需懒加载、带序号防竞态、失败静默退回主引擎；他的整行 LSTM 黑盒与我们的逐字白盒候选表用对齐投票互补，详见 [`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md)。
- **诚实 + 强制基准门禁**：默认关闭文件名/指纹/答案查表；新增 `model/mandatory_benchmark.json`（**通用数据集 universal 全部 820 条 + 易错/踩坑专项 25 条 = 843 条**），通用任意一条失败即强制基准不通过、前端弹出失败提示；训练包装器 `tools/train_then_gate.py` 训完自动跑。

## 发布包里的已训练模型

完整清单、量化格式、指标来源与各模型能力卡见 **[`发布包与模型说明.md`](发布包与模型说明.md)**。下面是发布包自带的模型速览（体积为当前文件实测大小）：

| 模型 / 数据包 | 作用与能力 | 规模与指标 | 体积 / 压缩量化 |
|---|---|---|---|
| `model/big_model.json` | **统一大模型**（默认加载）：69,427 字通用字形 + 字体/数据集/验证码/噪点/轨迹/规则/笔画/英文数字/常见字符集专家 | 69,427 字；合并 9 个训练模型、**18 个专家模块**（含 SJS3 笔画轨迹专家、英文数字粗体与验证码风格专家、常见字符集专训专家） | 260.7 MB；`web/big_model_data.bin.gz` 46.63 MB（gzip）；file:// 回退 JS 62.18 MB |
| `model/glyph_codec.bin` + `web/glyph_codec_data.js` | 离线优先字形编码包（SJG2，量化最高保真档 **pq8-40：PQ 40×256 + 8-bit 索引**，raw 不可用时回退第 1 档；另有 7 档可选），前端大模型免解压直接查表评分 | 246,519 条原型（21 列表），量化最高保真档重建余弦均值 **0.9710**（P05 0.9518） | 默认 **14,889,990 B（约 14.20 MiB / JS 18.93 MiB）**；**PQ 40×256 + 8 bit 索引 + 9,204 条残差**；全部档位见 `web/glyph_codec_data_<id>.js` |
| `model/glyph_model.json` 及 `_sans/_serif/_kai` | 通用字形原型与三种风格单模型，可单独加载或用于自定义训练 | 7165 字 × 29 字体、202,499 训练样本；验证 Top-1 质心 83.75%，分组 94.63% | 14.8 MB / 7.4 MB ×3；20×20 原型 uint8 |
| `model/captcha_model.json` | 验证码专用字形模型 | 106 字符（字母数字 + 常用汉字 + 算术符号），7,420 合成样本 | 0.22 MB |
| `model/harmonyos_font_model.json` / `noto_font_model.json` / `opensource_font_model.json` / `extra_public_fonts_model.json` | 各开源字体家族分字重字形模型（HarmonyOS 7 字重、Noto 2 字重、Noto/UKai 4 字体、MiSans/霞鹜文楷/得意黑/站酷小薇扩展） | 7165 字/家族；用于字体对齐与风格覆盖 | 3.7 MB ×3 + 22 KB |
| `model/stroke_codex.bin` | **SJS3.1 细化多语言笔画码表**：按书写系统存笔画中线 + `font-fallback` 全字表字体骨架兜底 + `font-ext` 扩展字表兜底 | 13 种书写系统、79,910 条字条（去重 69,707 字符）；RDP eps=1.2、步长≤22/1024 加密、每笔≤32 点；69,427 全字表 / 全部数据集标签 100% 覆盖 | 16,701,981 B；JS 22,269,436 chars |
| `model/font_stroke_align_hd.bin(.gz)` + `web/font_align_hd_data.js` | 字体×笔画 32×32 高清骨架对齐基准，用于精排锚点、越级救援与高置信保护 | 28 个字体家族（12 基础家族 + 16 内置字重）× 7165 码点 | 原始位图 25.7 MB；gzip 8.72 MB / JS 11.7 MB；1 bit/像素 |
| `model/stroke_brush_profiles.json` + `web/stroke_brush_data.js` | **全字表笔锋/粗细参考画像**：像素笔宽、粗细变化率、起收笔笔锋、顿笔峰值、轨迹密度；轨迹精排三路并重（形状 0.56 + 几何 0.34 + 笔锋 0.10） | 7165/7165 字（7160 实际字体渲染 + 5 符号默认兜底） | 175,518 B；JS 161,254 chars；按字形包围盒归一化百分比，抗缩放 |
| `model/font_stroke_trajectories.bin.gz` | **全字体家族×全字表骨架笔画折线（FST1）**：`font_stroke_align_hd.bin` 32×32 骨架经 8 邻域追踪/端点分叉拆笔/共线简化，输出等比例归一化 256 网格逐笔折线，供字体数据集训练“字形→笔画轨迹” | 28 家族 × 7165 码点（每字 uint8 笔画数 + 每笔点数 + x,y uint8），覆盖与报告见 `reports/font_stroke_dataset_report.json` | `model/font_stroke_trajectories.bin.gz`（合并后 gzip，原始分片在 `reports/fst_parts/` 不入库） |
| `model/font_brush_profiles.bin` | **全字体家族×全字表逐笔/码点笔锋画像（FBP1）**：每字 16 字节（笔宽/粗细变异/起收笔锋/顿笔峰值/轨迹密度/笔画数/逐笔均宽前 8/转折棱角占比/凌空断笔占比），按字体家族区分粗细与笔锋 | 28 家族 × 7165 字，报告 `reports/font_brush_profiles_report.json`；构建脚本 `tools/build_font_brush_profiles.py` | 每字 20 B，28×7165×20 ≈ 4.0 MB |
| `model/font_stroke_coupling.bin` + `web/font_stroke_coupling_data.js` | 字体字形 ↔ 笔画库耦合修复表（FSC1）：缺笔画字回退字体锚点 | 28 家族对齐分 + 最佳家族 + flags；平均最佳 F1 0.9257、80 字修复 | 236,768 B / JS 253,371 B；uint8 分 + bitset 打包 |
| `model/dataset_bank.bin` + `web/dataset_bank_data.js` | 全部已知数据集量化记忆库（SJB1），编码包评分后取 max 抬升；防污染闸门/去重/冲突 id 过滤/噪片裁剪 | 1,366 条原型 / 147 字、400 维 | 548,707 B；**uint8×400 维量化** |
| `model/noise_model.json` / `noise_trajectory_model.json` | 雪花噪点原型与去噪轨迹专家 | 32×32 掩码 2 类噪点；轨迹原型 4,192 像素样本 | 6.4 KB / 2.5 KB |
| `model/runtime_logic.json` | 模型侧规则包 v1.2：精排参数、弱项字对（含高置信保护）、长句修复、验证码伪标点清理、短语纠偏、保护字/几何专家、噪点去噪决策 `noise_policy` 8 条、逐字规则 `char_rules`（含 `punct_alnum_priority`/`alnum_top_protect`/`case_height.model_trust_gap`） | 随大模型下发，前端只执行规则 | 约 8.8 KB；内嵌进 `big_model_data.bin.gz` 与编码包头 |
| `model/experts/stroke_render_expert.json` | **笔画轨迹专家**：把 SJS3 笔画中线渲染为 20×20 灰度原型并入大模型 | 7,041 字；与字体质心平均余弦 0.796 | 3.8 MB 源数据；8-bit 灰度原型，随大模型与编码包量化下发 |
| `model/experts/alnum_bold_expert.json` | **英文数字粗体字形专家**：多套开源字体粗体英文数字原型，补字母/数字粗体验证码 | 62 字；20×20 特征 | 34 KB；并入大模型 extra（priority 47） |
| `model/experts/alnum_captcha_style_expert.json` | **英文数字验证码风格专家**：5 字库 × 正常/波浪/细描边/旋转长条 20 原型，补验证码失真字形 | 55 字 × 20 原型 = 1,100 原型；合成自检 Top-1 146/165 | 595 KB 源 JSON；并入大模型 extra（priority 48），按当前量化档编码 |
| `model/experts/error_brush_specialist.json` | **错误字集手绘笔锋专家**（独立参考包）：为历史失败样本的正确字/混淆字自绘压力笔锋与 2 个手绘变体 | 69 字、203 笔、2 个手绘变体 | 37.8 KB + `web/error_brush_specialist_data.js` 47.2 KB；20×20 uint8 模板 |
| `model/experts/handdrawn_missing_stroke_expert.json` | **缺失字符集手绘笔画专家**（独立参考包）：补齐 SJS3 缺失的 124 个全角字母数字/标点/符号 | 124/124 字；追踪 225 条笔画 + 压力笔锋重绘 | 134.5 KB + `web/handdrawn_stroke_data.js` 219.0 KB；面积模板与手绘模板各 400 B/字 |
| `model/experts/common_charset_expert.json` | **常见字符集专训专家**：拉丁 52 / 数字 10 / ASCII 标点 32 / 全角 94 / 中文标点 21 / 数学箭头 32 / 特殊符号 26 / 希腊 49 / 拉丁扩展 62 共 378 字 × 11 字体 × 3 风格（plain/bold/small）原型 | 9,888 个 20×20 原型；合成自检 Top-1 81.94%（576 条） | 5.35 MB 源 JSON；并入大模型 extra（priority 52） |
| `model/imported_ddddocr_teacher_model.json` / `imported_llm_synth_model.json` / `imported_llm_synth_weights_model.json` | 开源教师蒸馏与合成数据训练的小模型 | 84 字 / 571 样本；79 字 / 237 样本；权重模型 | 179 KB / 169 KB / 43 KB |
| `model/targeted_reranker.json` / `targeted_reranker_all.json` | 形近字针对性重排器（81 对，含弱项专训）/ 全字对重排器（默认关闭） | 只在候选命中同一字对时启用 | 约 250 KB / 1.7 MB |
| `model/context_model.json` / `watermark_expert.json` | 离线上下文先验（包内语料）/ 浅色水印分离专家 | 汉字 unigram 频率先验 / 独立阈值校准 | 6.1 KB / 417 B |

> 压缩与量化口径：大模型/适配数据用 **gzip 无损压缩** + base64 懒解码；字形编码包用 **乘积量化（PQ 子空间码本）+ 低比特索引打包 + 残差精确原型**；笔画码表用 **8-bit 坐标 + RDP 折线压缩**；字体对齐为 **1024 bit/字的 32×32 骨架位图**；对齐分/数据集向量用 **uint8 量化**。

> **量化模型全部可选**：前端「量化模型档位」提供 4/5/6/8-bit × PQ 20/40 共 8 档（`pq8-40` 量化最高保真/回退第 1 档、`pq6-40`、`pq5-40`、`pq4-40`、`pq8-20`、`pq6-20`、`pq5-20`、`pq4-20`，分别对应 `web/glyph_codec_data_<id>.js`），以及**未量化原始大模型 raw（默认）**（直接读 `web/big_model_data.bin.gz`，file:// 按开关回退内嵌模型）；支持 `?quant=<id>` 与本地保存选择，按需动态加载对应编码包；不自动回退到其他档位；选中哪档只加载哪档。

## 当前实测（诚实口径）

> 全链参数、各版本全链参数与诚实准确率、框架设计思路、防垃圾数据集污染规则见 [`全链参数与版本实测.md`](全链参数与版本实测.md)；逐版更新见 `模型迭代日志.md`。

- **V38.2（当前，模型权重与主判定规则未变，V38.1 基准结论继续有效）**：新增 Tesseract.js 离线辅助 + 大模型原型解码提速约 1.8×（4 主列表 681→396ms、18 个 extra 专家列表 633→337ms，69,427 原型逐字节对拍 0 差异，Node 实测）；回归冒烟 12/12；Chromium `file://` 实测整页 `domContentLoaded` 1.38s / `load` 3.15s / 模型就绪 6.1s（其中字形解码 0.94s），并新增 `window.__SJ_LOAD_TIMINGS__` 埋点。
- **V38.1 全量严格基准（942 条唯一清单）**：**942/942 = 100.00%**（平均 922ms / 中位 583ms，`reports/codec_v382/bench_943.json`）；数据集：imported_ddddocr_teacher 571/571、imported_llm_synth 237/237、captcha_eval 120/120、builtin_seed 6/6、provided_materials 4/4、user_uploaded 4/4。
- **验证码专项基准（V38.1 fresh）**：`captcha_eval` **120/120 = 100%**（`reports/codec_v382/bench_captcha_eval.json`，平均 2.9s）、`captcha_common` **808/808 = 100%**（`reports/codec_v382/bench_captcha_common.json`）。
- **V38.1 本轮修复（不查表，全部通用规则）**：`idxAll` 候选过滤 CJK 笔画符号（㇚ 等 U+31C0–31EF）；`case_height` 参考高度由「仅字母」改为「字母+数字」；输出前 `normalizeLatinWidth`（全角→半角）；`applyContextPrior` 信任保护跳过全角孪生候选并把 `rerank_trust_top1_min` 调到 0.97。942 条清单 = 原 943 条删 1 条 bbox 截断的 universal 记录、修正 2 条 greeting 标注（图片实际为「大家好，这个是一个测试」）。
- **强制基准门禁**：`python3 tools/mandatory_gate.py`（通用 universal 820 + 易错/踩坑专项 25 = 843 条；通用任意一条失败即不通过）；训练包装器 `tools/train_then_gate.py -- <训练命令...>`。
- **独立泛化基准（非全量口径，不作为强制门禁）**：24 字体×12 单字 284/288 = 98.61%；形近字 114 条 106/114 = 92.98%；变形 189 条 139/189 = 73.54%；24 字体全量冒烟平均 Top-1 99.75%。
- **说明**：全量基准部分样本与训练同源，不能直接当作未见样本泛化率；量化审计 `audit_quantization.py` 21/21、运行时链路审计 `check_runtime_chains.py` 30/30 通过；历史版本成绩见 `全链参数与版本实测.md` 与 `模型迭代日志.md`。

## 强制基准门禁（每次训练后必跑）

```bash
python3 tools/build_mandatory_manifest.py   # 新增踩坑样本后重建清单（model/mandatory_benchmark.json）
python3 tools/mandatory_gate.py             # fresh 跑 843 条：通用 820 + 易错专项 25；失败退出码 1
python3 tools/mandatory_gate.py --resume    # 分片未跑完时续跑
python3 tools/train_then_gate.py -- <训练命令...>   # 训完自动强制门禁，不通过禁止合并/发布
```

- **判定**：通用数据集任意一条识别失败 → **强制基准不通过**（前端加载 `web/mandatory_gate_status.js` 后弹出失败提示）；易错专项任意一条失败同样不通过；其他追加数据集不作为强制门禁。
- **产物**：`reports/mandatory_benchmark_result.json`（`passed`、`universal`、`pitfall`、`universal_failures`、`pitfall_failures`）与 `web/mandatory_gate_status.js`。

## 自动量化与发布工作流

```bash
# 本地一键：重建全部 8 档 PQ 量化（默认 pq8-40）→ 重嵌 raw 回退 → 同步入口 → 审计 → 强制门禁 → 打包
python3 tools/auto_quantize_publish.py --sample 8000 --package
# 只重建量化/审计（调试，不发布）
python3 tools/auto_quantize_publish.py --sample 8000 --no-gate
```

- 顺序固定为：`build_quant_variants.py`（8 档：`pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20`）→ `embed_big_model.py`（raw gzip + fallback）→ `sync_config.py` → `build_standalone.py` → `audit_quantization.py`（21/21）→ `check_runtime_chains.py`（28/28）→ `mandatory_gate.py`（843 条，失败禁止打包）→ `zip` + `reports/release_manifest.json` 指纹。
- GitHub Actions 已配置两套（全部为纯 shell 步骤，不依赖第三方 Actions 或外部网盘/CDN）：`.github/workflows/auto-quantize.yml`（`master` 改动模型规则/量化工具/前端入口时自动触发，也可手动 `workflow_dispatch`）与 `.github/workflows/release.yml`（推送 `v*` 标签或手动触发）。仓库含完整大模型资源时自动执行 8 档量化 + 强制门禁 + 打包；轻量源码树（仓库未跟踪大模型/数据集二进制）则自动执行静态校验、重建 `霜迹.html` 并通过 `git archive` 生成源码发布包，随后自动创建 GitHub Release（附发布包、门禁结果、发布清单）。

## 快速开始

```bash
# 1) 直接使用：浏览器打开 霜迹.html（离线 file:// 可用）或 web/index.html
# 2) 可选后端（一键环境检测 + 自动启动并打开浏览器）
python3 一键启动整合包.py
# 3) 重建入口与打包
python3 tools/build_standalone.py
cd .. && zip -rq 霜迹文字识别工坊.zip shuangji-ocr-studio -x '*/__pycache__/*' '*.pyc'
```

第一次打开会直接加载未量化通用大模型（默认 `raw`，不回退其他档位）、全部内置数据集、SJS3.1 细化笔画码表（全字表覆盖）与 28 家族全码点字体对齐锚点；选择示例图或上传图片点击「识别图片文字」即可。

识别区的「Tesseract.js 辅助优化」勾选框默认开启（`localStorage` 键 `shuangji_tesseract_aux`，设为 `0` 即关闭，行为与 V38.1 一致）；关闭或加载失败不影响主引擎结果。

## 文档导航（详细内容分开放）

| 文档 | 内容 |
|---|---|
| [`架构与设计思路.md`](架构与设计思路.md) | **为什么这样设计、巧思与取舍、完整运行时链路、训练与门禁闭环** |
| [`发布包与模型说明.md`](发布包与模型说明.md) | **各已训练模型能力卡、用途、指标、压缩/量化格式与发布包清单** |
| [`技术栈与架构总览.md`](技术栈与架构总览.md) | 技术栈、运行时架构、资产重建顺序 |
| [`使用说明.md`](使用说明.md) | 图文操作步骤：识别、框选打标、训练、字体库、去噪轨迹、后端 |
| [`模型迭代日志.md`](模型迭代日志.md) | **更新日志**：各版本改动、真实基准与踩坑（说明文档不写更新日志） |
| [`基准测试与评估说明.md`](基准测试与评估说明.md) | 诚实评估口径、强制基准门禁、必跑冒烟、分片汇总命令 |
| [`模块职责说明.md`](模块职责说明.md) | 每个目录/文件/前端模块/后端接口/工具负责什么 |
| [`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md) | **V38.2 融合说明**：他的思路（整行 LSTM 黑盒）× 我们的思路（切片逐字白盒候选）的差异、解耦边界与后续强化点 |
| [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | 第三方许可与内置 Tesseract.js 资产清单（Apache-2.0） |
| [`SKILL.md`](SKILL.md) / `.skills/` | 给 AI 协作修改用的技能包与硬性约束 |
| [`开源清单与白名单.md`](开源清单与白名单.md) | **开源范围**：已开源的模型/数据集白名单（机器可读 `model/open_source_whitelist.json`）与排除项说明 |
| [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) / [`LICENSE`](LICENSE) | 第三方字体/笔画/数据许可与 MIT 许可 |

## 许可

MIT License（Copyright 2027 DandanLLab）。发布包内第三方字体、开源笔画数据与数据集的许可与来源见 `THIRD_PARTY_NOTICES.md` 与 `model/stroke_codex_sources.json`。
