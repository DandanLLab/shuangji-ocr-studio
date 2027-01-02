#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 Tesseract.js 通用运行时的纯离线内嵌资源包（file:// 双击打开也能用辅助引擎）。

只打包通用运行时，不打包任何 .traineddata / .traineddata.gz 语言包模型：
  worker.min.js                     tesseract.js 7.0.0 worker 脚本
  core/tesseract-core-lstm.wasm.js  tesseract.js-core 7.0.0 标量 LSTM 内核（任何支持 WebAssembly 的浏览器都能跑）

LSTM 模型文件由用户在页面「加载模型/权重/适配器」中手动选择，只保存在内存，不入仓库、不自动扫描。

输出：web/vendor/tesseract/offline_bundle.js
  window.__SJ_TESSERACT_OFFLINE_BUNDLE__ = { version, runtimeOnly: true, files: { name: {gz, raw, b64} } }
  - worker/core 先 gzip 再 base64，运行时用 DecompressionStream('gzip') 解压。
运行：python3 tools/build_tesseract_offline_bundle.py
"""
import base64
import gzip
import hashlib
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, "web", "vendor", "tesseract")

SPEC = {
    "worker.min.js": {"path": "worker.min.js", "gz": True},
    "core-lstm.wasm.js": {"path": "core/tesseract-core-lstm.wasm.js", "gz": True},
}


def main():
    files = {}
    total = 0
    for name, spec in SPEC.items():
        p = os.path.join(VENDOR, spec["path"])
        raw = open(p, "rb").read()
        payload = gzip.compress(raw, 9) if spec["gz"] else raw
        b64 = base64.b64encode(payload).decode("ascii")
        total += len(b64)
        files[name] = {
            "gz": spec["gz"],
            "raw": len(raw),
            "b64": b64,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        print("%-24s raw=%9d payload=%9d b64=%9d" % (name, len(raw), len(payload), len(b64)))
    out = os.path.join(VENDOR, "offline_bundle.js")
    header = (
        "/* 霜迹 OCR 工坊 · Tesseract.js 通用运行时离线内嵌包（自动生成，勿手改；生成脚本 tools/build_tesseract_offline_bundle.py）\n"
        " * 仅含：tesseract.js 7.0.0 worker / tesseract.js-core 7.0.0 lstm 内核\n"
        " * 不含任何语言包/训练模型（.traineddata/.traineddata.gz 需用户手动选择载入）\n"
        " * 许可：Apache-2.0（见同目录 LICENSE.tesseract.js.md、LICENSE.tesseract.js-core.txt）\n"
        " * 全部为本地内嵌字节，不引用任何 CDN 或远程地址。 */\n"
    )
    body = "window.__SJ_TESSERACT_OFFLINE_BUNDLE__=" + json.dumps(
        {"version": "2.0-runtime-only", "runtimeOnly": True, "files": files}, ensure_ascii=False, separators=(",", ":")
    ) + ";\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(header + body)
    print("-> %s (%.2f MB, b64 total %.2f MB)" % (out, os.path.getsize(out) / 1048576.0, total / 1048576.0))


if __name__ == "__main__":
    main()
