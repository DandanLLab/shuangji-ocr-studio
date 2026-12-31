# Skill：霜迹高清字体×笔画对齐基准（32×32 骨架记忆）

## 何时使用
- 需要把字体文件转成笔画/骨架文件、扩充字体家族、按 Unicode 码点做高清笔画对齐锚点。
- 修改 `tools/build_font_stroke_align_hd.py`、`web/font_align_hd.js`、`web/font_align_hd_data.js`、`model/font_stroke_align_hd.bin.gz` 或把高清笔画对齐接入精排锚点时，先读本 Skill。

## 资产与格式
- 原始位图：`model/font_stroke_align_hd.bin`（32×32 骨架，1024 bit = 128 Byte / 字 × 12 字体家族 × 7165 码点）。
- 压缩件：`model/font_stroke_align_hd.bin.gz`，前端资源 `web/font_align_hd_data.js`（gzip+base64 懒解码，`DecompressionStream('gzip')`）。
- 运行时：`web/font_align_hd.js` → `window.__SJ_FONT_ALIGN_HD__.decode()` / `.detail(model, ch, mask32)`；`mask32` 由 `glyphFeatureFromSlice(slice, m, 'skeleton_hd')` 生成。
- 报告：`reports/font_align_hd_report.json`（分辨率、各字体覆盖、原始/压缩字节、压缩比）。
- 位序：`charset` 为去重后的 `big_model.json` 字符表；`codepoints` 为同序 Unicode 码点数组，`Map(codepoint → index)` 查表；第 `f` 个字体家族、第 `ci` 个字的掩码偏移 = `(f * C + ci) * 128`；像素 `(x,y)` 位于字节 `i>>3` 的 `1<<(i&7)`，`i=y*32+x`。
- 12 个字体家族：harmonyos、notosans、notoserif、ukai、misans、lxgw、smiley、zcool、wqyzenhei、droidsans、uming、gkai（全部来自随包/系统开源字体；Source Han 系统文件为 0 字节，已剔除）。

## 构建口径（必须一致）
1. 160×160 画布、字号 110 渲染字符，裁 bbox。
2. 等比缩放到 64×64 高分辨率网格内区 52×52（32 格制内区 26 格、外边距 3 格，与 20 格制 16/2 同一 80% 占比），LANCZOS 缩放、阈值 >20。
3. 64×64 Zhang-Suen 细化 → 骨架质心平移到 (31.5,31.5) → 2×2 any 合并为 32×32。
4. 只用 CJK（U+3400–U+9FFF、U+F900+）和 ASCII 字母数字，其余填 0；空掩码不计覆盖。
5. 改采样/细化口径必须重跑 `python3 tools/build_font_stroke_align_hd.py`，并同步 `web/font_align_hd_data.js` 与报告。

## 锚点使用约束
- 对齐分 = `0.55 × chamfer(sigma=2.4) + 0.45 × 1格容差F1`，跨 12 家族取最高。
- 仅作精排锚点/诊断：形近字（己/已、未/末、土/士）在低分辨率下差距极小，禁止低于 0.06 分差或未经 font/similar 双基准验证就强覆盖。
- 诚实基准：`window.__SHUANGJI_BENCH_HONEST__=true`；改识别逻辑后必须跑 font 288、similar 114、deform 189、943 全量并追加 `模型迭代日志.md`。
- 文件体积：前后端交付前确认 `font_align_hd_data.js` 为 gzip+base64（约 2–4MB 级），不要把 10MB 原始二进制直接内联进 `霜迹.html`。

## V35 运行时接入（已启用）
- `霜迹.html` 与 `web/index.html` 在 `app.js` 前引入 `font_align_hd_data.js`、`font_align_hd.js`；`font_align_hd.js` 加载后自动 `decode()`，解码完成挂到 `window.__SJ_FONT_ALIGN_HD_OBJ__`，失败不影响基础识别。
- 精排 `scoreFeatureAgainstModel(q,m,outScores,slice)` 触发时只提取一次 `skeleton_hd`（64×64 细化→32×32），对 Top-8 精排候选逐一调用 `detail(model, ch, mask)`（全 12 家族；可选第 4 参数 `topK` 做行/列投影预筛）；`detail` 为单遍距离循环 + 距离权重查表 + 1.05 格盒式容差 F1，兼容旧打分口径。
- 高清门控：候选间最高/次高 HD 分差 `hdGap = maxHdTop - maxHdSecond`，仅当 `hdGap ≥ refineHdMinGap`（默认 0.05）才把 `hdSim * refineHdWeight`（默认 0.20）加入精排；形近字分差过小时完全不加，避免把 人/入、己/巳 等小分差带偏。
- 越级救援：原始 Top-8 之外的候选（`refineHdRescueTopN`，默认 20）若 `hdSim ≥ 0.94` 且高出 Top-8 最高 HD `≥ 0.08`（`refineHdRescueMargin`）且 raw ≥ top1×0.55，则直接采纳并记 `__SJ_LAST_REFINE_DEBUG__.hdRescue`。
- 高置信保护：`hdStrong =（越级救援命中）或（门控通过且最终候选 hdSim ≥ 0.90、领先次高 ≥ 0.08）`；`hdStrong` 从 `topCharOfModel` → `bestGlyphModelMatch` → `applyContextPrior`，命中时跳过弱项字对/语言先验覆盖，防止把 HD 已纠正的 清、密、证 等再翻回去。
- 调试：`__SJ_LAST_REFINE_DEBUG__` 的每个候选含 `raw/rawBest/cc/iou/edgeCos/strokeSim/hdSim/hdWeight/hdGap/hdGapOk/refined`，另有 `hdRescue`；`__SJ_LAST_CTX_DEBUG__` 记录上下文先验入口 c0 与是否跳过。
- 当前基准结果与回归详见 `模型迭代日志.md` 的 V35 段；调参时先重跑 `reports/hd_mix_manifest.json`（12 难例+4 形近字）快速冒烟，再跑全量 font 288 / similar 114。

