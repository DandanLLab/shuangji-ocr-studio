#!/usr/bin/env python3
"""干净 PDF 提取器：有字体/文本层的页直接提取，没有的纯图片页按页渲染成帧。

两类页面统一输出到同一目录，供干净文本语料、字型库和逐行 OCR 使用：
  - text 页：提取行、逐字 bbox、字号/字体、颜色与嵌入字体文件（fonts/ + manifest）
  - image 页：整页渲染为 PNG（images/page_xxxx.png），可由 --layout 调用前端同一套
    拆行/逐字切片无头钩子，再裁成逐行图片（lines/），交给后续 OCR/训练
  - empty 页：空白页跳过，不渲染

用法：
    python3 tools/extract_clean_pdf.py input.pdf --out reports/clean_pdf_extract/input
    python3 tools/extract_clean_pdf.py input.pdf --out out_dir --layout           # 图片页顺便拆行/切片
    python3 tools/extract_clean_pdf.py input.pdf --out out_dir --mode image       # 强制按纯图片页渲染
    python3 tools/extract_clean_pdf.py input.pdf --out out_dir --render-text-pages # 文本页也渲染图

说明：PDF 原文件不会复制进输出目录；嵌入字体只在输出目录落盘，不入库；不查表、不自动改写文本。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

try:
    import pymupdf as fitz  # type: ignore
except Exception:  # pragma: no cover
    import fitz  # type: ignore

try:
    from PIL import Image  # type: ignore
except Exception:  # pragma: no cover
    Image = None

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "shuangji-clean-pdf-extract"
VERSION = 1


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_slug(text: str, fallback: str = "pdf") -> str:
    s = re.sub(r"[^0-9A-Za-z_-]+", "_", text).strip("_")
    return s or fallback


def safe_font_name(text: str, fallback: str = "font") -> str:
    s = re.sub(r"[^0-9A-Za-z_.-]+", "_", text).strip("._")
    return s[:80] or fallback


def r2(v) -> float:
    try:
        return round(float(v), 2)
    except Exception:
        return 0.0


def norm_font_key(name: str) -> str:
    s = re.sub(r"^[A-Z]{6}\+", "", str(name or ""))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def font_analysis(data: bytes) -> dict:
    """读取嵌入字体 cmap/字形数量；失败时如实返回错误，不假装可用。"""
    out = {"parsed": False}
    if not data:
        return out
    try:
        from fontTools.ttLib import TTFont
        tt = TTFont(io.BytesIO(data), fontNumber=0, lazy=True)
        try:
            cmap = tt.getBestCmap() or {}
        except Exception:
            cmap = {}
        out.update({
            "parsed": True,
            "glyph_count": int(tt["maxp"].numGlyphs) if "maxp" in tt else None,
            "cmap_count": len(cmap),
            "units_per_em": int(tt["head"].unitsPerEm) if "head" in tt else None,
        })
        try:
            names = tt["name"].names
            fam = None
            for rec in names:
                if rec.nameID in (1, 16):
                    try:
                        fam = rec.toUnicode()
                        if fam:
                            break
                    except Exception:
                        pass
            if fam:
                out["family"] = fam
        except Exception:
            pass
        out["cmap_sample"] = [chr(cp) for cp in sorted(cmap.keys())[:24]]
        try:
            tt.close()
        except Exception:
            pass
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def visible_text_stats(page) -> dict:
    """来自 texttrace 的可见字符统计；不可见 OCR 文本层（render_mode=3）不计入 text 页。"""
    total = 0
    visible = 0
    invisible = 0
    try:
        traces = page.get_texttrace()
    except Exception:
        traces = []
    if traces:
        for sp in traces:
            n = len(sp.get("chars") or [])
            if not n:
                continue
            total += n
            typ = sp.get("type", 0)
            op = sp.get("opacity", 1.0)
            try:
                op = float(op)
            except Exception:
                op = 1.0
            if typ == 3 or op <= 0.05:
                invisible += n
            else:
                visible += n
        return {"trace": True, "total_chars": total, "visible_chars": visible, "invisible_chars": invisible}
    # 老版本 PyMuPDF 无 texttrace 时退化为文本长度统计
    try:
        t = page.get_text("text") or ""
    except Exception:
        t = ""
    n = len(re.sub(r"\s+", "", t))
    return {"trace": False, "total_chars": n, "visible_chars": n, "invisible_chars": 0}


def extract_fonts(doc, out_dir: Path, prefix: str, wanted_xrefs: set[int] | None = None) -> tuple[list[dict], dict[int, dict], dict[str, dict]]:
    """按 xref 抽取嵌入字体文件并返回 (全局列表, by_xref, by_norm_key)。"""
    fonts_dir = out_dir / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    out: list[dict] = []
    by_xref: dict[int, dict] = {}
    by_key: dict[str, dict] = {}
    seen: set[int] = set()
    for pno in range(doc.page_count):
        page = doc[pno]
        try:
            entries = page.get_fonts(full=True)
        except Exception:
            entries = []
        for ent in entries:
            try:
                xref, ext, ftype, basefont, name, encoding, referencer = (list(ent) + [None] * 7)[:7]
            except Exception:
                continue
            try:
                xref = int(xref)
            except Exception:
                xref = 0
            if wanted_xrefs is not None and xref not in wanted_xrefs:
                continue
            if xref in seen:
                continue
            seen.add(xref)
            rec = {
                "xref": xref,
                "ext": str(ext or ""),
                "type": str(ftype or ""),
                "basefont": str(basefont or ""),
                "resource_name": str(name or ""),
                "encoding": str(encoding or ""),
                "embedded": False,
                "file": None,
                "bytes": 0,
                "sha256": None,
                "norm_key": norm_font_key(basefont or name or ""),
            }
            content = b""
            if xref > 0:
                try:
                    fname, fext, fsubtype, content = doc.extract_font(xref)
                    content = content or b""
                    if content:
                        use_ext = (fext or ext or "bin").lower().strip(".")
                        use_ext = re.sub(r"[^a-z0-9]+", "", use_ext) or "bin"
                        base = safe_font_name(re.sub(r"^[A-Z]{6}\+", "", str(fname or basefont or f"font_{xref}")))
                        rel = f"fonts/{prefix}_{base}_{xref}.{use_ext}"
                        dest = out_dir / rel
                        dest.write_bytes(content)
                        rec.update({
                            "embedded": True,
                            "file": rel,
                            "bytes": len(content),
                            "sha256": sha256_bytes(content),
                            "font_file_name": str(fname or ""),
                            "font_file_ext": use_ext,
                            "font_file_subtype": str(fsubtype or ""),
                        })
                        rec.update(font_analysis(content))
                        rec["font_file_name"] = str(fname or "")
                except Exception as e:
                    rec["extract_error"] = f"{type(e).__name__}: {e}"
            out.append(rec)
            by_xref[xref] = rec
            if rec["norm_key"]:
                by_key.setdefault(rec["norm_key"], rec)
    return out, by_xref, by_key


def page_font_entries(doc, pno: int) -> list[dict]:
    page = doc[pno]
    try:
        raw = page.get_fonts(full=True)
    except Exception:
        raw = []
    out = []
    for ent in raw:
        try:
            xref, ext, ftype, basefont, name, encoding, referencer = (list(ent) + [None] * 7)[:7]
        except Exception:
            continue
        try:
            xref = int(xref)
        except Exception:
            xref = 0
        out.append({
            "xref": xref, "ext": str(ext or ""), "type": str(ftype or ""),
            "basefont": str(basefont or ""), "name": str(name or ""),
            "encoding": str(encoding or ""), "referencer": referencer,
            "norm_key": norm_font_key(basefont or name or ""),
        })
    return out


def extract_text_page(doc, pno: int, page, prefix: str, extracted_fonts_by_key: dict[str, dict], extracted_fonts_by_xref: dict[int, dict]) -> dict:
    """提取文本页的行、逐字 bbox 与字体信息；保持 PDF 原始字符，不做猜测性替换。"""
    raw = page.get_text("rawdict", sort=True)
    pfont_entries = page_font_entries(doc, pno)
    pfont_by_norm = {e["norm_key"]: e for e in pfont_entries if e.get("norm_key")}

    def font_ref_for(span_font: str) -> dict:
        nk = norm_font_key(span_font)
        ent = pfont_by_norm.get(nk)
        ex = None
        if ent:
            ex = extracted_fonts_by_xref.get(int(ent.get("xref") or 0))
        if ex is None:
            ex = extracted_fonts_by_key.get(nk)
        return {
            "font_key": span_font,
            "font_norm": nk,
            "embedded": bool(ex and ex.get("embedded")),
            "extracted_file": (ex or {}).get("file"),
            "font_basefont": (ex or {}).get("basefont") or (ent or {}).get("basefont") or span_font,
            "font_xref": (ex or {}).get("xref") if ex else (ent or {}).get("xref"),
        }

    lines_out: list[dict] = []
    for blk in raw.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            dirv = ln.get("dir") or (1.0, 0.0)
            line_chars: list[dict] = []
            span_meta: list[dict] = []
            for sp in ln.get("spans", []):
                sp_chars = sp.get("chars", []) or []
                text = sp.get("text") or "".join(str((ch or {}).get("c") or "") for ch in sp_chars)
                if not text and not sp_chars:
                    continue
                fr = font_ref_for(sp.get("font") or "")
                span_meta.append({
                    "text": text,
                    "font": sp.get("font") or "",
                    "size": r2(sp.get("size") or 0),
                    "flags": int(sp.get("flags") or 0),
                    "color": int(sp.get("color") or 0),
                    "alpha": sp.get("alpha"),
                    **fr,
                })
                for ch in sp.get("chars", []) or []:
                    c = ch.get("c")
                    if c is None:
                        continue
                    bb = ch.get("bbox") or (0, 0, 0, 0)
                    org = ch.get("origin") or (bb[0], bb[3])
                    line_chars.append({
                        "ch": c,
                        "bbox": [r2(bb[0]), r2(bb[1]), r2(bb[2]), r2(bb[3])],
                        "cell": [r2(bb[0]), r2(bb[1]), r2(bb[2]), r2(bb[3])],
                        "origin": [r2(org[0]), r2(org[1])],
                        "font": sp.get("font") or "",
                        "font_norm": fr["font_norm"],
                        "font_ref": fr["extracted_file"],
                        "embedded": fr["embedded"],
                        "size": r2(sp.get("size") or 0),
                        "flags": int(sp.get("flags") or 0),
                    })
            if not line_chars:
                continue
            text = "".join(c["ch"] for c in line_chars).strip()
            if not text:
                continue
            # 去掉首尾空白字符（保留行内字符），bbox 用字符框并集
            while line_chars and not line_chars[0]["ch"].strip():
                line_chars.pop(0)
            while line_chars and not line_chars[-1]["ch"].strip():
                line_chars.pop()
            if not line_chars:
                continue
            text = "".join(c["ch"] for c in line_chars)
            x0 = min(c["bbox"][0] for c in line_chars)
            y0 = min(c["bbox"][1] for c in line_chars)
            x1 = max(c["bbox"][2] for c in line_chars)
            y1 = max(c["bbox"][3] for c in line_chars)
            sizes = [c["size"] for c in line_chars if c.get("size")]
            fonts = [c["font"] for c in line_chars if c.get("font")]
            lines_out.append({
                "bbox": [r2(x0), r2(y0), r2(x1), r2(y1)],
                "line_box": [r2(v) for v in (ln.get("bbox") or (x0, y0, x1, y1))],
                "dir": [r2(dirv[0]), r2(dirv[1])],
                "text": text,
                "font": Counter(fonts).most_common(1)[0][0] if fonts else "",
                "font_size": r2(Counter(sizes).most_common(1)[0][0]) if sizes else 0,
                "chars": line_chars,
                "spans": span_meta,
            })
    # 行序：先上后下、同 y 从左到右
    lines_out.sort(key=lambda l: (round((l["bbox"][1] + l["bbox"][3]) / 2, 1), l["bbox"][0]))
    for i, l in enumerate(lines_out):
        l["index"] = i
    text = "\n".join(l["text"] for l in lines_out)
    page_fonts = []
    for ent in pfont_entries:
        ex = extracted_fonts_by_xref.get(int(ent.get("xref") or 0))
        page_fonts.append({
            **ent,
            "embedded": bool(ex and ex.get("embedded")),
            "file": (ex or {}).get("file"),
            "bytes": (ex or {}).get("bytes", 0),
        })
    # 简单的版面提示：横向行占比；多栏检测只做保守标记，不丢文本
    dirs = [l["dir"] for l in lines_out if l.get("dir")]
    horizontal = sum(1 for d in dirs if d[0] > 0.9 and abs(d[1]) < 0.2)
    horiz_ratio = round(horizontal / len(dirs), 4) if dirs else 0.0
    widths = sorted((l["bbox"][2] - l["bbox"][0]) for l in lines_out)
    med_w = widths[len(widths) // 2] if widths else 0
    page_w = float(page.rect.width)
    likely_two_col = bool(len(lines_out) >= 6 and med_w < page_w * 0.52)
    return {
        "mode": "text",
        "needs_ocr": False,
        "image": None,
        "fonts": page_fonts,
        "lines": lines_out,
        "text": text,
        "layout_hint": {
            "horizontal_ratio": horiz_ratio,
            "line_count": len(lines_out),
            "median_line_width": r2(med_w),
            "page_width": r2(page_w),
            "likely_multi_column": likely_two_col,
        },
    }


def render_page_png(page, dest: Path, dpi: int) -> tuple[int, int]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    pix = page.get_pixmap(dpi=int(dpi), alpha=False)
    pix.save(str(dest))
    return int(pix.width), int(pix.height)


def read_layout_and_crop_lines(out_dir: Path, manifest: dict, pad: int = 8) -> dict:
    """把 pdf_clean_images_layout.mjs 产生的行框裁成逐行 PNG，写回页面 JSON/manifest。"""
    if Image is None:
        raise RuntimeError("需要 Pillow 才能裁逐行图片")
    updated = 0
    lines_total = 0
    for rec in manifest.get("pages", []):
        if rec.get("mode") != "image":
            continue
        pg_path = out_dir / rec["json"]
        layout_path = out_dir / "pages" / f"{rec['page_id']}.layout.json"
        if not pg_path.exists() or not layout_path.exists():
            continue
        pg = json.loads(pg_path.read_text(encoding="utf-8"))
        lay = json.loads(layout_path.read_text(encoding="utf-8"))
        img_rel = rec.get("image") or pg.get("image")
        if not img_rel or not (out_dir / img_rel).exists():
            continue
        im = Image.open(out_dir / img_rel).convert("RGB")
        w, h = im.size
        rows = lay.get("rows") or []
        line_dir = out_dir / "lines" / rec["page_id"]
        if line_dir.exists():
            shutil.rmtree(line_dir)
        line_dir.mkdir(parents=True, exist_ok=True)
        lines = []
        for i, row in enumerate(rows):
            bb = row.get("bbox") or [0, 0, 0, 0]
            x0 = max(0, int(float(bb[0]) - pad))
            y0 = max(0, int(float(bb[1]) - pad))
            x1 = min(w, int(float(bb[2]) + pad + 0.999))
            y1 = min(h, int(float(bb[3]) + pad + 0.999))
            if x1 <= x0 or y1 <= y0:
                continue
            rel = f"lines/{rec['page_id']}/line_{i + 1:04d}.png"
            dest = out_dir / rel
            im.crop((x0, y0, x1, y1)).save(dest)
            lines.append({
                "index": i,
                "bbox": [r2(x0), r2(y0), r2(x1), r2(y1)],
                "ink_bbox": bb,
                "image": rel,
                "cells": row.get("cells") or [],
                "text": "",
            })
        pg["layout"] = {
            "file": f"pages/{rec['page_id']}.layout.json",
            "layout_type": lay.get("layout_type"),
            "layout_label": lay.get("layout_label"),
            "rows": len(rows),
            "slices": lay.get("slices", len(lay.get("cells") or [])),
            "split_lines": True,
        }
        pg["layout_lines"] = lines
        pg_path.write_text(json.dumps(pg, ensure_ascii=False, indent=2), encoding="utf-8")
        lay_info = {"rows": len(rows), "slices": pg["layout"]["slices"], "lines_dir": f"lines/{rec['page_id']}"}
        rec["layout"] = dict(lay_info)
        rec["lines"] = len(lines)
        if isinstance(rec.get("stats"), dict):
            rec["stats"]["lines"] = len(lines)
            rec["stats"]["slices"] = pg["layout"]["slices"]
        # frames 与 pages 在 manifest 中是两份记录，同步回写图片帧条目
        for fr in manifest.get("frames", []):
            if fr.get("page_id") == rec.get("page_id"):
                fr["layout"] = dict(lay_info)
                fr["lines"] = len(lines)
                if isinstance(fr.get("stats"), dict):
                    fr["stats"]["lines"] = len(lines)
                    fr["stats"]["slices"] = pg["layout"]["slices"]
                break
        updated += 1
        lines_total += len(lines)
    manifest["layout_stats"] = {"pages": updated, "rows": lines_total, "pad": pad}
    manifest.setdefault("stats", {})["image_rows"] = lines_total
    manifest["stats"]["line_crops"] = lines_total
    manifest["time_updated"] = now_iso()
    return manifest


def now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_layout_node(out_dir: Path, resume: bool = True) -> None:
    node_script = ROOT / "tools" / "pdf_clean_images_layout.mjs"
    if not node_script.exists():
        raise FileNotFoundError(f"缺少 {node_script}")
    cmd = ["node", str(node_script), "--dir", str(out_dir)]
    if resume:
        cmd.append("--resume")
    env = os.environ.copy()
    try:
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3600, env=env)
    except Exception as e:
        raise RuntimeError(f"调用无头布局脚本失败：{e}")
    if cp.returncode not in (0, 3):
        raise RuntimeError(f"无头布局失败 rc={cp.returncode}\n{cp.stderr[-2000:]}")
    sys.stderr.write(cp.stderr[-1000:] if cp.stderr else "")
    sys.stdout.write(cp.stdout or "")


def extract_pdf(pdf_path: Path, out_dir: Path, mode: str = "auto", dpi: int = 200, min_text_chars: int = 8,
                extract_embedded_fonts: bool = True, render_text_pages: bool = False, prefix: str | None = None,
                do_layout: bool = False, layout_pad: int = 8) -> dict:
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(f"找不到 PDF：{pdf_path}")
    out_dir = Path(out_dir).resolve()
    # 清理本工具上次生成的固定子目录，避免旧页面残留
    for sub in ("pages", "images", "fonts", "lines"):
        p = out_dir / sub
        if p.exists():
            shutil.rmtree(p)
    for sub in ("pages", "images", "fonts", "lines"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)
    slug = safe_slug(pdf_path.stem)
    prefix = safe_slug(prefix, slug) if prefix else slug
    src_sha = sha256_file(pdf_path)
    doc = fitz.open(str(pdf_path))
    if getattr(doc, "needs_pass", False):
        try:
            ok = doc.authenticate("")
        except Exception:
            ok = False
        if not ok:
            raise RuntimeError("PDF 加密，无法提取；请先在本地解密")
    global_fonts = []
    by_xref: dict[int, dict] = {}
    by_key: dict[str, dict] = {}
    if extract_embedded_fonts:
        try:
            global_fonts, by_xref, by_key = extract_fonts(doc, out_dir, prefix)
        except Exception as e:
            sys.stderr.write(f"[clean-pdf] 字体抽取警告：{e}\n")
    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "time_created": now_iso(),
        "source": {
            "path": str(pdf_path),
            "filename": pdf_path.name,
            "sha256": src_sha,
            "size_bytes": pdf_path.stat().st_size,
            "page_count": doc.page_count,
        },
        "options": {
            "mode": mode,
            "dpi": dpi,
            "min_text_chars": min_text_chars,
            "extract_embedded_fonts": bool(extract_embedded_fonts),
            "render_text_pages": bool(render_text_pages),
            "prefix": prefix,
            "layout": bool(do_layout),
        },
        "stats": {"pages": 0, "text_pages": 0, "image_pages": 0, "empty_pages": 0, "lines": 0, "chars": 0, "frames": 0, "font_files": 0},
        "fonts": global_fonts,
        "pages": [],
        "frames": [],
    }
    for pno in range(doc.page_count):
        page = doc[pno]
        page_id = f"{prefix}_p{pno + 1:04d}"
        tstat = visible_text_stats(page)
        visible_chars = int(tstat.get("visible_chars") or 0)
        has_images = False
        try:
            has_images = bool(page.get_images(full=False))
        except Exception:
            pass
        has_drawings = False
        if not has_images:
            try:
                has_drawings = bool(page.get_drawings())
            except Exception:
                pass
        if mode == "image":
            pmode = "image"
        elif mode == "text":
            pmode = "text"
        else:
            if visible_chars >= min_text_chars:
                pmode = "text"
            elif has_images or has_drawings:
                pmode = "image"
            else:
                pmode = "empty"
        page_json = {
            "format": FORMAT,
            "page_id": page_id,
            "page": pno + 1,
            "source": pdf_path.name,
            "source_sha256": src_sha,
            "page_size": [r2(page.rect.width), r2(page.rect.height)],
            "page_rotation": int(getattr(page, "rotation", 0) or 0),
            "text_layer": {
                "trace": tstat.get("trace"),
                "visible_chars": visible_chars,
                "invisible_chars": int(tstat.get("invisible_chars") or 0),
                "total_chars": int(tstat.get("total_chars") or 0),
            },
            "has_image": has_images,
            "has_vector_drawings": has_drawings,
        }
        if pmode == "text":
            content = extract_text_page(doc, pno, page, prefix, by_key, by_xref)
            page_json.update(content)
            # 文本页可选渲染成图，供真值字框训练/评测对照
            if render_text_pages:
                img_rel = f"images/{page_id}.png"
                iw, ih = render_page_png(page, out_dir / img_rel, dpi)
                page_json["image"] = img_rel
                page_json["image_size"] = [iw, ih]
            lines = page_json.get("lines") or []
            chars = sum(len(l.get("chars") or []) for l in lines)
            page_json["stats"] = {"lines": len(lines), "chars": chars, "slices": len(lines)}
            manifest["stats"]["text_pages"] += 1
            manifest["stats"]["lines"] += len(lines)
            manifest["stats"]["chars"] += chars
            rec = {
                "page_id": page_id, "page": pno + 1, "mode": "text",
                "json": f"pages/{page_id}.json", "image": page_json.get("image"),
                "text_chars": chars, "lines": len(lines), "needs_ocr": False,
                "page_size": page_json["page_size"],
            }
        elif pmode == "image":
            img_rel = f"images/{page_id}.png"
            iw, ih = render_page_png(page, out_dir / img_rel, dpi)
            page_json.update({
                "mode": "image", "needs_ocr": True, "image": img_rel,
                "image_size": [iw, ih], "dpi": int(dpi),
                "fonts": page_font_entries(doc, pno),
                "lines": [], "text": "",
                "stats": {"lines": 0, "chars": 0, "slices": 0, "frames": 1},
            })
            manifest["stats"]["image_pages"] += 1
            manifest["stats"]["frames"] += 1
            rec = {
                "page_id": page_id, "page": pno + 1, "mode": "image",
                "json": f"pages/{page_id}.json", "image": img_rel,
                "image_size": [iw, ih], "dpi": int(dpi),
                "text_chars": 0, "lines": 0, "needs_ocr": True,
                "page_size": page_json["page_size"],
            }
            manifest["frames"].append(rec)
        else:
            page_json.update({
                "mode": "empty", "needs_ocr": False, "image": None,
                "fonts": page_font_entries(doc, pno), "lines": [], "text": "",
                "stats": {"lines": 0, "chars": 0, "slices": 0},
            })
            manifest["stats"]["empty_pages"] += 1
            rec = {
                "page_id": page_id, "page": pno + 1, "mode": "empty",
                "json": f"pages/{page_id}.json", "image": None,
                "text_chars": 0, "lines": 0, "needs_ocr": False,
                "page_size": page_json["page_size"],
            }
        pg_path = out_dir / "pages" / f"{page_id}.json"
        pg_path.write_text(json.dumps(page_json, ensure_ascii=False, indent=2), encoding="utf-8")
        rec["stats"] = page_json.get("stats", {})
        manifest["pages"].append(rec)
        manifest["stats"]["pages"] += 1
    try:
        doc.close()
    except Exception:
        pass
    manifest["stats"]["font_files"] = sum(1 for f in global_fonts if f.get("embedded") and f.get("file"))
    manifest["stats"]["embedded_fonts"] = manifest["stats"]["font_files"]
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if do_layout and manifest["frames"]:
        run_layout_node(out_dir, resume=True)
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest = read_layout_and_crop_lines(out_dir, manifest, pad=layout_pad)
        (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="干净 PDF 提取器：文本页提取行/字/嵌入字体，纯图片页逐页渲染成帧")
    ap.add_argument("pdf", help="输入 PDF 文件路径")
    ap.add_argument("--out", "-o", default=None, help="输出目录（默认 reports/clean_pdf_extract/<文件名>）")
    ap.add_argument("--mode", choices=["auto", "text", "image"], default="auto", help="auto=有可见文本层走 text，否则图片页渲染；text/image 强制模式")
    ap.add_argument("--dpi", type=int, default=200, help="图片页渲染 DPI（默认 200）")
    ap.add_argument("--min-text-chars", type=int, default=8, help="auto 模式判为文本页的最少可见字符数（默认 8）")
    ap.add_argument("--no-extract-fonts", action="store_true", help="不抽取嵌入字体文件")
    ap.add_argument("--render-text-pages", action="store_true", help="文本页也渲染 PNG（供字框/字形样本对照）")
    ap.add_argument("--layout", action="store_true", help="图片页调用无头布局钩子拆行/切片并裁逐行图片")
    ap.add_argument("--layout-pad", type=int, default=8, help="逐行裁图上下左右留边像素（默认 8）")
    ap.add_argument("--prefix", default=None, help="page_id 前缀（默认取 PDF 文件名）")
    ap.add_argument("--json", action="store_true", help="stdout 只输出摘要 JSON")
    args = ap.parse_args(argv)
    pdf_path = Path(args.pdf)
    slug = safe_slug(pdf_path.stem)
    out_dir = Path(args.out) if args.out else (ROOT / "reports" / "clean_pdf_extract" / slug)
    try:
        man = extract_pdf(
            pdf_path=pdf_path, out_dir=out_dir, mode=args.mode, dpi=max(36, min(600, args.dpi)),
            min_text_chars=max(1, args.min_text_chars),
            extract_embedded_fonts=not args.no_extract_fonts,
            render_text_pages=args.render_text_pages, prefix=args.prefix,
            do_layout=args.layout, layout_pad=max(0, args.layout_pad),
        )
    except Exception as e:
        sys.stderr.write(f"[clean-pdf] 失败：{type(e).__name__}: {e}\n")
        return 1
    summary = {
        "out": str(out_dir),
        "source": man["source"]["filename"],
        "pages": man["stats"]["pages"],
        "text_pages": man["stats"]["text_pages"],
        "image_pages": man["stats"]["image_pages"],
        "empty_pages": man["stats"]["empty_pages"],
        "lines": man["stats"]["lines"],
        "chars": man["stats"]["chars"],
        "frames": man["stats"]["frames"],
        "font_files": man["stats"]["font_files"],
        "image_rows": man["stats"].get("image_rows", man.get("layout_stats", {}).get("rows", 0)),
        "line_crops": man["stats"].get("line_crops", 0),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
