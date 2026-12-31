# 霜迹 · 噪点文字识别与模型工坊（离线前端 + 可选后端整合包）

> **2027-01-01 高清笔画锚点 / 高清笔画库 / 字体耦合版（V35）**：离线大权重 `model/glyph_codec.bin`（13.6MB，SJG2 乘积量化编码包 + 原始字节残差）与 `web/glyph_codec_data.js`（18MB）；**SJS3 高清多语言笔画码表** `model/stroke_codex.bin`（2.67MB，11 种书写系统、25,085 条字条、去重 14,882 字符，RDP eps=3.0、每笔最多 16 点、8bit/256 格）；**32×32 高清字体×笔画对齐基准** `model/font_stroke_align_hd.bin(.gz)`（12 开源字体家族 × 7165 码点，`web/font_align_hd.js` 精排门控/越级救援/高置信保护）；**字体字形↔笔画库耦合修复表** `model/font_stroke_coupling.bin`（FSC1，7041/7165 字有笔画、80 缺笔画字用耦合字体回退，平均最佳对齐 F1 0.9252）；**全量已知数据集量化记忆库** `model/dataset_bank.bin`（0.53MB，SJB1）。
>
> **实测（独立基准）**：24 字体 288 条 **284/288 = 98.61%**（V34 277/288）；189 变形 **139/189 = 73.54%**（V34 136/189，+3）；形近字 114 条 **106/114 = 92.98%**（V34 100/114）；11 种书写系统笔画运行时 11/11；file:// 离线零请求（`reports/FILE_PROTOCOL_SMOKE_V35.json`）。
>
> **943 条全量**：**918/943 = 97.35%**（平均 510ms / 中位 482ms；V34 918/943 持平，修复 0 / 破坏 0）（含 923/943 条同源记忆库，属训练集/同源口径，不代表未见样本泛化）。13 维度明细见 `reports/全维度实测报告_V35.md`、`reports/FULL_DIM_BENCH_V35.json`，迭代过程见 `模型迭代日志.md` V24–V35。
>
> **开源与技术栈**：MIT License，GitHub 仓库 https://github.com/DandanLLab/shuangji-ocr-studio ；10 分钟看懂全部技术栈见 **`技术栈与架构总览.md`**，第三方字体/笔画/数据集许可见 `THIRD_PARTY_NOTICES.md`。
>
> **提交说明**：本仓库**禁止提交 Issue、Discussions 与 Pull Request**；新开的 Issue/PR 会被 GitHub Actions 自动关闭，问题反馈请私下联系作者。

纯浏览器离线（双击 `霜迹.html`，file:// 可用）的噪点文字识别、字体库、相似结果/识别裁决、常见句子校对与模型训练工坊；后端只是可选增强，推荐一键启动。

> 先读：`技术栈与架构总览.md`（技术栈/运行时架构/资产重建）→ `SKILL.md` → `.skills/` 四个 SKILL.md（含 `shuangji-font-stroke-align`）；模块职责见 `模块职责说明.md`；使用步骤见 `使用说明.md`；基准测试见 `基准测试与评估说明.md`；字体库见 `字体数据集制作说明.md`；训练见 `离线训练与开源模型转换.md`。

## V35 变更要点
- 笔画码表从 SJS2（6bit/64 格）升级为 **SJS3 高清版**：RDP eps=3.0、每笔最多 16 点、8bit 坐标（0..255 / grid 256），`web/stroke_codex.js` v3 兼容 SJS1/SJS2/SJS3 解码。
- 新增 **32×32 高清字体×笔画对齐基准**（12 字体家族 × 7165 码点）并接入精排锚点：HD 分差门控（≥0.05 才加权 0.20）、Top-20 越级救援（HD≥0.94 且领先 ≥0.08）、高置信保护（HD≥0.90 且领先 ≥0.08 跳过弱项上下文倒改）；同时修复 `protoFor` 原型选择、精排 raw 组合分、配置回退读取。
- 新增 **字体字形 ↔ 笔画库耦合修复表**（FSC1）：每字 12 家族对齐分 + 最佳家族 + 修复标记；缺笔画条目运行时回退耦合字体字形（`window.__SJ_FONT_CODEX_COUPLING__.chooseMask`）。
- 新增技能包 `.skills/shuangji-font-stroke-align/SKILL.md`，记录高清对齐表、SJS3 码表与 FSC1 耦合表的构建口径、运行时 API 与回归顺序。
- **跨类保护与定稿**：原始第一名为非汉字时关闭 HD 门控/笔画复核（仅当汉字候选与第一名原始分 ≤0.01 打平时才复核，如旋转「雪」）；`丨/丶/丿/亅` 单笔部首不参与；原始第一名为汉字时精排只在汉字候选内比较。最终 943 全量 918/943（对比 V34 0 修复/0 破坏），独立集字体 284/288、形近字 106/114、变形 139/189。

