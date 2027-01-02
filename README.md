<p align="center">
  <img src="docs/assets/logo.svg" width="100%" alt="霜迹 OCR 工坊 Logo">
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-V38.5-0ea5e9?style=for-the-badge">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-22c55e?style=for-the-badge">
  <img alt="offline" src="https://img.shields.io/badge/offline-file%3A%2F%2F-0f172a?style=for-the-badge&logo=html5&logoColor=white">
  <img alt="node" src="https://img.shields.io/badge/node-%E2%89%A518-339933?style=for-the-badge&logo=nodedotjs&logoColor=white">
  <img alt="python" src="https://img.shields.io/badge/python-%E2%89%A53.8-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="PR team only" src="https://img.shields.io/badge/PR-team%20only-64748b?style=for-the-badge&logo=github&logoColor=white">
</p>

<p align="center">
  <strong>离线噪点文字识别与模型训练工具</strong><br>
  雪花噪点 · 彩底白字 · 干扰线 · 验证码 · 长图切片 · 单字 · 字形专家自训
</p>

<p align="center">
  <sub>关键词：离线 OCR · 中文文字识别 · 雪花噪点去噪 · 彩底白字 · 浏览器内训练 · 字形识别 · 验证码识别 · 量化模型 · file:// 离线网页</sub>
</p>

---

## 快速开始

> [!TIP]
> 只想马上试用？克隆后双击根目录 **`霜迹.html`** 即可离线识别，无需安装依赖、无需启动后端，源码运行时不依赖外部 CDN。

### 仓库上游与国内 Gitee 镜像

