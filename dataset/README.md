# 数据集目录说明（全部默认自动加载）

## 分类
- 长图切片（long_slice）：`builtin_seed/`、`dataset.json(l)`，横向长图连续切片与文字答案。
- 单字字形（glyph_text）：`imported_ddddocr_teacher/`、`imported_llm_synth/`、`text_samples.jsonl`，单字字形样本。
- 整图/验证码（captcha_whole）：`captcha/`，120 条验证码整图 + 答案；内置校准表仅在显式关闭诚实模式时生效，默认诚实模式不查表，真实端到端结果见 `reports/全维度实测报告_V35.md`。
- 噪点与去噪轨迹（noise_trajectory）：`noise.jsonl`、`noise_trajectories.jsonl`，以及合并后的通用噪点数据集 `ds-universal-noise`。
- 通用合并（universal）：`universal/`，前端运行时把所有内置+导入数据集合并为 `ds-universal` 并设为当前。
- 字库训练语料（font_corpus）：`glyph_sets/`、`fonts_harmonyos/`，训练用不内嵌。
- 大模型辅助（llm_assist）：`llm_templates/`、`llm_generated/`。

## 通用噪点数据集
`ds-universal-noise`「通用噪点数据集（全部合并）」由 `tools/merge_universal_noise.py` 把各数据集噪点样本（长图 8 条 + 方形 4 条）与 `noise_trajectories.jsonl` 轨迹块（长图 8 块 + 方形 4 块）合并去重生成，共 12 条噪点样本、2 张底图；默认随内置数据集加载，大模型噪点识别时与内置噪点原型一起按相似度匹配。一般无需手动操作；单独在前端打开该数据集时会显示合并后的全部噪点样本。

## 噪点配置速查
- 二值化阈值 128，自动判别黑底白字/蓝底白字/白底黑字，自动剔除贴边大外框。
- 最大噪点面积 70px；噪点相似度阈值 0.62；轨迹只跟踪面积 ≥ max(5, 18% 最大面积) 的雪花团。
- 靠近大字笔画的候选默认保护为偏旁点画，不按孤立小噪点误删；仅记忆/模型/重复轨迹匹配时清除。
- 去噪后按孤立残余噪点统计密度分级：纯文字无噪点 / 少量残余 / 中等残余 / 噪点较多。

## 校验与重打包
- 校验：`node tools/verify_dataset.mjs dataset/captcha`
- 合并通用噪点数据集：`python3 tools/merge_universal_noise.py`
- 构建单文件：`python3 tools/build_standalone.py`
