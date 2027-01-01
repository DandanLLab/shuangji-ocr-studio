# CDN 与托管导入说明（轻量 SDK + GitHub Pages 完整引擎）

> 原则：**仓库源码本身零 CDN**（前端页面、模型、数据、Worker、Tesseract.js 教师资产全部本地离线加载）；这里的 CDN / Pages 仅用于**外部项目直接引入我们开源出来的轻量浏览器 SDK 和已训练好的模型**。
>
> 托管策略：
> - **轻量 SDK `web/shuangji_ocr_api.js`**（约 14.9 KB，单文件，v1.1.0）：由 jsDelivr 及国内镜像节点托管；
> - **完整引擎 + 预训练模型**（`web/index.html`、`app.js`、`big_model_runtime.bin.gz`、`big_model_data.bin.gz`、专家/笔画/数据集等，单文件最大约 65 MB）：由 **GitHub Pages** 公开托管（`master` 根目录 + `.nojekyll` 原样发布），第三方站点无需自己训练模型、也无需自己部署引擎页；
> - jsDelivr 等公共 CDN 对单文件超过 20 MB 的模型资源返回 403（`File size exceeded the configured limit of 20 MB`），所以大文件只走 GitHub Pages；**全量 SDK `web/shuangji_full_api.js` 不做公开 CDN 推广**，需要时请自行部署 `web/` 静态资源或从克隆仓库/本机站点加载。

## 1. 已实测可用的 CDN 地址（2027-01-02 验证）

轻量 SDK 单文件地址（把 `<CDN>` 换成下表任意节点）：

```text
https://<CDN>/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js
```

| 节点 | `<CDN>` | 说明 / 实测 |
|---|---|---|
| jsDelivr 官方 | `cdn.jsdelivr.net` | 200，`application/javascript; charset=utf-8` |
| jsDelivr Fastly | `fastly.jsdelivr.net` | 200，`application/javascript; charset=utf-8` |
| jsDelivr Gcore | `gcore.jsdelivr.net` | 200，`application/javascript; charset=utf-8` |
| jsDelivr TestingCF | `testingcf.jsdelivr.net` | 200，`application/javascript; charset=utf-8` |
| jsDelivr 国内镜像 1 | `cdn.jsdmirror.com` | 200，`application/javascript; charset=utf-8` |
| jsDelivr 国内镜像 2 | `jsd.onmicrosoft.cn` | 200，`application/javascript; charset=utf-8` |

可直接使用的完整链接示例：

```html
<!-- 官方节点 -->
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js"></script>
<!-- 国内镜像（与上面二选一，或用示例页的自动回退加载器） -->
<script src="https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js"></script>
```

说明与限制：

- **版本引用**：本页实测与示例统一钉在已验证提交 `@c8f7965`（v1.1.0 轻量 SDK，六个节点均返回 14,865 B 新版）；`@master` 跟随默认分支但 jsDelivr 边缘缓存可能滞后，更新后可用 purge 刷新或改用最新提交号。
- **`raw.githubusercontent.com` 不能直接当 `<script>`**：实测返回 `content-type: text/plain` 且带 `X-Content-Type-Options: nosniff`，浏览器会拒绝执行；只能下载文件或配合自建代理。
- **GitHub 代理节点**（如 `ghproxy.net`、`gh-proxy.com`）可下载 raw 文件，但返回 `text/plain`，不建议直接 `<script>` 引入；仅作为获取源码的备用通道。
- **全量 SDK 不通过公共 CDN 分发**：`web/shuangji_full_api.js` 以及完整 `web/` 资源（含大模型/笔画/数据，部分单文件 22–63 MB 超过公共 CDN 的 20 MB 单文件限制）不走 jsDelivr；完整 `web/`（含预训练模型）改由 GitHub Pages 原样托管（见 2.1），也可自行部署到自己的静态站点/CDN。

## 2. 引入后怎么调用（两种引擎来源）

CDN 只托管 14.9 KB 的轻量 SDK 桥接文件；真正跑识别的是引擎页 `web/index.html?embed=1` 与其模型/数据资源。**不需要自己训练模型**：引擎页加载的就是仓库随源码发布的预训练模型（通用大模型 raw + 专家/笔画码表/数据集）；训练只是可选的扩展能力（自定义字体、数据集等）。

### 2.1 第三方站点零部署：直接用 GitHub Pages 托管的引擎 + 预训练模型

仓库已开启 GitHub Pages（`master` 根目录 + `.nojekyll`），第三方站点只需引入上面的 CDN 轻量 SDK，并把 `engineUrl` 指向：

```text
https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1
```

可直接复制的完整示例（任意站点、任意目录都能用）：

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

