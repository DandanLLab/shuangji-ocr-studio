#!/usr/bin/env python3
"""生成干净文档模式自串联语料（页面 PNG + 行/字级标签 + manifest）。

输入：dataset/clean_doc_corpus/sources/（由 tools/fetch_clean_doc_sources.py 生成）
输出：dataset/clean_doc_corpus/v001/{train,eval}/{images,labels}/ 与 manifest.json
固定 seed，可复现；训练章回与评测章回严格隔离。

用法：
    python3 tools/build_clean_doc_corpus.py
    python3 tools/build_clean_doc_corpus.py --seed 20270102 --version v001
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
CORPUS_ROOT = ROOT / "dataset" / "clean_doc_corpus"
SOURCES_DIR = CORPUS_ROOT / "sources"

PAGE_W, PAGE_H = 1240, 1754
SIZES = (24, 32)

# (key, family, style, candidates[(path, ttc_index, relative_to_repo)])
FONT_SPECS = [
    {
        "key": "NotoSerifCJKsc-Regular",
        "family": "Noto Serif CJK SC",
        "style": "宋体",
        "candidates": [
            ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 2),
            ("/usr/share/fonts/opentype/noto/NotoSerifCJK-VF.otf.ttc", 2),
        ],
        "fc_match": "Noto Serif CJK SC",
    },
    {
        "key": "NotoSansCJKsc-Regular",
        "family": "Noto Sans CJK SC",
        "style": "黑体",
        "candidates": [
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-VF.otf.ttc", 2),
        ],
        "fc_match": "Noto Sans CJK SC",
    },
    {
        "key": "LXGWWenKai-Regular",
        "family": "LXGW WenKai",
        "style": "文楷",
        "candidates": [
            (str(ROOT / "dataset/fonts/public_extra/LXGWWenKai-Regular.ttf"), 0),
        ],
        "fc_match": "LXGW WenKai",
    },
    {
        "key": "MiSans-Regular",
        "family": "MiSans",
        "style": "现代黑体",
        "candidates": [
            (str(ROOT / "dataset/fonts/public_extra/MiSans-Regular.ttf"), 0),
            (str(ROOT / "dataset/fonts_harmonyos/HarmonyOS_SansSC_Regular.ttf"), 0),
        ],
        "fc_match": "MiSans",
    },
]

FORBIDDEN_START = set("，。、；：！？）》」』”’】〕…—·,.!?;:)]}%‰℃")
FORBIDDEN_END = set("（《「『“‘【〔([{")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_text(s: str) -> str:
    return sha256_bytes(s.encode("utf-8"))


def resolve_font(spec: dict) -> tuple[str, int]:
    for path, idx in spec["candidates"]:
        if Path(path).exists():
            return path, idx
    try:
        out = subprocess.check_output(
            ["fc-match", "-f", "%{file}|%{index}", spec["fc_match"]],
            text=True,
            timeout=10,
        ).strip()
        if "|" in out:
            p, i = out.rsplit("|", 1)
            if Path(p).exists():
                return p, int(i or 0)
    except Exception:
        pass
    raise FileNotFoundError(f"找不到字体 {spec['family']}（{spec['key']}），请先安装字体")


def load_cmap(path: str, index: int) -> set[int]:
    tt = TTFont(path, fontNumber=index, lazy=True)
    return set(tt.getBestCmap().keys())


def wrap_paragraph(text: str, max_chars: int, first_indent: int = 2) -> list[tuple[str, int]]:
    """按字符数折行；首行缩进 2 字，避头尾标点，并消除过短的末行（每行 14–32 字）。"""
    if len(text) < 14:
        return []
    n = len(text)
    lines: list[tuple[str, int, int]] = []  # (text, indent_em, capacity)
    start = 0
    first = True
    while start < n:
        indent = first_indent if first else 0
        capacity = max_chars - indent
        if n - start <= capacity:
            lines.append((text[start:], indent, capacity))
            break
        end = start + capacity
        while end > start + 1 and (text[end] in FORBIDDEN_START or text[end - 1] in FORBIDDEN_END):
            end -= 1
        if end <= start:
            end = start + capacity
        lines.append((text[start:end], indent, capacity))
        start = end
        first = False

    # 末行过短：把最后两行合并后重新均衡拆分，找不到合法断点则尝试直接并入上一行
    if len(lines) > 1 and len(lines[-1][0]) < 14:
        prev_t, prev_indent, prev_cap = lines[-2]
        last_t, _, _ = lines[-1]
        merged = prev_t + last_t
        cap1, cap2 = prev_cap, max_chars
        k_lo, k_hi = max(14, len(merged) - cap2), min(cap1, len(merged) - 14)
        chosen = None
        if k_lo <= k_hi:
            target = min(cap1, max(14, (len(merged) + 1) // 2))
            for delta in range(0, len(merged)):
                for k in (target - delta, target + delta):
                    if k_lo <= k <= k_hi and merged[k] not in FORBIDDEN_START and merged[k - 1] not in FORBIDDEN_END:
                        chosen = k
                        break
                if chosen is not None:
                    break
        if chosen is not None:
            lines[-2:] = [(merged[:chosen], prev_indent, cap1), (merged[chosen:], 0, cap2)]
        elif len(merged) <= prev_cap:
            lines[-2:] = [(merged, prev_indent, prev_cap)]

    return [(t, ind) for t, ind, _ in lines]

def split_chunks(paras: list[str], n_chunks: int) -> list[list[str]]:
    """按字符数把段落顺序切成 n_chunks 块，块间不重叠，每块尽量均衡。"""
    if len(paras) < n_chunks:
        raise ValueError(f"段落数 {len(paras)} 少于分块数 {n_chunks}")
    total = sum(len(p) for p in paras)
    chunks: list[list[str]] = [[] for _ in range(n_chunks)]
    cum = 0
    for p in paras:
        idx = min(n_chunks - 1, int(cum * n_chunks / max(total, 1)))
        chunks[idx].append(p)
        cum += len(p)
    # 极端情况下某个 chunk 可能为空：从相邻块挪一段
    for i in range(n_chunks):
        if not chunks[i]:
            for j in range(n_chunks):
                if len(chunks[j]) > 1:
                    chunks[i].append(chunks[j].pop())
                    break
    if any(not c for c in chunks):
        raise RuntimeError("段落分块失败：存在空块")
    return chunks


def page_rng(base_seed: int, *parts: object) -> random.Random:
    key = "|".join(str(x) for x in (base_seed,) + parts)
    return random.Random(int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:16], 16))


def render_page(
    page_id: str,
    split: str,
    src: dict,
    paras: list[str],
    font_spec: dict,
    font_path: str,
    font_index: int,
    font_size: int,
    base_seed: int,
    cmap: set[int],
    slot_index: int,
    slot_count: int,
) -> tuple[Image.Image, dict, dict]:
    rng = page_rng(base_seed, split, src["id"], font_spec["key"], font_size)
    margin = rng.choice([0.06, 0.07, 0.08, 0.09, 0.10, 0.11])
    line_height = rng.choice([1.4, 1.5, 1.6, 1.7, 1.8])
    margin_x = round(PAGE_W * margin)
    margin_y = round(PAGE_H * margin)
    avail_w = PAGE_W - 2 * margin_x
    avail_h = PAGE_H - 2 * margin_y
    max_chars = max(14, min(32, int((avail_w - 4) // font_size)))
    line_height_px = round(font_size * line_height, 2)

    # 过滤该字体不支持的字符（当前 4 字体对 5 部来源覆盖率为 100%）
    usable: list[str] = []
    for p in paras:
        clean = "".join(ch for ch in p if ord(ch) in cmap or ch in " \t")
        if clean:
            usable.append(clean)
    wrapped: list[tuple[str, int]] = []
    for p in usable:
        wrapped.extend(wrap_paragraph(p, max_chars, first_indent=2))
    if not wrapped:
        raise RuntimeError(f"{page_id}: 没有可渲染文本")

    # 同一部书/同一 split 的全文按行数均分给 8 个 slot；每个 slot 取其中一段，互不重叠
    total_lines = len(wrapped)
    a = (slot_index * total_lines) // slot_count
    b = ((slot_index + 1) * total_lines) // slot_count
    if b <= a:
        a, b = min(slot_index, total_lines - 1), min(slot_index + 1, total_lines)
    wrapped = wrapped[a:b]

    font = ImageFont.truetype(font_path, font_size, index=font_index)
    probe_top = font.getbbox("国", anchor="ls")[1]
    max_lines_fit = max(1, int((avail_h - 0.5 * font_size) // line_height_px))
    target_cap = 26 if font_size == 24 else 18
    n_lines = min(len(wrapped), target_cap, max_lines_fit)
    chosen = wrapped[:n_lines]

    img = Image.new("L", (PAGE_W, PAGE_H), 255)
    draw = ImageDraw.Draw(img)
    label_lines = []
    for li, (text, indent_em) in enumerate(chosen):
        y_top = margin_y + li * line_height_px
        baseline = y_top - probe_top
        x = margin_x + indent_em * font_size
        chars = []
        union = None
        for ch in text:
            b = draw.textbbox((x, baseline), ch, font=font, anchor="ls")
            draw.text((x, baseline), ch, font=font, fill=0, anchor="ls")
            adv = float(font.getlength(ch))
            cb = [round(b[0]), round(b[1]), round(b[2]), round(b[3])]
            chars.append({
                "ch": ch,
                "bbox": cb,
                "cell": [round(x, 1), round(y_top, 1), round(x + adv, 1), round(y_top + font_size, 1)],
            })
            if union is None:
                union = list(cb)
            else:
                union = [min(union[0], cb[0]), min(union[1], cb[1]), max(union[2], cb[2]), max(union[3], cb[3])]
            x += adv
        if union is None:
            union = [margin_x, round(y_top), margin_x, round(y_top + font_size)]
        line_text = "".join(c["ch"] for c in chars)
        label_lines.append({
            "bbox": union,
            "text": line_text,
            "indent_em": indent_em,
            "line_box": [margin_x, round(y_top, 1), round(margin_x + avail_w, 1), round(y_top + line_height_px, 1)],
            "chars": chars,
        })

    label = {
        "page_id": page_id,
        "split": split,
        "source_id": src["id"],
        "source_title": src["title"],
        "source_file": f"dataset/clean_doc_corpus/sources/{src['file']}",
        "font": font_spec["key"],
        "font_family": font_spec["family"],
        "font_style": font_spec["style"],
        "font_size": font_size,
        "line_height": line_height,
        "line_height_px": line_height_px,
        "chars_per_line_max": max_chars,
        "margin": margin,
        "margin_x": margin_x,
        "margin_y": margin_y,
        "page_size": [PAGE_W, PAGE_H],
        "seed": base_seed,
        "text": "\n".join(l["text"] for l in label_lines),
        "lines": label_lines,
    }
    meta = {
        "page_id": page_id,
        "split": split,
        "source_id": src["id"],
        "source_title": src["title"],
        "font": font_spec["key"],
        "font_size": font_size,
        "line_height": line_height,
        "margin": margin,
        "lines": len(label_lines),
        "chars": sum(len(l["text"]) for l in label_lines),
    }
    return img, label, meta


def verify_row_bands(img: Image.Image, label: dict) -> tuple[bool, int, str]:
    """检查图像水平投影行带数量/位置是否与标签行框一致（训练语料整洁性自检）。"""
    w, h = img.size
    px = img.load()
    bands = []
    in_band = False
    start = 0
    for y in range(h):
        has_ink = False
        for x in range(w):
            if px[x, y] < 200:
                has_ink = True
                break
        if has_ink and not in_band:
            start = y
            in_band = True
        elif not has_ink and in_band:
            bands.append((start, y - 1))
            in_band = False
    if in_band:
        bands.append((start, h - 1))
    if len(bands) != len(label["lines"]):
        return False, len(bands), f"row bands {len(bands)} != lines {len(label['lines'])}"
    for band, line in zip(bands, label["lines"]):
        y0, y1 = line["bbox"][1], line["bbox"][3]
        if y1 < band[0] - 2 or y0 > band[1] + 2:
            return False, len(bands), f"band {band} vs line bbox {line['bbox']}"
    return True, len(bands), ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v001")
    ap.add_argument("--seed", type=int, default=20270102)
    ap.add_argument("--out", default="")
    ap.add_argument("--keep-debug", action="store_true")
    args = ap.parse_args()

    src_manifest = json.loads((SOURCES_DIR / "manifest.json").read_text(encoding="utf-8"))
    sources = [e for e in src_manifest["entries"] if e.get("use_in_v001")]
    if len(sources) != 5:
        raise RuntimeError(f"v001 需要 5 部公版来源，实际 {len(sources)}")
    for s in sources:
        if not (SOURCES_DIR / s["file"]).exists():
            raise FileNotFoundError(SOURCES_DIR / s["file"])

    out_root = Path(args.out) if args.out else CORPUS_ROOT / args.version
    if out_root.exists():
        shutil.rmtree(out_root)
    for split in ("train", "eval"):
        (out_root / split / "images").mkdir(parents=True, exist_ok=True)
        (out_root / split / "labels").mkdir(parents=True, exist_ok=True)

    fonts = []
    font_runtime: dict[str, tuple[dict, str, int, set[int]]] = {}
    for spec in FONT_SPECS:
        path, idx = resolve_font(spec)
        cmap = load_cmap(path, idx)
        fonts.append({
            "key": spec["key"],
            "family": spec["family"],
            "style": spec["style"],
            "file": path,
            "ttc_index": idx,
            "sha256": sha256_bytes(Path(path).read_bytes()),
            "glyph_count": len(cmap),
        })
        font_runtime[spec["key"]] = (spec, path, idx, cmap)

    pages_meta = []
    verify_fail = []
    for split in ("train", "eval"):
        page_idx = 0
        for src in sources:
            text = (SOURCES_DIR / src["file"]).read_text(encoding="utf-8")
            all_paras = [p.strip() for p in text.split("\n\n") if p.strip()]
            a, b = src[f"{split}_range"]
            split_paras = all_paras[a:b]
            if not split_paras:
                raise RuntimeError(f"{src['title']} {split} 段落为空")
            slot_count = len(FONT_SPECS) * len(SIZES)
            slot = 0
            for font_idx, spec in enumerate(FONT_SPECS):
                for size in SIZES:
                    page_idx += 1
                    page_id = f"{args.version}_{split}_{page_idx:04d}"
                    spec_r, path, tidx, cmap = font_runtime[spec["key"]]
                    img, label, meta = render_page(
                        page_id=page_id,
                        split=split,
                        src=src,
                        paras=split_paras,
                        font_spec=spec_r,
                        font_path=path,
                        font_index=tidx,
                        font_size=size,
                        base_seed=args.seed,
                        cmap=cmap,
                        slot_index=slot,
                        slot_count=slot_count,
                    )
                    slot += 1
                    img_path = out_root / split / "images" / f"{page_id}.png"
                    img.save(img_path, "PNG", optimize=True)
                    label_path = out_root / split / "labels" / f"{page_id}.json"
                    label_text = json.dumps(label, ensure_ascii=False, separators=(",", ":")) + "\n"
                    label_path.write_text(label_text, encoding="utf-8")
                    ok, band_count, reason = verify_row_bands(img, label)
                    if not ok:
                        verify_fail.append((page_id, reason))
                    meta.update({
                        "image": f"{split}/images/{page_id}.png",
                        "label": f"{split}/labels/{page_id}.json",
                        "image_sha256": sha256_bytes(img_path.read_bytes()),
                        "label_sha256": sha256_text(label_text),
                        "text_sha256": sha256_text(label["text"]),
                        "row_bands": band_count,
                        "row_bands_ok": ok,
                    })
                    pages_meta.append(meta)
        if page_idx != 40:
            raise RuntimeError(f"{split} 页数 {page_idx} != 40")

    train_texts = {p["text_sha256"] for p in pages_meta if p["split"] == "train"}
    eval_texts = {p["text_sha256"] for p in pages_meta if p["split"] == "eval"}
    overlap_texts = sorted(train_texts & eval_texts)

    manifest = {
        "schema": "shuangji-clean-doc-corpus-v1",
        "version": args.version,
        "created": "2027-01-02",
        "seed": args.seed,
        "page_size": [PAGE_W, PAGE_H],
        "fonts": fonts,
        "font_sizes": list(SIZES),
        "sources_file": "dataset/clean_doc_corpus/sources/manifest.json",
        "source_ids": [s["id"] for s in sources],
        "split_counts": {
            "train": sum(1 for p in pages_meta if p["split"] == "train"),
            "eval": sum(1 for p in pages_meta if p["split"] == "eval"),
        },
        "eval_locked": True,
        "train_eval_text_overlap": len(overlap_texts),
        "row_bands_verify": {
            "checked": len(pages_meta),
            "failed": len(verify_fail),
            "failures": verify_fail,
        },
        "note": "v001 基线：5 部公版书 × 4 字体 × 24/32px，40 train + 40 eval；按章回切分，eval 锁定不参与训练；页面 PNG 由固定 seed 重建。",
        "pages": pages_meta,
    }
    (out_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"[{args.version}] generated {len(pages_meta)} pages -> {out_root}")
    print(f"  train={manifest['split_counts']['train']} eval={manifest['split_counts']['eval']} "
          f"overlap_texts={len(overlap_texts)} row_bands_failed={len(verify_fail)}")
    for f in fonts:
        print(f"  font {f['key']}: {f['glyph_count']} glyphs")
    for split in ("train", "eval"):
        ps = [p for p in pages_meta if p["split"] == split]
        print(f"  {split}: lines={sum(p['lines'] for p in ps)} chars={sum(p['chars'] for p in ps)}")
    if verify_fail:
        print("  WARN row bands:", verify_fail[:5])
    if overlap_texts:
        print("  WARN train/eval duplicated texts:", len(overlap_texts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
