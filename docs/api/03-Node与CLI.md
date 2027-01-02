# 03 · Node.js 代码包与 CLI

> 本册从 [`../轻量推理接口与调用说明.md`](../轻量推理接口与调用说明.md) 拆出；安装与训练见 [`../安装与库调用说明.md`](../安装与库调用说明.md)。

## 4. Node.js 全量 API：`api/shuangji_full.mjs`（v1.1.0）

无需浏览器、无需启动后端，直接在 Node 脚本/服务端/CLI 工具中 import：

```js
import { createFull } from './api/shuangji_full.mjs';
const full = await createFull({
  quant: 'raw',                        // 默认 raw 未量化通用大模型
  silent: true,                        // 静默默认初始化日志
  defaultOptions: { threshold: 128 }   // 可选：启动时设置的默认识别参数（非法会抛错）
});
const caps = await full.capabilities();          // tier:'full', methods:43, recognizeOptions:9
console.log((await full.getParams()).threshold); // 128
const r = await full.recognizeFile('图片.png', { simThreshold: 0.62 });
console.log(r.text, r.summary.avgScore, r.detail[0].candidates);
await full.loadImageFile('图片.png', { name: '测试图' });
console.log((await full.listDatasets()).total);  // 9
console.log((await full.saveSample({ label: '雪', x: 0, y: 0, w: 60, h: 60 })).ok); // true
const exp = await full.exportDatasets(0);        // {ok:true, level:0, data:...}
await full.setBackendUrl(''); full.close();
```

- 方法集合与浏览器全量 `ShuangjiFull` 对齐（43 个方法 + `status/capabilities/recognize/recognizeBatch/recognizeFile/...`），支持 camelCase 同名调用：`getParams/setParams/resetParams/listDenoiseTemplates/applyDenoiseTemplate/getQuantConfig/switchQuant/listModels/reloadModels/loadAllGlyphModels/recognize/recognizeFile/recognizePixels/recognizeImageData/recognizeInput/recognizeBatch/getLastRecognition/getCurrentImage/loadImageFile/loadImage/loadImagePixels/listDatasets/getActiveDataset/setActiveDataset/listSamples/importDatasetText/exportDatasets/datasetCounts/saveSample/saveRecognitionAsSamples/removeSample/trainActiveDataset/trainAndExportModel/trainSmallModel/getTeacherConfig/setTeacherEnabled/teacherScore/teacherLabel/getTeacherHardCases/getTeacherHardCasesJsonl/clearTeacherHardCases/getBackendUrl/setBackendUrl/backendCall`。
- 输入：`recognizeFile(path)`、`recognize(path | dataURL | {filePath}|{dataUrl}|{base64}|{buffer,filename}|{width,height,data})`、`recognizePixels(w,h,rgba,opts)`、`loadImageFile/loadImage/loadImagePixels`；`recognizeBatch` 逐项返回，失败项带 `inputIndex`。
- **安装库补充方法**：`runtimeInfo()` / `dataPaths()` / `ensureDataDirs()`（运行时定位与数据目录）、`importDatasetFile(file, fileName?)`（读任意路径 JSON/JSONL 数据集导入）、`exportDatasetsToFile(level, outPath?)`（导出到指定文件；默认 `<dataPaths().exports>/datasets_export_level<level>.json`，返回 `{ok,level,file,bytes}`）。CLI 入口支持 `--runtime-info` / `--version` / `--help`，经 npm `bin` 符号链接调用时用 `fs.realpathSync` 判定入口。
- 模型/参数/数据集/训练接口与前端同引擎同规则；**Node 限制**：
  - `teacherScore()` / `teacherLabel()` 明确返回 `{ok:false, error:'Tesseract 教师模型仅在浏览器前端可用（需要 Worker/WebAssembly）；Node 全量 API 不加载教师'}`；`getTeacherConfig()` 仍可查看默认关闭配置。
  - 数据集保存在当前 Node 进程内存（`localStorage` 桩），进程退出即消失；需持久化请 `exportDatasets(level)` 导出并在下次 `importDatasetText()` 导入。
  - 依赖 Canvas 像素特征的训练（`trainActiveDataset/trainAndExportModel/trainSmallModel`）在 Node 沙箱中 Canvas 为桩，接口可调用但像素特征/缩略图降级；正式训练请在浏览器前端或服务端训练脚本执行。
