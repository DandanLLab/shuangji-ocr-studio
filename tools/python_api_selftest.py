#!/usr/bin/env python3
"""霜迹 OCR 工坊 · Python 库自测（轻量 + 全量，经 Node 桥）。
运行：python3 tools/python_api_selftest.py
依赖：Node.js ≥ 18、python3、Pillow（仅测试 PIL 输入时使用）。
"""
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shuangji_ocr import create_ocr, create_full, ShuangjiError  # noqa: E402

IMG = str(ROOT / "reports/bench_manifest/crops/builtin_seed_00000.png")


def test_light():
    ocr = create_ocr()
    caps = ocr.capabilities()
    assert caps["tier"] == "light", caps.get("tier")
    assert caps["apiVersion"] == "1.1.0"
    assert len(caps["recognizeOptions"]) == 9
    assert caps["recognizeDefaults"]["threshold"] == 128
    assert caps["features"]["inference"] is True and caps["features"]["dataset"] is False
    r = ocr.recognize_file(IMG, {"threshold": 128})
    assert r["text"] == "雪", r
    assert r["slices"] == 1
    assert r["summary"]["avgScore"] > 0.9
    assert 1 <= len(r["detail"][0]["candidates"]) <= 5
    assert r["options"]["threshold"] == 128
    bad = ocr.recognize_file(IMG, {"threshold": 999})
    assert bad["text"] == "" and "threshold" in bad["error"]
    bad2 = ocr.recognize_file(IMG, {"bogus": 1})
    assert "bogus" in bad2["error"]
    r2 = ocr.recognize_file(IMG, threshold=140, simThreshold=0.6)
    assert r2["text"] == "雪" and r2["options"]["threshold"] == 140 and r2["options"]["simThreshold"] == 0.6
    batch = ocr.recognize_batch([IMG, IMG], {"threshold": 128})
    assert [x["text"] for x in batch] == ["雪", "雪"], batch
    try:
        from PIL import Image
        im = Image.open(IMG).convert("RGBA")
        assert ocr.recognize(im)["text"] == "雪"
        assert ocr.recognize_pixels(im.width, im.height, im.tobytes())["text"] == "雪"
        buf = io.BytesIO(); im.save(buf, format="PNG")
        assert ocr.recognize(buf.getvalue())["text"] == "雪"
    except ImportError:
        pass
    blocked = False
    try:
        ocr._api().request("light", "listDatasets", [], timeout=10)
    except ShuangjiError as e:
        blocked = "只提供推理" in str(e)
    assert blocked, "轻量 API 必须拒绝非推理方法"
    ocr.close()
    # default_options 与非法参数
    ocr2 = create_ocr(default_options={"threshold": 150})
    r3 = ocr2.recognize_file(IMG)
    assert r3["options"]["threshold"] == 150 and r3["text"] == "雪"
    ocr2.close()
    return {"caps": len(caps["recognizeOptions"]), "text": r["text"], "avg": r["summary"]["avgScore"], "batch": [x["text"] for x in batch]}


def test_full():
    full = create_full()
    caps = full.capabilities()
    assert caps["tier"] == "full"
    assert caps["apiVersion"] == "1.1.0"
    assert len(caps["methods"]) == 43
    assert len(caps["recognizeOptions"]) == 9
    assert full.get_params()["threshold"] == 128
    bad_set = full.set_params({"threshold": 999})
    assert bad_set["ok"] is False and "threshold" in bad_set["error"]
    ok_set = full.set_params({"threshold": 140})
    assert ok_set["ok"] is True and full.get_params()["threshold"] == 140
    full.reset_params()
    assert full.get_params()["threshold"] == 128
    assert len(full.list_denoise_templates()) >= 1
    assert len(full.get_quant_config()["variants"]) == 9
    assert full.switch_quant("no-such-quant")["ok"] is False
    assert full.list_models()["count"] == 1
    r = full.recognize_file(IMG, {"threshold": 128})
    assert r["text"] == "雪" and r["summary"]["avgScore"] > 0.9
    bad = full.recognize_file(IMG, {"threshold": 999})
    assert bad["text"] == "" and "threshold" in bad["error"]
    batch = full.recognize_batch([IMG, IMG])
    assert [x["text"] for x in batch] == ["雪", "雪"]
    li = full.load_image_file(IMG, name="py_test.png")
    assert li["ok"] is True and li["width"] == 170 and li["height"] == 170
    ds = full.list_datasets()
    assert ds["total"] == 9
    cnt = full.dataset_counts()
    assert "数据集" in cnt["text"]
    ss = full.list_samples({"limit": 2, "includeThumb": False})
    assert ss["ok"] and len(ss["samples"]) == 2
    sv = full.save_sample({"label": "雪", "x": 0, "y": 0, "w": 60, "h": 60, "kind": "text"})
    assert sv["ok"] is True
    last = full.get_last_recognition()
    assert isinstance(last, dict)
    tc = full.get_teacher_config()
    assert tc["enabled"] is False and tc["ready"] is False
    ts = full.teacher_score(IMG)
    assert ts["ok"] is False and "浏览器前端可用" in ts["error"]
    tl = full.teacher_label("x")
    assert tl["ok"] is False and "浏览器前端可用" in tl["error"]
    exp = full.export_datasets(0)
    assert exp["ok"] is True and exp["data"] is not None
    assert full.set_backend_url("http://127.0.0.1:9/")["ok"] is True
    full.set_backend_url("")
    full.close()
    return {"methods": len(caps["methods"]), "text": r["text"], "avg": r["summary"]["avgScore"], "datasets": ds["total"], "samples": ss["total"]}


if __name__ == "__main__":
    light = test_light()
    full = test_full()
    print("PYTHON API SELFTEST PASS", json.dumps({"light": light, "full": full}, ensure_ascii=False))
