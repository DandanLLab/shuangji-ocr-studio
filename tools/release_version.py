#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve the release version from the Markdown changelog.

Authoritative source: docs/模型迭代日志.md (latest version heading, e.g. V38.6).
Usage:
  python3 tools/release_version.py                 # prints 38.6
  python3 tools/release_version.py --prefix-v      # prints V38.6
  python3 tools/release_version.py --json          # detail JSON
  python3 tools/release_version.py --write-version # sync root VERSION file
  python3 tools/release_version.py --doc path/to/doc.md
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys

DEFAULT_DOC = "docs/模型迭代日志.md"
# 匹配二级~四级标题里的版本号（如 "## V38.6 ..."、"### 规则外移 V36.1（..."），
# 排除带后缀的文档版本标题（如 "### V38.6-docs"）以及 API 版本（v1.1.0 在标题里位于 38.x 之后不会抢先）。
HEADING_RE = re.compile(r"^\s{0,3}#{2,4}\s*(.*)$")
VERSION_RE = re.compile(r"(?<![0-9A-Za-z_.-])[Vv](\d+(?:\.\d+){1,2})(?![0-9A-Za-z_.-])")


def _repo_root(root=None) -> pathlib.Path:
    if root:
        return pathlib.Path(root).expanduser().resolve()
    return pathlib.Path(__file__).resolve().parent.parent


def resolve_doc_path(root=None, doc=None) -> pathlib.Path:
    base = _repo_root(root)
    p = pathlib.Path(doc or os.environ.get("SHUANGJI_RELEASE_DOC") or DEFAULT_DOC)
    return p if p.is_absolute() else (base / p)


def release_version_info(root=None, doc=None) -> dict:
    base = _repo_root(root)
    doc_path = resolve_doc_path(base, doc)
    if not doc_path.is_file():
        raise FileNotFoundError("release version document not found: %s" % doc_path)
    best = None
    for lineno, line in enumerate(doc_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        m = HEADING_RE.match(line)
        if not m:
            continue
        title = m.group(1).strip()
        v = VERSION_RE.search(title)
        if not v:
            continue
        parts = tuple(int(x) for x in v.group(1).split("."))
        if best is None or parts > best[0]:
            best = (parts, v.group(1), lineno, title)
    if best is None:
        raise ValueError("no version heading found in %s" % doc_path)
    _, ver, lineno, title = best
    try:
        rel = str(doc_path.relative_to(base)).replace(os.sep, "/")
    except Exception:
        rel = str(doc_path)
    return {"version": ver, "prefixed": "V" + ver, "doc": rel, "line": lineno, "heading": title}


def resolve_release_version(root=None, doc=None) -> str:
    return release_version_info(root, doc)["version"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Resolve release version from docs/模型迭代日志.md")
    ap.add_argument("--root", default="", help="repository root (default: parent of tools/)")
    ap.add_argument("--doc", default="", help="changelog path (default: docs/模型迭代日志.md)")
    ap.add_argument("--prefix-v", action="store_true", help="print V38.6 instead of 38.6")
    ap.add_argument("--json", action="store_true", help="print detail JSON")
    ap.add_argument("--write-version", action="store_true", help="also write root VERSION file as V<version>")
    args = ap.parse_args(argv)
    try:
        info = release_version_info(args.root or None, args.doc or None)
    except Exception as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    if args.write_version:
        target = _repo_root(args.root or None) / "VERSION"
        target.write_text(info["prefixed"] + "\n", encoding="utf-8")
        info["versionFile"] = str(target)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    elif args.prefix_v:
        print(info["prefixed"])
    else:
        print(info["version"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