- **模型就是从这里加载的**：引擎页会从 `https://dandanllab.github.io/shuangji-ocr-studio/web/` 拉取 `app.js`、默认 raw 大模型优先读 `big_model_runtime.bin.gz`（39.63 MiB，预解码无损二进制包，原型字节与原始模型逐字节一致；不可用/与源不一致时自动回退 `big_model_data.bin.gz` 46.63 MiB，不支持 fetch 时回退 `big_model_data_fallback.js` 65.2 MiB）以及专家/数据集数据。入口页在解析早期就预取大模型；`stroke_codex_data.js`（22.3 MB）、`font_align_hd_data.js`（12.0 MB）与量化码包（`glyph_codec_data.js`/`glyph_codec_data_<id>.js`，约 19 MB）不再阻塞首屏，大模型就绪后后台懒加载，首次识别前等待就绪。首屏模型就绪的传输量由原来约 109 MB（23 个脚本约 62.5 MB + 大模型约 46.6 MB）降到约 58 MB，40 Mbps 限速实测 27.1s→11.9s（约 2.3 倍），本机 headless 5.0s→1.6s；模型资源请求已从 `no-store` 改为默认缓存策略，二次刷新命中浏览器 HTTP 缓存（持久配置实测 transferSize=0）约 1.1–1.3s。GitHub Pages 响应带 `access-control-allow-origin: *`，跨域 iframe / 跨站 `<script>` 都能正常加载。
- **根目录没有索引页**：按“根目录只留一个展示文档 README.md”的约定没有放 `index.html`，所以 `https://dandanllab.github.io/shuangji-ocr-studio/` 本身是 404；**直接访问 `/web/index.html?embed=1` 即可**，不需要额外加首页或索引页。
- **大文件不走 jsDelivr**：`big_model_runtime.bin.gz`（41.5 MB）、`big_model_data.bin.gz`（48.9 MB）、`big_model_data_fallback.js`（65.2 MB）、`stroke_codex_data.js`（22.3 MB）在 jsDelivr 均返回 403（超过 20 MB 限制）；GitHub Pages 可完整托管（站点总量约 300 MB，低于 1 GB 限制）。
- **实测**：从第三方源（本机 8811 端口的另一站点）用无头 Chromium 引入上述 CDN 轻量 SDK、`engineUrl` 指向 GitHub Pages，传 `img` 元素识别 `dataset/images/img-seed-square.png` 返回 `text: "字"`，`slices: 1`，冷启动 10–116 秒（多次实测），识别本身约 0.7 秒（2027-01-02）。
- **国内访问**：GitHub Pages 在国内网络可能较慢或不稳定；需要稳定国内访问时，把仓库 `web/` 目录整体部署到自己的静态站点/对象存储，再把 `engineUrl` 换成你的地址即可（页面代码不用改）。

### 2.2 同源部署或自建引擎页

- 宿主页和引擎页**同源**（例如都是你自己站点部署的 `web/`）：不用传 `engineUrl`，SDK 默认指向脚本同目录的 `index.html?embed=1`。
- 宿主页通过 **CDN 引入 SDK**、引擎页部署在别处（你自己的站点/静态托管）：必须传 `engineUrl`。

```html
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js"></script>
<script>
  // 同源部署时可省略 engineUrl；自建引擎页时替换成你的地址
  const ocr = ShuangjiOCR.create({
    engineUrl: 'https://你的站点/shuangji/web/index.html?embed=1',
    // quant: 'raw',                        // 可选：raw / pq8-40 / ...（默认 raw）
    // defaultOptions: { threshold: 128 }   // 可选：统一识别参数
  });
  const r = await ocr.recognize(imageOrCanvasOrBlob);
  console.log(r.text, r.slices, r.detail, r.ms);
</script>
```

- 传入的 `engineUrl` 页面必须带完整 `web/` 静态资源（`web/index.html`、`app.js`、`big_model_runtime.bin.gz`、`big_model_data.bin.gz`、`*_data.js`、`vendor/` 等），只放一个 HTML 不够。
- 纯本地克隆时可以直接打开仓库里的 `examples/shuangji_ocr_cdn_demo.html`：它从 CDN 自动回退加载轻量 SDK，引擎地址默认指向同仓库 `../web/index.html?embed=1`（也可在页面里改成你部署的引擎地址或上面的 GitHub Pages 地址）。
- 传入 `<img>` 元素时 SDK 会优先用 `naturalWidth/naturalHeight` 取原图像素，页面用 CSS 缩放展示不影响识别；跨域图片仍需 `crossOrigin="anonymous"` 或改传 Blob/canvas。

## 3. 自动回退加载器（多 CDN 依次尝试）

示例文件：[`examples/shuangji_ocr_cdn_loader.js`](../examples/shuangji_ocr_cdn_loader.js)；演示页：[`examples/shuangji_ocr_cdn_demo.html`](../examples/shuangji_ocr_cdn_demo.html)。

```html
<script src="../examples/shuangji_ocr_cdn_loader.js"></script>
<script>
  const { url } = await ShuangjiCDN.load();       // 依次尝试官方 + Fastly/Gcore/TestingCF + 国内镜像
  console.log('loaded from', url);
  // 本地克隆用相对路径；第三方站点可换成 GitHub Pages 引擎地址（见 2.1）
  const ocr = ShuangjiOCR.create({ engineUrl: '../web/index.html?embed=1' });
  const r = await ocr.recognize(img);
  console.log(r.text);
</script>
```

加载顺序（任一成功即停止，全部失败才报错）：

1. `https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`
2. `https://fastly.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`
3. `https://gcore.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`
4. `https://testingcf.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`
5. `https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`
6. `https://jsd.onmicrosoft.cn/gh/DandanLLab/shuangji-ocr-studio@c8f7965/web/shuangji_ocr_api.js`

## 4. 相关文档

- 轻量 SDK 全部方法、输入类型与返回结构：[`api/02-浏览器SDK.md`](api/02-浏览器SDK.md) / [`api/01-识别参数与返回结构.md`](api/01-识别参数与返回结构.md)
- Node / CLI / Python 调用：[`api/03-Node与CLI.md`](api/03-Node与CLI.md) / [`api/04-Python库.md`](api/04-Python库.md)
- 安装成库与任意目录训练：[`安装与库调用说明.md`](安装与库调用说明.md)
