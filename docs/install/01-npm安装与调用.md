# 01 · npm 安装与调用（shuangji-ocr-studio）

> 前置：Node.js ≥ 18、npm ≥ 9（实测 Node v22.24.0 / npm 10.9.9）。本册只讲 npm 侧；Python 见 [`02-Python安装与调用.md`](02-Python安装与调用.md)。
>
> **轻量 + 全量 + 原生库在同一个 npm 包里**，装一次即可。包内自带 `backend/` 与 `backend_native/bin/`（Rust 原生库 + 原生服务二进制），无需单独安装原生库；有 Python 3 时默认用 Python 后端经 ctypes 加载原生库，否则自动回退原生独立服务。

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

### 方式 D2 · 直接安装库脚本（推荐）

```bash
./install_npm.sh                                  # 全局安装（等价 npm install -g .）
./install_npm.sh --js-mode local --project-dir /path/to/your-app
./install_npm.sh --js-mode tarball --project-dir /path/to/your-app
./install_npm.sh --js-mode github --project-dir /path/to/your-app
./install_npm.sh --js-mode yarn --project-dir /path/to/your-app
./install_npm.sh --js-mode pnpm --project-dir /path/to/your-app
```

等价跨平台入口：`python3 install_lib.py js --js-mode <global|local|tarball|github|yarn|pnpm|npx|pack|publish>`。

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
| `shuangji-ocr-studio`（默认入口，同 `./index`） | `api/shuangji_index.mjs` | 统一入口：同时导出 `createOCR`（轻量）、`createFull`（全量）、`startNativeBackend`、`nativeBackendInfo`、`runtimeInfo/dataPaths/findRuntimeRoot` 等 |
| `shuangji-ocr-studio/light` | `api/shuangji_ocr.mjs` | 轻量 API：只有推理 `createOCR()` + `recognize/recognizeFile/recognizePixels/recognizeBatch` |
| `shuangji-ocr-studio/full` | `api/shuangji_full.mjs` | 全量 API：43 个前端同能力方法 + `importDatasetFile/exportDatasetsToFile` + 运行时方法 |
| `shuangji-ocr-studio/native` | `api/shuangji_native.mjs` | 原生后端探测/启动：`nativeBackendInfo`、`startNativeBackend` |
| `shuangji-ocr-studio/bridge` | `api/shuangji_bridge.mjs` | JSON-Lines 持久 Node 桥（Python 库/其它语言使用） |
| `shuangji-ocr-studio/runtime` | `api/shuangji_runtime.mjs` | 运行时定位器：`findRuntimeRoot/runtimeInfo/dataPaths/ensureDataDirs/registerRuntimeRoot/isRuntimeRoot` |
| `shuangji-ocr-studio/browser` | `web/shuangji_ocr_api.js` | 浏览器轻量 SDK（UMD `ShuangjiOCR`） |
| `shuangji-ocr-studio/browser/full` | `web/shuangji_full_api.js` | 浏览器全量 SDK（UMD `ShuangjiFull`） |
| `shuangji-ocr-studio/python` | `shuangji_ocr/__init__.py` | 包内 Python 源码 |

bin 命令：`shuangji-ocr`（轻量 CLI）、`shuangji-train`（训练入口转发器）与 `shuangji-backend`（启动内置原生后端）。

## 3. 调用示例

### 已在代码库中：一条 import 引入

```js
// 轻量 + 全量 + 原生后端启动器统一从包入口导入
import { createOCR, createFull, nativeBackendInfo, startNativeBackend } from 'shuangji-ocr-studio';

console.log(nativeBackendInfo()); // root/library/binary/pythonServer，确认包内自带原生库

// 启用内置原生库加速（自动启动本机回环后端；不传 nativeBackend 则纯本地离线）
const ocr = await createOCR({ quant: 'raw', silent: true, nativeBackend: true });
try {
  const r = await ocr.recognizeFile('图片.png', { threshold: 140 });
  console.log(r.text, r.summary.avgScore, ocr.backendStatus().accelStats);
} finally {
  ocr.close(); // 同时关闭本实例自动启动的原生后端
}

const full = await createFull({ quant: 'raw', silent: true, nativeBackend: true });
try {
  console.log((await full.capabilities()).methods.length); // 43
  console.log((await full.listModels()).models.length);
} finally {
  full.close();
}
```

- 若仓库源码就在项目目录里且不想 npm install：`import { createOCR } from './shuangji-ocr-studio/api/shuangji_index.mjs';`（建议先 `npm install ./shuangji-ocr-studio`）。
- 单独启动原生后端给其它进程用：`npx shuangji-backend --port 8787`，再通过 `backendUrl` / `backendKey` / `backendAccel: true` 接入。
- 可运行示例：[`../../examples/import_in_existing_project.mjs`](../../examples/import_in_existing_project.mjs)。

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
npx shuangji-ocr 图片.png --native-backend --json   # 自动启动内置原生库加速
npx shuangji-ocr 图片.png --runtime-info
npx shuangji-ocr 图片.png --threshold 140 --denoise 1 --quant pq8-40 --json
npx shuangji-ocr --capabilities
npx shuangji-backend --port 8787                     # 启动内置后端（含原生库）
npx shuangji-backend --info                          # 查看原生库/二进制路径
npx shuangji-train paths
npx shuangji-train --data-dir ./my-ocr-data ddddocr --src ./验证码图片 --name my_captcha
```

## 5. 打包内容与体积

- 本轮完整包实测：tarball `shuangji-ocr-studio-1.1.0.tgz` **876.6 MiB**（919.2 MB），解压约 **1.3 GB**，**1,333 个文件**；`python3 tools/build_packages.py --npm-only` 会校验原生库/原生二进制、排除本地密钥与缓存。
- 包含：`api/`、`web/`、`model/`、`tools/`、`shuangji_ocr/`、`backend/`、`backend_native/bin/` + `src/`、`config.json`、`examples/`、`docs/`、`install_*` 脚本、示例测试图。
- 不包含：`dataset/`、未压缩 `model/big_model.json`、`model/opensource/**`、`backend/runtime_auth.json`、备份与缓存。
- 能力与仓库版一致：9 数据集 / 946 样本 / 4 参数模板 / 9 量化档位（raw + 8 档 PQ）/ 1 统一大模型 / 原生加速库随包安装。
