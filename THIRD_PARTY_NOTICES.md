# 第三方数据、字体与开源项目声明

霜迹本体的前端、后端、训练与基准脚本以 MIT License 开源（见 `LICENSE`）。下列上游素材/项目**不改变其原有许可**，分发或再发布时请保留各自声明；详细来源 URL 与用途见 `model/stroke_codex_sources.json`、`docs/开源项目与模型转换.md` 与 `字体数据集制作说明.md`。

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

## 合成数据与基准

`dataset/`、`reports/` 下的合成验证码、字体基准、变形基准、形近字基准由本项目脚本生成，可按 `基准测试与评估说明.md` 复现；已包含的第三方素材在 `dataset/datasets_index.json` 与各目录 README 中标注来源。

## 免责声明

本项目按“现状”提供，不附带任何明示或暗示担保；使用者应确保其输入图片、字体与训练数据拥有合法授权，并自行承担合规责任。
