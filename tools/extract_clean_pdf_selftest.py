#!/usr/bin/env python3
"""干净 PDF 提取器自检：合成带嵌入字体文本页、纯图片页、不可见 OCR 文本层图片页，
验证 text/image/empty 分流、字体抽取、图片帧渲染、无头拆行与逐行裁图。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import pymupdf as fitz  # type: ignore
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import extract_clean_pdf as ep  # noqa: E402

CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    str(ROOT / "dataset/fonts/public_extra/LXGWWenKai-Regular.ttf"),
    str(ROOT / "dataset/fonts/public_extra/MiSans-Regular.ttf"),
]


def find_cjk_font() -> str | None:
    for p in CJK_FONT_CANDIDATES:
        if Path(p).exists():
            return p
    return None


def make_text_pdf(path: Path, font_path: str | None) -> list[str]:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    lines = ["满纸荒唐言，一把辛酸泪。", "都云作者痴，谁解其中味？"]
    if font_path:
        for i, line in enumerate(lines):
            page.insert_text((72, 100 + i * 42), line, fontname="cleanfont", fontfile=font_path, fontsize=24)
    else:
        lines = ["Clean PDF text layer line one.", "Second clean line for extraction."]
        for i, line in enumerate(lines):
            page.insert_text((72, 100 + i * 30), line, fontname="helv", fontsize=16)
    doc.save(str(path), deflate=True)
    doc.close()
    return lines


def make_clean_page_image(path: Path, font_path: str | None) -> list[str]:
    w, h = 900, 1200
    im = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(im)
    lines = ["满纸荒唐言，一把辛酸泪。", "都云作者痴，谁解其中味？", "说到辛酸处，荒唐愈可悲。"]
    if font_path:
        font = ImageFont.truetype(font_path, 36)
    else:
        font = ImageFont.load_default()
        lines = ["Clean image PDF line one.", "Second clean image PDF line.", "Third clean image PDF line."]
    for i, line in enumerate(lines):
        draw.text((70, 110 + i * 72), line, fill="black", font=font)
    im.save(path)
    return lines


def make_image_pdf(path: Path, img_path: Path):
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_image(fitz.Rect(0, 0, 595, 842), filename=str(img_path))
    doc.new_page(width=595, height=842)  # 空白页 -> empty
    # 不可见 OCR 文本层 + 图片：应按图片页处理，且记录不可见字符数
    p3 = doc.new_page(width=595, height=842)
    p3.insert_image(fitz.Rect(0, 0, 595, 842), filename=str(img_path))
    p3.insert_text((72, 90), "hidden ocr layer text", fontname="helv", fontsize=12, render_mode=3)
    doc.save(str(path), deflate=True)
    doc.close()


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sj_clean_pdf_selftest_"))
    try:
        font_path = find_cjk_font()
        text_pdf = tmp / "text_with_font.pdf"
        lines = make_text_pdf(text_pdf, font_path)
        out_text = tmp / "out_text"
        man = ep.extract_pdf(text_pdf, out_text, mode="auto", dpi=120, min_text_chars=8)
        check(man["stats"]["text_pages"] == 1, f"文本页分流失败：{man['stats']}")
        check(man["stats"]["image_pages"] == 0, "文本页不应判成图片页")
        check(man["stats"]["lines"] == 2, f"行数不对：{man['stats']['lines']}")
        check(man["stats"]["chars"] >= 20, f"字符数不对：{man['stats']['chars']}")
        if font_path:
            check("满纸荒唐言" in "".join(json.loads((out_text / man["pages"][0]["json"]).read_text("utf-8"))["lines"][0]["text"]), "文本提取内容不对")
            check(man["stats"]["font_files"] >= 1, "嵌入字体未抽取")
            font_rec = [f for f in man["fonts"] if f.get("embedded")][0]
            check((out_text / font_rec["file"]).exists() and (out_text / font_rec["file"]).stat().st_size > 0, "字体文件不存在")
            pg = json.loads((out_text / man["pages"][0]["json"]).read_text("utf-8"))
            ch0 = pg["lines"][0]["chars"][0]
            check(isinstance(ch0.get("bbox"), list) and ch0.get("cell") and ch0.get("font"), "逐字字段不完整")
            check(ch0.get("embedded") is True and ch0.get("font_ref"), "逐字未关联嵌入字体")
        else:
            check(man["stats"]["lines"] == 2 and "Clean PDF text" in json.loads((out_text / man["pages"][0]["json"]).read_text("utf-8"))["text"], "无 CJK 字体时文本提取失败")

        img_path = tmp / "clean_page.png"
        make_clean_page_image(img_path, font_path)
        image_pdf = tmp / "image_only.pdf"
        make_image_pdf(image_pdf, img_path)
        out_img = tmp / "out_img"
        man2 = ep.extract_pdf(image_pdf, out_img, mode="auto", dpi=120, min_text_chars=8, do_layout=True, layout_pad=6)
        st = man2["stats"]
        check(st["image_pages"] == 2 and st["empty_pages"] == 1, f"图片/空白分流不对：{st}")
        check(st["text_pages"] == 0 and st["frames"] == 2, f"帧数不对：{st}")
        check(len(man2["frames"]) == 2, "frames 数量不对")
        for rec in man2["frames"]:
            check(rec.get("needs_ocr") is True, "图片页 needs_ocr 应为 true")
            check((out_img / rec["image"]).exists(), "图片页渲染 PNG 缺失")
            pg = json.loads((out_img / rec["json"]).read_text("utf-8"))
            check(pg["mode"] == "image" and pg["image_size"][0] > 0, "图片页 JSON 结构不对")
            rows = pg.get("layout_lines") or []
            check(len(rows) == 3, f"图片页应拆出 3 行，实际 {len(rows)}：{rec['page_id']}")
            check(pg.get("layout", {}).get("split_lines") is True, "layout 未标记已裁行")
            for ln in rows:
                check((out_img / ln["image"]).exists(), "逐行裁图缺失")
                check(len(ln.get("cells") or []) >= 8, "逐字切片过少")
            check(rec.get("layout", {}).get("rows") == 3, "manifest 未回写图片页行数")
        # 第三页有不可见文本层，但仍应是图片页并记录 invisible_chars
        third = [p for p in man2["pages"] if p["page"] == 3][0]
        pg3 = json.loads((out_img / third["json"]).read_text("utf-8"))
        check(pg3["mode"] == "image", "不可见 OCR 文本层不应判成 text 页")
        check(pg3["text_layer"]["invisible_chars"] > 0, "未记录不可见文本层字符数")
        # 强制 image 模式：文本 PDF 也渲染成图片帧
        out_force = tmp / "out_force_image"
        man3 = ep.extract_pdf(text_pdf, out_force, mode="image", dpi=100, do_layout=False)
        check(man3["stats"]["image_pages"] == 1 and man3["stats"]["frames"] == 1, "强制 image 模式失败")
        # 文本页可选渲染
        out_render = tmp / "out_render_text"
        man4 = ep.extract_pdf(text_pdf, out_render, mode="auto", dpi=100, render_text_pages=True)
        rec4 = man4["pages"][0]
        check(rec4.get("image") and (out_render / rec4["image"]).exists(), "render_text_pages 未生成页图")
        # CLI 入口
        cli_out = tmp / "out_cli"
        rc = ep.main([str(text_pdf), "--out", str(cli_out), "--dpi", "100", "--json"])
        check(rc == 0 and (cli_out / "manifest.json").exists(), "CLI 入口失败")
        print(json.dumps({
            "pass": True,
            "text_pdf": {"pages": man["stats"]["pages"], "text_pages": man["stats"]["text_pages"], "lines": man["stats"]["lines"], "chars": man["stats"]["chars"], "font_files": man["stats"]["font_files"]},
            "image_pdf": {"image_pages": st["image_pages"], "empty_pages": st["empty_pages"], "frames": st["frames"], "image_rows": st.get("image_rows"), "line_crops": st.get("line_crops")},
            "font_family": (man["fonts"][0].get("family") if man["fonts"] else None),
        }, ensure_ascii=False, indent=2))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