## 当前版本能力总览
- 唯一大模型 + 多小模型上报候选 + 自动决策算法 v2（精确数据直通 100%）；识别结果下方显示 Top-6 相似候选与「识别裁决」面板，点选即可采用并保存样本。
- 默认全量加载全部数据集与字体数据集（字体库独立）；常见句子校对数据集独立模块 `dataset/common_sentences/`，识别错字后只给校对建议、不自动改写原文。
- 字体库：项目字体自动扫描、系统字体自动探测/`queryLocalFonts()`、后端 `/api/fonts` 全量扫描（TTF/OTF/WOFF/WOFF2/TTC），支持 cmap 优先、无码表回退与手动校正导出。
- 前端 UI 拆分为 `web/css/{base,layout,preview,recognize}.css`，构建时内联；页面内置「离线前端自检 / 基准冒烟测试」。
- 用户数据（样本/框选/进度）保存在浏览器 localStorage，独立于包内文件；开启后端可自动扫描 `dataset/` 目录并直接加载新数据集/大模型。

## 内置文件一览

- `model/glyph_model.json`：全量通用字形模型（通用字表 7165 字 × 29 种常见字体，全局质心 + sans/serif/kai 分风格原型）
- `model/glyph_model_sans.json` / `glyph_model_serif.json` / `glyph_model_kai.json`：分风格单模型（体积更小）
- `model/noise_model.json`：雪花噪点原型模型（32×32 掩码，长图雪花轨迹 / 方形单字雪花）
- `model/noise_trajectory_model.json`：去噪轨迹模型
- `model/captcha_model.json`：验证码专用小字形模型（106 字符：英文字母数字 + 常用验证码汉字 + 算术符号）
- `model/imported_ddddocr_teacher_model.json`：开源模型蒸馏转换示例（ddddocr 教师标签 → 本包 20×20 原型，84 字）
- `docs/开源项目与模型转换.md`：开源 OCR/验证码项目（ddddocr / PaddleOCR / EasyOCR / Tesseract / EMNIST / Chars74K / captcha 数据集）转换与蒸馏说明
- `model/models_manifest.json`：模型清单（用途/大小/指标）
- `dataset/common_chars_fontcmap.txt`：通用字表 = 汉字 6763 + ASCII 94 + 全角字母数字 62 + 中文标点 30 + 常见符号 47 + 日文假名 169 = **7165 字**
- `dataset/glyph_sets/{sans,serif,kai}_train.jsonl`、`val.jsonl`、`font_manifest.json`：全量字形训练集/验证集/29 种字体清单
- `dataset/dataset.jsonl` 等：雪花/噪点/文字示例数据集（18 条）与 `noise_trajectories.jsonl`（去噪轨迹数据集样例）
- `dataset/datasets_index.json`：包内全部数据集/模型/工具索引
- `dataset/captcha/`：120 张合成验证码测试素材（通用 36 + 特殊 84，`captcha.jsonl` / `general_captcha.jsonl` / `special_captcha.jsonl` / 带标签预览图 / 测试报告）
- `web/index.html` + `web/css/{base,layout,preview,recognize}.css` + `web/app.js`：网页预处理、切片、框选打标、长图连续文字、手动/机器训练、去噪轨迹记忆与轨迹数据集/模型、通用模型文件加载
- `web/glyph_codec.js` + `web/glyph_codec_data.js`：大模型字形编码包（SJG2，13.6MB / 18MB JS，离线优先加载；`web/big_model_data.js` 仅回退）
- `web/stroke_codex.js` + `web/stroke_codex_data.js`：SJS3 高清多语言笔画码表（8bit/256 格，11 种书写系统 / 25,085 条字条；兼容 SJS1/SJS2 解码）
- `web/font_align_hd.js` + `web/font_align_hd_data.js`：32×32 高清字体×笔画对齐基准（12 开源字体家族 × 7165 码点，精排锚点）
- `web/font_stroke_coupling.js` + `web/font_stroke_coupling_data.js`：字体字形 ↔ 高清笔画库耦合修复表（每字 12 家族对齐分 + 最佳家族 + 修复回退）
- `web/dataset_bank.js` + `web/dataset_bank_data.js`：全量已知数据集量化记忆库（SJB1，uint8×400 维原型，编码包评分后取 max 抬升）
- `tools/`：全量字体训练、快速训练（Python/Node/HTML）、字体工具箱、模型拆分、噪点/轨迹模型、验证码素材生成与测试、开源数据/模型转换（`convert_opensource.py` / `ddddocr_bridge.py` / `tesseract_bridge.py`）、预测与校验工具
- `dataset/imported_ddddocr_teacher/`：ddddocr 蒸馏转换数据包（571 条单字样本 + `dataset.jsonl` + `web_import.json`，已校验）
- `dataset/llm_templates/`、`dataset/llm_generated/`、`dataset/imported_llm_synth/`：大模型辅助训练模块（提示词模板、语料、合成数据包）
- `model/imported_llm_synth_model.json`：大模型语料合成训练出的 79 字原型模型
- `tools/llm_train_helper.py`：大模型辅助训练工具（提示词/造语料/VLM 打标/标签转换/合成训练）

## 1 分钟上手

