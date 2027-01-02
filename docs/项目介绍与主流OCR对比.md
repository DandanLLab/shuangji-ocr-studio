# 霜迹项目介绍与主流 OCR 对比

> 一句话：**霜迹是“字型库 + 字形解码器 + 可训练工坊”**。PDF、整页文档、表格、票据、云 OCR 都是附带边界或外围生态，不是主线。

安装、接口和训练命令统一见 [`../README.md`](../README.md) 与 [`安装与库调用说明.md`](安装与库调用说明.md)。本文只讲定位、主线和对比。

---

## 一、主线：字型库 + 字形解码

| 层 | 做什么 | 对应资产 / 流程 |
|---|---|---|
| **字型库（glyph library）** | 把“每个字长什么样”编码成可检索、可匹配、可扩展的字形资产 | 统一大模型的 69,427 字通用质心原型 + 24 个专家；28 字体家族 × 7165 码点、32×32 骨架；SJS3 笔画码表（11 种书写系统、25,085 条字条、去重 14,882 字符）；FSC1 字体↔笔画耦合；SJB1 同源记忆库；字根 / 几何 / 笔锋画像 |
| **字形解码器（glyph decoder）** | 把输入图片里的字形“解码”成字型库中的候选字、分数与判定依据 | 去噪决策 → 自动/手动切片 → 400 维字形特征 → 与原型 / 专家匹配 → 每片 Top-K 候选 → 结构精排、笔画 / 字体骨架 / 几何校验、弱项上下文规则 → 文本输出 |
| **工坊层** | 建库、用库、让错例回流 | `霜迹.html` 纯前端 `file://` 离线、npm / pip 库、CLI、可选后端原生加速；打标、数据集、错题本、教师打分/打标/难例、浏览器自训、专家合并、强制基准门禁 |

主线闭环只有一句话：**建字型库 → 解码字型库 → 拿用户错例和教师标注反哺字型库**。

需要说清楚：

- **字型库不是字体文件库**：`.ttf/.otf`（思源、Noto 等）是屏幕和排版渲染用的字体；霜迹的字型库是识别用的字形原型、骨架、笔画、耦合关系和专家特征库。字体扫描可以把外部字体转成字型库资产，但两者不是一回事。
- **解码字型库不是解压字库文件**：这里的解码是“拿图片里的字形去字型库里检索、匹配、打分并解出字符”，不是解析字体文件格式。
- **不是纯模板匹配**：原型 + 专家 + 笔画/字体耦合 + 规则 + 强制门禁，能处理噪点、形变、水印、装饰字体，并支持把错例继续训练、合并专家。

---

## 二、字型库怎么建、怎么解码

### 建库来源

1. **通用字形原型**：69,427 字全字表质心，作为唯一统一大模型的底座；
2. **字体与骨架**：扫描项目字体和系统字体，提取码表、32×32 骨架、字形抗噪对齐；
3. **笔画与字根**：SJS3 笔画码表 + 字根拆解 + 几何 / 笔锋画像，给形近字和缺笔画字提供参考系；
4. **数据集与错例**：用户框选打标、错题本、教师标注样本，切成单字进入记忆库 / 专家训练；
5. **专家模型**：噪点、轨迹、验证码、字体、形近字、极小带噪单字、水印、长文本切片等，独立训练后合并为 24 个专家，挂在同一个大模型下仲裁。

### 解码流程

```
输入图片
  → 自适应预处理 / 去噪决策（干净图跳过，贴近笔画不擦）
  → 自动切片或手动框选（框选顺序即文字顺序）
  → 每片提取 400 维字形特征
  → 字型库检索：通用大模型原型 + 24 个专家打分
  → 每片输出 Top-K 候选与分数
  → 结构精排 / 笔画 / 字体骨架 / 几何校验
  → 弱项规则与高置信保护（只在高置信保护下纠偏）
  → 最终文本 + 每片候选、分数、去噪决策与规则依据
```

### 强项与边界

