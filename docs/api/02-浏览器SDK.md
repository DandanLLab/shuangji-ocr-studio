# 02 · 浏览器 SDK（全量 ShuangjiFull / 轻量 ShuangjiOCR）

> 本册从 [`00-接口总览与分册导航.md`](00-接口总览与分册导航.md) 拆出；安装与训练见 [`../安装与库调用说明.md`](../安装与库调用说明.md)。

## 2. 浏览器全量 SDK：`web/shuangji_full_api.js`（v1.1.0，UMD `ShuangjiFull`）

### 2.1 接入与创建

```html
<!-- 全量 SDK 不托管 CDN：把完整 web/（至少 index.html、app.js 与模型数据）放到你的静态站点/本机 -->
<script src="https://你的站点/.../web/shuangji_full_api.js"></script>
<script>
  const full = ShuangjiFull.create();                 // 默认同目录 web/index.html?embed=1
  const caps = await full.capabilities();             // tier=full, methods=43 个, recognizeOptions=9 项
  const r = await full.recognize(imgOrCanvas, { threshold: 128 });
  console.log(r.text, r.summary.avgScore, r.detail);
</script>
```

- 宿主页**没有**加载完整前端时，SDK 自动创建一个隐藏 iframe 指向引擎页 `index.html?embed=1`，用 `postMessage` 桥接引擎页内的 `window.ShuangjiFull`（同源、跨域、CDN、`file://` 均可用）；宿主页本身就是完整前端（存在带引擎标记的 `window.ShuangjiFull`）时直接同页调用，不建 iframe。
- 也提供顶层单例快捷方法：`ShuangjiFull.recognize(...)`、`ShuangjiFull.capabilities()` 等（首次调用自动创建默认实例）。
- 示例：`web/shuangji_full_api.js` 独立引入即可，**不要**在 `web/index.html` 内再引入它（完整前端自身已经暴露 `window.ShuangjiFull` 引擎）。

`ShuangjiFull.create(options)` 选项：

| 选项 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `engineUrl` | string | 脚本同目录 `index.html?embed=1` | 完整引擎页地址（可带 `?quant=` 等） |
| `engineUrls` | string[] \| string | `[engineUrl]` | 多个备用引擎地址（数组或逗号/空白分隔字符串），按顺序尝试；前一个启动失败/超时自动切换下一个 |
| `bootTimeoutMs` | number | `45000` | 引擎页启动超时（脚本加载/首屏引导未在时限内响应则切换下一个引擎，或抛出明确启动失败错误） |
| `baseUrl` | string | — | 站点根地址；与 `entry` 组合成 `baseUrl + entry` |
| `entry` | string | `index.html`（无 `baseUrl` 时） / `web/index.html`（有 `baseUrl` 时） | 引擎页相对路径 |
| `quant` | string | 不追加 | 传给引擎的量化档位：`raw` 或 `pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20` |
| `timeoutMs` | number | `180000` | 单次请求超时 |
| `modelLoadTimeoutMs` | number | `300000` | 等待模型加载超时（慢网/冷启动，含引擎页启动等待） |
| `pollMs` | number | `250` | 轮询引擎模型就绪的间隔 |
| `backendUrl` | string | — | 可选后端地址（如 `http://127.0.0.1:8787`）；传入后默认启用后端原生加速并自动带 API Key/开关参数，失败回退纯本地 |
| `backendKey` | string | — | 可选后端 API Key（也可用 `apiKey`）；经 iframe 引擎 URL 传给引擎页读取后由引擎页从地址栏清除，不进入识别结果 |
| `backendAccel` | bool | 有 `backendUrl` 时 `true`，否则 `false` | 是否启用原生特征批量打分（`/api/native/feature_predict_batch`） |
| `lineBlockContext` | bool | `false` | 是否启用整行/整块上下文重排 |
| `backend` | object | — | 上述 `backendUrl/backendKey/backendAccel/lineBlockContext` 的对象写法 `{url,key,accel,context}` |

- 轻量/全量实例均新增 `backendStatus()`：返回 `{url, accel, lineBlockContext, accelStats, lineBlockStats}`；不传上述后端选项时保持纯本地离线默认行为。

### 2.2 实例方法（43 个 + `ready`/`destroy`/`toImageData` 等辅助）

**状态与能力**

| 方法 | 参数 | 返回 / 说明 |
|---|---|---|
| `ready()` | — | 等 iframe 与通用大模型就绪，返回状态对象 |
| `status()` | — | `{models, big, logic, quant, status, lastText, lastError}` |
| `capabilities()` | — | 全量能力清单：`tier:'full'`、`methods[43]`、`recognizeOptions[9]`、`recognizeDefaults`、`resultFields`、`detailFields`、`fullFeatures`、`teacher` |