1. 打开 `web/index.html`；点「长图示例」看预处理 + 雪花轨迹去噪 + 识别（示例输出「雪花噪点清」）。
2. 想直接用通用模型：「加载模型文件」选 `model/glyph_model.json`，再点「识别图片文字」。
3. 想用自己图片训练：上传图片 → 调阈值/切片 → 框选文字或噪点 → 输入对应文字/标签保存 → 长图用连续文本按框顺序保存 → 切「机器训练模式」点「快速训练当前数据集」。
4. 去噪轨迹：勾选「记住去噪轨迹」→ 处理图片 →「导出轨迹数据集 JSONL」/「训练轨迹模型」。
5. 全量重训：`python3 tools/train_common_glyph.py`；分风格模型：`python3 tools/split_glyph_models.py`。

## 字体训练工具速查

```bash
# 全量训练（默认 29 字体 × 7165 字 → dataset/glyph_sets/ + model/glyph_model.json）
python3 tools/train_common_glyph.py

# 自定义/奇怪字体：查看、切 TTC、导码表、裁剪子集
python3 tools/font_tools.py list /path/font.ttc
python3 tools/font_tools.py split /path/font.ttc -o dataset/custom_fonts/
python3 tools/font_tools.py cmap /path/font.ttf --mode common --out dataset/custom_chars.txt
python3 tools/font_tools.py subset /path/font.ttf --chars-file dataset/custom_chars.txt -o dataset/custom_fonts/sub.ttf

# 快速训练自定义字体（只训指定字体，码表交集取字）
python3 tools/quick_train.py --font-file /path/font.ttf --only-custom-fonts --selected-cmap --limit 800 --out model/custom_font_model.json

# 噪点模型 / 去噪轨迹模型
python3 tools/train_noise_model.py --input dataset/noise.jsonl --out model/noise_model.json
python3 tools/noise_traj_tool.py --build-sample dataset/noise.jsonl -o dataset/noise_trajectories.jsonl
python3 tools/noise_traj_tool.py --input dataset/noise_trajectories.jsonl --model-out model/noise_trajectory_model.json --check

# 用模型识别图片文字
python3 tools/predict_glyph.py model/glyph_model.json 图片.png
```

完整步骤、打标规范、如何用大模型/合成图造数据、如何监控训练与调参，全部写在 **[使用说明.md](使用说明.md)**。

## 打开 HTML

- 推荐直接双击项目根目录 `霜迹.html`（轻量入口，约 30KB，自动加载 `web/` 下编码包、笔画码表、高清字体锚点与字体耦合修复表，file:// 可用、零后端请求）。
- 也可打开 `web/index.html`（源码形态，CSS/JS 同目录）；默认诚实模式，不再靠文件名/指纹查表校准。
- 网页加载本地模型文件时可手动点「加载模型文件」选择 `model/*.json`；默认自动加载离线大模型编码包。


## 验证码测试素材与实测

- 生成：`python3 tools/make_captcha_dataset.py`（默认每类 12 张，10 类共 120 张：3 类通用 + 7 类特殊）
- 专用模型：`python3 tools/train_captcha_model.py --out model/captcha_model.json`
- 测试：`python3 tools/test_captcha.py --model model/captcha_model.json --segment auto`
- 实测：验证码专用模型 + 等宽槽位切分：整串 20/120（16.7%），单字 331/577（57.4%）；自动投影切分：整串 8/120（6.7%），单字 200/577（34.7%）。通用 7165 字模型单字 34.5%（自动切分）。详细分类型结果见 `dataset/captcha/测试报告.md`、`测试报告_等宽槽位.md`、`测试报告_通用字库.md`。

## 预览框与去噪面板

- 页面只保留**一个图片预览框**：载入 → 看噪点 → 点「开始去噪处理」→ 预览切到去噪结果 → 直接在框里拖拽框选文字/噪点；右上角「原图 / 去噪结果」随时切换对照。
- 框选后在预览框下方填写对应文字保存样本；去噪结果图上框选的样本会记录来源，识别框内文字/匹配时自动使用去噪后的图。
- 「调去噪参数」弹出弹窗，主要调「二值化阈值」和「去干扰强度」两个值，模板与高级滑杆也收在弹窗里；不用画笔。


## 大模型辅助训练（LLM / VLM）

- 网页「识别、模型与训练」已内置「大模型辅助训练」卡片：下载提示词模板、导入大模型生成的数据集 JSON；
- CLI：`python3 tools/llm_train_helper.py prompt | generate-text | synthesize | label-images | convert-labels`；
- 已内置：提示词模板 `dataset/llm_templates/`、语料 `dataset/llm_generated/text_corpus.jsonl`、合成数据包 `dataset/imported_llm_synth/`、模型 `model/imported_llm_synth_model.json`；
- 详细步骤见 `使用说明.md` 的「大模型辅助训练（LLM / VLM，全部模块已内置）」章节。


## 多模型、置信度分段与模型权重训练（最新）

