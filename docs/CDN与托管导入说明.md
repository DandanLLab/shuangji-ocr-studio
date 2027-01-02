# CDN 与托管导入说明

> 仓库源码默认零 CDN：页面、模型、数据、Worker 与 Tesseract.js 教师资产全部本地离线加载。这里的 CDN 与托管仅用于外部项目直接引入轻量浏览器 SDK 和使用已训练好的模型。

- 轻量 SDK：`web/shuangji_ocr_api.js`（单文件，约 21 KB / 21,477 B，v1.1.0），由 jsDelivr 及国内镜像节点托管。
- 完整引擎与预训练模型：由 GitHub Pages 托管 `web/`（`master` 根目录 + `.nojekyll`）；单文件超过 20 MB 的模型不走 jsDelivr。
- 全量 SDK `web/shuangji_full_api.js` 不做公开 CDN 分发，需要时自行部署 `web/` 或从仓库加载。

## 1. CDN 地址

```text
https://<CDN>/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js
```

| 节点 | `<CDN>` |
|---|---|
| jsDelivr 官方 | `cdn.jsdelivr.net` |
| jsDelivr Fastly | `fastly.jsdelivr.net` |
| jsDelivr Gcore | `gcore.jsdelivr.net` |
| jsDelivr TestingCF | `testingcf.jsdelivr.net` |
| jsDelivr 国内镜像 1 | `cdn.jsdmirror.com` |

```html
<!-- 官方节点 -->
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<!-- 国内镜像 -->
<script src="https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
```

说明：

- 默认 `@master` 跟随主仓库更新；jsDelivr 对分支的缓存可能滞后数小时（实测推送后仍返回旧版，purge 接口会限流），需要立即生效时可改用 `@<提交号或标签>`（例如 `@3a636db8f35d`，新引用直接回源）或自托管 SDK 文件。
- `raw.githubusercontent.com` 与 GitHub 代理节点返回 `text/plain`，不能直接作为 `<script>` 引入。
- 全量 SDK 与完整 `web/` 资源（含模型/笔画/数据）不走 jsDelivr，使用 GitHub Pages 或自行托管。

## 2. 调用方式

轻量 SDK 只是桥接层，识别由引擎页 `web/index.html?embed=1` 与预训练模型完成，无需自行训练或部署模型。

### 2.1 使用 GitHub Pages 引擎

引擎地址：

```text
https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1
```

完整示例：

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

- 引擎页从同一目录加载 `app.js`、`big_model_runtime.bin.gz`、`big_model_data.bin.gz`、专家/数据集资源；不支持或不可用时自动回退对应模型文件。
- 入口固定为 `/web/index.html?embed=1`；仓库根目录是项目展示页（`index.html`），不是引擎页。
- GitHub Pages 偶发返回 503，且国内网络访问大文件较慢：引擎页启动引导会对每个脚本 fetch 重试（最多 5 次），SDK 对启动与请求设有超时；需要国内稳定访问时，把 `web/` 部署到自己的静态站点或对象存储，并用 `engineUrls` 同时提供自建引擎地址。
- 大文件（`big_model_runtime.bin.gz`、`big_model_data.bin.gz`、`big_model_data_fallback.js`、`stroke_codex_data.js` 等）只走 GitHub Pages 或自建静态托管。

### 2.2 同源或自建引擎页

```html
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<script>
  const ocr = ShuangjiOCR.create({
    engineUrl: 'https://你的站点/shuangji/web/index.html?embed=1',
    // quant: 'raw',
    // defaultOptions: { threshold: 128 }
  });
  const r = await ocr.recognize(imageOrCanvasOrBlob);
  console.log(r.text, r.slices, r.detail, r.ms);
</script>
```

