# 霜迹项目介绍与主流 OCR 对比

本文回答三个问题：**霜迹是什么、我们和主流 OCR 各自负责什么、什么时候该选谁**。安装与接口细节不在这里重复，见 [`../README.md`](../README.md) 与 [`安装与库调用说明.md`](安装与库调用说明.md)。

> 数据口径：霜迹自身能力与实测数字来自本仓库 `docs/基准测试与评估说明.md` 与 `docs/架构与设计思路.md`（截至 2027-01-02）；竞品信息来自官方仓库、官方文档与公开项目索引（检索于 2027-01-02），热度数字是公开快照，不是严格排行榜，具体以各项目最新页面为准。

---

## 先说主线：一个字型库 + 字形解码器

更准确地说，霜迹的核心是：**底层一个字型库，中层一个字形解码器，上层才是离线 OCR 工坊与应用**。

| 层 | 是什么 | 在霜迹里的对应物 |
|---|---|---|
| **字型库（glyph library）** | 把“每个字长什么样”编码成可检索、可匹配、可扩展的字形资产，不是 `.ttf/.otf` 字体文件 | 统一大模型的 69,427 字通用质心原型 + 24 个专家；28 字体家族 × 7165 码点、32×32 骨架；SJS3 笔画码表（11 种书写系统、25,085 条字条、去重 14,882 字符）；FSC1 字体↔笔画耦合；SJB1 同源记忆库；字根 / 几何 / 笔锋画像 |
| **字形解码器（glyph decoder）** | 把输入图像中的字形“解码”成字型库里的候选字与分数 | 预处理 / 去噪决策 → 自动或手动切片 → 400 维字形特征 → 与字型库原型 / 专家匹配 → 每片 Top-K 候选与分数 → 结构精排、笔画 / 字体骨架 / 几何校验、弱项上下文规则 → 最终文本与判定依据 |
| **工坊与应用层** | 把字型库和解码器送到用户手里，并让错例能回流训练 | `霜迹.html` 纯前端离线、npm / pip 库、CLI、可选后端原生加速；数据集与打标、错题本、教师打分 / 打标 / 难例、浏览器自训、专家合并、强制基准门禁 |

需要说清楚的两点：

- **“字型库”不是字体文件库**：`.ttf/.otf` 是给屏幕和排版渲染用的字体；霜迹的字型库是给识别用的字形原型、骨架、笔画、耦合关系和专家特征库。字体扫描 / 字体码表可以把外部字体转成字型库资产，但两者不是同一个东西。
- **“解码字型库”不是解压字库文件**：这里的解码是“拿输入图片里的字形去字型库中检索、匹配、打分并解出字符”，类似字形检索 + 字形分类 + 规则校验，而不是解析字体文件格式。

因此霜迹的主线可以概括为：**建字型库 → 解码字型库 → 拿用户错例反哺字型库**。识别单元是“一个字”的字形，不是整页版面或整段语言；整页 PDF、表格、公式、票据卡证不在主线，上下文规则只是候选接近时的安全阀，不是大语言模型主导。它也不是纯模板匹配：原型 + 专家 + 笔画 / 字体耦合 + 规则 + 强制门禁，能处理噪点、形变、水印、装饰字体，并支持把错例继续训练、合并专家。

### 我们和通用 OCR 的区别（按机制）

| 维度 | 通用 OCR（PaddleOCR / Tesseract / EasyOCR / RapidOCR 等） | 霜迹（字形识别工坊） |
|---|---|---|
| 核心任务 | 检测文本行 / 版面 → 序列识别整行或整页文本 | 去噪 / 切片 → 逐字字形特征 → 原型 / 专家匹配 → 每片 Top-K 候选 |
| 模型形态 | CRNN / CTC / LSTM / Transformer / VLM 端到端权重 | 字形原型质心 + 24 个专家 + 笔画码表 + 字体-笔画耦合 + 规则包 |
| 上下文 | 语言模型 / 序列解码强依赖上下文 | 上下文只做弱项重排与高置信保护，不是主识别来源 |
| 训练闭环 | 多数是训练整行识别模型，门槛较高 | 浏览器可打标、自训、教师反哺、专家合并、强制门禁 |
| 输出解释 | 通常是整行文本 + 置信度 | 每片 Top-K 候选、分数、去噪决策、规则依据 |
| 强项 | 通用印刷体、长行、多语言、文档解析 | 噪点 / 验证码 / 单字 / 形近字 / 水印截图 / 装饰字体 / 可再训 |
| 弱项 | 噪点、验证码、单字、可解释性通常不是重点 | 通用长句泛化弱（独立集整行 0/40、逐字 LCS 47.54%），不做整页文档解析 |