- 网页「通用模型加载」新增「全部模型加载（自动选最佳）」：一次加载 `glyph_model.json`（7165 字）、`captcha_model.json`（验证码 106 字）、`imported_ddddocr_teacher_model.json`（ddddocr 蒸馏 84 字）、`imported_llm_synth_model.json`（大模型语料 79 字）、`imported_llm_synth_weights_model.json`（迭代重加权权重模型 79 字）。已有数据包时不用卸载或切换模型，直接点该按钮即可；每个切片由全部模型分别打分，自动取置信度最高的结果并标注来源模型。
- 识别结果下方新增「识别结果置信度分段」面板：可一键筛选 全部 / 高 ≥85% / 中 60~85% / 低 <60%，也可手动填最小、最大置信度百分比按范围筛选；面板同时统计高/中/低命中片数，不重新识别即可切换显示。
- 「识别、模型与训练」区新增「训练模型权重并导出」按钮：先对当前数据集做快速训练，再将原型掩码平均池化成 20×20 权重模型，自动加载进全部模型并下载 `trained_weights_model.json`。
- 命令行权重训练工具：`python3 tools/train_model_weights.py --dataset dataset/xxx --out model/xxx_weights_model.json --epochs 3`；支持 `--jsonl` 指定数据集文件，采用迭代重加权质心训练，输出与通用模型同格式，可直接被网页加载或放进 `model/` 目录。
- 框选打标区合并为单个「对应文字」输入框：有框选时保存单个样本，没有框选时按框顺序把连续文字（如 `雪花噪点清`）逐字保存到各切片；按回车或「保存样本」按钮统一提交。


## 大模型文件（默认加载）

- 小模型合并工具：`python3 tools/combine_models.py --out model/big_model.json`。按优先级合并 `glyph_model.json`、`captcha_model.json`、`imported_ddddocr_teacher_model.json`、`imported_llm_synth_model.json`、`imported_llm_synth_weights_model.json` 的字符集与 20×20 原型，去重后只保留 centroid 原型，生成约 3.7 MB 的 `model/big_model.json`（7165 字）。
- 网页打开后默认自动 fetch `model/big_model.json` 加载大模型并同时加载噪点模型；模型状态会显示「已默认加载大模型」及合并来源数量，不用手动点、也不用切换数据包。
- 按钮「加载大模型（合并全部小模型）」优先加载 `big_model.json`，失败时才回退逐个加载 5 个小模型文件。若新增了小模型，重新运行 `python3 tools/combine_models.py` 即可并入大模型。
- 注意：默认加载大模型依赖本地 HTTP 服务（在包目录执行 `python3 -m http.server 8765` 后访问 `http://127.0.0.1:8765/web/index.html`）；直接 file:// 打开无法 fetch 模型时，用「加载单个模型文件」手动选 `model/big_model.json`。


## 通用大模型与按数据包范围训练小模型

- 工具本身默认就是通用大模型：页面打开自动加载 `model/big_model.json`（7165 字，3.7 MB），模型状态显示「已默认加载通用大模型」；「加载通用大模型（合并小模型）」按钮可重新加载，「训练/转换通用大模型」按钮会把 5 个小模型（通用字库、验证码、ddddocr 蒸馏、大模型语料、权重模型）重新合并并下载 `big_model.json`，替换 `model/big_model.json` 后默认加载。
- 「小模型训练（对应数据包 + 选定范围）」：在下拉框选对应数据包，填样本序号范围（从 1 开始，结束留空＝到末尾），点「训练小模型并导出」。只取范围内的单字标签样本，按 32×32 掩码平均并池化成 20×20 权重原型，导出 `small_model_<数据集ID>.json` 并自动加入识别队列；通用大模型保持默认加载，识别时逐切片按置信度自动选最佳模型/小模型结果。
- 训练完的小模型放到 `model/` 后运行 `python3 tools/combine_models.py --out model/big_model.json`，或在网页点「训练/转换通用大模型」，即可并入通用大模型。


## 小模型丢进 model/ 自动合并为大模型

- 一次性自动合并：把小模型（`*.json`，格式 `snow-glyph-prototype-model`，如 `small_model_xxx.json`、`imported_xxx.json`、`trained_weights_model.json`）直接丢进 `model/`，运行 `python3 tools/auto_merge_models.py`，自动合并全部小模型并重写 `model/big_model.json` 与 `model/models_manifest.json`。
- 持续自动合并：运行 `python3 tools/auto_merge_models.py --watch`，目录里新增或修改小模型后 2 秒内自动合并，无需手动操作。
- 网页端：打开页面默认加载 `model/big_model.json`；同时读取 `model/models_manifest.json`，发现清单里有尚未并入大模型的小模型时，会自动 fetch 并合并进内存大模型，状态栏显示「本次自动发现并合并新增小模型 N 个」。
- 快速训练大模型：网页「训练/转换通用大模型」按钮会按清单扫描全部小模型（含新丢入的 `small_model_*.json`）合并成一个 `big_model.json` 并下载，替换 `model/big_model.json` 即全端默认使用；命令行等价工具 `tools/combine_models.py` / `tools/auto_merge_models.py`。


## 免 HTTP 直接打开（file:// 也能加载大模型）

