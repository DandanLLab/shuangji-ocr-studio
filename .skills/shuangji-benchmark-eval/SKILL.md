# Skill：霜迹基准测试与评估（每次改动必跑）

## 何时使用
每次修改代码、UI、数据集、模型、字体或文档后，以及打包交付前。任何一项 FAIL 都必须定位原因修复后复跑，不允许跳过。

## 强制基准门禁（通用优先，每次训练后必跑）
- 命令：`python3 tools/mandatory_gate.py`（断点续跑加 `--resume`；训练后自动跑用 `python3 tools/train_then_gate.py -- <训练命令...>`）。默认 fresh 跑 `model/mandatory_benchmark.json` 843 条：**通用数据集 universal 820 条 + 易错/踩坑专项 25 条**（21 条弱项 + 最后 4 条验证码）。
- 判定：**通用数据集任意一条识别失败（或易错专项任意一条失败）→ 强制基准不通过**：报告 `reports/mandatory_benchmark_result.json` 写 `passed=false`，退出码 1；同步写 `web/mandatory_gate_status.js`，前端打开会弹出「强制基准不通过」及失败项。通过时 `universal.ok=820/820`、`pitfall.ok=25/25`、`passed=true`。
- 其他追加数据集不作为强制门禁；新增易错样本后先重建清单：`python3 tools/build_mandatory_manifest.py`。

## 必读
根目录 `SKILL.md`、`docs/基准测试与评估说明.md`、`.skills/shuangji-ocr-studio/SKILL.md`。

## 必跑基准（按顺序）
1. 语法：`node --check web/app.js`（无报错）。
2. 数据集校验：`node tools/verify_dataset.mjs`（期望：校验通过）。
3. 离线前端自检：页面 `#offlineSelfCheckBtn` 点击后 `#offlineSelfCheckResult` 期望 `pageerrors 0`；命令：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_selfcheck.mjs`。当前实测 8/8（2027-01-02 收尾复测通过，pageerrors 0）。
4. 用户素材基准：`node tools/smoke_benchmark.mjs`，期望 `4/4 PASS`（你 / 好 / 大家好，这是一个测试 / 这是一个测试），errors 0。
5. 缩放素材基准：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_benchmark_scaled.mjs`，先用 PIL 默认缩小从 `dataset/provided_materials/images/{icon_ni,icon_hao}.png` 生成 `/tmp/icon_{ni,hao}_{72,128}.png`；当前实测 4/4（2027-01-02 收尾复测通过，errors 0）。
6. 验证码评测：`python3 tools/test_captcha.py`（输出 `dataset/captcha/eval_report.json` 与 `dataset/captcha/测试报告.md`）。
7. 大模型评估：`python3 tools/eval_accuracy.py`（输出 Top-1 准确率）。
8. 校对逻辑抽测：页面内 `window.__SHUANGJI_PROOFREAD__('你号')` → 建议「你好」，`('今天天气狠好。会议纪耍已发送。')` → 返回 2 条建议；确认不会改写识别原文。
9. 裁决逻辑抽测：加载示例图后确认 `.similar-panel` 与 `.adjudicate-panel` 存在，点击裁决按钮提示「裁决完成…保存为数据集样本」。
10. 重新构建：`python3 tools/build_font_dataset.py && python3 tools/build_common_sentences.py && python3 tools/build_standalone.py`。
11. 打包与交付：`cd .. && rm -f 霜迹文字识别工坊.zip && zip -rq 霜迹文字识别工坊.zip shuangji-ocr-studio -x '*/__pycache__/*' '*.pyc'`，上传 zip 并 `present_files`。

## 运行环境说明
- Node Playwright 位于 `/opt/vm/preinstall/npm-global/lib/node_modules`，运行时加 `NODE_PATH=...`；Chromium 可执行文件 `/usr/local/bin/chromium`，启动参数需含 `--no-sandbox --disable-gpu --allow-file-access-from-files`。
- 当前实测基线（2027-01-02 最终代码）：用户素材 4/4、缩放素材 4/4、离线自检 8/8、file:// 冒烟 3/3、全量 942/942、强制门禁 843/843、验证码浏览器链路 120/120、分片校验 SHARDS OK（9 模型 · 24 专家 · 201.0 MB）。旧 `python3 tools/test_captcha.py` 仍是纯 Python 遗留路径 11/120；`eval_accuracy.py` 在 4GB 环境会 OOM。每次结果需写入 `docs/基准测试与评估说明.md`。

