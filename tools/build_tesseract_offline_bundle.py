#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 Tesseract.js 纯离线内嵌资源包（file:// 双击打开也能用辅助引擎）。

输入（web/vendor/tesseract/，均由 npm 包解包而来，本地自带、零 CDN）：
  worker.min.js                     tesseract.js 7.0.0 worker 脚本
  core/tesseract-core-lstm.wasm.js  tesseract.js-core 7.0.0 标量 LSTM 内核（任何支持 WebAssembly 的浏览器都能跑）
  lang/chi_sim.traineddata.gz       @tesseract.js-data/chi_sim 4.0.0_best_int
  lang/eng.traineddata.gz           @tesseract.js-data/eng 4.0.0_best_int

输出：web/vendor/tesseract/offline_bundle.js
  window.__SJ_TESSERACT_OFFLINE_BUNDLE__ = { version, files: { name: {gz, raw, b64} } }
  - 文本类（worker/core）先 gzip 再 base64，运行时用 DecompressionStream('gzip') 解压；
  - 语言包本身就是 .gz，直接 base64 内嵌，运行时交给 worker 自己 gunzip。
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
    "chi_sim.traineddata.gz": {"path": "lang/chi_sim.traineddata.gz", "gz": False},
    "eng.traineddata.gz": {"path": "lang/eng.traineddata.gz", "gz": False},
}


def main():
    files = {}
    total = 0
    for name, spec in SPEC.items():
        p = os.path.join(VENDOR, spec["path"])
        raw = open(p, "rb").read()
        if spec["gz"]:
            payload = gzip.compress(raw, 9)
        else:
            payload = raw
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
        "/* 霜迹 OCR 工坊 · Tesseract.js 离线内嵌资源包（自动生成，勿手改；生成脚本 tools/build_tesseract_offline_bundle.py）\n"
        " * 含：tesseract.js 7.0.0 worker / tesseract.js-core 7.0.0 lstm 内核 / chi_sim+eng 4.0.0_best_int 语言包\n"
        " * 许可：Apache-2.0（见同目录 LICENSE.tesseract.js.md、LICENSE.tesseract.js-core.txt）\n"
        " * 全部为本地内嵌字节，不引用任何 CDN 或远程地址。 */\n"
    )
    body = "window.__SJ_TESSERACT_OFFLINE_BUNDLE__=" + json.dumps(
        {"version": "1.0", "files": files}, ensure_ascii=False, separators=(",", ":")
    ) + ";\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(header + body)
    print("-> %s (%.2f MB, b64 total %.2f MB)" % (out, os.path.getsize(out) / 1048576.0, total / 1048576.0))


if __name__ == "__main__":
    main()
