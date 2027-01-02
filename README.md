<p align="center">
  <img src="docs/assets/logo.svg" width="100%" alt="霜迹 OCR 工坊 Logo">
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-V38.6-0ea5e9?style=for-the-badge">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-22c55e?style=for-the-badge">
  <img alt="offline" src="https://img.shields.io/badge/offline-file%3A%2F%2F-0f172a?style=for-the-badge&logo=html5&logoColor=white">
  <img alt="node" src="https://img.shields.io/badge/node-%E2%89%A518-339933?style=for-the-badge&logo=nodedotjs&logoColor=white">
  <img alt="python" src="https://img.shields.io/badge/python-%E2%89%A53.8-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="PR team only" src="https://img.shields.io/badge/PR-team%20only-64748b?style=for-the-badge&logo=github&logoColor=white">
</p>

<p align="center">
  <strong>字型库 + 字形解码器 + 可训练工坊</strong><br>
  离线字形识别 · 雪花噪点 · 彩底白字 · 干扰线 · 验证码 · 长图切片 · 单字 · 字形专家自训
</p>

<p align="center">
  <sub>字型库 · 字形解码 · 离线 OCR · 中文文字识别 · 雪花噪点去噪 · 彩底白字 · 浏览器内训练 · 验证码识别 · 量化模型 · file:// 离线网页</sub><br>
  <sub>Shuangji OCR Studio · offline OCR · Chinese OCR · browser OCR · glyph recognition · OCR training · captcha OCR · pure frontend</sub>
</p>

<p align="center">
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/web/"><img src="docs/assets/screenshot-app.png" alt="霜迹 OCR 工坊在线界面预览" width="900"></a>
</p>

<p align="center">
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/">项目首页</a> ·
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/docs/">文档中心（HTML）</a> ·
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/web/">在线试用</a> ·
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/web/fixed-demo.html">使用大厅（在线演示页）</a> ·
  <a href="https://dandanllab.github.io/shuangji-ocr-studio/web/try.html">极简识图</a> ·
  <a href="https://github.com/DandanLLab/shuangji-ocr-studio/releases/latest">发布包</a>
</p>

---

## 快速开始

> 克隆后双击根目录 **`霜迹.html`** 即可离线识别，无需安装依赖、无需启动后端，运行时不依赖外部 CDN。

### 仓库上游与国内 Gitee 镜像