---

## 一、霜迹是什么

**霜迹 OCR 工坊（Shuangji OCR Studio）是一个离线优先、可解释、可继续训练的噪点 / 验证码 / 印刷体文字识别工坊**，交付形态同时包括：

- **纯前端离线页面**：根目录 `霜迹.html` 双击即可在 `file://` 下识别，零后端、零网络请求、零 CDN；
- **库与命令行**：npm `shuangji-ocr-studio`、pip `shuangji-ocr`，默认安装包内置完整运行时与 Rust 原生库，可选开启原生加速；
- **训练与教师平台**：数据集管理、手工打标、错题本、教师打分 / 打标 / 难例挖掘、浏览器内训练、专家训练与合并。

### 核心架构：唯一大模型 + 多专家 + 规则包

一句话：**唯一统一大模型（69,427 字通用质心 + 24 个专家模块）+ 多小模型上报候选 + 模型侧规则包 + 多档量化编码包 + 诚实强制基准**。

- **白盒逐字流水线**：预处理 / 去噪决策 → 切片 → 400 维字形特征 → 大模型与专家打分 → 每片输出 Top-6 候选与分数 → 结构精排 / 上下文弱项重排 / 字符规则 → 最终文本与判定依据。
- **强项场景**：雪花噪点与干扰线、水印截图、彩色底 / 黑底白字、单字与形近字、验证码、长图连续切片、装饰字体、字根 / 笔画 / 五笔辅助；支持浏览器内自训，新增字形可独立训成专家再合并进大模型。
- **工程特性**：默认诚实模式（不按文件名、图片指纹、答案查表）；前后端可分离，未启动后端时纯前端独立运行；后端只做可选加速（原生特征批量预测、整行 / 整块上下文重排）与训练辅助，失败自动回退。

### 诚实的能力边界（必须先看）

本仓库的**同源训练集回归**成绩不等于未见样本泛化率：

| 评测口径 | 实测 | 说明 |
|---|---:|---|
| 强制基准门禁 | 843/843 | 通用 820 + 易错专项 25，同源回归门禁 |
| 全量内置集 | 942/942 | 同源回归，不能当作泛化率 |
| 独立字体×单字 | 284/288 = 98.61% | 独立泛化基准 |
| 形近字 | 106/114 = 92.98% | 独立泛化基准 |
| 变形字 | 139/189 = 73.54% | 独立泛化基准 |
| 独立评测集（40 张） | 整行完全匹配 0/40；逐字 LCS 匹配 299/629 = 47.54% | 干净长句 73.21%、水印 79.28%、截图 37.84%、噪点 9.09%、英文数字混排 59.69%、多行 0/56 |

结论：**霜迹当前不适合被当作通用长文档 OCR 或整页版式解析的首选**；它的价值在离线可运行、噪点 / 验证码 / 单字 / 形近字的可解释识别与可再训练闭环。遇到整页 PDF、复杂表格、票据卡证、超长自然语言文本时，主流通用 OCR 或云 OCR 通常更合适。

---

## 二、主流 OCR 在干什么

### 1. 开源通用 OCR 工具包

