# 第三方数据、字体与开源项目声明

霜迹本体的前端、后端、训练与基准脚本以 MIT License 开源（见 `LICENSE`）。下列上游素材/项目**不改变其原有许可**，分发或再发布时请保留各自声明；详细来源 URL 与用途见 `model/stroke_codex_sources.json`、`docs/开源项目与模型转换.md` 与 `数据集制作与分类指南.md`。

## 笔画码表（SJS3，`model/stroke_codex.bin`）上游

| 上游 | 许可 | 用途 |
|---|---|---|
| MakeMeAHanzi `graphics.txt` | Arphic Public License | 简体中文笔画基线 |
| AnimCJK `graphicsZhHans.txt` / `graphicsZhHant.txt` / `graphicsJa.txt` / `graphicsKo.txt` | Arphic Public License | 简繁中文、日文汉字、韩文汉字补充 |
| AnimCJK `graphicsJaKana.txt` | LGPL-3.0 | 日文平假名/片假名 |
| hanzi-writer-data-youyin | 代码 MIT，数据沿用上游开放许可 | 拉丁/希腊/西里尔/谚文/注音等补充 |
| DejaVuSans-Bold 骨架 | Bitstream Vera / DejaVu 许可 | 拉丁、数字、符号骨架 |

## 开源字体

项目内置/公开字体（HarmonyOS Sans SC、MiSans、思源/Noto 系列、霞鹜文楷 LXGW WenKai、AR PL UKai/UMing、Smiley Sans 等）均来自其公开分发渠道，各自保留原始许可；仓库不重新分发字体二进制文件，需通过 `tools/fetch_public_fonts.py` 或自行下载放到对应字体目录。

## 开源 OCR / 验证码项目与数据集

`docs/开源项目与模型转换.md` 记录的 ddddocr、PaddleOCR、EasyOCR、Tesseract、EMNIST、Chars74K 及验证码数据集等仅作为转换/蒸馏/对照说明；仓库不包含这些项目的代码或原始数据副本，使用时请遵守各项目许可。

## 前端内置的 Tesseract.js 通用运行时（Apache-2.0，默认关闭；不含模型文件）

| 组件 | 版本 / 来源 | 许可 | 仓库位置 |
|---|---|---|---|
| tesseract.js | 7.0.0（npm `tesseract.js`） | Apache-2.0 | `web/vendor/tesseract/tesseract.min.js`、`worker.min.js`、`LICENSE.tesseract.js.md` |
| tesseract.js-core | 7.0.0（npm `tesseract.js-core`，LSTM 内核 3 档） | Apache-2.0 | `web/vendor/tesseract/core/tesseract-core-*-lstm.wasm.js`、`LICENSE.tesseract.js-core.txt` |
| 离线内嵌资源包 | 由 `tools/build_tesseract_offline_bundle.py` 从上述通用运行时生成（仅 worker + lstm 内核，无语言包） | — | `web/vendor/tesseract/offline_bundle.js`（file:// 双击打开用） |
| ONNX Runtime Web | 1.31.1（npm `onnxruntime-web`，CPU/WASM 通用运行时） | MIT | `web/vendor/onnxruntime/`（`ort.min.js` + wasm 运行时 + LICENSE/NOTICE，不含任何 ONNX 模型） |
| marked | 12.0.2（npm `marked`，文档中心 Markdown 渲染器） | MIT | `web/vendor/marked/marked.min.js`、`LICENSE.marked.md` |
| TensorFlow.js | 4.22.0（npm `@tensorflow/tfjs`，浏览器通用运行时） | Apache-2.0 | `web/vendor/tensorflow/tf.min.js` + LICENSE/NOTICE（不含任何模型权重） |

- 仅用作**默认关闭的教师模型**（`web/tesseract_aux.js` v2.0：只有用户显式打开开关才加载，仅做教师打分/教师打标保存样本/难例 JSONL/行框校验来反哺训练，**不改写运行时识别结果**，主引擎仍是项目自研通用大模型）。
- vendor 构建产物中默认的 CDN 占位地址已替换为本地不可达占位（实际调用始终显式传入本地 `web/vendor/tesseract/...` 路径或内嵌资源包），**运行时零 CDN、不联网**。
- 仓库只保留通用运行时，不携带任何第三方 `.traineddata` / `.traineddata.gz`、ONNX、TensorFlow.js 模型文件；模型文件只能由用户在页面手动选择载入。

## 合成数据与基准

`dataset/`、`reports/` 下的合成验证码、字体基准、变形基准、形近字基准由本项目脚本生成，可按 `基准测试与评估说明.md` 复现；已包含的第三方素材在 `dataset/datasets_index.json` 与各目录 README 中标注来源。

## 全量字根拆解与五笔编码数据（`model/radical_decomposition.json`）

| 上游 | 来源 | 许可 / 说明 | 用途 |
|---|---|---|---|
| CHISE/CHISE-IDS | https://github.com/chise/ids （`IDS-UCS-*.txt`） | GPL-2.0-or-later | 31,036 个 CJK 汉字的 IDS 结构、一级部件、递归字根序列 |
| cjkvi/cjkvi-ids | https://github.com/cjkvi/cjkvi-ids （`ids.txt`，去除 `[GTKJV]` 来源标记） | GPLv2（来自 CHISE 项目） | 未解析 CDP 实体的回退拆解源；直接补全 494 字，并经递归子部件回退参与 4,799 字的补全 |
| BabelStone IDS Database | https://www.babelstone.co.uk/CJK/IDS.TXT （Unicode 16.0，2025-06-27） | 文件头声明 IDS 数据为事实数据，个人/商业使用无需许可或署名；作者 Andrew West 放弃呈现格式版权 | 仅用于 CJKVI 仍含 `{nn}` 或句读占位的字，直接补全 36 字（如「帰、棄、辨」） |
| FlyingOE/UnicodeCJK-WuBi | https://github.com/FlyingOE/UnicodeCJK-WuBi （`CJK*.txt`） | 上游 README 列出 86/98/06 各版来源，仓库未附明确 LICENSE 文件；正式再分发前需复核授权 | 每字 86/98/06 三版五笔码（当前字表 06 版 100% 覆盖） |

- 该数据文件由 `tools/build_radical_decomposition.py` 生成，作为独立数据保留上游来源信息；主程序代码仍为 MIT。
- 字根表仅用于查询、结构分析和训练辅助，不参与运行时识别改写，不影响默认诚实模式。
- 原始 CHISE 拆解含未编码 CDP/GT 实体的 5,427 字经 CJKVI-ids、BabelStone IDS 与子部件递归回退补全 5,329 字；仍有 98 字（0.32%）的缺件在所有公开 IDS 源中都没有编码，保留 `◇` 占位并如实统计，不伪造为具体字根。
- `reports/radical_wubi_mapping_audit.json` 为三版五笔码与字根前缀的统计审计；只把满足证据门槛的字根键位标为 verified，未 verified 的映射不作为事实展示。

## 免责声明

本项目按“现状”提供，不附带任何明示或暗示担保；使用者应确保其输入图片、字体与训练数据拥有合法授权，并自行承担合规责任。