**识别与图片**

| 方法 | 参数 | 说明 |
|---|---|---|
| `recognize(input, options?)` | 图片输入、识别参数 | 通用识别入口 |
| `recognizeInput(input, options?)` | 同上 | `recognize` 别名 |
| `recognizeImageData(imageData, options?)` | `{width,height,data}` | 像素识别 |
| `recognizePixels(w, h, rgba, options?)` | 宽、高、RGBA `Uint8ClampedArray` | 直接送像素识别 |
| `recognizeBatch(inputs[], options?)` | 输入数组、识别参数 | 串行批量识别，返回等长结果数组 |
| `getLastRecognition()` | — | 上一次 API 识别结果（无则 `null`） |
| `getCurrentImage()` | — | `{hasImage, name, width, height, datasetId}` |
| `loadImage(input, opts?)` | 图片输入；`opts.name` | 把图片载入引擎当前图（后续保存样本/打标） |
| `loadImagePixels(w, h, rgba, opts?)` | 宽、高、RGBA；`opts.name` | 像素载入当前图，返回 `{ok,width,height,name,slices}` |

**参数与去噪模板**

| 方法 | 参数 | 说明 |
|---|---|---|
| `getParams()` | — | 当前 9 项识别参数 |
| `setParams(partial)` | 部分参数对象 | 合并并校验后应用到前端滑杆同一份状态；非法返回 `{ok:false,error,options}` |
| `resetParams()` | — | 恢复默认 9 项参数，返回 `{ok:true,options}` |
| `listDenoiseTemplates()` | — | 去噪/识别参数模板列表（内置 4 个，含 `id/name/params`） |
| `applyDenoiseTemplate(id)` | 模板 id（如 `v1-default`） | 应用模板；不存在返回 `{ok:false,error}` |

**模型与量化档位**

| 方法 | 参数 | 说明 |
|---|---|---|
| `getQuantConfig()` | — | `{active, current, default, storageKey, variants[9]:{id,label,bits,nsub,bytes}}` |
| `switchQuant(id)` | `raw / pq8-40 / pq6-40 / pq5-40 / pq4-40 / pq8-20 / pq6-20 / pq5-20 / pq4-20` | 写入选择并重新加载大模型，返回 `{ok, activeId, current, status}` |
| `listModels()` | — | `{count, models:[{name,big,charset,source}], big, quant}` |
| `reloadModels()` | — | 重新加载大模型，返回 `{ok,status}` |
| `loadAllGlyphModels()` | — | 重新加载全部字形模型，返回 `{ok,status}` |

**数据集与样本**

| 方法 | 参数 | 说明 |
|---|---|---|
| `listDatasets()` | — | `{activeDatasetId, total, datasets:[{id,name,description,builtin,active,samples,textSamples,noiseSamples,images}]}` |
| `getActiveDataset()` | — | 当前数据集摘要或 `null` |
| `setActiveDataset(id)` | 数据集 id | 切换活动数据集，返回 `{ok,dataset}` 或 `{ok:false,error}` |
| `listSamples(opts?)` | `{datasetId?, offset?=0, limit?=全部, includeThumb?=false}` | `{ok,datasetId,total,offset,limit,samples:[{id,imageId,label,kind,x,y,w,h,tags,note,created,user,(thumb)}]}` |
| `importDatasetText(text, fileName?)` | 数据集 JSON/JSONL 文本、文件名 | 解析导入并设为活动数据集，返回 `{ok,imported[],activeDatasetId}` 或 `{ok:false,error}` |
| `exportDatasets(level?)` | `level` 0/1/2（默认 0，越大越完整） | `{ok,level,data}`，`data` 为可持久化/迁移的数据集载荷 |
| `datasetCounts()` | — | `{text}` 数据集/样本计数说明 |
| `saveSample(spec)` | `{label, x?, y?, w?, h?, kind?='text'|'noise', tags?, note?, datasetId?}` | 把当前图（需先 `loadImage*`）的框保存为样本；不传框用当前选区或整图；返回 `{ok,datasetId,sample,dataset}` |
| `saveRecognitionAsSamples(text?, opts?)` | 连续文字（缺省用上次识别结果）、`{datasetId?}` | 把当前切片识别结果按框顺序保存为连续文字样本，返回 `{ok,saved,datasetId,samples,text}` |
| `removeSample(id, opts?)` | 样本 id、`{datasetId?}` | 删除样本，返回 `{ok,removed,datasetId,samples}` |