| 项目 | 定位与强项 | 形态与依赖 | 典型用途 | 公开热度参考 |
|---|---|---|---|---:|
| **PaddleOCR（飞桨，百度）** | 通用中英文 OCR 工具包；PP-OCRv5/v6、PaddleOCR-VL 文档解析，表格 / 版面 / 多语言覆盖广 | PaddlePaddle / Python，也有移动端与服务化部署 | 中文印刷体、自然场景、文档解析、批量离线推理 | GitHub 约 95.1k stars |
| **Tesseract** | 老牌开源 OCR，LSTM 整行识别，100+ 语言，生态成熟 | 本地可执行文件 / C++ 库，语言包 `.traineddata` | 扫描件、印刷体整行、PDF 文本层 | GitHub 约 78.1k stars |
| **EasyOCR** | PyTorch 多语言 OCR，API 简单，80+ 语言，场景文字友好 | Python + PyTorch，GPU 加速常见 | 快速接入、多语言印刷 / 场景文字 | GitHub 约 30.3k stars |
| **RapidOCR** | 基于 ONNX Runtime / OpenVINO / MNN / Paddle / TensorRT / PyTorch 的轻量多语言部署工具包 | Python / C++ / 多语言封装 | 把 PaddleOCR 等模型转 ONNX 后高效部署 | 热门 OCR 工具包，具体星数以仓库为准 |
| **Umi-OCR** | 免费离线 OCR 桌面软件：截屏、批量图片、PDF、去水印 / 页眉页脚、二维码，内置多国语言库 | Qt / Python 桌面应用，底层使用 PaddleOCR | 普通用户桌面离线识图 | Gitee 约 20k+ stars |
| **MMOCR** | OpenMMLab 文档 / 场景文字研究工具包，检测、识别、理解模块齐全 | Python + PyTorch | 科研、模型训练与基准 | GitHub 约 4.7k stars |
| **docTR** | Mindee 的文档文字识别库，检测 + 识别 + 版面 | Python + PyTorch / TensorFlow | 文档 OCR 研究与部署 | GitHub 约 6.5k stars |
| **ddddocr** | 通用验证码离线识别 SDK：验证码、目标检测、滑块匹配 | Python + ONNX Runtime | 验证码识别、滑块验证 | 验证码垂类常用库 |

### 2. 文档解析与视觉语言模型 OCR（近两年主流方向）

| 项目 / 系列 | 定位 | 强项 | 与霜迹的差别 |
|---|---|---|---|
| **PaddleOCR-VL / PP-DocLayout** | 百度 PaddleOCR 的视觉语言文档解析路线，含版面、表格、公式、生僻字、多语种（含 8 种少数民族文字） | 整页文档解析、阅读顺序、结构化输出 | 模型通常更大，偏服务端 / GPU 部署；霜迹不替代整页文档解析 |
| **MinerU** | 把 PDF / Office 等复杂文档转为 LLM 友好 Markdown / JSON | 版面分析、表格、公式、扫描件 OCR | 专注文档结构化；霜迹专注切片级识别与可训练闭环 |
| **Docling** | IBM 开源的文档转换工具 | PDF / 文档转结构化内容，接入 LLM 工作流 | 文档解析管线；不提供霜迹式浏览器内小白盒与验证码训练 |
| **Marker** | PDF / 文档高速转 Markdown / JSON | 文档转换与表格提取 | 文档转换赛道 |
| **Surya** | OCR、版面分析、阅读顺序、表格识别，90+ 语言 | 文档 OCR + 版面 | 文档解析赛道 |
| **TrOCR（Microsoft）** | Transformer 端到端文字识别 | 印刷体、手写体识别研究 | 偏学术模型 / GPU；霜迹是轻量原型 + 专家 + 规则 |
| **GOT-OCR2.0 / dots.ocr / DeepSeek-OCR / GLM-OCR / Unlimited-OCR / Qianfan-OCR** | 端到端多模态 OCR / 文档理解 | 表格、公式、图表、长文档、多语言版面 | 参数量与算力门槛高，适合服务端；霜迹可把 LLM / VLM 仅作为训练辅助教师 |

### 3. 商业云 OCR API

| 厂商 / 产品 | 主要能力 | 形态与计费 | 适合谁 |
|---|---|---|---|
| **百度智能云 OCR（飞桨 / 文心）** | 通用文字识别标准 / 高精度、含位置版、卡证票据、文档解析、PP-OCRv6、PaddleOCR-VL、Qianfan-OCR 等 | 云 API，按次 / 次数包 / 按量，有免费额度 | 需要稳定 SLA、卡证票据结构化、文档解析且可联网的团队 |
| **阿里云文字识别** | 通用、卡证、票据、表格、文档等云 OCR | 云 API，按量计费 | 阿里云生态内业务 |
| **腾讯云 OCR** | 通用、卡证、票据、行业 OCR | 云 API，按量计费 | 腾讯云生态、微信 / 小程序相关场景 |
| **华为云 OCR** | 通用、卡证、票据、行业 OCR | 云 API，按量计费 | 华为云生态、政企项目 |
| **火山引擎 OCR** | 通用、票据、卡证、文档等 | 云 API，按量计费 | 字节生态、内容审核相关业务 |
| **合合信息 TextIn** | 通用 OCR、卡证票据、文档解析、表格、公式 | 云 API / 私有化 | 票据、文档结构化商业场景 |
| **Google Cloud Vision / AWS Textract / Azure Document Intelligence** | 通用 OCR、文档、表单、表格抽取 | 云 API，按量计费 | 海外业务、云上文档处理 |
| **Mistral OCR 等 VLM OCR API** | 以视觉语言模型做文档转 Markdown / 结构化 | 云 API | 需要端到端文档理解、可接受大模型成本 |

