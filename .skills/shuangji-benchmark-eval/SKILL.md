# Skill：霜迹基准测试与评估（每次改动必跑）

## 何时使用
每次修改代码、UI、数据集、模型、字体或文档后，以及打包交付前。任何一项 FAIL 都必须定位原因修复后复跑，不允许跳过。

## 必读
根目录 `SKILL.md`、`基准测试与评估说明.md`、`.skills/shuangji-ocr-studio/SKILL.md`。

## 必跑基准（按顺序）
1. 语法：`node --check web/app.js`（无报错）。
2. 数据集校验：`node tools/verify_dataset.mjs`（期望：校验通过）。
3. 离线前端自检：页面 `#offlineSelfCheckBtn` 点击后 `#offlineSelfCheckResult` 期望 `pageerrors 0`；命令：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_selfcheck.mjs`。当前实测 7/8（长图示例「雪花噪点清」为已知弱项，输出「挈花属点m」），若该项修复则回到 8/8。
4. 用户素材基准：`node tools/smoke_benchmark.mjs`，期望 `4/4 PASS`（你 / 好 / 大家好，这是一个测试 / 这是一个测试），errors 0。
5. 缩放素材基准：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_benchmark_scaled.mjs`，先用 PIL 默认缩小从 `dataset/provided_materials/images/{icon_ni,icon_hao}.png` 生成 `/tmp/icon_{ni,hao}_{72,128}.png`；当前实测 3/4（icon_ni_72→仃、icon_ni_128→价，其余通过）。
6. 验证码评测：`python3 tools/test_captcha.py`（输出 `dataset/captcha/eval_report.json` 与 `dataset/captcha/测试报告.md`）。
7. 大模型评估：`python3 tools/eval_accuracy.py`（输出 Top-1 准确率）。
8. 校对逻辑抽测：页面内 `window.__SHUANGJI_PROOFREAD__('你号')` → 建议「你好」，`('今天天气狠好。会议纪耍已发送。')` → 返回 2 条建议；确认不会改写识别原文。
9. 裁决逻辑抽测：加载示例图后确认 `.similar-panel` 与 `.adjudicate-panel` 存在，点击裁决按钮提示「裁决完成…保存为数据集样本」。
10. 重新构建：`python3 tools/build_font_dataset.py && python3 tools/build_common_sentences.py && python3 tools/build_standalone.py`。
11. 打包与交付：`cd .. && rm -f 霜迹文字识别工坊.zip && zip -rq 霜迹文字识别工坊.zip shuangji-ocr-studio -x '*/__pycache__/*' '*.pyc'`，上传 zip 并 `present_files`。