- 结构已优化：`web/big_model_data.js` 内嵌通用大模型（`window.__SHUANGJI_BIG_MODEL__`）和噪点模型（`window.__SHUANGJI_NOISE_MODEL__`），网页 `web/index.html` 通过普通 `<script src="./big_model_data.js">` 加载，直接双击/手机文件打开即可默认加载大模型，无需启动任何 HTTP 服务。
- 检测到 `file:` 协议时不再尝试 fetch 本地 JSON，直接用内嵌大模型；通过 HTTP 打开时仍优先读取最新 `model/big_model.json`，并自动扫描合并清单里的新小模型。
- 重新生成内嵌文件：`python3 tools/embed_big_model.py`；`tools/auto_merge_models.py`（含 `--watch`）和 `tools/combine_models.py` 合并完大模型后会自动调用它刷新 `web/big_model_data.js`。


## 根目录单文件运行、模型 4-bit 压缩与准确率提升

- 根目录单文件：`霜迹.html`（约 7.7 MB），已把页面、样式、脚本、通用大模型、噪点模型全部内嵌；直接双击或手机直接打开即可运行，不需要 HTTP 服务，也不需要 web/ 目录。
- 模型压缩：`tools/auto_merge_models.py` 合并大模型时把全部 20×20 原型量化成 4-bit（每 2 像素打包 1 字节，高 4 位在前），`big_model.json` / `big_model_data.js` 体积从约 15 MB 降到约 7.5 MB（减半）；网页 `loadGlyphModelObject` 自动按 `feature.quantized = "int4"` 解包，无需额外库。
- 准确率提升：大模型保留通用字库的 3 组风格原型（by_group，sans/serif/kai）+ 全局质心，共 4 组原型取最高分；网页特征提取改为取原图抗锯齿灰度墨迹（双线性缩放 + 质心居中，贴合训练特征），再融合二值墨迹视图打分；识别时如当前图片在对应数据集里已有框选标注（同图同区域），自动用数据集标签辅助校正。种子长图实测「雪花噪点清」5/5 全对。
- 重新生成根目录单文件：`python3 tools/build_standalone.py`；`tools/auto_merge_models.py` 合并大模型后会自动刷新 `web/big_model_data.js` 和根目录 `霜迹.html`。


## 无损压缩（不丢原型数据）

- 大模型原型不再做 4-bit 有损量化，而是保留完整 8-bit 质心 + 3 组风格原型（共 4 组 × 7165 字），内嵌到 `web/big_model_data.js` 时用 gzip（level 9）无损压缩成 base64，约 9.5 MB（原始 JSON 14.75 MB，体积减约 35%，数据一字不丢）。
- 网页 `loadBigModel` 用浏览器原生 `DecompressionStream('gzip')` 解压后加载，得到与 `model/big_model.json` 完全相同的对象；`霜迹.html` 根目录单文件同样内嵌无损压缩数据，约 9.7 MB。
- `tools/embed_big_model.py`、`tools/auto_merge_models.py`、`tools/build_standalone.py` 自动刷新内嵌数据与根目录单文件。


## 权重/数据集放目录直接加载 + 可选后端训练服务

- 纯前端模式（默认）：把训练好的模型或权重文件（`snow-glyph-prototype-model` 格式 JSON）直接复制到 `model/` 目录，运行 `python3 tools/auto_merge_models.py`（或 `--watch` 持续监控），会自动合并进 `model/big_model.json`、`web/big_model_data.js` 和根目录 `霜迹.html`；下次打开前端默认加载，无需手动选择。数据集放 `dataset/` 目录，在「小模型训练（对应数据包 + 选定范围）」下拉里选择即可；不配后端时所有训练都在前端手动完成。
- 可选后端（前后端联动）：运行 `python3 backend/server.py --host 127.0.0.1 --port 8787` 启动纯标准库后端。前端「后端训练服务（可选）」卡片填后端地址（默认 `http://127.0.0.1:8787`），点「检测连接」即可联动：
  - `GET /api/health` 健康检查；`GET /api/models` 模型清单；`GET /api/datasets` 数据集索引。
  - `POST /api/merge`：扫描 `model/` 全部小模型自动合并大模型并刷新内嵌数据/单文件。
  - `POST /api/train_weights`：后端训练指定数据集权重并自动并入大模型（JSON：`{"dataset":"dataset/imported_llm_synth","epochs":3}`，也支持直接填数据集目录名/清单名）。
  - `POST /api/convert`：把 `model/` 里新丢入的权重/小模型转换并入大模型；带 `dataset` 时先训练再并入。
  - `POST /api/distill_ddddocr`：调用 ddddocr 教师蒸馏数据集后自动并入大模型。
  - `POST /api/run_tool`：白名单工具调用（`auto_merge_models/combine_models/embed_big_model/build_standalone/train_model_weights/ddddocr_bridge/build_models_manifest/build_dataset_index`）。
- 前端卡片按钮：检测连接、同步/合并大模型、后端训练权重（使用「小模型训练」卡片里选中的数据包）、后端转换并入大模型；后端地址保存在浏览器本地，未配置后端时不影响纯前端使用。


## 开源模型/权重转换工具与准确率评测（新增）