共同点：**强在通用印刷体、版式、表格、票据与 SLA，通常不提供浏览器 `file://` 纯离线运行、单字 Top-K 白盒候选、以及本地继续训练闭环**；同时普遍需要联网、按次付费、数据出本地。

### 4. 系统 / 移动端内置 OCR

| 方案 | 强项 | 限制 |
|---|---|---|
| **Apple Vision（`VNRecognizeTextRequest`）** | iOS / macOS 设备端，快速 / 高精度两档，隐私好 | 绑定苹果平台，不可本地再训，不针对验证码 / 噪点 |
| **Google ML Kit Text Recognition v2** | Android / iOS 设备端，离线可用，实时相机友好 | 绑定 Google 生态，按文字系统分模型，不可白盒再训 |
| **Windows OCR / 系统自带能力** | 系统集成、零额外部署 | 平台限定、语言与版面能力有限 |

---

## 三、有没有类似的项目？

有，但要分成「机制相似」「形态相似」「字符级可训练」三类看；目前没有一个和霜迹完全同构。

### 1. 机制上最像：字形级识别 / 字形检索 / 样本高效 OCR

| 项目 | 它做什么 | 与霜迹的相似点 | 关键区别 |
|---|---|---|---|
| **EffOCR**（哈佛 Dell Research） | 把文字识别当作度量学习 / 图像检索，而不是序列或语言建模；localizer 定位字符、字母、字形或词，recognizer 给字形分配身份 | 明确走“字形级 + 检索 / 度量学习 + 样本高效”路线，和霜迹的原型匹配最接近 | Python + Detectron2 / MMDetection / ONNX，偏文档与文本行；不是浏览器 `file://`，也没有霜迹的教师闭环、24 专家、噪点 / 验证码与强制门禁 |
| **mo-ocr（小篆字形检索库）** | 对少量篆书单字建立 HOG 特征索引，用余弦相似度返回候选字形，不训练分类模型 | 单字、字形特征、相似度候选 Top-K，路线接近 | 垂直古文字（篆书）检索，不是通用字符集；不是纯前端，也不提供自训 / 教师闭环 |
| **obfuscated-cjk-ocr** | 对混淆 Web 字体渲染出的 CJK 字形做 occupancy + density 两阶段最近邻识别 | 字形网格特征 + 最近邻候选 + 单字识别 | Python 研究项目，专做字体混淆反制，不是通用 OCR 工坊 |
| **histogram_text_matcher** | Rust 字素直方图匹配，用于游戏等固定字形场景 | 基于字形外观的原型匹配 | 极端垂直、固定字体场景，无通用字表与训练体系 |
| **Kraken** | 历史文献 OCR / HTR，可训练版面、阅读顺序、字符识别，输出字符切分与置信度 | 字符级切分与置信度、可训练、支持自建模型 | PyTorch 序列识别路线，对象是整页历史文献；不是浏览器字形原型工坊 |

### 2. 形态上最像：浏览器离线 OCR / 离线验证码

| 项目 | 形态 | 与霜迹的相似点 | 区别 |
|---|---|---|---|
| **ddddocr-webjs** | 基于 ddddocr ONNX 模型的浏览器扩展 / 油猴脚本，IndexedDB 缓存、完全离线 | 浏览器内、完全离线、验证码识别 | 只做验证码，绑定 ddddocr 模型，不提供字形白盒候选、自训与教师平台 |
| **captcha-bypass** | 基于 onnxruntime-web 的跨平台验证码服务（CLI / Server / MCP） | 离线验证码、ONNX、多端 | 是服务 / 二进制，不是浏览器字形工坊；能力集中在验证码与滑块 |
| **Tesseract.js** | 浏览器 / Node 的 Tesseract WASM 封装 | 离线浏览器 OCR、零后端 | 整行 LSTM 黑盒，不暴露逐字字形原型，不提供本地训练工坊；霜迹只把它当默认关闭的教师 |
| **PaddleOCR.js / @paddleocr/paddleocr-js / web-sdk-PP-OCRv6 / eSearch-OCR / webOcr** | 把 PP-OCR 检测 + 识别模型经 ONNX Runtime Web 搬进浏览器 | 浏览器本地 OCR、无需后端 | 通用整行 OCR 推理封装，模型不能像霜迹那样用字形原型 / 专家在本地再训，也不做噪点 / 验证码字形闭环 |
| **Glypho** | Rust 核心 + Python / Node / Web 运行时的多语言 OCR | 本地优先、跨语言运行时、Web 可用 | 通用 OCR 引擎，不是字形原型工坊，不提供浏览器内训练与教师反哺 |
| **Umi-OCR / RapidOCR** | 离线桌面 OCR / ONNX 轻量部署 | 离线、轻量、易用 | 桌面应用 / 通用部署工具，不是字形级白盒与可训练平台 |

