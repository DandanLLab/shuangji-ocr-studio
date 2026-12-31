#!/usr/bin/env bash
# 霜迹文字识别工坊 · 一键启动整合包（macOS / Linux）
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 一键启动整合包.py "$@"
elif command -v python >/dev/null 2>&1; then
  exec python 一键启动整合包.py "$@"
elif command -v node >/dev/null 2>&1; then
  echo "未检测到 Python，但检测到 Node.js：启动纯前端服务器（后端训练不可用）"
  exec node tools/serve_node.mjs
else
  echo "未检测到 Python 和 Node.js：请安装 Python 3.8+（https://www.python.org/downloads/）后重试"
  exit 1
fi