- **强项**：雪花噪点与干扰线、水印截图、彩底 / 黑底白字、单字与形近字、验证码、长图连续切片、装饰字体、多语言笔画覆盖；浏览器内可打标自训。
- **同源回归**：强制门禁 843/843（通用 820 + 易错专项 25）、全量 942/942；这是回归门禁，不是泛化率。
- **独立泛化**：独立字体×单字 284/288 = 98.61%，形近字 106/114 = 92.98%，变形 139/189 = 73.54%；独立评测集 40 张整行完全匹配 20/40、逐字 LCS 578/629 = 91.89%（基线 47.54%）。**通用长句和整页文档不是主赛道，不能拿同源 942 当对外泛化宣传。**

---

## 三、“附带内容”的边界

下面这些属于附带能力、边界说明或外围生态，**不是霜迹的主线，也不作为主要对比对象**：

- 整页 PDF / Office 转 Markdown、版面分析、表格 / 公式 / 票据卡证结构化——主线和实现都不做，需要时用 MinerU、Docling、Marker、PaddleOCR-VL 或云 OCR；
- 通用整页版面 / 表格 / PDF 转 Markdown——PaddleOCR、Tesseract、EasyOCR、RapidOCR 或文档解析工具更合适；霜迹当前工作主线是**验证码 + 干净文本**（单行长句、干净小说、干净单栏横排文档页逐行逐字），水印/截图/噪点/装饰字体/英文数字混排不再开弱项专项；
- 云 OCR API、系统端侧 SDK（Apple Vision、Google ML Kit）——属于外部选型参照，不是霜迹要替代的产品；
- 教师模型——ddddocr、Tesseract.js、ONNX、LLM/VLM 只用于打分、打标、难例和训练数据，不改写运行时识别结果；PaddleOCR / EasyOCR / RapidOCR 等可通过标签导出和 `convert_opensource.py` 转成训练数据，不成为运行时依赖。

---

## 四、有没有类似的项目？

有，但分成“机制相似”和“形态相似”两类；目前没有一个和霜迹完全同构。

### 1. 机制最像：字形级识别 / 字形检索 / 字符级可训练 OCR

| 项目 | 它做什么 | 相似点 | 关键区别 |
|---|---|---|---|
| **EffOCR**（哈佛 Dell Research） | 把文字识别当作度量学习 / 图像检索，而不是序列或语言建模；localizer 定位字符/字形/词，recognizer 给字形分配身份 | 明确走“字形级 + 检索 / 度量学习 + 样本高效”路线，和字型库解码最接近 | Python + Detectron2 / MMDetection / ONNX，偏文档文本行；不是浏览器 `file://`，没有霜迹的教师闭环、24 专家、噪点/验证码与强制门禁 |
| **mo-ocr（小篆字形检索库）** | 对少量篆书单字建 HOG 特征索引，用余弦相似度返回候选字形，不训练分类模型 | 单字、字形特征、相似度 Top-K，路线接近 | 垂直古文字检索，非通用字符集，不是纯前端，不提供自训 / 教师闭环 |
| **obfuscated-cjk-ocr** | 对混淆 Web 字体的 CJK 字形做 occupancy + density 两阶段最近邻识别 | 字形网格特征 + 最近邻候选 + 单字识别 | Python 研究项目，专做字体混淆反制，不是通用工坊 |
| **Kraken** | 历史文献 OCR/HTR，可训练版面、阅读顺序、字符识别，输出字符切分与置信度 | 字符级切分与置信度、可训练、可自建模型 | PyTorch 序列识别路线，对象是整页历史文献，不是浏览器字形原型工坊 |
| **字体文件库（Noto、思源、霞鹜等）** | 提供 `.ttf/.otf` 渲染字形 | 提供“字长什么样”的原始素材，可被霜迹扫描成骨架 / 码表资产 | 只负责渲染，不是识别用原型库，不能直接解码图片里的字形 |

### 2. 形态最像：浏览器离线 OCR / 离线验证码