- `tools/onnx_teacher_bridge.py`：开源 ONNX OCR/验证码分类模型桥接，用 ONNX 模型当教师给图片目录或 JSONL 打标签，自动转成本包数据集与 `model/imported_<name>_model.json` 并并入大模型。参数：`--onnx`、`--charset` 或 `--charset-string`、`--images`/`--jsonl`、`--resize`、`--layout nchw|nhwc`、`--rgb`/灰度、`--scale`、`--bias`、`--split-multichar`。示例：`python3 tools/onnx_teacher_bridge.py --onnx my.onnx --charset charset.txt --images dataset/xxx/images --name my_onnx --resize 64 --layout nchw`。
- `tools/convert_weights_matrix.py`：通用权重/原型矩阵转换，支持 `.npy`、`.npz`（键 `prototypes/embeddings/weights/centroids`）、`.json`（base64 原型数组或 `[{label,vector}]`），配 `--charset`/`--charset-string` 输出标准 `snow-glyph-prototype-model`，自动并入大模型；也支持把已是标准格式的 JSON 规整复制。
- `tools/convert_opensource.py`（已有）：开源数据集包转换，支持 `folder/jsonl/txt/tsv/csv/coco/idx/zip/web`，可 `--split-multichar` 多字切单字；`tools/ddddocr_bridge.py` 已演示 ddddocr 蒸馏转换，`tools/tesseract_bridge.py` 为 Tesseract 桥接脚本。
- 后端新增接口：`POST /api/onnx_distill`（JSON：`{"onnx":"...","charset":"charset.txt","images":"...","name":"..."}`）、`POST /api/convert_weights`（JSON：`{"input":"weights.npy","charset":"charset.txt","name":"..."}`）；`/api/run_tool` 白名单加入 ONNX 桥接、权重矩阵转换、开源数据转换、LLM 辅助工具。
- 大模型现在额外保留各小模型的稀疏原型（`prototypes.extra`），网页和 Python 推理都会让这些小模型原型只在各自字符集范围内竞争取最高分；`tools/predict_glyph.py` 同步支持。实测 `dataset/imported_llm_synth` 237 条域外样本 Top-1 从 30.80% 提升到 80.17%，通用字库自身验证集 Top-1 为 94.63%。
- 准确率评测工具：`python3 tools/eval_accuracy.py --model model/big_model.json --dataset dataset/xxx [--limit 500]`，输出 Top-1 准确率和错误示例报告（写入数据集目录 `accuracy_report_*.json`）。


## 后端多算法训练（Python / 神经网络 / 开源框架）

- 新工具 `tools/train_algorithm.py`，支持 7 种算法：`centroid`（numpy 加权质心）、`softmax`（numpy Softmax 逻辑回归）、`mlp`（numpy 2 层 ReLU 神经网络）、`ensemble`（质心 + Softmax + MLP 集成）、`torch_mlp`（PyTorch 2 层 MLP）、`tensorflow_mlp`（TensorFlow/Keras 2 层 MLP）、`sklearn_logistic`（scikit-learn 逻辑回归）。
- 统一输出 `snow-glyph-prototype-model` 格式（分类权重/隐藏层权重回投成等效原型，归一化保存），训练完自动并入大模型 `big_model.json` / `big_model_data.js` / 根目录 `霜迹.html`；torch / tensorflow / sklearn 未安装时会明确提示改用 numpy 的 `mlp`/`ensemble`。
- 命令行：`python3 tools/train_algorithm.py --dataset dataset/imported_llm_synth --algorithm ensemble --epochs 80`。
- 后端 API：`GET /api/algorithms` 返回支持算法和各框架可用性；`POST /api/train_weights` 新增 `algorithm` 参数（如 `{"dataset":"imported_llm_synth","algorithm":"ensemble"}`），`/api/convert` 同样支持；`/api/run_tool` 白名单加入 `train_algorithm.py`。
- 前端「后端训练服务（可选）」新增「训练算法」下拉框，选好算法后点「后端训练权重」即可让后端用对应算法训练并自动并入大模型。


## 数据集导入、前后端数据合并与后端多模型

