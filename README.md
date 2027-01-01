# 霜迹 OCR 工坊

**离线噪点文字识别与模型训练工具**：支持雪花噪点、水印、干扰线、验证码、长图与单字识别；主引擎为自研切片去噪 + 逐字白盒大模型，纯前端 `file://` 可直接运行，源码零 CDN。

V38.3 附带默认关闭的 **Tesseract.js 离线教师模型**（只反哺训练，不改写运行时结果）与 **npm / pip 可安装的双轨 API（全量 + 轻量）**。

> 仓库已关闭 Issue / Pull Request / Discussions 入口。

---

## 快速使用

### 1. 克隆并直接打开（纯前端离线）

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
```

克隆后双击根目录 **`霜迹.html`**（`file://` 离线可用）；或打开 **`web/index.html`** 点「长图示例 / 方形单字示例」试用。仓库已随源码托管原始大模型的无损压缩包 `model/big_model.json.gz`（约 47MB，因 GitHub 单文件 100MB 限制不存未压缩 JSON；需要原始 JSON 时执行 `gunzip -c model/big_model.json.gz > model/big_model.json`，前端默认 raw 大模型优先读预解码运行时二进制包 `web/big_model_runtime.bin.gz`（39.63 MiB，原型字节与原始模型逐字节一致，免去 273MB JSON 文本解码和 base64 逐条解码；不可用时自动回退 `web/big_model_data.bin.gz`，`file://` 仍走内嵌回退。`web/stroke_codex_data.js`、`web/font_align_hd_data.js` 与量化码包改为大模型就绪后后台懒加载/按需加载，模型请求不再强制 `no-store`，重复访问可复用浏览器缓存）。可选后端启动：

```bash
python3 一键启动整合包.py
```

### 2. 安装成库（直接复制命令）

**方法 A · 一键全链（同时装 Python 库 + Node.js 库）**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
python3 一键安装全链.py
```

**方法 B · 只装 Node.js（npm）库**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
python3 一键安装全链.py --node-only
```

**只装 Node.js 库（不克隆仓库，直接装 GitHub 版本）**

```bash
npm install github:DandanLLab/shuangji-ocr-studio
```

**只装 Python 库（克隆仓库后）**

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
pip install .
```

> Windows 用 `一键安装全链.bat`；Linux/macOS 也可用 `bash 一键安装全链.sh`。脚本自动检测并跳过已安装的包；`--dry-run` 只预览，`--core-only` 不装 ddddocr/onnxruntime。

### 3. 网页直接引入（用仓库预训练模型，无需自己训练、无需自己部署）

任意站点引入 CDN 轻量 SDK，`engineUrl` 指向 GitHub Pages 托管的完整引擎与预训练模型即可识别（复制即用）：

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

默认加载仓库内置预训练模型（通用大模型 + 专家/笔画/字库），训练只用于扩展自定义数据；国内镜像、大文件托管与限制见 [`docs/CDN与托管导入说明.md`](docs/CDN与托管导入说明.md)。

---

## 文档入口

- 快速上手与最短调用（浏览器 CDN / Node / Python / CLI）：[`docs/项目概览与文档导航.md`](docs/项目概览与文档导航.md)
- 全部安装方式（npm / Python / tarball / wheel / 防重复安装 / 数据目录 / 任意目录训练）：[`docs/安装与库调用说明.md`](docs/安装与库调用说明.md)
- 双轨 API 全套方法、参数与返回结构：[`docs/轻量推理接口与调用说明.md`](docs/轻量推理接口与调用说明.md)
- 轻量 SDK 的 GitHub CDN 与国内镜像：[`docs/CDN与托管导入说明.md`](docs/CDN与托管导入说明.md)
- 与 Tesseract.js 的区别、融合方式与教师模型：[`docs/Tesseract.js融合说明.md`](docs/Tesseract.js融合说明.md)
- 我们的思路、每一步实现与踩过的坑：[`docs/项目详细说明与实现足迹.md`](docs/项目详细说明与实现足迹.md)
- 完整文档导航、设计核心、实测与发布：[`docs/项目概览与文档导航.md`](docs/项目概览与文档导航.md)

---

MIT License（Copyright 2027 DandanLLab）。第三方许可见 [`THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md)。