- `api/shuangji_full.mjs --help` / `--version` 可查看用法；`api/shuangji_full.mjs` 的 `createFullApi` / `createOCRFull` 为同名别名导出。

---
## 4.1 可选后端原生加速（默认关闭）

```js
// 轻量/全量都可传；不传 backendUrl 时完全纯本地离线（不发起任何 /api 请求）
const ocr = await createOCR({ quant: 'raw', backendUrl: 'http://127.0.0.1:8787', backendKey: process.env.SHUANGJI_BACKEND_KEY, backendAccel: true, lineBlockContext: true });
const r = await ocr.recognizeFile('图片.png');
console.log(ocr.backendStatus()); // {url, accel, accelStats:{used,batches,items,fallback,elapsedMs,lastError}, lineBlockStats}
// Node 全量：createFull 同选项，另有 backendStatus() / setBackend({backendUrl,backendKey,backendAccel,lineBlockContext})
```

- 传 `backendUrl` 默认 `backendAccel=true`；可用 `backendAccel:false` 只连接不加速；`setBackend({backendUrl:''})` 可运行时关闭。
- 请求失败自动回退纯前端本地打分（`accelStats.fallback++`），识别仍然返回；未配置后端地址时 `/api/` 请求直接被无头沙箱拒绝。

---

## 5. Node.js 轻量 API 与 CLI：`api/shuangji_ocr.mjs`（v1.1.0）

### 5.1 代码包

```js
import { createOCR } from './api/shuangji_ocr.mjs';
const ocr = await createOCR({
  quant: 'raw',                         // 默认 raw；支持 8 档量化
  silent: true,                         // 静默初始化日志
  defaultOptions: { threshold: 128 }    // 可选默认识别参数
});
console.log(ocr.capabilities().recognizeOptions.map(o => o.key)); // 9 项
const r = await ocr.recognizeFile('图片.png', { simThreshold: 0.62 });
const pix = await ocr.recognizePixels(w, h, rgbaUint8Clamped);
const b = await ocr.recognizeBatch(['a.png', 'b.png'], { threshold: 140 });
console.log(r.text, r.summary, r.detail, b.map(x => x.text));
```

- 实例方法：`status() / capabilities() / recognizeFile(file, options?) / recognizePixels(w,h,rgba,options?) / recognize(input, options?) / recognizeBatch(inputs, options?) / runtime() / runtimeInfo() / dataPaths() / ensureDataDirs() / close()`；属性 `version:'38.3'`, `apiVersion:'1.1.0'`, `quant`。
- 模块顶层导出 `runtimeInfo / findRuntimeRoot / dataPaths / ensureDataDirs`（与全量 API、`api/shuangji_runtime.mjs` 相同）；`dataPaths()` 返回 `{root,datasets,models,exports,cache}`（受 `SHUANGJI_DATA_DIR` / `SHUANGJI_HOME` 控制，默认 `~/.shuangji-ocr`）。
- `recognize(input)` 输入：文件路径字符串、`data:image/...` dataURL、`{filePath}`、`{dataUrl}`、`{base64}`、`{buffer,filename}`、`{width,height,data:RGBA}`。
- 也导出顶层便捷函数（每次调用新建/复用单例引擎）：`recognizeFileApi(file, options)`、`recognizeApi(input, options)`、`recognizePixelsApi(w,h,rgba,options)`、`capabilitiesApi(options)`，以及 `RECOGNIZE_OPTION_SPECS`、`API_VERSION`、`ENGINE_VERSION`。
- 与前端同一套引擎；首次初始化约 6 秒，之后同一实例复用；不加载教师。

