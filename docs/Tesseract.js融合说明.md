# Tesseract.js 融合说明（他的思路 × 我们的思路 × 教师反哺，V38.3）

> 上游仓库：<https://github.com/naptha/tesseract.js>（Apache-2.0）。仓库只保留通用运行时 `web/vendor/tesseract/`（tesseract.js 7.0.0 + tesseract.js-core 7.0.0 三档 LSTM 内核 + `offline_bundle.js` 运行时内嵌包）。
> 不含任何 `.traineddata` / `.traineddata.gz` 语言包模型：LSTM 模型文件只由用户在页面手动选择载入（仅当前页面内存、不入库、不自动扫描）。
> 教师模块：`web/tesseract_aux.js` v2.0；配置：`config.json → frontend.tesseractAux`（`enabled: false`、`role: "teacher"`、`mode: "teacher-training-only"`）；界面开关：识别区「Tesseract.js 教师模型」（**默认关闭**，`localStorage['shuangji_tesseract_teacher'] = '1'` 才开）。

## 0. V38.3 定位变更（先看这里）

- **默认关闭，不加载**：配置 `enabled=false`，旧 V38.2 的 `shuangji_tesseract_aux` 默认开启键不再读取；开关关闭时不会加载任何 Tesseract 资源，教师按钮禁用。
- **只作教师，反哺训练**：开启后只做教师打分、教师打标并保存样本（标签 `tesseract_teacher`）、难例 JSONL 导出、行/词框校验；**不再改写运行时识别结果**（V38.2 的低置信自动校正已移除，主引擎始终是自研统一大模型 + 专家 + 规则）。
- **自定义 LSTM 手动载入**：在「加载模型/权重/适配器」里手动选择 `.traineddata` / `.traineddata.gz` 后，通过 `tesseract_aux.loadCustomModel(file)` 以黑盒模型登记（`recognizeBlackBox()` 显式调用）；模型只保存在当前页面内存，刷新后恢复默认配置，不写入仓库目录、不自动扫描。
- **不进入诚实基准**：无头诚实基准（942/120/808）不加载 `tesseract_aux.js`，衡量的是主引擎本身。

## 1. 他的思路（Tesseract.js / Tesseract LSTM）

- **整行端到端 LSTM 识别**：一张图（一行或多行）喂给训练好的 LSTM 网络（`.traineddata` 语言包），直接吐出一整串文本；内部自己做二值化/版面分析/行分割（PSM 7 单行、PSM 6 块等），字与字之间靠 CTC 式序列解码。
- **黑盒整串输出**：给前端的主要是整行文本 + 整体置信度 + 行/词/字级 bbox 与逐字置信（`blocks`），没有「切片的 Top-K 候选分数表」，单字候选不确定性拿不到，且 CJK 词框常失真（整行框/重叠框/个别词置信 0）。
- **模型即语言包**：模型 = 官方在大量真实/合成排版文本上训练的 LSTM 权重（chi_sim 约 40MB 解压、eng 约 23MB），强项是**印刷体长行、常见字体、自然语言上下文**；弱项是雪花噪点、验证码、生僻字/符号、装饰字体、孤立单字。
- **工程形态**：浏览器/Node 通用 JS 库，Worker + WASM（tesseract.js-core），通过 fetch 拉 worker/core/lang（默认 CDN，本仓库已替换为本地路径/内嵌包）。

## 2. 我们的思路（霜迹 OCR 工坊）

- **先切片、再逐字匹配的「白盒」流水线**：图像预处理（去噪/二值化/雪花轨迹清理/网格与版式切分）→ 每个文字切片提 400 维字形特征 → 自研统一**通用大模型**（69,427 字全字表原型）+ 18 内嵌/7 独立**专家模型** + 笔画码表 SJS3.1（13 书写系统 79,910 条轨迹）+ 字体／笔画对齐 + 笔锋画像 → **每个切片给出 Top-K 候选 + 分数** → 规则层（大小写高度归一、数字/字母消歧、上下文先验、形近字重排器、常见句校对建议）→ 最终文本。
- **全离线、可解释**：所有推理在浏览器纯前端完成（`file://` 双击 `霜迹.html` 可用），模型/码表/数据全部随仓库开源、白名单管理，默认诚实模式（不查表、不虚报）；每一步候选与分数可回看、可导出数据集再训练。
- **强项**：单字/形近字/验证码/雪花噪点/水印截图/长图连续切片/多语言笔画覆盖；**弱项**：整行自然语言上下文先验弱于大语料训练过的 LSTM、对极端模糊/残缺长行鲁棒性有限。

## 3. 区别一句话

