# Skill：霜迹基准测试与评估（每次改动必跑）

## 何时使用

每次修改代码、UI、数据集、模型、字体或文档后，以及打包交付前。任何一项 FAIL 必须定位根因修复后复跑，不允许跳过。

## 强制基准门禁（每次训练/改模型后必跑）

- **命令**：`python3 tools/mandatory_gate.py`（断点续跑加 `--resume`；训练后自动跑用 `python3 tools/train_then_gate.py -- <训练命令...>`）。fresh 跑 `model/mandatory_benchmark.json` 843 条：通用数据集 universal 820 条 + 易错/踩坑专项 25 条（21 条弱项 + 最后 4 条验证码）。
- **判定**：通用或易错专项任意一条识别失败 → 不通过：`reports/mandatory_benchmark_result.json` 写 `passed=false`，退出码 1；同时写 `web/mandatory_gate_status.js`，前端打开会弹窗。通过标准：`universal.ok=820/820`、`pitfall.ok=25/25`、`passed=true`。
- 其他追加数据集不作为强制门禁；新增易错样本后先重建清单：`python3 tools/build_mandatory_manifest.py`。

## 必跑自检（按需组合）

1. 语法：`node --check web/app.js` 无报错。
2. 数据集校验：`node tools/verify_dataset.mjs` 校验通过。
3. 离线前端自检：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_selfcheck.mjs`，期望 8/8、pageErrors 0（页面等价入口 `#offlineSelfCheckBtn`）。
4. 用户素材基准：`node tools/smoke_benchmark.mjs`，期望 4/4 PASS（errors 0）。
5. 缩放素材基准：`NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules node tools/smoke_benchmark_scaled.mjs`，期望 4/4（先用 PIL 生成 `/tmp/icon_{ni,hao}_{72,128}.png`）。
6. 静态审计：`python3 tools/check_runtime_chains.py`（30/30）、`python3 tools/audit_quantization.py`（21/21）；`python3 tools/verify_model_shards.py` 输出 `SHARDS OK`。
7. 识别逻辑/规则改动：按需跑全量 942（`tools/headless_all_images.mjs --manifest reports/bench_manifest/manifest_v25_final.json --resume --batch 25`）、独立泛化抽检、校对与裁决页面抽测；每次结果同步到 `docs/基准测试与评估说明.md` 与 `docs/模型迭代日志.md`。
8. 构建：`python3 tools/build_font_dataset.py && python3 tools/build_common_sentences.py && python3 tools/build_standalone.py`；改 `config.json` 时先 `python3 tools/sync_config.py`。
9. 打包：仅当用户要求交付 zip 时执行 `zip -rq 霜迹文字识别工坊.zip shuangji-ocr-studio -x '*/__pycache__/*' '*.pyc'`。

## 改 API / 后端 / 客户端后的附加自测

- API/包：`node tools/ocr_api_selftest.mjs`、`node tools/full_api_selftest.mjs`、`python3 tools/python_api_selftest.py`、`python3 tools/dual_api_browser_selftest.py`。
- 教师/错题本：`node tools/tesseract_teacher_selftest.mjs`（8 项）、`node tools/error_book_selftest.mjs`（11 项）。
- 上下文/后端加速：先 `python3 tools/native_setup.py --build`（需要时），启动临时后端 `python3 backend/server.py --host 127.0.0.1 --port 8798`（Key 从 `backend/runtime_auth.json` 读，勿外泄），再跑 `node tools/line_block_context_selftest.mjs`（13 项）、`python3 tools/line_block_context_backend_selftest.py`（11 项）、`node tools/smoke_benchmark.mjs`；Node/CLI/Python/浏览器 SDK 后端加速需验证 `used>0 && fallback===0`，坏地址必须回退 `fallback:1` 且仍返回正确结果；测完停止临时后端、删除临时测试页。
- 上下文或后端加速的改动未重跑全量 942 时，不得把历史 942/942 当成该轮新结果。

## 运行环境

- Node Playwright 在 `/opt/vm/preinstall/npm-global/lib/node_modules`，运行时加 `NODE_PATH=...`；Chromium 在 `/usr/local/bin/chromium`，启动参数含 `--no-sandbox --disable-gpu --allow-file-access-from-files`。
- 4GB/2 核环境不要并发多个 Chromium/全量基准，单路 `--resume --batch 25` 续跑；日志/分片写 `reports/`，不写 `/tmp`（重启会清）。
- 旧 `python3 tools/test_captcha.py` 为纯 Python 遗留路径（11/120），`tools/eval_accuracy.py` 在 4GB 环境会 OOM；两者不作为当前浏览器主链路成绩。

## 诚实口径红线

- 必须用 `window.__SHUANGJI_BENCH_HONEST__=true`（默认即 true）关闭查表校准；旧查表 100% 不作数。
- 部分全量样本与训练同源（记忆库/专家训练见过），不能当作未见样本泛化率；原生 raw 打分与纯前端分数不等价，不虚报改字收益。
- 任何未跑完、未验证或未通过的数字不得写成已达标；模型/规则每次变更都要把真实版本与实测追加进 `docs/模型迭代日志.md`，并同步更新 `docs/基准测试与评估说明.md`、相关说明与 Skills。
- 数据集记忆库 `model/dataset_bank.bin` 必须按当前 `glyphFeatureFromSlice` 特征重采重建，否则旧记忆库制造假回归。
