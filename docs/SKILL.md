# 霜迹 OCR 工坊 · Skills 总入口（任何 AI 修改前必读）

本文件是技能总索引与硬性约束；逐版本变更与历史成绩统一记在 `模型迭代日志.md`，不在本文件重复。

## 必读 Skills

1. `.skills/shuangji-ocr-studio/SKILL.md`：项目总则、离线前端架构、模块职责、唯一大模型、自动决策、校对、字体库与浏览器存储。
2. `.skills/shuangji-model-training/SKILL.md`：模型训练流程（字形原型、权重、字体码表、小模型合并大模型、后端/原生重建）。
3. `.skills/shuangji-benchmark-eval/SKILL.md`：评估与基准测试（每次改动必跑冒烟、强制门禁与回归）。
4. `.skills/shuangji-font-stroke-align/SKILL.md`：高清字体×笔画对齐、字体耦合与相关构建。

## 说明文档地图

| 主题 | 文档 |
|---|---|
| 首页、快速开始、安装命令 | `../README.md` |
| 文档总索引 | `项目概览与文档导航.md` |
| 下一阶段主线：干净文档模式（P0） | `干净文档模式主线.md` |
| 干净文档自串联语料与训练闭环 | `干净文档语料与训练计划.md` |
| 项目介绍、字型库与字形解码主线、相似项目对比 | `项目介绍与主流OCR对比.md` |
| 日常操作、训练、教师策略、高级选项 | `使用说明.md` |
| 架构、技术栈与核心模块 | `架构与设计思路.md` |
| 模块职责与边界 | `模块职责说明.md` |
| 数据集分类、字体库与制作 | `数据集制作与分类指南.md` |
| 专家模型、工具命令与扩展 | `专家模型说明.md` |
| 发布包、模型、量化与资产 | `发布包与模型说明.md` |
| 基准实测、强制门禁与冒烟 | `基准测试与评估说明.md` |
| 逐版本变更与历史实测 | `模型迭代日志.md` |
| 踩坑与修复记录 | `踩坑与修复记录.md` |
| 独立模型文件推理 | `独立模型文件推理说明.md` |
| 分片按需加载与 O(1) 寻片 | `按需分片加载与快速寻片说明.md` |
| 整行/整块上下文与后端原生加速 | `整行整块上下文编码与后端加速说明.md` |
| 字根拆解与五笔编码 | `字根拆解与五笔编码说明.md` |
| Tesseract.js 教师模型 | `Tesseract.js融合说明.md` |
| 开源项目与离线模型转换 | `开源项目与模型转换.md` |
| 双轨 API 总览与分册 | `api/00-接口总览与分册导航.md` |
| 安装成库、数据目录、任意目录训练 | `安装与库调用说明.md` |
| GitHub CDN 与国内镜像托管 | `CDN与托管导入说明.md` |
| GitHub 主上游与 Gitee 只读镜像 | `Gitee镜像与上游同步说明.md` |
| 发布工作流与自动标签 | `发布工作流与自动标签.md` |
| 开源许可与白名单 | `开源清单与白名单.md`、`THIRD_PARTY_NOTICES.md` |

## 硬性规则

1. **纯前端离线优先**：双击 `霜迹.html`（`file://`）必须可用；后端只是可选增强，默认关闭的原生加速/上下文开关由「一键连接后端」或显式开关启用，失败自动回退纯前端。
2. **统一大模型 + 24 个专家**：唯一大模型统一仲裁，小模型只上报候选；专家按 `name` 独立管理，单独训练/替换不得污染其它专家。
3. **默认诚实模式**：不查表、不按文件名/图像指纹/数据集标签校准、不虚报测试结果；未跑完或未达标的数字不得写成已达标。
4. **教师策略**：检测到的教师模型（ddddocr / ONNX / Tesseract.js / LLM 等）只用于教师打分、教师打标、难例挖掘与训练辅助，不直接输出运行时识别结果；Tesseract.js 教师默认关闭，只通过显式开关或训练管线触发。
5. **默认全量加载**：全部数据集、字体库默认加载；`font_corpus` 与 `sentence_proof` 独立存放、独立加载；用户独立数据保存在浏览器 `localStorage`，不写入包内文件。
6. **只建议不改原文**：相似候选由用户点选采用；错字/常见句校对只给替换建议，绝不自动改写识别原文；错题本人工确认才入库。
7. **模型与代码分离**：根目录 `霜迹.html` 约 30KB 轻量入口，由 `tools/build_standalone.py` 生成，外部加载 `web/`；大模型与辅助资产独立文件、按需/懒加载，支持失败回退。
8. **UI 拆分**：CSS 源码分文件放 `web/css/{base,layout,preview,recognize}.css`，不合并回单一 `styles.css`；保留全部既有元素 id。
9. **特征同源**：训练特征必须与前端 `glyphFeatureFromSlice` 同源；字体数据包按字体/字重保留独立原型；公开字体训练后跑 `tools/smoke_all_fonts.py` 全量冒烟。
10. **配置唯一源**：`config.json` 为唯一配置源，改后必须 `python3 tools/sync_config.py` 同步 `web/config.js`；后端鉴权默认开启，`/api/config` 不回传明文 Key。
11. **发布纪律**：GitHub 是唯一主上游，本地只推 `origin master`，Gitee 为只读镜像自动同步；每次模型或识别规则改动必须跑强制门禁与冒烟，未通过不打包、不发布。

## 强制基准门禁（每次训练 / 改模型后必跑）

- `python3 tools/mandatory_gate.py`：跑 `model/mandatory_benchmark.json`（843 条 = 通用数据集 universal 820 条 + 易错/踩坑专项 25 条）。**通用或易错专项任意一条失败即不通过**，退出码 1；写 `reports/mandatory_benchmark_result.json` 与 `web/mandatory_gate_status.js` 让前端弹窗提示。
- 训练包装：`python3 tools/train_then_gate.py -- <训练命令...>`；新增踩坑样本后 `python3 tools/build_mandatory_manifest.py` 重建清单。
- 其他必跑：`python3 tools/check_runtime_chains.py`（30/30）、`node tools/smoke_benchmark.mjs`（4/4）、`node tools/smoke_selfcheck.mjs`（8/8）、`node --check web/app.js`、`python3 tools/build_standalone.py`；改 API/包时再跑 `tools/ocr_api_selftest.mjs`、`tools/full_api_selftest.mjs`、`tools/python_api_selftest.py`、`tools/dual_api_browser_selftest.py`。

## 当前能力与实测入口（不在本文写死数字）

- 当前模型/实测汇总：`基准测试与评估说明.md`
- 逐版本变更：`模型迭代日志.md`
- 架构与关键函数：`.skills/shuangji-ocr-studio/SKILL.md` 与 `架构与设计思路.md`