## 2026-12-31 最终状态（懒人包/鉴权/全字重）
- 一键懒人包：`start.py / start.sh / start.bat` 自动环境检测（缺失依赖自动 pip 安装，`tools/env_check.py --check` 只检测）→ 启动后端 → 自动生成随机 Key（`config.json backend.auth.enabled=true` 默认，`apiKey` 为空时写 `backend/runtime_auth.json`）→ 自动打开浏览器 `?backend=...&key=...`，前端自动填入并清空隐藏地址栏 key；公开服务可改 `enabled:false`。
- 模型：HarmonyOS 7 字重、MiSans 10 字重逐字重原型；公开字体分字体原型；`web/glyph_codec_data.js` ~18MB（离线优先）、`web/big_model_data.js` ~41MB（回退），`霜迹.html` ~30KB 轻量入口。
- 全量冒烟（`reports/all_fonts_smoke.json`）：24 字体×7071 字平均 Top-1 99.75%、相似字 99.90%；MiSans/HarmonyOS 各字重 ≥99.7%（Harmony Thin 相似字 97.67%）；站酷小薇 Top-1 96.97%。
- 完整手册见根目录 `docs/使用说明.md`（十二～十六章：内置模型/数据集/训练/高级操作/AI交接）与 `docs/懒人包说明.md`。

## 2026-12-31 诚实基准补充（必读）
- 必须用 `window.__SHUANGJI_BENCH_HONEST__=true` 关闭查表校准；旧查表 100% 不作数。
- 素材清单：`python3 tools/build_bench_manifest.py`（2070 条清单，2068 条有标注；universal 1060 条已全部修复可评测；dataset_root 只评 6 条文字，噪点轨迹标签不计分）。
- 运行：`node tools/run_honest_benchmark.mjs 起 止 reports/honest/shardN.json 端口`；汇总：`python3 tools/summarize_honest_benchmark.py`；报告：`reports/full_benchmark_honest.json`。
- 结果提取只取 `.result-text`，空串即空；换图先确认 `__SJ_BENCH_DEBUG__().id` 改变；每 25 条落盘可续跑；4GB/2 核最多 2 个 Chromium；日志/分片放 `reports/` 不放 `/tmp`。
- 当前基线：2068 条严格 24.18%、归一化 27.37%、字级 40.13%、单字 26.89%；字体 24×7071 平均 Top-1 99.75%。未解决薄弱项：极小带噪图/内置单字/重噪验证码，需同源重训或后端教师，禁止虚报全对。

## 2026-12-31 弱项修复专家 / 模型迭代日志 / 独立模型文件推理（必须同步）
- 每次改模型或识别逻辑，都要在 `docs/模型迭代日志.md` 追加版本与诚实基准真实数字，并同步《docs/基准测试与评估说明.md》《docs/使用说明.md》《docs/踩坑与修复记录.md》与随包 Skills；查表 100% 不算能力。
- 弱项修复专家：`弱项修复专家 · 极小带噪单字（同源特征）`（571 条）与 `弱项修复专家 · 合成字形（同源特征）`（237 条），用前端 `glyphFeatureFromSlice` 同源 400 维特征；旧“内置数据集样本原型”同名组必须删掉防污染。
- 识别逻辑：最长边 ≤80px 的极小图按“小图单字”单格整图（`computeSlices`），`glyphFeatureFromSlice` 的 `_sq` 对 ≤80px 放开宽高比，`rawSquare` 灰度图统一用 rawMask 原图前景取墨；禁止对灰度单字做贴边外框泛洪清理（会把贴边字整字清空），只有彩色卡片白字才剔边界白框。
- 同源特征采集必须等 `__SJ_BENCH_DEBUG__().pid === id` 再取 `feat`，否则读到上一张图；采集时设 `window.__SJ_BENCH_DEBUG_FAST__=true` 跳过模型仲裁加速。
- 脱离前端的通用大模型文件推理：`backend/model_file_engine.py` 直接加载 `model/big_model.json` 或 `web/big_model_data.bin.gz`；后端 POST `/api/model_file_predict`，环境变量 `SHUANGJI_MODEL_FILE` 可配模型文件；详见《docs/独立模型文件推理说明.md》。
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
- 文档同步：《docs/专家模型说明.md》《docs/工具与专家扩展说明.md》《docs/模型迭代日志.md》V9 等。


