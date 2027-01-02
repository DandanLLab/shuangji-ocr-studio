#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整行/整块上下文编码与前端特征批量加速 · 原生后端自测（不启动 HTTP 服务）。
用法：python3 tools/line_block_context_backend_selftest.py
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import native_runtime  # noqa: E402


def main() -> int:
    rt = native_runtime.get_native_runtime()
    if rt is None:
        print("FAIL 原生库不可用：" + (native_runtime.native_runtime_error() or "未构建，请先运行 python3 tools/native_setup.py --build"))
        return 1
    model = json.loads((ROOT / "model" / "line_block_context.json").read_text(encoding="utf-8"))
    passed = total = 0

    def chk(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
        print(("PASS " if ok else "FAIL ") + name + ("：" + detail if detail else ""))

    h = rt.get("/api/context/health")
    chk("原生上下文引擎加载", bool(h.get("ok")) and bool(h.get("available")) and h.get("engine") == "native-rust-context-v1", f"charset={h.get('charset')} bigram={h.get('bigram_count')}")
    chk("原生 bigram 规模与模型文件一致", h.get("charset") == len(model.get("charset", "")) and h.get("bigram_count") == model.get("bigram_count"), f"{h.get('bigram_count')} / {model.get('bigram_count')}")

    text = "霜迹文字识别工坊，第一行 hello 123！\n\n第二段：整行整块编码测试🙂"
    enc_res = rt.post("/api/context/encode_block", {"text": text})
    enc = enc_res.get("encoding") or {}
    chk("整行整块编码", bool(enc_res.get("ok")) and enc.get("lineCount") == 3 and enc.get("tokenCount", 0) > 0, f"lines={enc.get('lineCount')} tokens={enc.get('tokenCount')}")
    dec = rt.post("/api/context/decode_block", {"encoding": enc})
    chk("编码往返", bool(dec.get("ok")) and dec.get("text") == text)
    dec2 = rt.post("/api/context/decode_block", {"b64": enc_res.get("b64")})
    chk("序列化 Base64 往返", bool(dec2.get("ok")) and dec2.get("text") == text, f"b64={len(enc_res.get('b64', ''))}")

    gm = {"char": "认", "score": 0.6, "candidates": [{"char": "认", "score": 0.6}, {"char": "别", "score": 0.58}]}
    opts = {"enabled": True, "minSupport": 0, "minDelta": -5, "scoreGapMax": 1}
    a = rt.post("/api/context/analyze", {"gm": gm, "ctx": {"prevText": "识", "nextText": "别"}, "opts": opts})
    chk("候选表内上下文分析", bool(a.get("ok")) and a.get("applied") is True and a.get("to") == "别", str(a.get("reason")))
    rs = rt.post("/api/context/rescore", {"gm": gm, "ctx": {"prevText": "识"}, "opts": opts})
    chk("开启后候选内重排", bool(rs.get("ok")) and (rs.get("gm") or {}).get("char") == "别" and (rs.get("gm") or {}).get("lineBlockContextApplied") is True)
    rs_off = rt.post("/api/context/rescore", {"gm": gm, "ctx": {"prevText": "识"}, "opts": {"enabled": False}})
    chk("默认影子模式不改字", (rs_off.get("gm") or {}).get("char") == "认")

    items = [
        {"line": 0, "gm": {"char": "识", "score": 1.0, "candidates": [{"char": "识", "score": 1.0}]}},
        {"line": 0, "gm": gm},
        {"line": 0, "gm": {"char": "别", "score": 1.0, "candidates": [{"char": "别", "score": 1.0}]}},
    ]
    seq_opts = {"enabled": True, "minSupport": 0, "minDelta": 0.1, "scoreGapMax": 1}
    seq = rt.post("/api/context/rescore_sequence", {"items": items, "opts": seq_opts})
    seq_ch = (seq.get("items") or [{}, {}, {}])[1].get("gm", {}).get("char")
    chk("序列双向行内重排", bool(seq.get("ok")) and seq.get("applied", 0) == 1 and seq_ch == "别", f"applied={seq.get('applied')} char={seq_ch}")
    seq_off = rt.post("/api/context/rescore_sequence", {"items": items, "opts": {"enabled": False, "minSupport": 0, "minDelta": 0.1, "scoreGapMax": 1}})
    chk("序列默认影子模式不改字", bool(seq_off.get("ok")) and seq_off.get("applied") == 0 and (seq_off.get("items") or [{},{},{}])[1].get("gm", {}).get("char") == "认" and seq_off.get("shadow", 0) >= 1)

    vec = [0.1] * 400
    fb = rt.post("/api/feature_predict_batch", {"topk": 4, "items": [{"gray": vec, "binary": vec, "wGray": 0.85, "wBin": 0.15}, {"gray": vec}]})
    res = fb.get("results") or []
    chk("前端特征批量原生打分", bool(fb.get("ok")) and fb.get("count") == 2 and len(res) == 2 and len(res[0].get("candidates") or []) <= 4 and res[0].get("candidates"))

    rt.close()
    print(f"整行整块上下文原生后端自测：{passed}/{total} 通过")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