### 5.2 CLI 参数全表

```bash
node api/shuangji_ocr.mjs 图片.png
node api/shuangji_ocr.mjs 图片.png --json
node api/shuangji_ocr.mjs a.png b.png --json --threshold 140 --sim-threshold 0.60
node api/shuangji_ocr.mjs 图片.png --no-clean-traj --max-area 55 --quant pq8-40
```

| 参数 | 取值 / 默认值 | 对应识别参数 / 说明 |
|---|---|---|
| `--threshold <0-255>` | 默认 `128` | `threshold` 二值化阈值 |
| `--denoise <0-8>` | 默认 `0` | `denoise` 邻域去噪强度 |
| `--slice-count <0-12>` | 默认 `0` | `sliceCount` 强制切片数（0=自动） |
| `--sim-threshold <0.35-0.90>` | 默认 `0.62` | `simThreshold` 相似度/去噪阈值 |
| `--max-area <4-200>` | 默认 `70` | `maxArea` 最大噪点面积阈值 |
| `--clean-traj [0|1]` / `--no-clean-traj` | 默认 `1` | `cleanTraj` 清理轨迹噪点 |
| `--clean-isolated [0|1]` / `--no-clean-isolated` | 默认 `1` | `cleanIsolated` 清理孤立噪点 |
| `--skip-clean [0|1]` / `--no-skip-clean` | 默认 `1` | `skipClean` 干净切片跳过去噪 |
| `--keep-glyph [0|1]` / `--no-keep-glyph` | 默认 `1` | `keepGlyph` 去噪保护笔画 |
| `--quant <id>` | 默认 `raw` | 量化档位：`raw` 或 `pq8-40/pq6-40/pq5-40/pq4-40/pq8-20/pq6-20/pq5-20/pq4-20` |
| `--json`, `-j` | 关 | 输出完整 JSON（单图对象 / 多图数组；含 `file/ok/text/slices/detail/summary/ms/apiMs/options`） |
| `--backend <url>` | — | 可选后端地址；设置后默认启用原生特征加速（等价 `backendUrl`） |
| `--api-key <key>` | 环境变量 `SHUANGJI_BACKEND_KEY` | 后端 API Key（推荐用环境变量避免出现在命令历史） |
| `--no-backend-accel` | — | 只连接后端但不开启原生特征加速 |
| `--line-block-context [0|1]` / `--no-line-block-context` | 默认 `0` | 是否启用后端整行/整块上下文重排 |
| `--quiet`, `-q` | 关 | 静默兼容参数（stdout 始终只放结果） |
| `--capabilities` | — | 输出引擎能力 + 参数规格 JSON 后退出 |
| `--runtime-info` | — | 输出运行时定位/已安装检测/数据目录 JSON 后退出（不加载模型） |
| `--help`, `-h` | — | 显示帮助并退出 |
| `--version`, `-v` | — | 显示版本并退出 |

- 参数形式支持 `--key value` 与 `--key=value`；`--clean-traj` 等布尔参数可跟 `0/1/true/false/yes/no/on/off`，也可用 `--no-*` 关闭。
- 退出码：`0` 全部成功；`1` 参数错误或未提供图片；`2` 存在识别失败（批量时失败项 `ok:false` 并带 `error`）。
- 多图不加 `--json` 时逐行输出 `文字\t文件名`；失败行输出 `ERROR: 错误\t文件名`。
- 带 `--backend` 且使用 `--json` 时，每条结果额外附带 `backend` 字段（同 `engine.backendStatus()` 统计）；不带 `--backend` 时返回结构不变。
- 旧版基础用法兼容：`node api/shuangji_ocr.mjs 图片.png` 仍直接输出文字。

---