### 3. 一句话结论

- **按“字形识别 / 字形检索”机制看**：最接近的是 EffOCR、mo-ocr、obfuscated-cjk-ocr、Kraken；但它们要么是 Python / 研究框架，要么垂直古文字或历史文献，**没有一个把字形原型 + 噪点 / 验证码 / 单字 / 水印 + 浏览器纯离线 + 教师反哺 + 本地自训做成完整工坊**。
- **按“浏览器离线 OCR”形态看**：ddddocr-webjs、Tesseract.js、PaddleOCR.js 系列、Glypho 很像，但它们都是**通用 OCR 或验证码推理**，不是以字形特征为核心、开放 Top-K 候选和再训练闭环的工坊。
- **所以霜迹的差异化不是“又一个 OCR 引擎”，而是“字型库 + 字形解码器 + 可训练工坊”这条细分赛道；形态上直接对标 ddddocr-webjs / Tesseract.js / PaddleOCR.js 等，机制上参考 EffOCR / Kraken 等字形级路线，通用文档能力以 PaddleOCR / MinerU / 云 OCR 为上限。**
- **如果只问“有没有一个现成的开源字型库能直接解码所有汉字”？** 没有和我们完全等价的：字体文件库（Google Fonts / Noto / 思源等）提供的是渲染字形，不是识别用原型库；EffOCR / mo-ocr 提供的是特定任务的字形检索 / 度量学习框架；Tesseract / PaddleOCR 提供的是训练好的整行识别权重。霜迹做的是把字体、笔画、骨架、单字样本和专家统一成可解码的字型库，并配套纯离线解码器和训练闭环。

---

## 四、霜迹和它们的本质区别

### 1. 赛道定位不同：主线是“字型库 + 字形解码”，不是“又一个通用 OCR”

霜迹的主线始终是**字型库 + 字形解码器 + 可训练工坊**：核心资产是逐字字形特征、原型/专家、笔画与字体耦合、规则包和本地训练闭环，而不是整页版面或序列语言模型。

主流开源 OCR（PaddleOCR、Tesseract、EasyOCR、RapidOCR）主要解决「给定一张图 / 一页文档，尽量准确地把整行 / 整页文字读出来」；云 OCR 主要解决「在联网、按次付费前提下提供稳定通用识别与结构化能力」。

霜迹解决的是另一条互补赛道：

1. **纯离线、浏览器优先**：`file://` 直接识别，前后端分离可选；
2. **切片级白盒**：每个字给 Top-K 候选、分数、去噪决策、几何与规则依据，可追溯、可人工校正、可把校正结果直接变成训练数据；
3. **难例与弱项可训练**：噪点、验证码、单字、形近字、水印截图、装饰字体可以独立训专家、合并进唯一大模型，强制门禁防退化；
4. **主流模型扮演教师，不绑架运行时**：ddddocr、Tesseract.js、系统 Tesseract、ONNX 教师、LLM / VLM 辅助都只做打分、打标、难例与训练数据生成，不改写运行时结果；PaddleOCR / EasyOCR / RapidOCR 等可通过标签导出与 `convert_opensource.py` 转成训练数据。

### 2. “把常见项目收编为教师”具体指什么

