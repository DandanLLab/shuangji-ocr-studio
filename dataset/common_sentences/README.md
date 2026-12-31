# 常见句子校对数据集（独立模块）

- 位置：`dataset/common_sentences/`，不与其他数据集混放。
- `dataset.jsonl`：每行一条 `{id,type,topic,text,wrong_variants,...}`。
- 用途：识别结果校对（命中 wrong_variants 时提示标准句子）、常见句快速填框、扩充语料。
- 重新生成：`python3 tools/build_common_sentences.py`，同步生成 `web/builtin_sentences_data.js` 并默认加载到前端独立数据集「常见句子 · 校对数据集（独立）」。