| 项目 | 与霜迹的相似点 | 区别 |
|---|---|---|
| **ddddocr-webjs** | 浏览器内完全离线验证码识别，IndexedDB 缓存模型 | 绑定 ddddocr 模型，只做验证码，不提供字型库白盒候选、自训与教师平台 |
| **Tesseract.js** | 浏览器 / Node 离线 OCR、零后端 | 整行 LSTM 黑盒，不暴露逐字字形原型，不提供本地训练工坊；霜迹只把它当默认关闭的教师 |
| **PaddleOCR.js / @paddleocr/paddleocr-js / web-sdk-PP-OCRv6 / eSearch-OCR / webOcr** | 浏览器本地 ONNX 推理，无需后端 | 通用整行 OCR 推理封装，不能在浏览器里像霜迹那样练字形原型 / 专家，也不做噪点 / 验证码字形闭环 |
| **Glypho** | Rust 核心 + Python / Node / Web 本地运行 | 通用 OCR 引擎，不是字型库 + 字形解码工坊 |
| **Umi-OCR / RapidOCR** | 离线、轻量、易用 | 桌面应用 / ONNX 通用部署工具，不是字形级白盒与可训练平台 |

### 结论

- **机制上**：最接近的是 EffOCR、mo-ocr、obfuscated-cjk-ocr、Kraken；它们要么是 Python / 研究框架，要么垂直古文字或历史文献，**没有一个把“字型库 + 噪点/验证码/单字/水印解码 + 浏览器纯离线 + 教师反哺 + 本地自训”做成完整工坊**。
- **形态上**：ddddocr-webjs、Tesseract.js、PaddleOCR.js 系列、Glypho 很像，但它们都是通用 OCR 或验证码推理，不是字型库解码工坊。
- **霜迹的定位不是“又一个 OCR 引擎”，而是“字型库 + 字形解码器 + 可训练工坊”**：形态上参考 ddddocr-webjs / Tesseract.js / PaddleOCR.js，机制上参考 EffOCR / Kraken；通用文档、PDF、云 OCR 仅作外部选型与能力上限，不进入主线。

---

## 五、一句话对外口径

**“霜迹不是 PaddleOCR 的平替，也不是云 OCR 的免费版。它底层是一个可扩展的字型库，中层是字形解码器，上层是离线 OCR 工坊：把噪点、验证码、单字、形近字、水印截图这些难例，变成可在浏览器里解释、校正、再训练的字形资产。”**

---

## 六、参考与来源

- 本仓库：`docs/架构与设计思路.md`、`docs/基准测试与评估说明.md`、`docs/开源项目与模型转换.md`、`docs/Tesseract.js融合说明.md`
- 字形识别 / 字形检索相似项目：
  - EffOCR：<https://github.com/dell-research-harvard/effocr>
  - mo-ocr 小篆字形检索：<https://huggingface.co/spaces/mnhkahn/mo-ocr>
  - obfuscated-cjk-ocr：<https://github.com/albond/obfuscated-cjk-ocr>
  - histogram_text_matcher：<https://github.com/iwanders/histogram_text_matcher>
  - Kraken：<https://github.com/mittagessen/kraken>
- 浏览器离线 OCR / 验证码：
  - ddddocr-webjs：<https://github.com/MakotoArai-CN/ddddocr-webjs>
  - Tesseract.js：<https://github.com/naptha/tesseract.js>
  - PaddleOCR.js：<https://github.com/X3ZvaWQ/paddleocr.js/>、<https://www.npmjs.com/package/@paddleocr/paddleocr-js>
  - web-sdk-PP-OCRv6：<https://github.com/chenmohan123/web-sdk-PP-OCRv6>
  - eSearch-OCR：<https://github.com/xushengfeng/eSearch-OCR/>
  - Glypho：<https://github.com/rinqaku/Glypho>
- 附带生态参考：PaddleOCR <https://github.com/PaddlePaddle/PaddleOCR>、MinerU <https://github.com/opendatalab/MinerU>、Tesseract <https://github.com/tesseract-ocr/tesseract>、EasyOCR <https://github.com/JaidedAI/EasyOCR>、RapidOCR <https://github.com/RapidAI/RapidOCR>、Umi-OCR <https://github.com/hiroi-sora/Umi-OCR>、ddddocr <https://github.com/sml2h3/ddddocr>