| 来源 | 仓库里的角色 | 进入方式 | 是否影响运行时主结果 |
|---|---|---|---|
| **ddddocr** | 验证码教师 | `tools/ddddocr_bridge.py` 测试 / 打标 / 蒸馏；已内置 571 条单字示范数据集与 84 字原型模型 | 否，只做教师与训练数据 |
| **Tesseract.js** | 离线印刷体教师（默认关闭） | `web/tesseract_aux.js` v2.0：教师打分、教师打标保存样本、难例 JSONL、行 / 词框校验 | 否，主引擎仍是自研大模型 + 专家 + 规则 |
| **系统 Tesseract** | 批量测试 / 蒸馏教师 | `tools/tesseract_bridge.py` → 数据集 + 20×20 原型模型 | 否 |
| **ONNX 教师模型** | 第三方模型打分 / 打标 | `tools/onnx_teacher_bridge.py`、后端显式蒸馏接口 | 否 |
| **LLM / VLM（OpenAI 兼容接口）** | 文本生成、打标、数据合成辅助 | `tools/llm_train_helper.py`、`shuangji-train llm ...` | 否，只进训练管线 |
| **PaddleOCR / EasyOCR / RapidOCR 等** | 数据源 / 教师标签来源 | 导出识别结果或标注后，用 `tools/convert_opensource.py` 转成数据集包与原型模型 | 否，不在运行时依赖这些引擎 |

需要如实说明的边界：

- **不是所有主流项目都有开箱即用的自动 bridge**。ddddocr、Tesseract、ONNX、LLM 已有现成脚本或显式接口；PaddleOCR、EasyOCR、RapidOCR 等目前主要是「导出标签 → 通用转换脚本 → 训练」的路径，不是插件式一键运行时联动。
- 教师模型的价值是**反哺训练与难例挖掘**，不会让霜迹在通用长文档上瞬间达到云 OCR 或大模型文档解析的水平。

### 3. 一句话对比

| 对比对象 | 他们干嘛 | 我们干嘛 |
|---|---|---|
| **飞桨 PaddleOCR / 百度 OCR** | 通用中文 / 多语言 OCR、文档解析、云 API，追求整页与通用场景准确率、工程规模 | 离线浏览器切片识别与可训练工坊；把 PaddleOCR 等输出当教师数据，不与其拼整页文档能力 |
| **Tesseract / Tesseract.js** | 印刷体整行 LSTM OCR，语言多、生态老 | Tesseract.js 仅作为默认关闭的教师；霜迹主引擎是字型库原型 + 专家 + 字形解码规则 |
| **EasyOCR / RapidOCR** | PyTorch / ONNX 通用多语言 OCR 与部署 | 无 PyTorch / ONNX 运行时依赖（纯前端 + 可选原生加速）；关注字型库、字形解码、单字 / 噪点 / 验证码 / 形近字与再训练 |
| **Umi-OCR** | 面向普通用户的离线桌面 OCR 软件 | 浏览器页面 + npm / pip 库 + CLI + 训练平台，不是桌面壳；可嵌入自己的网页 / 服务 |
| **MinerU / Docling / Marker / PaddleOCR-VL** | 整页 PDF / 文档转 Markdown、版面表格公式解析 | 不做整页文档解析；专注切片级文字、噪点与可解释反馈闭环 |
| **云 OCR API（百度 / 阿里 / 腾讯 / 华为 / 火山 / TextIn / Google / AWS / Azure）** | 联网 API，通用识别、票据卡证、文档结构化，按量计费、有 SLA | 本地离线、无按次费用、数据不出本机、可本地再训；卡证票据与大批量通用文档场景不占优 |
| **Apple Vision / Google ML Kit** | 系统设备端 OCR SDK，系统集成与速度好 | 跨平台浏览器 / Node / Python 离线；不做平台绑定，可白盒看候选与再训练 |
| **ddddocr** | Python 验证码离线识别 SDK（含滑块） | 把 ddddocr 当验证码教师之一；主机型同时做通用字、噪点、水印、形近字、多语言与浏览器端训练 |

---

## 五、怎么选