**训练（沿用前端同一套流程）**

| 方法 | 参数 | 说明 |
|---|---|---|
| `trainActiveDataset()` | — | 快速训练当前数据集，返回 `{ok,datasetId,samples,hint,models}` |
| `trainAndExportModel()` | — | 训练并导出权重模型，返回 `{ok,models,status}` |
| `trainSmallModel(opts?)` | `{datasetId?, start?, end?}` | 指定范围训练小模型，返回 `{ok,hint,models}` |

**教师模型（默认关闭，只反哺训练，不改写识别结果）**

| 方法 | 参数 | 说明 |
|---|---|---|
| `getTeacherConfig()` | — | `{enabled, ready, available, config:{role:'teacher', maxChars, teacherLabelMinConf, teacherPriorWeight, lowScoreThreshold, minGapThreshold, minCandScore, hardCaseMining, hardCaseMax, bboxVerify, timeoutMs, mode:'teacher-training-only', lang, oem, psm, offlineBundle, note}, hardCases}` |
| `setTeacherEnabled(on)` | bool | 写入开关（`localStorage` 键 `shuangji_tesseract_teacher`）并刷新界面；仅显式 `true` 才加载教师资源 |
| `teacherScore()` | — | 对当前识别结果做教师打分/行框校验；未开启返回 `{ok:false,error}`；不改写识别结果 |
| `teacherLabel()` | — | 教师打标并保存样本到当前数据集；未开启返回 `{ok:false,error}` |
| `getTeacherHardCases()` | — | 教师难例数组 |
| `getTeacherHardCasesJsonl()` | — | 教师难例 JSONL 文本 |
| `clearTeacherHardCases()` | — | 清空难例，返回 `{ok,hardCases}` |

**后端联动**

| 方法 | 参数 | 说明 |
|---|---|---|
| `getBackendUrl()` | — | 当前自定义后端地址（无则空串） |
| `setBackendUrl(url)` | 地址字符串（空串清除） | 写入自定义后端地址，返回 `{ok,url}` |
| `backendCall(path, body?)` | 接口路径、请求体 | 调用后端接口，返回 `{ok,data}` 或 `{ok:false,error}` |

**其它**：`destroy()` 卸载隐藏 iframe 与监听器；`toImageData(input)` 把图片输入转成 `{width,height,data}`；`version`（`1.1.0`）、`tier`（`full`）、`engineUrl`。

### 2.3 完整示例

```js
const full = ShuangjiFull.create({ quant: 'raw', timeoutMs: 180000 });
await full.ready();
const caps = await full.capabilities();
console.log(caps.tier, caps.methods.length, caps.recognizeOptions.map(o => o.key));

const r = await full.recognize(dataUrlOrCanvas, { threshold: 128, simThreshold: 0.62 });
console.log(r.text, r.summary.avgScore);

const bad = await full.recognize(dataUrlOrCanvas, { threshold: 999 }); // {error:'参数 threshold 超出范围 0..255（当前 999）', text:''}

await full.setParams({ threshold: 140 });
console.log((await full.getParams()).threshold); // 140
await full.resetParams();

await full.loadImage(dataUrlOrCanvas, { name: '测试图.png' });
const ds = await full.listDatasets();               // total=9
const sv = await full.saveSample({ label: '雪', x: 0, y: 0, w: 60, h: 60, kind: 'text' });
const exp = await full.exportDatasets(0);           // {ok:true, level:0, data:...}
const tc = await full.getTeacherConfig();           // 默认 {enabled:false, ready:false}
const ts = await full.teacherScore();               // 未开启: {ok:false, error:'教师模型未开启（默认关闭）...'}
await full.destroy();
```

---
## 3. 浏览器轻量 SDK：`web/shuangji_ocr_api.js`（v1.1.0，UMD `ShuangjiOCR`）

只有推理，不暴露数据集/训练/教师/模型管理；与全量 SDK 共用同一套识别参数与返回结构。