## 运行环境说明
- Node Playwright 位于 `/opt/vm/preinstall/npm-global/lib/node_modules`，运行时加 `NODE_PATH=...`；Chromium 可执行文件 `/usr/local/bin/chromium`，启动参数需含 `--no-sandbox --disable-gpu --allow-file-access-from-files`。
- 当前实测基线（2027-01-01 V35 最终代码）：用户素材 4/4、缩放素材 3/4（PIL 夹具）、离线自检 7/8（长图示例已知弱项）、pageerrors 0；验证码集整串 11/120（9.2%）、单字 176/580（30.3%）；大模型 Top-1 82.70%（237 样本）；943 全量 918/943=97.35%（平均 510ms / 中位 482ms）；独立集字体 284/288、形近字 106/114、变形 139/189。每次结果需写入 `基准测试与评估说明.md`。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`一键启动整合包.py/.sh/.bat` 自动环境检测（缺失依赖自动 pip 安装，`一键环境检测.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `懒人包说明.md`。

## 2026-12-31 诚实基准补充（必读）
- 必须用 `window.__SHUANGJI_BENCH_HONEST__=true` 关闭查表校准；旧查表 100% 不作数。
- 素材清单：`python3 tools/build_bench_manifest.py`（2070 条清单，2068 条有标注；universal 1060 条已全部修复可评测；dataset_root 只评 6 条文字，噪点轨迹标签不计分）。
- 运行：`node tools/run_honest_benchmark.mjs 起 止 reports/honest/shardN.json 端口`；汇总：`python3 tools/summarize_honest_benchmark.py`；报告：`reports/full_benchmark_honest.json`。
- 结果提取只取 `.result-text`，空串即空；换图先确认 `__SJ_BENCH_DEBUG__().id` 改变；每 25 条落盘可续跑；4GB/2 核最多 2 个 Chromium；日志/分片放 `reports/` 不放 `/tmp`。
- 当前基线：2068 条严格 24.18%、归一化 27.37%、字级 40.13%、单字 26.89%；字体 24×7071 平均 Top-1 99.75%。未解决薄弱项：极小带噪图/内置单字/重噪验证码，需同源重训或后端教师，禁止虚报全对。

## 2026-12-31 弱项修复专家 / 模型迭代日志 / 独立模型文件推理（必须同步）
- 每次改模型或识别逻辑，都要在 `模型迭代日志.md` 追加版本与诚实基准真实数字，并同步《基准测试与评估说明.md》《使用说明.md》《踩坑与修复记录.md》与随包 Skills；查表 100% 不算能力。
- 弱项修复专家：`弱项修复专家 · 极小带噪单字（同源特征）`（571 条）与 `弱项修复专家 · 合成字形（同源特征）`（237 条），用前端 `glyphFeatureFromSlice` 同源 400 维特征；旧“内置数据集样本原型”同名组必须删掉防污染。
- 识别逻辑：最长边 ≤80px 的极小图按“小图单字”单格整图（`computeSlices`），`glyphFeatureFromSlice` 的 `_sq` 对 ≤80px 放开宽高比，`rawSquare` 灰度图统一用 rawMask 原图前景取墨；禁止对灰度单字做贴边外框泛洪清理（会把贴边字整字清空），只有彩色卡片白字才剔边界白框。
- 同源特征采集必须等 `__SJ_BENCH_DEBUG__().pid === id` 再取 `feat`，否则读到上一张图；采集时设 `window.__SJ_BENCH_DEBUG_FAST__=true` 跳过模型仲裁加速。
- 脱离前端的通用大模型文件推理：`backend/model_file_engine.py` 直接加载 `model/big_model.json` 或 `web/big_model_data.bin.gz`；后端 POST `/api/model_file_predict`，环境变量 `SHUANGJI_MODEL_FILE` 可配模型文件；详见《独立模型文件推理说明.md》。
- 后台日志写 `reports/logs/`，不要写 `/tmp`（环境重启会清空并杀后台进程）；基准脚本每 25 条落盘可断点续跑。

## 2026-12-31 V5 默认诚实与长句修复
- `isHonestBench()` 默认开启（`config.json → frontend.honestMode` 默认 true），仅显式 `window.__SHUANGJI_BENCH_HONEST__=false` 或 `honestMode=false` 才回退旧查表校准；普通打开也必须诚实回答，不能默认查表。
- 长句修复：`refineLongSentenceText()` 将中文两侧之间的横线 `－—–-` 收回「一」，数字/英文/公式横线不动；默认诚实实测 chat_test=这是一个测试、你/好正确；chat_greeting 图片实际多一个“个”，标注缺字按素材标注不一致记录。

## V6 长文本/水印
- 长图内容切片上限放宽到 80，长句逐字切片；中文标点/横线归一；顶部彩色标题栏剔除、浅色水印低于阈值不参与墨迹；默认诚实模式禁止查表。实测仍有逗号漏切与形近字误判，禁止虚报 100%。


## V9 专家扩展（新增）
- 专家独立按 name 管理：`tools/register_expert.py list/extract/add/merge`，写前备份、只替换同名专家、可 --embed。
- 长文本小字专家重训：`tools/train_small_font_expert.py`；水印专家：`tools/train_watermark_expert.py`（16 张奇形水印 → `model/watermark_expert.json`）。
- 切分投影用强墨迹 strong 过滤浅水印；识别用 rawInk。长句实测序列相似度 90.27%（严格逐位 50/56=89.3%），不夸大。
- 文档同步：《专家模型说明.md》《工具与专家扩展说明.md》《模型迭代日志.md》V9 等。


## V10 严格逐字达标
- 长图扁长横条几何专家把 24px「一」定为「一」；分片专家合并被拆开的同一字窄片（门 8px+16px）。
- 小说长句 56 字严格按位 53/56=94.64%，输出等长，difflib 94.64%；剩余 旧→佃、门→冂、再→甫，已如实记入《模型迭代日志.md》V10。


## V11 补充
- 公开第一章测试：`reports/long_text_bench2`（《剑来》63 字、《三体》56 字）。三体实测 50/56=89.29%；剑来 63 字因基准 6 秒等待超时未出结果，需放宽等待。
- 新增 `tools/train_confusable_expert.py`（实验性形近字多字号增强）；全量追加会抢占原型导致退化，已默认不启用并回退到 V10 模型（长句 53/56=94.64%）。


## V12 基准与弱项
- 公开第一章严格逐字：《剑来》61/63=96.83%、《三体》51/56=91.07%；原小说长句 53/56=94.64%。均默认诚实模式、输出等长。
- 强项：单行印刷体长句+浅灰水印、标点归一、一横几何专家、同字窄片合并；同源808=99.75%、llm_synth=100%。
- 弱项：单字形近混淆（位/伎、持/待、来/夹、四/口、组/咀、常/堂、官/芎、旧/佃、门/冂、再/甫）；多行换行/竖排未支持；装饰字体弱；深色水印会当文字；全量32张长文本基准待重跑。
