# CDN 与托管导入说明（轻量 SDK）

> 原则：**仓库源码本身零 CDN**（前端页面、模型、数据、Worker、Tesseract.js 教师资产全部本地离线加载）；这里的 CDN 仅用于**外部项目通过 `<script>` 直接引入我们开源出来的轻量浏览器 SDK 文件**。
>
> 托管策略：**只托管轻量 SDK `web/shuangji_ocr_api.js`**（约 12 KB，单文件）；**全量 SDK `web/shuangji_full_api.js` 不托管 CDN**，需要时请自行部署 `web/` 静态资源或从克隆仓库/本机站点加载。

## 1. 已实测可用的 CDN 地址（2027-01-02 验证）

轻量 SDK 单文件地址（把 `<CDN>` 换成下表任意节点）：

```text
https://<CDN>/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js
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
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<!-- 国内镜像（与上面二选一，或用示例页的自动回退加载器） -->
<script src="https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
```

说明与限制：

- **版本引用**：`@master` 跟随默认分支（jsDelivr 有缓存，更新后可用 `https://purge.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js` 刷新）；需要钉死版本时把 `@master` 换成发布标签/提交（如 `@v38.3-1` 或 commit SHA）。
- **`raw.githubusercontent.com` 不能直接当 `<script>`**：实测返回 `content-type: text/plain` 且带 `X-Content-Type-Options: nosniff`，浏览器会拒绝执行；只能下载文件或配合自建代理。
- **GitHub 代理节点**（如 `ghproxy.net`、`gh-proxy.com`）可下载 raw 文件，但返回 `text/plain`，不建议直接 `<script>` 引入；仅作为获取源码的备用通道。
- **全量 SDK 不托管**：`web/shuangji_full_api.js` 以及完整 `web/` 资源（含大模型/笔画/量化数据，部分单文件 22–63 MB 超过公共 CDN 的 20 MB 单文件限制）不通过 CDN 分发；请本地部署或用自己的静态站点/CDN。

## 2. 引入后怎么调用（必须给引擎页地址）

CDN 只托管 12 KB 的轻量 SDK 桥接文件；真正跑识别的是引擎页 `web/index.html?embed=1` 与其模型/数据资源。因此：

- 宿主页和引擎页**同源**（例如都是你自己站点部署的 `web/`）：不用传 `engineUrl`，SDK 默认指向脚本同目录的 `index.html?embed=1`。
- 宿主页通过 **CDN 引入 SDK**、引擎页部署在别处（你自己的站点/静态托管）：必须传 `engineUrl`。

```html
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<script>
  // 引擎页需可被浏览器访问（含 web/ 完整资源）；同源部署时可省略 engineUrl
  const ocr = ShuangjiOCR.create({
    engineUrl: 'https://你的站点/shuangji/web/index.html?embed=1',
    // quant: 'raw',                        // 可选：raw / pq8-40 / ...（默认 raw）
    // defaultOptions: { threshold: 128 }   // 可选：统一识别参数
  });
  const r = await ocr.recognize(imageOrCanvasOrBlob);
  console.log(r.text, r.slices, r.detail, r.ms);
</script>
```

- 传入的 `engineUrl` 页面必须带完整 `web/` 静态资源（`web/index.html`、`app.js`、`big_model_data.bin.gz`、`*_data.js`、`vendor/` 等），只放一个 HTML 不够。
- 纯本地克隆时可以直接打开仓库里的 `examples/shuangji_ocr_cdn_demo.html`：它从 CDN 自动回退加载轻量 SDK，引擎地址默认指向同仓库 `../web/index.html?embed=1`（也可在页面里改成你部署的引擎地址）。

## 3. 自动回退加载器（多 CDN 依次尝试）

示例文件：[`examples/shuangji_ocr_cdn_loader.js`](../examples/shuangji_ocr_cdn_loader.js)；演示页：[`examples/shuangji_ocr_cdn_demo.html`](../examples/shuangji_ocr_cdn_demo.html)。

```html
<script src="../examples/shuangji_ocr_cdn_loader.js"></script>
<script>
  const { url } = await ShuangjiCDN.load();       // 依次尝试官方 + Fastly/Gcore/TestingCF + 国内镜像
  console.log('loaded from', url);
  const ocr = ShuangjiOCR.create({ engineUrl: '../web/index.html?embed=1' });
  const r = await ocr.recognize(img);
  console.log(r.text);
</script>
```

加载顺序（任一成功即停止，全部失败才报错）：

1. `https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
2. `https://fastly.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
3. `https://gcore.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
4. `https://testingcf.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
5. `https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
6. `https://jsd.onmicrosoft.cn/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`

## 4. 相关文档

- 轻量 SDK 全部方法、输入类型与返回结构：[`api/02-浏览器SDK.md`](api/02-浏览器SDK.md) / [`api/01-识别参数与返回结构.md`](api/01-识别参数与返回结构.md)
- Node / CLI / Python 调用：[`api/03-Node与CLI.md`](api/03-Node与CLI.md) / [`api/04-Python库.md`](api/04-Python库.md)
- 安装成库与任意目录训练：[`安装与库调用说明.md`](安装与库调用说明.md)
