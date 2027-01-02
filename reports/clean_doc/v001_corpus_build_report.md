# 干净文档语料 v001 生成报告

- 日期：2027-01-02
- 范围：只生成并锁定语料，尚未跑 OCR 基线评测，不含识别准确率数字。
- 输出目录：`dataset/clean_doc_corpus/v001/`
- 来源：`dataset/clean_doc_corpus/sources/manifest.json`
- 总清单：`dataset/clean_doc_corpus/v001/manifest.json`

## 来源

| id | 书名 | 公版域 | train 章回 | eval 章回 | 段落 train/eval | 字数 train/eval |
|---|---|---|---|---:|---:|
| xiyouji | 西游记 | 明·吴承恩 | 第一回 | 第二回 | 59 / 43 | 6,862 / 7,008 |
| shuihu | 水浒传 | 明·施耐庵 | 第一回 | 第二回 | 31 / 57 | 5,654 / 13,718 |
| sanguo | 三国演义 | 明·罗贯中 | 第一回 | 第二回 | 34 / 28 | 4,672 / 5,730 |
| honglou | 红楼梦 | 清·曹雪芹 | 第一回 | 第二回 | 38 / 15 | 6,711 / 5,636 |
| daodejing | 道德经 | 春秋·老子 | 第 1–40 章 | 第 41–81 章 | 40 / 41 | 3,240 / 3,130 |
| zibian | 自写补充句子 | 项目原创 | 备用 | 备用 | 11 / 11 | 828 / 797 |

- 公版文本取自固定 commit 的公开仓库并清洗；`zibian.txt` 只作为后续补充，`use_in_v001=false`。
- 文本按章回隔离：train 与 eval 段落区间不重叠。

## v001 生成统计

- 版式：1240×1754，白底黑字，单栏横排，左对齐；首行缩进 2 字；页边距 6%–11%；行距 1.4–1.8；每行 14–32 字。
- 组合：5 部书 × 4 字体（Noto Serif CJK SC、Noto Sans CJK SC、LXGW WenKai、MiSans）× 24/32px。
- train：40 页，800 行，22,253 字；eval：40 页，806 行，23,207 字。
- eval 已锁定，不参与训练；train/eval 页面文本 hash 零重合。
- 行带自检：80/80 页通过（图像水平投影行带数与标签行框一致，行框逐行命中）。
- 标签字段：`page_id, split, source_id, font, font_size, line_height, margin, page_size, lines[{bbox,text,indent_em,line_box,chars[{ch,bbox,cell}]}]`。

## 复现

```bash
python3 tools/fetch_clean_doc_sources.py
python3 tools/build_clean_doc_corpus.py
```

- `dataset/**/*.png` 默认不入库；已生成的页图保留在本地工作区。
- v001 评测集页面图（40 张）作为固定评测集入库，标签与 manifest 一并入库。
