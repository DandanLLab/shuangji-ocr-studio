# 01 · npm 安装与调用（shuangji-ocr-studio）

> 前置：Node.js ≥ 18、npm ≥ 9（实测 Node v22.24.0 / npm 10.9.9）。本册只讲 npm 侧；Python 见 [`02-Python安装与调用.md`](02-Python安装与调用.md)。
>
> **轻量 + 全量在同一个 npm 包里**，装一次即可，不需要单独安装「全量包」。

## 1. 直接复制安装

### 方式 A · 从 GitHub 直接安装（不用克隆）

```bash
npm install github:DandanLLab/shuangji-ocr-studio
```

### 方式 B · 克隆仓库后本地安装

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
npm install .
```

### 方式 C · 全局安装（提供 `shuangji-ocr` / `shuangji-train` 命令）

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
npm install -g .
```

### 方式 D · 离线 tarball（拷到别的机器安装）

在源机器打包：

```bash
git clone https://github.com/DandanLLab/shuangji-ocr-studio.git
cd shuangji-ocr-studio
npm pack --pack-destination dist
```

把 `dist/shuangji-ocr-studio-1.1.0.tgz` 拷到目标机器后安装：

```bash
npm install ./shuangji-ocr-studio-1.1.0.tgz
```

### 方式 E · 不安装直接运行

```bash
npx --yes shuangji-ocr-studio 图片.png --json
```

### 其它方式

| 场景 | 命令 |
|---|---|
| 公共 npm（发布后可用） | `npm install shuangji-ocr-studio` |
| GitHub HTTPS | `npm install git+https://github.com/DandanLLab/shuangji-ocr-studio.git` |
| GitHub SSH | `npm install git+ssh://git@github.com/DandanLLab/shuangji-ocr-studio.git` |
| 本地目录 symlink（开发） | `npm install ./shuangji-ocr-studio` |
| 全局安装（发布后） | `npm install -g shuangji-ocr-studio` |
| yarn | `yarn add shuangji-ocr-studio` |
| pnpm | `pnpm add shuangji-ocr-studio` |
| 预览打包内容 | `npm pack --dry-run` |
| 发布到 npm（需先 `npm login`） | `npm publish` |

> 当前环境 `npm whoami` 未登录，公共 npm 安装需发布后可用；GitHub / 本地 / tarball / 全局方式均已可用。

## 2. 包入口（exports）

| 导入路径 | 实际文件 | 说明 |
|---|---|---|
| `shuangji-ocr-studio`（同 `./light`） | `api/shuangji_ocr.mjs` | 轻量 API：只有推理 `createOCR()` + `recognize/recognizeFile/recognizePixels/recognizeBatch`；另导出 `runtimeInfo/findRuntimeRoot/dataPaths/ensureDataDirs` |
| `shuangji-ocr-studio/full` | `api/shuangji_full.mjs` | 全量 API：43 个前端同能力方法 + `importDatasetFile/exportDatasetsToFile` + 运行时方法 |
| `shuangji-ocr-studio/bridge` | `api/shuangji_bridge.mjs` | JSON-Lines 持久 Node 桥（Python 库/其它语言使用） |
| `shuangji-ocr-studio/runtime` | `api/shuangji_runtime.mjs` | 运行时定位器：`findRuntimeRoot/runtimeInfo/dataPaths/ensureDataDirs/registerRuntimeRoot/isRuntimeRoot` |
| `shuangji-ocr-studio/browser` | `web/shuangji_ocr_api.js` | 浏览器轻量 SDK（UMD `ShuangjiOCR`） |
| `shuangji-ocr-studio/browser/full` | `web/shuangji_full_api.js` | 浏览器全量 SDK（UMD `ShuangjiFull`） |
| `shuangji-ocr-studio/python` | `shuangji_ocr/__init__.py` | 包内 Python 源码 |

bin 命令：`shuangji-ocr`（轻量 CLI）与 `shuangji-train`（训练入口转发器）。

## 3. 调用示例

### 轻量 API（只有推理）

```js
import { createOCR, runtimeInfo } from 'shuangji-ocr-studio';

console.log(runtimeInfo().dataPaths);
const ocr = await createOCR();
console.log((await ocr.capabilities()).recognizeOptions.length); // 9 个识别参数
const r = await ocr.recognizeFile('图片.png', { threshold: 140 });
console.log(r.text, r.summary.avgScore);
```

### 全量 API（与前端同能力）

```js
import { createFull } from 'shuangji-ocr-studio/full';

const full = await createFull();
console.log((await full.listModels()).models.length); // 1
console.log((await full.listDatasets()).total);       // 9
await full.exportDatasetsToFile(0);
await full.importDatasetFile('./我的数据集.json');
console.log(full.dataPaths().models);
```

CommonJS 项目可用动态导入：

```js
const { createOCR } = await import('shuangji-ocr-studio');
```

### 浏览器

```html
<!-- 本地/自建站点：直接引入仓库中的轻量 SDK（全量 SDK 不托管 CDN） -->
<script src="./web/shuangji_ocr_api.js"></script>
<script>
  const r = await ShuangjiOCR.recognize(imageOrCanvas);
  console.log(r.text, r.slices, r.detail);
</script>
```

CDN 引入（jsDelivr 官方 + 国内镜像 + 自动回退）：[`../CDN与托管导入说明.md`](../CDN与托管导入说明.md)。

## 4. 命令行

```bash
npx shuangji-ocr 图片.png --json
npx shuangji-ocr 图片.png --runtime-info
npx shuangji-ocr 图片.png --threshold 140 --denoise 1 --quant pq8-40 --json
npx shuangji-ocr --capabilities
npx shuangji-train paths
npx shuangji-train --data-dir ./my-ocr-data ddddocr --src ./验证码图片 --name my_captcha
```

## 5. 打包内容与体积

- tarball：`shuangji-ocr-studio-1.1.0.tgz`，**发布资产 275,613,371 B**（约 263 MiB；本地完整源码树打包 333,309,016 B，约 318 MiB），解压 **525,688,911 B**（约 501.3 MiB），**325 个文件**。
- 包含：`api/`、`web/`（大模型 raw gzip + 量化码包 + 笔画/字体/数据集内嵌资产 + 离线 Tesseract.js vendor）、`model/`（自有模型/专家）、`tools/`、`shuangji_ocr/`、`docs/`、`examples/`、示例测试图。
- 不包含：`dataset/`、未压缩 `model/big_model.json`（260 MB）、`model/opensource/**`、备份与缓存。
- 能力与仓库版一致：9 数据集 / 946 样本 / 4 参数模板 / 9 量化档位（raw + 8 档 PQ）/ 1 统一大模型。
