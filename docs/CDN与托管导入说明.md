# CDN 与托管导入说明

> 仓库源码默认零 CDN：页面、模型、数据、Worker 与 Tesseract.js 教师资产全部本地离线加载。这里的 CDN 与托管仅用于外部项目直接引入轻量浏览器 SDK 和使用已训练好的模型。

- 轻量 SDK：`web/shuangji_ocr_api.js`（单文件，约 17.2 KB，v1.1.0），由 jsDelivr 及国内镜像节点托管。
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

- 默认 `@master` 跟随主仓库更新；jsDelivr 边缘缓存可能短暂滞后，需要锁版本时可改为 `@<提交号或标签>`。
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
- 入口固定为 `/web/index.html?embed=1`，仓库根目录没有索引页。
- GitHub Pages 在部分国内网络较慢；需要国内稳定访问时，可获取源码后把 `web/` 部署到自己的静态站点或对象存储，并替换 `engineUrl`。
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
4. `https://testingcf.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`
5. `https://cdn.jsdmirror.com/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js`

## 4. 相关文档

- 浏览器 SDK：[`api/02-浏览器SDK.md`](api/02-浏览器SDK.md)
- 识别参数与返回结构：[`api/01-识别参数与返回结构.md`](api/01-识别参数与返回结构.md)
- Node / CLI / Python：[`api/03-Node与CLI.md`](api/03-Node与CLI.md) / [`api/04-Python库.md`](api/04-Python库.md)