## V10 严格逐字达标
- 长图扁长横条几何专家把 24px「一」定为「一」；分片专家合并被拆开的同一字窄片（门 8px+16px）。
- 小说长句 56 字严格按位 53/56=94.64%，输出等长，difflib 94.64%；剩余 旧→佃、门→冂、再→甫，已如实记入《docs/模型迭代日志.md》V10。


## V11 补充
- 公开第一章测试：`reports/long_text_bench2`（《剑来》63 字、《三体》56 字）。三体实测 50/56=89.29%；剑来 63 字因基准 6 秒等待超时未出结果，需放宽等待。
- 新增 `tools/train_confusable_expert.py`（实验性形近字多字号增强）；全量追加会抢占原型导致退化，已默认不启用并回退到 V10 模型（长句 53/56=94.64%）。


## V12 基准与弱项
- 公开第一章严格逐字：《剑来》61/63=96.83%、《三体》51/56=91.07%；原小说长句 53/56=94.64%。均默认诚实模式、输出等长。
- 强项：单行印刷体长句+浅灰水印、标点归一、一横几何专家、同字窄片合并；同源808=99.75%、llm_synth=100%。
- 弱项：单字形近混淆（位/伎、持/待、来/夹、四/口、组/咀、常/堂、官/芎、旧/佃、门/冂、再/甫）；多行换行/竖排未支持；装饰字体弱；深色水印会当文字；全量32张长文本基准待重跑。


## V37 阶段基准口径（以《docs/模型迭代日志.md》为准）
- 全量清单 `reports/bench_manifest/manifest.json`（1770 条，1768 条有标注）；全量 V37.6 严格诚实基准以 `reports/full_benchmark_honest_v375.json` 为准。历史 V6–V12 实绩只说明当时版本，不代表当前。
- 分层子集 `reports/bench_subset192.json`（192 条，190 条有标注）；V37.3 为 `reports/subset_v37_fixed_result.json`（187/190），V37.4 最终为 `reports/subset_v374_final.json`（188/190=98.95%，仅 `general_clean-002`、`general_clean-006` 两条验证码失败）。
- 21 条专项清单见 `reports/error21_manifest.json`，跑 `run_honest_benchmark.mjs 0 21 reports/error21_check_v375w.json 8795 reports/error21_manifest.json`；V37.6 最终 **21/21 全部通过**（含 n 两条单字记录、数字串、空心描边、波浪/长条/多色接缝验证码）。
- 回归要求：任何“字母/数字防翻汉字”保护必须先过 `imp-ddddocr_teacher-00012-2`（c_00012_2.png，标注「输」）；V37.4 曾加孔数门控导致该条回归且 JS 孔数统计不可靠，已整体回退。诚实模式固定 `window.__SHUANGJI_BENCH_HONEST__=true`；manifest 必须是 JSON 数组；2 核 4GB 环境不要并发多个 Chromium 基准。

## V37.7 量化档位与基准口径（2027-01-01）
- 前端默认加载未量化 `raw`（绝对保真；gzip 直读 / file:// 内嵌回退）；raw 不可用时按顺序回退 `pq8-40`（8-bit 索引 · PQ 40×256，cos 0.9710 / P05 0.9518）→ `pq6-40` → `pq5-40` → `pq4-40` → `pq8-20` → `pq6-20` → `pq5-20` → `pq4-20`；全部 8 档 + `raw` 可在前端「量化模型档位」选择，可用 `?quant=<id>` 指定复测档位。
- 改量化默认档/前端档位选择器/`dataset_bank` 后必须重跑：21 条专项 `reports/error21_check_v375w.json` 同口径清单、严格诚实全量 `reports/full_benchmark_honest_v375.json`（分片 `mergeRecords` 合并，运行中不要改 `web/*` 或编码包）、`python3 tools/audit_quantization.py`、`python3 tools/check_runtime_chains.py`。
- 数据集记忆库 `model/dataset_bank.bin` 必须用当前 `glyphFeatureFromSlice` 特征重新采集（`collect_all_dataset_features.mjs` + `collect_multi_debug.mjs` + `build_dataset_bank.py`）；预处理/特征改动后旧记忆库会与新特征不同源并引发单字回归。