- 宿主页与引擎页同源时可省略 `engineUrl`，SDK 默认指向同目录 `index.html?embed=1`。
- `engineUrl` 页面必须带完整 `web/` 静态资源，仅放一个 HTML 不够。
- 本地克隆可直接打开 `examples/shuangji_ocr_cdn_demo.html`：自动回退加载轻量 SDK，引擎地址默认指向 `../web/index.html?embed=1`。
- 传入 `<img>` 时 SDK 使用原图像素；跨域图片需 `crossOrigin="anonymous"` 或改传 Blob/canvas。

### 2.3 连接稳定性：超时、重试与多引擎回退

GitHub Pages 等公共静态托管会偶发 503 或间歇性限速，v1.1.0 的轻量/全量 SDK 与引擎页已做如下处理，外部调用无需额外改造：

- 引擎页 `web/index.html` 底部内联启动引导：脚本并行 `fetch` 后再按序执行；每个脚本最多重试 5 次，前 4 次单连接限时 45s（遇到 503、截断或限速就换新连接重试），并带 15s 停滞检测，最后一次只检测停滞以保证慢网最终能加载完。启动中会替引擎桥回应 `ping`/`status`（带 `加载中 x/y · 文件名` 进度），失败时上报 `boot-error`，不再出现脚本 503 后静默卡死。
- 大模型默认走分片按需加载（`web/model_shards/`，每片 ≤ 7.6 MB，并发加载）：分片读取带 503/截断重试与停滞检测；默认分片路径下不再整包预取 `big_model_runtime.bin.gz`，避免与分片抢占带宽。`?shards=off` 或分片失败时才回退整包（`big_model_data.bin.gz` 等）。
- 页面启动脚本顺序：`web/index.html` 只先加载约 68KB 的 `GROUP_A`（模型地址/配置/行块上下文）就立即执行 `app.js` 绑定选图/拖拽/预览，重型 `GROUP_B`（笔画/数据集/耦合数据）、`shuangji_ocr_api.js` 与约 7.7MB 的 `builtin_datasets_data.js` 放到后面后台加载（`builtin_datasets_data.js` 到达后经 `window.__SJ_APPLY_BUILTIN_DATASETS__` 幂等并入数据集）；模型加载在 `window.__SJ_SCRIPTS_READY__` 就绪后才开始。另内置一段早期可用层：即使 `app.js` 本身还在下载，HTML 页面也能先弹出选图框、在 canvas 预览图片并显示加载进度，`app.js` 执行后自动接管并载入已选图片。
- 轻量 SDK `ShuangjiOCR.create()` / 全量 SDK `ShuangjiFull.create()` 新增 `bootTimeoutMs`（默认 `45000`，引擎页启动超时）与 `engineUrls`（备用引擎地址数组，按顺序尝试，前一个启动失败或超时自动切下一个）。
- 启动失败或超时会抛出明确中文错误，例如 `引擎页启动失败：app.js 加载失败（已重试 5 次）：HTTP 503（…）` 或 `引擎页 45 秒内未响应：…（…请检查网络，或用 engineUrls 提供备用引擎地址）`；模型加载超时仍由 `modelLoadTimeoutMs`（默认 `180000`）控制，单次请求由 `timeoutMs`（默认 `120000`）控制。
- GitHub Pages 慢或不可达时推荐写法（自建引擎优先，主仓库 Pages 兜底）：

```js
const ocr = ShuangjiOCR.create({
  engineUrls: [
    'https://你的站点/shuangji/web/index.html?embed=1',
    'https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1'
  ],
  bootTimeoutMs: 30000
});
await ocr.ready();          // 启动失败/超时会 reject 明确错误，可在这里更新界面提示
const r = await ocr.recognize(img);
console.log(r.text, r.slices, ocr.engineUrl); // ocr.engineUrl 为实际命中的引擎地址
```

## 3. 自动回退加载器

文件：[`examples/shuangji_ocr_cdn_loader.js`](../examples/shuangji_ocr_cdn_loader.js)；演示页：[`examples/shuangji_ocr_cdn_demo.html`](../examples/shuangji_ocr_cdn_demo.html)。