## V35 高清笔画码表 SJS3（已启用）
- `tools/build_stroke_codex.py` 由 SJS2 升级为 SJS3：笔画中线做 RDP eps=3.0、每笔最多 16 点、8bit 坐标（0..255，grid 256）、最多 255 笔；magic `SJS3`，header `version 3.0 / bit_depth 8 / rdp_eps 3.0 / max_points_per_stroke 16`；块体结构仍为 `ns, np, x, y...`（每坐标 1 字节，与 SJS2 相同）。
- 产物：`model/stroke_codex.bin` 2,665,668 B（V33 SJS2 为 2,045,076 B）、`web/stroke_codex_data.js` 3,554,347 字符；11 种书写系统、25,085 条字条；报告 `reports/stroke_codex_v3_report.json`；`web/stroke_codex.js` v3 兼容 SJS1/SJS2/SJS3，`version` 暴露 `'3.0'`；`node tools/check_stroke_langs.mjs` 11/11 通过（代表字解码、笔画数、20×20 渲染、自相似度）。
- 源数据下载与许可仍由 `ensure_sources()` 与 `model/stroke_codex_sources.json` 管理；`ensure_sources()` 会下载 MakeMeAHanzi、AnimCJK 5 套、Youyin 63 分块到 `/tmp`，环境清理后需重新下载。

## V35 字体字形 ↔ 高清笔画库耦合修复（FSC1，已启用）
- 构建：`python3 tools/couple_font_stroke.py` 读取 SJS3 码表与 `model/font_stroke_align_hd.bin`，把每个码点笔画渲染为 32×32 骨架（26/32 内区、质心对齐），与 12 字体家族字体骨架做 ±1 格容差双向 F1；每字 14 字节记录：12 个家族分（u8）+ 最佳家族索引 + flags（bit0 修复回退、bit1 有笔画码表、bit2 有字体字形）；修复阈值 `REPAIR_THR=45`（0..255）。
- 产物：`model/font_stroke_coupling.bin`（121,856 B，magic `FSC1`）、`web/font_stroke_coupling_data.js`（gzip 93,914 B / 125,501 字符）、`reports/font_stroke_coupling_report.json`；7165 码点中 7041 有 SJS3 笔画、124 缺失；80 缺笔画且有字体字形的条目回退字体字形修复；平均最佳对齐 F1 0.9252、中位 0.9776；44 字既无笔画也无字体字形，标记无锚点。
- 运行时：`web/font_stroke_coupling.js` → `window.__SJ_FONT_CODEX_COUPLING__`，提供 `decode()`、`get(ch)`（返回 12 家族分、最佳家族、repaired/hasCodex/fontAvailable）、`chooseMask(ch, alignModel, codexModel[, lang])`（优先 SJS3 笔画渲染 32×32；修复项返回耦合字体字形 1024-bit 掩码，source=`font`）、`stats()`；`霜迹.html` 与 `web/index.html` 在 `font_align_hd.js` 后引入 `font_stroke_coupling_data.js`、`font_stroke_coupling.js`，加载后自动 `decode()`。
- 修改顺序：改字体或码表后依次跑 `build_stroke_codex.py` →（字体有变则）`build_font_stroke_align_hd.py` → `couple_font_stroke.py` → `check_stroke_langs.mjs` 与 `smoke_file_protocol.mjs`（file:// 断言 strokeVersion=3.0、coupling 解码、`chooseMask('雪')` 返回 `codex`），再跑 font 288 / similar 114 / deform 189 / 943 全量。
- 当前基准：SJS3 + 耦合版 font 284/288=98.61%、similar 106/114=92.98%、deform 139/189=73.54%（SJS2 为 140/189；SJS3 仅 deform-0011 花→箅 一条翻转，V34 为 136/189）；详见 `模型迭代日志.md` V35。