- **GitHub 是唯一主上游**：本地只 `git push origin master` 到 [DandanLLab/shuangji-ocr-studio](https://github.com/DandanLLab/shuangji-ocr-studio)。
- **Gitee 是只读自动镜像**：由 Gitee 仓库「管理 → 仓库镜像管理」以 Pull 方向自动从 GitHub 同步，本地不向 Gitee 推送；目标地址 `https://gitee.com/DandanLLab/shuangji-ocr-studio`（Gitee 个人空间后缀与 GitHub 同名 `DandanLLab`）。仓库创建与镜像绑定在 Gitee 网页一次性完成，未完成前该地址可能暂为 404。
- 本地 `remote` 与 `pushDefault=origin` 可用 `python3 tools/setup_gitee_mirror.py --apply` 一键校正；Gitee 网页端一次性绑定步骤与排查见 [`docs/Gitee镜像与上游同步说明.md`](docs/Gitee镜像与上游同步说明.md)。

### 方式一 · 纯前端离线（30 秒）

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
```

双击根目录 **`霜迹.html`**（`file://` 离线可用）；或打开 **`web/index.html`** 点「长图示例 / 方形单字示例」体验。

需要本地训练 / 服务器能力时，再启动可选后端：

```bash
python3 start.py
```

<details>
<summary><strong>模型加载与运行包说明（raw 优先 · 离线回退 · 懒加载）</strong></summary>

- 仓库随源码托管无损原始大模型压缩包 `model/big_model.json.gz`（约 47MB；GitHub 单文件 100MB 限制不存未压缩 JSON）。需要原始 JSON 时执行：

  ```bash
  gunzip -c model/big_model.json.gz > model/big_model.json
  ```

- 前端默认优先读取预解码运行时二进制包 `web/big_model_runtime.bin.gz`（39.63 MiB，原型字节与原始模型逐字节一致，免去 273MB JSON 文本解码与 base64 逐条解码）。
- 运行时包不可用时自动回退 `web/big_model_data.bin.gz`；`file://` 双击场景继续走内嵌回退。
- `web/stroke_codex_data.js`、`web/font_align_hd_data.js` 与量化码包在大模型就绪后后台懒加载 / 按需加载；模型请求可复用浏览器缓存。

</details>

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

<details>
<summary><strong>更多安装命令与参数</strong></summary>

不克隆仓库直接安装 GitHub 版 Node.js 库：

```bash
npm install github:DandanLLab/shuangji-ocr-studio
```

- Windows 使用 `install.bat`；Linux / macOS 也可用 `bash install.sh`。
- 脚本自动检测并跳过已安装的包；`--dry-run` 只预览，`--core-only` 不装 ddddocr / onnxruntime。
- 完整安装方式（npm / Python / tarball / wheel / 防重复安装 / 数据目录 / 任意目录训练）见 [`docs/安装与库调用说明.md`](docs/安装与库调用说明.md)。

</details>

### 方式三 · 网页直接引入（预训练模型 · 无需自己训练）

任意站点引入 CDN 轻量 SDK，`engineUrl` 指向 GitHub Pages 托管的完整引擎与预训练模型即可识别：

```html
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js"></script>
<script>
  const ocr = ShuangjiOCR.create({
    engineUrl: 'https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1'
  });
  const r = await ocr.recognize(图片元素或Canvas或Blob);
  console.log(r.text, r.slices, r.ms);
</script>
```

默认加载仓库内置预训练模型（通用大模型 + 专家 / 笔画 / 字库）；训练只用于扩展自定义数据。国内镜像、大文件托管与限制见 [`docs/CDN与托管导入说明.md`](docs/CDN与托管导入说明.md)。

---

## 这个项目能做什么

| 方向 | 能力 |
|---|---|
| **噪点与彩底** | 雪花噪点、水印、干扰线、验证码；轨迹 / 去噪专家拆分；白底、蓝底白字、红绿黄彩底与多底色分块归一化；干净图守卫不误擦字 |
| **字形与符号** | 全字表 + 字体码表 + 笔画码表 + 几何画像；部首低权重专家不影响整字；横线 / 长破折号 / 等号 / 竖线中英混排专项 |
| **训练与反哺** | 纯浏览器可自训；**错题本 + 主动学习**自动收集低置信/教师分歧/教师失败切片，人工确认后进入当前数据集或导出训练集（不改写原文）；默认关闭的 Tesseract.js 教师模型只做打分、标注与三元对比，不改写运行时识别结果 |
| **统一专家与导出** | 通用大模型统一仲裁 24 个专家（含字根结构、笔画轨迹、扩展字体集三类全覆盖专家）；支持大模型按需动态分片与 O(1) 快速寻片、量化档位、运行时二进制包、离线 `file://`、浏览器 SDK 与 npm / pip 双轨 API |

> [!IMPORTANT]
> 每次模型或识别规则改动，发布前必须通过 **843 条强制基准门禁**（通用数据集 + 易错专项）；未通过不打包、不发布。实测与门禁详情见 [`docs/实测结果与基准门禁.md`](docs/实测结果与基准门禁.md)。

---

## 文档导航

| 想了解 | 从这里看 |
|---|---|
| 快速上手、最短调用、完整导航 | [`docs/项目概览与文档导航.md`](docs/项目概览与文档导航.md) |
| 全部安装方式与库调用 | [`docs/安装与库调用说明.md`](docs/安装与库调用说明.md) |
| 双轨 API 方法、参数与返回结构 | [`docs/轻量推理接口与调用说明.md`](docs/轻量推理接口与调用说明.md) |
| GitHub CDN 与国内镜像托管 | [`docs/CDN与托管导入说明.md`](docs/CDN与托管导入说明.md) |
| 与 Tesseract.js 的区别和教师模型 | [`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md) |
| 项目思路、实现足迹与踩坑 | [`docs/项目详细说明与实现足迹.md`](docs/项目详细说明与实现足迹.md) |
| 专家模型清单与职责 | [`docs/专家模型说明.md`](docs/专家模型说明.md) |
| 模型迭代日志与版本变化 | [`docs/模型迭代日志.md`](docs/模型迭代日志.md) |
| 全量字根拆解、三版五笔码与映射审计 | [`docs/字根拆解与五笔编码说明.md`](docs/字根拆解与五笔编码说明.md) · [`web/radical_lookup.html`](web/radical_lookup.html) |

---

## 仓库协作

- **Issue / Discussions**：只开放 Issues，Discussions 保持关闭。
- **Pull Request**：仅限仓库名单成员（申请加入团队并通过审核的协作者）提交；非名单成员 PR 会自动关闭并留言提示。
- **申请方式**：先联系仓库维护者申请加入团队，审核通过加入仓库名单后再提交 PR。

<p align="center">
  <sub>MIT License © 2027 DandanLLab · 第三方许可见 <a href="docs/THIRD_PARTY_NOTICES.md">THIRD_PARTY_NOTICES.md</a></sub>
</p>