```html
<script src="../examples/shuangji_ocr_cdn_loader.js"></script>
<script>
  const { url } = await ShuangjiCDN.load();
  console.log('loaded from', url);
  const ocr = ShuangjiOCR.create({ engineUrl: '../web/index.html?embed=1' });
  const r = await ocr.recognize(img);
  console.log(r.text);
</script>
```

依次尝试以下 5 个节点，任一成功即停止：

1. `https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
2. `https://fastly.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
3. `https://gcore.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
4. `https://testingcf.jsdelivr.net/gh/DandanLLab/shuangji-ocr-stu
## 前端与模型分片持久缓存（2027-01-03）

- 在线页 `web/index.html` 与 SDK 嵌入的引擎页（`web/index.html?embed=1`）使用同一套 Cache Storage：`shuangji-frontend-<version>` 存前端脚本（含 `font_align_hd_data.js`、`stroke_codex_data.js`），`shuangji-model-shards-<version>` 存模型清单与分片（按 sha256 校验）。
- 版本号来自 `web/sj_frontend_version.json`（`tools/build_standalone.py` 生成，覆盖前端核心脚本/样式与所引用大模型的清单和分片大小）。启动时以 `no-store` 请求该文件，与 `localStorage.shuangji_frontend_cache_version` 比对：前端或大模型未变就复用缓存、刷新不重下；有变化才清旧缓存并重新下载。
- 分片下载对 ≥1MB 文件使用 1MB Range 分块 6 并发并显示真实字节进度；服务器不支持 Range 时自动回退整片下载。
- SDK 自身脚本由浏览器/CDN HTTP 缓存；jsDelivr `@master` 可能滞后，需要立即更新时用固定提交号引用。宿主页面刷新时隐藏 iframe 会自动复用引擎页缓存，不需要额外配置。

### 模型分片 CDN（2027-01-03）

- 仅部署版 `web/index.html` 启用：构建时 `web/sj_frontend_version.json` 附带固定提交的 `cdnBases`（jsDelivr 主、fastly 备用），指向 `web/model_shards/`；分片仍走原有 sha256 校验与 Cache Storage 持久缓存。
- 首次加载会在 CDN 与同源站点之间并发测速（256KB 探针）选主源，单分片失败自动切换备用地址；CDN 不可用/超时快速回退同源站点。
- 根目录单文件 `霜迹.html` 构建时移除 CDN 配置块，不含 CDN；本机/局域网/`file://` 启动（localhost、127.x、10.x、192.168.x、172.16-31.x、169.254.x、*.local、单段内网主机名）一律跳过 CDN，只用本机资源。

### 极简在线体验页与前端 JS CDN 回退（追加）

- 极简在线体验页：`web/try.html`（线上 `https://dandanllab.github.io/shuangji-ocr-studio/web/try.html`），打开后点击/拖入/粘贴图片即自动识别，无多余面板；固定版本演示页同步放入仓库 `web/fixed-demo.html`（线上 `https://dandanllab.github.io/shuangji-ocr-studio/web/fixed-demo.html`）。
- 前端 JS 也接入多源回退：`web/index.html` 先尝试同源 `sj_frontend_version.json`，失败后并行请求 jsDelivr 系列、GitHub Raw、github.com raw、GitHub 加速镜像、statically/githack 与 Gitee API 镜像；拿到版本清单后，把版本清单来源作为首选 JS 源，并复用模型分片测速记住的优选源；脚本下载失败/停滞时逐个切换同一批镜像（Gitee API 返回的 base64 JSON 自动解码）。
- 模型分片保持全链路测速排序：并发探测全部候选源后按耗时从快到慢，最快源优先并缓存排序；`web/try.html` 与 `examples/shuangji_ocr_cdn_loader.js` 的 SDK 脚本加载同样覆盖 jsDelivr 系列、GitHub Raw、Gitee 镜像和常见 GitHub 加速镜像。
- 根目录离线 `霜迹.html` 构建时仍整段移除所有 CDN 配置，保持离线零 CDN。
