# Skill：霜迹高清字体×笔画对齐（32×32 骨架 / SJS3 笔画 / FSC1 耦合 / 手绘补全）

## 何时使用

把字体转成骨架/笔画资产、扩充字体家族、调整精排 HD 锚点或笔画码表时；修改 `tools/build_font_stroke_align_hd.py`、`web/font_align_hd.js`、`web/font_align_hd_data.js`、`web/stroke_codex*.js`、`web/font_stroke_coupling*.js` 前先读本 Skill。

## 当前资产与格式

- **高清字体对齐**：`model/font_stroke_align_hd.bin(.gz)` + `web/font_align_hd_data.js` + `web/font_align_hd.js`；32×32 骨架 1024 bit（128 B/字）× 28 字体家族 × 7165 码点。家族：harmonyos、notosans、notoserif、ukai、misans、lxgw、smiley、zcool、wqyzenhei、droidsans、uming、gkai + harmonyos_thin/light/medium/semibold/bold/black + notosans_bold + misans_thin/extralight/light/normal/medium/semibold/demibold/bold/heavy。
- **SJS3.1 笔画码表**：`model/stroke_codex.bin`（16,701,981 B）+ `web/stroke_codex_data.js`（22,269,436 chars）；13 个语言块、79,910 条字条、去重 69,707 字符；`font-ext` 54,700 条兜底；69,427 全字表与全部数据集标签 100% 覆盖；`web/stroke_codex.js` v3 兼容 SJS1/SJS2/SJS3。
- **FSC1 字体↔笔画耦合**：`model/font_stroke_coupling.bin`（236,768 B）+ `web/font_stroke_coupling_data.js` + `web/font_stroke_coupling.js`（`window.__SJ_FONT_CODEX_COUPLING__` 的 `get/chooseMask/stats`）；每字 `F+2` 字节（28 家族分 + 最佳家族 + flags），平均最佳 F1 0.9257；80 缺笔画字回退字体锚点，124 字无 SJS3 笔画。
- **FST1/FBP1 轨迹与笔锋**：`model/font_stroke_trajectories.bin.gz`、`model/font_brush_profiles.bin`（28 家族×7165 字，每字 20 B）。
- **独立手绘参考包**（不改 `big_model.json` 权重）：错误字集自绘笔锋 `model/experts/error_brush_specialist.json`（69 字、203 笔）+ `web/error_brush_specialist_data.js`；缺失 124 字符手绘笔画 `model/experts/handdrawn_missing_stroke_expert.json` + `web/handdrawn_stroke_data.js`（`window.__SJ_HANDDRAWN_STROKE__`）。

## 构建口径

1. **字体对齐**：160×160 画布、110px 渲染、裁 bbox；等比缩到 64×64 内区 52×52（外边距 3 格，与 20 格制 16/2 同 80% 占比），LANCZOS、阈值 >20；64×64 Zhang-Suen 细化 → 骨架质心平移到 (31.5,31.5) → 2×2 any 合并 32×32；像素 `(x,y)` 位于字节 `i>>3` 的 `1<<(i&7)`，`i=y*32+x`。
2. **笔画码表**：按书写系统存笔画中线；RDP 压缩、步长≤22/1024、每笔≤32 点、8bit 坐标、最多 255 笔；补齐脚本 `tools/fill_missing_strokes.py`、`tools/patch_latin_strokes.py`，来源/许可见 `model/stroke_codex_sources.json`。
3. **耦合**：`python3 tools/couple_font_stroke.py` 用 SJS3 渲染 32×32 骨架与 28 家族骨架做 ±1 格 F1，阈值 `REPAIR_THR=45`。
4. 改采样/细化/码表口径必须重跑对应脚本并同步 `web/` 数据与报告；不要改前端脚本去适配旧数据。

## 锚点使用约束

- HD 对齐分 = `0.55 × chamfer(sigma=2.4) + 0.45 × 1格容差F1`，跨 28 家族取最高。
- 仅作精排锚点/诊断：形近字（己/已、未/末、土/士）低分辨率差距极小，禁止低于 0.06 分差或未经 font/similar 双基准验证就强覆盖。
- 精排门控：`hdGap ≥ refineHdMinGap`（默认 0.05）才加 `hdSim * refineHdWeight`（默认 0.20）；Top-8 之外候选 HD≥0.94 且领先 Top-8 最高 ≥0.08 且 raw ≥ top1×0.55 才越级救援；`hdStrong`（越级救援命中，或门控通过且最终 `hdSim≥0.90`、领先 ≥0.08）命中时跳过弱项/语言先验覆盖。
- 调试：`__SJ_LAST_REFINE_DEBUG__` 含 `raw/rawBest/cc/iou/edgeCos/strokeSim/hdSim/hdWeight/hdGap/hdGapOk/refined/hdRescue`；`__SJ_LAST_CTX_DEBUG__` 记录上下文入口。
- 离线优先：`web/font_align_hd.js` 加载后自动 `decode()` 挂到 `window.__SJ_FONT_ALIGN_HD_OBJ__`，失败不影响基础识别；字体数据脚本懒加载，不内联进 `霜迹.html`。

## 修改顺序与验收

```bash
python3 tools/build_font_stroke_align_hd.py      # 字体有变
python3 tools/build_stroke_codex.py               # 码表有变
python3 tools/couple_font_stroke.py
node tools/check_stroke_langs.mjs
node tools/smoke_file_protocol.mjs
# 再跑 font 288 / similar 114 / deform 189 与强制门禁
```

- 诚实基准 `window.__SHUANGJI_BENCH_HONEST__=true`；改识别逻辑后按 `基准测试与评估说明.md` 跑回归并追加 `docs/模型迭代日志.md`。
- 当前基准：font 284/288 = 98.61%、similar 106/114 = 92.98%、deform 139/189 = 73.54%；历史明细见 `docs/模型迭代日志.md`。