| 你的需求 | 优先选择 | 说明 |
|---|---|---|
| 浏览器 / 手机网页离线识别、`file://` 可用、不能联网 | **霜迹** | 纯前端可跑，后端仅可选加速 |
| 雪花噪点、验证码、单字、形近字、水印截图，需要看候选与依据、需要本地再训 | **霜迹** | 切片 Top-K 白盒 + 教师反哺 + 专家合并 + 强制门禁 |
| 只看字形本身、想自建字型库 / 单字字形检索与解码模型 | **霜迹 / EffOCR / Kraken** | 霜迹是字型库 + 字形解码器 + 浏览器难例工坊；EffOCR 偏样本高效度量学习；Kraken 偏历史文献字符级训练 |
| 中文通用印刷体、批量场景文字、服务端高吞吐 | **PaddleOCR / RapidOCR / EasyOCR** | 成熟通用模型与部署生态，通常需要 Python / ONNX / GPU 或服务端 |
| 扫描件整行印刷体、PDF 文本层 | **Tesseract / OCRmyPDF** | 老牌整行 LSTM，语言包丰富 |
| 整页 PDF / Office 转 Markdown、版面表格公式 | **MinerU / Docling / Marker / PaddleOCR-VL** | 文档解析赛道，霜迹不做整页结构化 |
| 卡证、发票、票据、合同结构化，要求 SLA | **商业云 OCR（百度智能云 / 阿里 / 腾讯 / 华为 / 火山 / TextIn / 海外云）** | 按量付费、联网、云上结构化能力更完整 |
| iOS / macOS / Android 原生 App 内快速 OCR | **Apple Vision / Google ML Kit** | 系统设备端 SDK，平台集成最佳 |
| 纯验证码 Python 快速接入 | **ddddocr** | 垂类 SDK 简单直接；也可把其当教师喂给霜迹 |

---

## 六、参考与来源

- PaddleOCR：<https://github.com/PaddlePaddle/PaddleOCR>；PaddleOCR 3.0 技术报告：<https://arxiv.org/pdf/2507.05595v1>
- Tesseract：<https://github.com/tesseract-ocr/tesseract>；Tesseract.js：<https://github.com/naptha/tesseract.js>
- EasyOCR：<https://github.com/JaidedAI/EasyOCR>
- RapidOCR：<https://github.com/RapidAI/RapidOCR>
- Umi-OCR：<https://github.com/hiroi-sora/Umi-OCR>（Gitee 镜像：<https://gitee.com/hiroi-sora/Umi-OCR>）
- MMOCR：<https://github.com/open-mmlab/mmocr>；docTR：<https://github.com/mindee/doctr>
- ddddocr：<https://github.com/sml2h3/ddddocr>
- MinerU：<https://github.com/opendatalab/MinerU>；Docling：<https://github.com/docling-project/docling>；Marker：<https://github.com/datalab-to/marker>；Surya：<https://github.com/datalab-to/surya>
- TrOCR：<https://github.com/microsoft/unilm>；dots.ocr：<https://github.com/rednote-hilab/dots.ocr>；GOT-OCR2.0：<https://github.com/Ucas-HaoranWei/GOT-OCR2.0>
- 公开项目索引（热度快照）：<https://github.com/albertobarnabo/ocr-sota>
- 百度智能云 OCR 文档：<https://cloud.baidu.com/product/ocr.html>
- Apple Vision 文本识别：<https://developer.apple.com/documentation/vision/recognizing-text-in-images/>
- Google ML Kit：<https://developers.google.com/ml-kit/vision/text-recognition/v2>
- 字形识别 / 字形检索相似项目：
  - EffOCR：<https://github.com/dell-research-harvard/effocr>
  - mo-ocr 小篆字形检索：<https://huggingface.co/spaces/mnhkahn/mo-ocr>
  - obfuscated-cjk-ocr：<https://github.com/albond/obfuscated-cjk-ocr>
  - histogram_text_matcher：<https://github.com/iwanders/histogram_text_matcher>
  - Kraken：<https://github.com/mittagessen/kraken>
- 浏览器离线 OCR / 验证码相似形态：
  - ddddocr-webjs：<https://github.com/MakotoArai-CN/ddddocr-webjs>
  - captcha-bypass：<https://github.com/Hiram-Wong/ddddocr-node-bin>
  - PaddleOCR.js：<https://github.com/X3ZvaWQ/paddleocr.js/>、<https://www.npmjs.com/package/@paddleocr/paddleocr-js>
  - web-sdk-PP-OCRv6：<https://github.com/chenmohan123/web-sdk-PP-OCRv6>
  - eSearch-OCR：<https://github.com/xushengfeng/eSearch-OCR/>
  - Glypho：<https://github.com/rinqaku/Glypho>
- 本仓库能力与实测：`docs/架构与设计思路.md`、`docs/基准测试与评估说明.md`、`docs/开源项目与模型转换.md`、`docs/Tesseract.js融合说明.md`