| 维度 | Tesseract.js（他 · 教师模型，默认关闭） | 霜迹 OCR 工坊（我们 · 主引擎） |
|---|---|---|
| 识别粒度 | 整行/整块序列解码 | 切片逐字，逐字候选+分数 |
| 模型形态 | 预训练 LSTM 语言包（黑盒） | 自研原型/专家/笔画码表组合（白盒、可再训） |
| 输出 | 文本 + 整体/逐字置信度 + 行/词/字框 | 文本 + 每片 Top-K 候选 + 判定规则 + 去噪轨迹 |
| 强项场景 | 印刷体整行、常见字体、自然语言上下文（教师） | 噪声验证码、单字、形近字、水印、多语言字符集 |
| 在本仓库的角色 | **教师**：打分/打标/难例/行框校验，反哺训练 | **唯一主引擎**：运行时识别结果只由它决定 |
| 离线/许可 | 官方默认拉 CDN，本仓库已本地化；Apache-2.0 | 全量随仓库、纯 `file://` 离线；MIT（上游保留 Apache-2.0） |

## 4. 融合方式（解耦 · 只反哺训练 · 不改主引擎）

1. **只保留通用运行时**：`web/vendor/tesseract/` 只保留 wasm 内核与 worker 等通用运行时，不携带任何 LSTM 语言包模型。用户手动选择 `.traineddata` / `.traineddata.gz` 后，才在浏览器本地通过 Tesseract.js 运行时以黑盒模型方式使用。
2. **教师打分（`teacherScore`）**：把我们的逐字结果（labels/picked）与教师整行结果做 Levenshtein 对齐，逐片记录本地 Top1/分数/分差、教师字、是否在候选表内、候选分、教师逐字置信、**教师先验重排**（`rerankByTeacher`：只给候选表内与教师字一致的候选加 `teacherPriorWeight(0.12) × 教师置信` 先验分并重排，不引入候选表外新字）与判定（`agree` / `teacher-corrected` / `teacher-candidate-kept` / `teacher-out-of-candidates` / `teacher-missing` / `teacher-noise`）。**只读不改**：结果仅写入报告与难例记录。
3. **教师打标并保存样本（喂我们的模型）**：教师整行置信取「逐字置信平均值」（避开 Tesseract 个别词框置信 0 的失真），达到 `teacherLabelMinConf`（默认 75）后，把教师整行文本按与本地逐字对齐（`align`）或字数=切片数（`positional`）映射到每个切片；对齐完整才写入当前数据集（`saveTeacherLabeledSamples`，标签 `Tesseract教师打标,连续文字,tesseract_teacher`），可导出 `web_import.json` 或继续前端训练/服务端训练；对不齐（漏字/多字/数量不一致）时拒写，避免脏标签。
4. **教师难例挖掘 + JSONL 导出**：教师与本地有分歧或行框校验异常时，自动记入 `localStorage['shuangji_tesseract_teacher_cases_v1']`（最多 `hardCaseMax=100` 条）：逐片分歧（本地字/教师字/判定/本地分/候选分/是否候选内/教师置信/教师先验重排位次）、教师建议校正（`suggestedChanges`，仅记录不应用）、`teacherSummary`、`bbox` 异常详情。界面可一键导出 `shuangji_teacher_hard_cases_*.jsonl` 用于弱项/难例训练。
5. **行/词框校验切片（`bboxVerify`）**：用教师返回的行/词框对照我们的切片 cell，找疑似漏切（框内应含字数 > 命中切片数）、疑似多切（切片数 > 字数）、教师未覆盖切片。Tesseract 对 CJK 的词框经常重叠/膨胀，先做可靠性检查（词框宽之和 ≤ 行宽×1.35、两两重叠不超过较小框 50% 等），不可靠就回退行框 + 重合度匹配（兼容最后一片 cell 延伸到图片边缘的情况）。只做诊断，不改切片。
6. **教师配置与开关**：`config.json → frontend.tesseractAux`：`enabled:false, role:"teacher", mode:"teacher-training-only", teacherPriorWeight:0.12, teacherLabelMinConf:75, hardCaseMining:true, hardCaseMax:100, bboxVerify:true`；界面「Tesseract.js 教师模型」开关写 `localStorage['shuangji_tesseract_teacher']`，关闭时按钮禁用、不加载任何资源。

## 5. 后续可继续强化的方向（尚未实现，保持解耦）

- 用教师行文本做更长程的语言模型先验（当前先验只用教师字 + 教师置信对已有候选重排，尚未训练独立 n-gram/语言模型）；
- 用教师行/词框做自动补切/合并（当前只诊断不自动改切片）；
- 用导出的教师难例 JSONL 在服务端批量训练弱项专家/重排器（当前是导出数据，训练流程复用现有 `tools/train_*`）；
- 用教师当教师蒸馏学生模型（已有 `tools/tesseract_bridge.py` 走系统 tesseract 二进制，前端教师导出样本可接入同一训练管线）。

## 6. 运行时解耦

Tesseract 教师默认关闭，仅 `web/tesseract_aux.js` 内按需懒加载；仓库只带通用运行时、不含语言包模型，未手动选择 LSTM 模型时会明确提示；`web/app.js` 识别链路里已无任何自动调用教师的代码路径（`renderRecognitionFiltered` 不再调度 Tesseract），主引擎结果始终由「自研大模型 + 专家 + 规则」决定；关掉开关或加载失败不影响识别。诚实模式无头基准不加载教师模块。