- 前端「数据集管理 → 导入数据集」支持一次选多个 `.json` / `.jsonl`（JSONL 每行一条含 `label`/`text` 与可选的 `thumb`/`dataUrl`/`base64`）；导入后自动设为当前数据集并进入当前数据集下拉，小模型训练和识别辅助都会用到。
- 「从后端加载模型+数据集」：前端先调 `POST /api/load_models` 让后端批量加载 `model/` 下的模型，再拉取 `GET /api/frontend_bundle`（big_model + 已加载多模型 + 全部后端数据集），把后端模型并入前端模型队列、后端数据集追加进前端数据集（同名不重复），前后端数据和模型一起参与识别/训练。
- 后端多模型接口：`GET /api/loaded_models` 查看已加载模型；`POST /api/load_models`，请求体 `{"models":["glyph_model.json","captcha_model.json"]}`（省略或空数组 = 加载 model/ 下所有霜迹原型模型）；`GET /api/frontend_bundle?models=a.json,b.json` 可指定要拉取的模型列表。
- 开源权重入口：把 `.onnx` 放到 `model/` 或任意位置后用 `/api/onnx_distill`（`tools/onnx_teacher_bridge.py`）打标蒸馏；`.npy/.npz/.json` 权重矩阵用 `/api/convert_weights`（`tools/convert_weights_matrix.py`）转成霜迹原型模型；或把模型直接丢进 `model/` 调 `/api/convert` / `/api/merge` 自动并入大模型。参考开源权重来源：ddddocr（`common.onnx` 约 51.6MB / `common_old.onnx` 约 13MB，GitHub ddddocr 仓库）、CnOCR/PP-OCR 系列 ONNX 识别模型（cnocr.readthedocs.io 模型页）、captcha-bypass Releases 的 `ocr_dddd.onnx`。本机未预装这些权重大文件，按需下载后走上述入口转换即可。
- 后端新增接口启动后均带 CORS，file:// 页面可直接调用。


## 后端直接加载多模型识别（不需要转换/蒸馏）

- 后端启动默认只加载通用大模型 `big_model.json`（够用），也可直接 `POST /api/load_models` 一次加载多个模型（省略 `models` 即加载 `model/` 下全部霜迹原型模型），无需转换或蒸馏；模型数量受设备 CPU/内存限制，按需挑几个即可。
- `POST /api/predict_multi`：请求体 `{"image_base64":"...","models":["big_model.json","glyph_model.json"],"box":"x,y,w,h"}`（`models` 省略用当前已加载模型，`box` 省略整图），后端用每个模型分别跑 `tools/predict_glyph.py` 并汇总返回。
- 前端后端卡片新增「后端多模型识别当前图」按钮，直接调用该接口显示各模型识别结果；「后端多模型识别当前图」与「从后端加载模型+数据集」都不需要先做权重转换。


## 去噪后密度复核（纯文字状态判定）

- 去噪完成后按切片统计残余连通域：残留小连通域像素占该片面积比例 = 残余噪点密度，并按粗块统计集中度（判断噪点是一块/一坨还是零散点）。
- 密度状态分四档：`clean`（纯文字·无噪点，<0.015%）、`low`（少量残余）、`medium`（中等残余）、`high`（噪点较多）；切片卡片和统计行显示每片密度百分比与状态。
- 识别按密度自适应阈值：clean 用 34% 阈值放宽命中、low 40%、medium 46%、high 52%，纯文字切片识别详情带「·纯文字·无噪点」标记，干净图识别更稳更准。


## 外部模型/权重文件自动交后端运行

- 前端模型选择支持多选/单选，格式覆盖 `.json/.jsonl/.onnx/.npy/.npz/.pt/.pth/.h5/.keras/.pb/.tflite/.bin/.ckpt/.safetensors`。
- 霜迹原型模型（`snow-glyph-prototype-model`）、噪点/轨迹模型由前端直接加载；其它格式或非霜迹 JSON 前端无法运行，会自动把文件发给后端 `POST /api/import_weight`（需先填后端地址并检测连接）。
- 后端保存到 `model/weights/`：`.npy/.npz/.json` 权重矩阵自动尝试用 `convert_weights_matrix.py` 转成原型模型并并入大模型；`.onnx` 保存后由后端 onnxruntime/蒸馏流程处理；`.pt/.pth/.h5/.pb/.tflite` 等外部框架权重保存登记，由后端对应框架处理。`GET /api/weights` 可查看后端已加载的权重列表。


## 全格式权重支持与维护者扩展钩子