```html
<!-- 轻量 SDK（约 21 KB 单文件）可直接从 GitHub CDN 引入；模型大文件走 GitHub Pages 引擎页 -->
<script src="https://cdn.jsdelivr.net/gh/DandanLLab/shuangji-ocr-studio@master/web/shuangji_ocr_api.js"></script>
<!-- 国内镜像/多节点自动回退见 docs/CDN与托管导入说明.md 与 examples/shuangji_ocr_cdn_demo.html -->
<script>
  const r = await ShuangjiOCR.recognize(canvasOrImgOrBlob, { threshold: 128 });
  console.log(r.text, r.slices, r.summary, r.detail, r.options, r.ms, r.apiMs);
  // 自定义实例 / 跨域引擎 / 默认识别参数：
  // 第三方站点零部署：engineUrl 指向 GitHub Pages 托管的完整引擎与预训练模型：
  // const ocr = ShuangjiOCR.create({ engineUrl: 'https://dandanllab.github.io/shuangji-ocr-studio/web/index.html?embed=1', quant: 'raw', defaultOptions: { threshold: 128 } });
  // 也可以改成你自己部署的引擎页（需含完整 web/ 资源）：
  // const ocr = ShuangjiOCR.create({ engineUrl: 'https://你的站点/shuangji/web/index.html?embed=1', quant: 'raw', defaultOptions: { threshold: 128 } });
</script>
```

`ShuangjiOCR.create(options)` 选项：

| 选项 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `engineUrl` | string | 脚本同目录 `index.html?embed=1` | 引擎页地址 |
| `engineUrls` | string[] \| string | `[engineUrl]` | 多个备用引擎地址（数组或逗号/空白分隔字符串），按顺序尝试；前一个启动失败/超时自动切换下一个 |
| `bootTimeoutMs` | number | `45000` | 引擎页启动超时（脚本加载/首屏引导未在时限内响应则切换下一个引擎，或抛出明确启动失败错误） |
| `baseUrl` / `entry` | string | — | 站点根地址 + 入口路径（`entry` 默认 `index.html`；配 `baseUrl` 时默认 `web/index.html`） |
| `quant` | string | 不追加 | 追加 `quant=` 到引擎地址 |
| `timeoutMs` | number | `120000` | 单次请求超时 |
| `modelLoadTimeoutMs` | number | `300000` | 模型加载等待超时（慢网/冷启动，含引擎页启动等待） |
| `pollMs` | number | `250` | 模型就绪轮询间隔 |
| `defaultOptions`（别名 `recognizeDefaults`） | object | `{}` | 本实例默认识别参数；单次调用 `options` 覆盖它 |

实例与顶层单例方法（`ShuangjiOCR.create()` 返回同一组方法；顶层 `ShuangjiOCR.ready()/status()/capabilities()/recognize()/recognizePixels()/recognizeBatch()/destroy()` 自动使用默认实例）：

| 方法 | 参数 | 返回 / 说明 |
|---|---|---|
| `ready()` | — | 等引擎与模型就绪，返回状态对象 |
| `status()` | — | `{models, big, logic, quant, status, lastText, lastError}` |
| `capabilities()` | — | 引擎能力 + `tier:'light'` + `recognizeOptions[9]` + `recognizeDefaults` + 输入/输出字段 |
| `recognize(input, options?)` | 图片输入、识别参数 | 识别并返回结果（含 `error` 或完整结果） |
| `recognizePixels(w, h, rgba, options?)` | 宽、高、RGBA | 直接送像素识别 |
| `recognizeBatch(inputs[], options?)` | 输入数组、识别参数 | 串行批量识别，失败项带 `inputIndex` |
| `toImageData(input)` | 图片输入 | 转 `{width,height,data}` |
| `destroy()` | — | 卸载隐藏 iframe 与消息监听器 |

- 同页直连：页面已存在完整引擎（`window.ShuangjiEngine`）时，SDK 直接在同页调用，不创建 iframe。
- 实例另带 `engineUrl`（实际命中的引擎地址）与 `engineUrls`（候选列表）；`destroy()` 同时清理启动超时定时器并 reject 未完成的 `ready()`。
- 启动失败/超时：引擎页脚本加载失败会通过 `boot-error` 消息立即 reject `ready()`；若引擎页在 `bootTimeoutMs`（默认 45s）内无响应也会 reject；`engineUrls` 有下一个候选时自动切换重试。模型加载超过 `modelLoadTimeoutMs`（默认 300s）报 `ShuangjiOCR 模型加载超时（…）`。
- 错误与参数校验与全量 API 一致：例如 `{bogus:1}` 返回 `'未知识别参数：bogus（可用参数：threshold, denoise, sliceCount, simThreshold, maxArea, cleanTraj, cleanIsolated, skipClean, keepGlyph）'`；`{threshold:999}` 返回 `'参数 threshold 超出范围 0..255（当前 999）'`。
- 返回值：`{text, slices, detail, summary, options, engine, ms, apiMs}` 或 `{error, text:'', slices:0, detail:[], summary, options}`。

---