- **GitHub 是唯一主上游**：本地只 `git push origin master` 到 [DandanLLab/shuangji-ocr-studio](https://github.com/DandanLLab/shuangji-ocr-studio)。
- **Gitee 只读镜像**：`https://gitee.com/DandanLLab/shuangji-ocr-studio` 由 Gitee 仓库镜像自动从 GitHub 同步；本地不向 Gitee 推送。
- 本地 `remote` 与 `pushDefault=origin` 可用 `python3 tools/setup_gitee_mirror.py --apply` 校正；同步排查见 [`docs/Gitee镜像与上游同步说明.md`](docs/Gitee镜像与上游同步说明.md)。

### 方式一 · 纯前端离线

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
```

双击根目录 **`霜迹.html`**（`file://` 离线可用），或打开 **`web/index.html`** 点「长图示例 / 方形单字示例」体验。

需要后端能力（原生特征加速、整行/整块上下文重排、教师打分打标、数据集保存/训练、字体扫描、模型托管）时启动可选后端：

```bash
python3 start.py
```

页面里点「一键连接后端」即可启用加速；不启动后端也不影响纯前端识别。

### 方式二 · 安装成库

**A · 一键全链（同时安装 Python 库 + Node.js 库）**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
python3 install.py
```

**B · 只安装 Node.js（npm）库**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
python3 install.py --node-only
```

**C · 只安装 Python 库（克隆仓库后）**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
pip install .
```

不克隆仓库直接安装 GitHub 版 Node.js 库：

```bash
npm install github:DandanLLab/shuangji-ocr-studio
```

- Windows 使用 `install.bat`；Linux / macOS 也可用 `bash install.sh`。
- 安装脚本自动检测并跳过已安装依赖，按需安装原生加速库的构建前置；`--dry-run` 只预览，`--core-only` 不装 ddddocr / onnxruntime。
- 完整安装方式（npm / Python / tarball / wheel / 数据目录 / 任意目录训练）见 [`docs/安装与库调用说明.md`](docs/安装与库调用说明.md)。
- 单独装库脚本：`./install_pip.sh`（pip）、`./install_npm.sh`（npm）、`./pack_libs.sh`（一次生成完整 `.whl` + `.tgz` 到 `dist/`）；默认安装的包已内置完整运行时与原生库 `backend_native/bin/`。

### 方式二之后 · 已经在代码库中怎么引入

```js
// Node.js（ESM；CommonJS 用 await import('shuangji-ocr-studio')）
import { createOCR, createFull } from 'shuangji-ocr-studio';
const ocr = await createOCR({ nativeBackend: true }); // 自动用包内原生库加速；不传则纯离线
console.log((await ocr.recognizeFile('图片.png')).text);
ocr.close();
```

```python
# Python（pip 安装的完整 wheel 自带运行时与原生库）
from shuangji_ocr import create_ocr, native_backend_info
ocr = create_ocr(native_backend=True)   # 不传 native_backend=True 则纯本地离线
print(ocr.recognize_file("图片.png")["text"])
ocr.close()
```

浏览器页面直接自托管引入：`<script src="./node_modules/shuangji-ocr-studio/web/shuangji_ocr_api.js"></script>`；只启后端：`npx shuangji-backend --port 8787`。完整对照表与可运行示例见 [`docs/安装与库调用说明.md`](docs/安装与库调用说明.md)、[`examples/import_in_existing_project.mjs`](examples/import_in_existing_project.mjs)、[`examples/import_in_existing_project.py`](examples/import_in_existing_project.py)。

### 方式三 · 网页直接引入（预训练模型 · 无需自己训练）

任意站点引入 CDN 轻量 SDK，`engineUrl` 指向 GitHub Pages 托管的完整引擎与预训练模型即可识别：

```html
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<script>
  const ocr = ShuangjiOCR.create({
    engineUrl: 'https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1'
  });
  const r = await ocr.recognize(图片元素或Canvas或Blob);
  console.log(r.text, r.slices, r.ms);
</script>
```

国内镜像、大文件托管与限制见 [`docs/CDN与托管导入说明.md`](docs/CDN与托管导入说明.md)。`ready()` 在引擎页脚本加载失败或启动超时（`bootTimeoutMs` 默认 45s）时会抛出明确中文错误而不是一直停在“加载中”；可用 `engineUrls` 同时提供自建引擎与 Pages 兜底，`ocr.engineUrl` 返回实际命中的地址。

---

## 这个项目能做什么

> 产品底座是 **字型库 + 字形解码器 + 可训练工坊**：建字型库 → 解码字型库 → 拿用户错例和教师标注反哺字型库。**当前工作主线是验证码 + 干净文本**（单行长句、干净小说、干净单栏横排文档页逐行逐字）；水印/截图/噪点/装饰字体/英文数字混排不再新开弱项专项，已有能力与回归保留。复杂版面、表格、票据卡证与云 OCR 只是附带边界；详见 [`docs/项目介绍与主流OCR对比.md`](docs/项目介绍与主流OCR对比.md)。

| 方向 | 能力 |
|---|---|
| **字型库与解码** | 唯一统一大模型 69,427 字通用原型 + 24 个专家；28 字体家族 × 7165 码点骨架、SJS3 笔画码表、字体↔笔画耦合、同源记忆库；输入图去噪 / 切片 / 400 维字形特征 → Top-K 候选与规则校验；干净单栏文档页按行逐字在主线内，复杂版面、表格与 PDF 排版解析不在主线 |
| **噪点与彩底** | 雪花噪点、水印、干扰线、验证码；轨迹/去噪专家拆分；白底、蓝底白字、红绿黄彩底与多底色分块归一化；干净图守卫不误擦字 |
| **字形与符号** | 全字表 + 字体码表 + 笔画码表 + 几何画像；部首低权重专家不影响整字；横线/长破折号/等号/竖线中英混排专项 |
| **训练与反哺** | 纯浏览器可自训；错题本 + 主动学习收集低置信/教师分歧/教师失败切片，人工确认后进入数据集或导出训练集（不改写原文）；教师模型只做打分、标注、难例与三元对比，不直接输出运行时识别结果 |
| **统一大模型与导出** | 唯一通用大模型统一仲裁 24 个专家（含字根结构、笔画轨迹、扩展字体集）；模型按需分片与 O(1) 寻片、量化档位、运行时二进制包、浏览器 SDK 与 npm / pip 双轨 API |
| **后端可选加速** | 原生特征批量预测、整行/整块上下文重排、教师辅助训练、字体扫描与模型托管；默认关闭、一键连接，失败自动回退纯前端 |

> **外部模型兼容**：仓库只保留自研模型；Tesseract.js 7.0.0、ONNX Runtime Web 1.31.1、TensorFlow.js 4.22.0 只内置通用运行时（无模型文件），第三方 `.traineddata` / `.onnx` / TFJS 模型需用户手动选择、仅内存加载、不入库；默认始终加载霜迹自研统一大模型。说明见 [`docs/开源项目与模型转换.md`](docs/开源项目与模型转换.md)。
>
> **质量门禁**：每次模型或识别规则改动，发布前必须通过 843 条强制基准门禁（通用 820 + 易错专项 25）；未通过不打包、不发布。实测口径见 [`docs/基准测试与评估说明.md`](docs/基准测试与评估说明.md)。

---

## 文档导航

完整分类索引见 [`docs/项目概览与文档导航.md`](docs/项目概览与文档导航.md)；在线文档中心直接渲染 `docs/` 现有 Markdown：[https://dandanllab.github.io/shuangji-ocr-studio/docs/](https://dandanllab.github.io/shuangji-ocr-studio/docs/)。首页只保留本页，详细说明都在 `docs/`。

| 想了解 | 从这里看 |
|---|---|
| 干净文本主线：语料、版式与训练闭环 | [`docs/干净文档语料与训练计划.md`](docs/干净文档语料与训练计划.md) |
| 项目介绍、字型库与字形解码主线、相似项目对比 | [`docs/项目介绍与主流OCR对比.md`](docs/项目介绍与主流OCR对比.md) |
| 日常操作、训练、教师策略、高级选项 | [`docs/使用说明.md`](docs/使用说明.md) |
| 架构、技术栈与核心设计 | [`docs/架构与设计思路.md`](docs/架构与设计思路.md) |
| 全部安装方式与库调用 | [`docs/安装与库调用说明.md`](docs/安装与库调用说明.md) |
| 双轨 API 总览与分册 | [`docs/api/00-接口总览与分册导航.md`](docs/api/00-接口总览与分册导航.md) |
| 数据集制作、分类与字体库 | [`docs/数据集制作与分类指南.md`](docs/数据集制作与分类指南.md) |
| 专家模型、工具命令与扩展 | [`docs/专家模型说明.md`](docs/专家模型说明.md) |
| 发布包、模型与量化资产 | [`docs/发布包与模型说明.md`](docs/发布包与模型说明.md) |
| 基准口径与强制门禁 | [`docs/基准测试与评估说明.md`](docs/基准测试与评估说明.md) |
| 模型迭代日志与版本变化 | [`docs/模型迭代日志.md`](docs/模型迭代日志.md) |
| 踩坑与修复记录 | [`docs/踩坑与修复记录.md`](docs/踩坑与修复记录.md) |
| 整行/整块上下文与后端原生加速 | [`docs/整行整块上下文编码与后端加速说明.md`](docs/整行整块上下文编码与后端加速说明.md) |
| Tesseract.js 教师模型 | [`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md) |
| 全量字根拆解与五笔编码 | [`docs/字根拆解与五笔编码说明.md`](docs/字根拆解与五笔编码说明.md) · [`web/radical_lookup.html`](web/radical_lookup.html) |
| 文档中心、GitHub Pages 托管与预览部署 | [在线文档中心](https://dandanllab.github.io/shuangji-ocr-studio/docs/)（直接渲染 `docs/*.md`） · [`docs/发布工作流与自动标签.md`](docs/发布工作流与自动标签.md) |

---

## 搜索关键词与别名

霜迹 OCR 工坊（Shuangji OCR Studio）· 中文 OCR · 离线 OCR · 浏览器 OCR · 纯前端 OCR · file:// 离线文字识别 · 雪花噪点识别 · 彩底白字 · 干扰线 / 验证码识别 · 长图切片 · 单字 / 形近字识别 · 字形识别 / 字形解码 / 字型库 / 字体识别 · OCR 训练 / 浏览器自训 · 教师模型 · 量化模型 · 24 专家 MoE 统一仲裁 · ONNX Runtime Web · Tesseract.js。

---

## 仓库协作

- **Issue / Discussions**：只开放 Issues，Discussions 保持关闭。
- **Pull Request**：仅限仓库名单成员提交；非名单成员 PR 会自动关闭并留言提示。
- **申请方式**：先联系仓库维护者申请加入团队，审核通过加入仓库名单后再提交 PR。

<p align="center">
  <sub>MIT License © 2027 DandanLLab · 第三方许可见 <a href="docs/THIRD_PARTY_NOTICES.md">THIRD_PARTY_NOTICES.md</a></sub>
</p>