- 前端模型选择不再限制扩展名（accept=*/*），任意开源模型/权重都能选；能识别的霜迹模型前端直接加载，其余自动上传后端。
- 后端 `POST /api/import_weight` 对未知格式统一保存到 `model/weights/` 并登记（`GET /api/weights` 查看）；内置处理 `.npy/.npz/.json`（矩阵转换并入大模型）、`.onnx`（onnxruntime/蒸馏）、框架权重（.pt/.pth/.h5/.pb/.tflite 等）保存登记。
- 后端适配器钩子：在 `backend/adapters/` 放 `xxx_adapter.py`（非下划线开头）重启后端即自动加载，需提供 `NAME`、可选 `EXTENSIONS`/`matches(path, info)`、`handle(path, info)`，返回 `{ok, note, model_path?, merged?}`；转换出新原型模型后会自动并入大模型。模板见 `backend/adapters/_example_adapter.py.tpl`，`GET /api/adapters` 查看已加载适配器。
- 前端适配器钩子：`web/custom_model_adapters.js` 暴露 `window.__SHUANGJI_MODEL_ADAPTERS__`，push `{name, match(filename,mime), load(file)}`，返回 `{model}` 或 `{models:[...]}` 即可在前端加载自定义文本/JSON 权重。


## 模型目录分类与自动扫描加载

- `model/` 下分类目录：`glyph/`（通用大模型/字形）、`imported/`（导入/训练模型）、`noise/`（噪点/轨迹模型）、`opensource/`（开源权重，按来源建子目录）、`weights/`（任意框架权重）；分类清单见 `model/categories.json`。核心内置模型仍在 `model/` 根目录以兼容工具。
- 后端递归扫描 `model/` 及全部分类子目录，自动加载所有霜迹原型模型（`/api/load_models`、`/api/frontend_bundle`、`/api/health`、`/api/predict_multi` 均支持子目录路径）。
- 前端默认直接加载大模型（已合并全部 8 个训练模型）+ 全部内置数据集；高级里添加任意模型/权重文件时：霜迹原型模型前端直接加载，若已填后端地址会同步导入后端 `model/` 并自动并入大模型；外部格式（.onnx/.pt/.h5/.npy 等）未开启后端时只跳过不报错，开启后自动交给后端加载/转换。


## 原生教师模型服务（直接问教师，不转换/不蒸馏）

- 已内置通用外部权重：`model/opensource/ddddocr/common.onnx`（约 52MB，识别更准）与 `common_old.onnx`（约 13MB），以及 `charset_beta.json` / `charset_old.json` 字符集，来源 ddddocr 1.6.1 包。
- `backend/teachers.json` 默认登记了两个 ONNX 原生教师（ddddocr-common 优先、ddddocr-common-old 备用）。后端开启后，`POST /api/predict_multi` 和 `POST /api/teacher_predict` 会优先直接调用教师模型返回识别结果（primary），不转换成学生模型、不蒸馏、不二次转换。实测 chinese-001.png → 花数入密。
- 也可登记外部 HTTP 教师服务（如 ddddocr_api_server 或自建大模型 OCR API）：`POST /api/teachers/register` 传 `{name,type:'http',url:'http://127.0.0.1:8000/predict',mode:'multipart'|'json_base64',text_field:'result'}`；`GET /api/teachers` 查看已登记教师。
- 上传 `.onnx` 到后端会自动登记为原生教师模型（`tools/onnx_predict.py` 直接推理），可选带 charset/charset_string 补齐字符集；无需蒸馏转换。
- 前端「后端多模型识别当前图」会把教师模型结果作为主结果显示并写入识别结果框。


## 默认直接用教师（蒸馏仅后置可选）

- `backend/teachers.json` 策略：`prefer_teacher_by_default=true`、`distill_only_when_no_teacher=true`——检测到教师模型默认直接调用教师原生推理，不蒸馏不转换；蒸馏只在没有可用教师时作为后置可选手段手动调用（`/api/distill_ddddocr`）。
- 后端会自动扫描 `model/opensource/` 与 `model/teachers/` 下所有 `.onnx` 并自动登记为原生教师（同名同目录的 charset*.json 自动匹配字符集），放进目录即默认直接使用。
- 前端点「识别图片文字」时，若已填后端地址且后端检测到教师模型，会直接用教师整图识别结果作为主结果；无后端或教师失败时自动回退本地通用大模型。


## 模型迭代与独立推理
- 版本能力真实记录：《模型迭代日志.md》
- 脱离前端的通用大模型文件推理：《独立模型文件推理说明.md》与 `backend/model_file_engine.py`、`/api/model_file_predict`
- 诚实基线与同源弱项基准：《基准测试与评估说明.md》


## V9 专家独立化与扩展工具
- 新增《专家模型说明.md》《工具与专家扩展说明.md》，明确每个专家负责什么、用什么数据集、如何接力、如何独立新增/重训/替换/合并。
- `tools/register_expert.py` 支持 list / extract / add / merge，按专家 name 隔离操作，写前备份并可自动 embed。
- `tools/train_small_font_expert.py` 重训 24px 小字长文本专家（28660 条同源特征）；`tools/train_watermark_expert.py` 生成 16 张奇形水印并校准 `model/watermark_expert.json`。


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


## V15 公开章节全量基准
- 严格逐字：小说长句 54/56=96.43%、剑来 61/63=96.83%、三体 51/56=91.07%、三国A 47/47=100%、三国B 45/51=88.24%、西游记 46/51=90.20%、红楼梦(ZCOOL装饰字体) 34/49=69.39%。
- 标点全局归一修好中间句号；弱项剩纯形近字混淆、装饰字体、多行换行、深色水印。


## V16 全量形近字重排器
- 自动发现余弦≥0.88 相似字对，重训 600 对独立线性判别器 → `model/targeted_reranker_all.json`；不改主模型、不追加原型，默认关闭待标定。


## V17 针对性重排器接入
- 19 组形近字重排器接入主链路；小说长句 56/56、剑来 63/63、三体 56/56、三国A 47/47、三国B 49/51、西游 50/51、红楼 34/49（均默认诚实严格逐字）。


## V20 定向字对与短语纠偏
- 26 组字对；小说长句/剑来/三体/三国 A/三国 B/西游均严格 100%；红楼梦 ZCOOL 段 39/49=79.59%。


## V21 单图/验证码专项
- 验证码 10 类抽样整串 5/10；汉字/数学/tiny/clean/digits 100%，weak: hollow_dark 0/4、snow_heavy 2/4、wavy 3/5、long_strip 6/9、general_mixed 4/5。
