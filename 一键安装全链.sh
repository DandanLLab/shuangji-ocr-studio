#!/usr/bin/env bash
# 霜迹 OCR 工坊 · 一键安装全链（Linux/macOS）：调用同目录 一键安装全链.py
cd "$(dirname "$0")" || exit 1
exec python3 一键安装全链.py "$@"