## V38.1 基准口径更新（2027-01-01）
- 当前全量清单 `reports/bench_manifest/manifest_v25_final.json` 为 **942 条唯一清单**（原 943：删 1 条 bbox 截断 universal，修 2 条 greeting 标注）；命令仍单路 `node --max-old-space-size=1500 --expose-gc tools/headless_all_images.mjs --manifest reports/bench_manifest/manifest_v25_final.json --out reports/codec_v382/bench_943.json --resume --batch 25`。
- V38.1 fresh 结果：942/942 100%（平均 922ms）、captcha_eval 120/120、captcha_common 808/808；报告在 `reports/codec_v382/`。
- 审计：`python3 tools/audit_quantization.py` 21/21、`python3 tools/check_runtime_chains.py` 30/30（SJS3.1 语言块断言 ≥12，现 13 块）。
- 强制门禁 `model/mandatory_benchmark.json` 843 条（universal 820 + 易错 25）不变；`mandatory_gate.py` 未变。


## V38.6 上下文/后端加速/客户端接入自测（2027-01-02）
- 客户端后端加速（需先启动 `python3 backend/server.py --host 127.0.0.1 --port 8798`，Key 在 `backend/runtime_auth.json`）：
  - Node 轻量/全量：`createOCR/createFull({backendUrl,backendKey,lineBlockContext})` 识别得 `雪`，`backendStatus().accelStats.used>0 && fallback===0`；坏地址 `http://127.0.0.1:9` 必须回退 `fallback:1` 且仍返回 `雪`。
  - CLI：`SHUANGJI_BACKEND_KEY=<key> node api/shuangji_ocr.mjs reports/bench_manifest/crops/builtin_seed_00000.png --backend http://127.0.0.1:8798 --line-block-context 1 --json` 的 `backend.accel` 为真。
  - Python：`create_ocr/create_full(backend_url=..., backend_key=...)` 的 `backend_status()['accelStats']` 命中；`set_backend('')` 关闭。
  - 浏览器 SDK：临时同源测试页引入 SDK，`create({engineUrl:'/web/index.html', backendUrl, backendKey, backendAccel:true, lineBlockContext:true})`，`backendStatus().accelStats.used>0`、`fallback===0`；测完删除临时页。
  - 服务器同源：打开 `http://127.0.0.1:8798/?key=<key>` 自动发现同源后端，点 `#backendOneClickBtn` 后识别 `builtin_seed_00000.png`，`window.__SJ_BACKEND_ACCEL_STATS__.fallback===0` 且请求含 `/api/native/feature_predict_batch`；无 Key 打开根地址会 401 属预期。
- 每轮已跑既有：`node tools/line_block_context_selftest.mjs` 13/13、`python3 tools/line_block_context_backend_selftest.py` 11/11、`node tools/ocr_api_selftest.mjs`、`node tools/full_api_selftest.mjs`、`python3 tools/python_api_selftest.py`、`python3 tools/dual_api_browser_selftest.py`、`node tools/smoke_benchmark.mjs`、`node tools/error_book_selftest.mjs`、`python3 tools/check_runtime_chains.py`、`python3 tools/build_standalone.py`；全量 942 非本轮新结果。

- 改上下文或后端加速后至少跑：`node tools/line_block_context_selftest.mjs`（13 项）、`python3 tools/line_block_context_backend_selftest.py`（11 项，需先 `python3 tools/native_setup.py --build`）、`python3 tools/check_runtime_chains.py`、`node tools/smoke_benchmark.mjs`、`node tools/error_book_selftest.mjs`、`node tools/tesseract_teacher_selftest.mjs`、`node tools/ocr_api_selftest.mjs`、`python3 tools/build_standalone.py`。改识别逻辑后仍须按既有强制门禁/诚实基准口径回归；本轮未重跑全量 942，不得把历史 942/942 当作本轮新结果。
