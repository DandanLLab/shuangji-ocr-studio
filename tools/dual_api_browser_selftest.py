#!/usr/bin/env python3
"""霜迹 OCR 工坊 · 浏览器双轨 API E2E 自测（file:// 隐藏 iframe + postMessage）。

覆盖：
  - 全量浏览器 SDK web/shuangji_full_api.js：capabilities/全参数识别/非法参数/参数设置/模板/量化/模型/
    载入图片/数据集/样本/教师默认关闭且不改写结果/销毁
  - 轻量浏览器 SDK web/shuangji_ocr_api.js：capabilities/默认识别参数/非法参数/批量/销毁

运行：python3 tools/dual_api_browser_selftest.py
依赖：Python playwright + Chromium（默认 /usr/local/bin/chromium，可用环境变量 CHROMIUM_PATH 覆盖）。
"""
import base64
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
IMG = ROOT / "reports/bench_manifest/crops/builtin_seed_00000.png"
CHROMIUM = os.environ.get("CHROMIUM_PATH", "/usr/local/bin/chromium")


def main():
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # pragma: no cover
        print("SKIP: 缺少 playwright（pip install playwright）", e)
        return 2
    data_url = "data:image/png;base64," + base64.b64encode(IMG.read_bytes()).decode("ascii")
    host_html = (
        '<!doctype html><meta charset="utf-8">'
        '<script src="../web/shuangji_full_api.js"></script>'
        '<script src="../web/shuangji_ocr_api.js"></script><body>host</body>'
    )
    tmp = ROOT / "tools" / "_dual_api_host_tmp.html"
    tmp.write_text(host_html, encoding="utf-8")
    full_js = r"""
    async (dataUrl) => {
      const out = {}; const full = ShuangjiFull.create({ quant: 'raw', timeoutMs: 120000, modelLoadTimeoutMs: 120000 });
      const t0 = performance.now(); await full.ready();
      const caps = await full.capabilities();
      out.caps = { tier: caps.tier, apiVersion: caps.apiVersion, methods: caps.methods.length, opts: caps.recognizeOptions.length };
      const r = await full.recognize(dataUrl, { threshold: 128, simThreshold: 0.62 });
      out.rec = { text: r.text, slices: r.slices, avg: r.summary && r.summary.avgScore, threshold: r.options && r.options.threshold, cands: r.detail && r.detail[0] && r.detail[0].candidates.length };
      const bad = await full.recognize(dataUrl, { threshold: 999 }); out.bad = bad.error || '';
      const sp = await full.setParams({ threshold: 140 }); out.setParams = sp.ok === true && sp.options.threshold === 140;
      out.getParams = (await full.getParams()).threshold; await full.resetParams();
      out.reset = (await full.getParams()).threshold;
      out.templates = (await full.listDenoiseTemplates()).length;
      out.quantVariants = (await full.getQuantConfig()).variants.length;
      out.models = (await full.listModels()).count;
      const li = await full.loadImage(dataUrl, { name: 'dual_test.png' }); out.loadImage = { ok: li.ok, w: li.width, h: li.height, slices: li.slices };
      out.datasets = (await full.listDatasets()).total;
      out.countsHasText = typeof (await full.datasetCounts()).text === 'string';
      out.samples = (await full.listSamples({ limit: 2, includeThumb: false })).total;
      out.saveSample = (await full.saveSample({ label: '雪', x: 0, y: 0, w: 60, h: 60, kind: 'text' })).ok === true;
      const last = await full.getLastRecognition(); out.last = !!(last && typeof last === 'object');
      const tc = await full.getTeacherConfig(); out.teacher = { enabled: tc.enabled, ready: tc.ready };
      const ts = await full.teacherScore(dataUrl); out.teacherScoreDefault = ts.ok === false && /未开启|仅/.test(ts.error || '');
      out.recAfter = (await full.recognize(dataUrl, { threshold: 128 })).text;
      await full.destroy(); out.ms = Math.round(performance.now() - t0); return out;
    }"""
    light_js = r"""
    async (dataUrl) => {
      const out = {}; const ocr = ShuangjiOCR.create({ quant: 'raw', timeoutMs: 120000, modelLoadTimeoutMs: 120000, defaultOptions: { threshold: 128 } });
      const t0 = performance.now(); await ocr.ready();
      const caps = await ocr.capabilities();
      out.caps = { tier: caps.tier, apiVersion: caps.apiVersion, methods: caps.methods, opts: caps.recognizeOptions.length, defaults: caps.recognizeDefaults.threshold };
      const r = await ocr.recognize(dataUrl, { simThreshold: 0.62 });
      out.rec = { text: r.text, slices: r.slices, threshold: r.options.threshold, avg: r.summary && r.summary.avgScore };
      const bad = await ocr.recognize(dataUrl, { bogus: 1 }); out.bad = bad.error || '';
      out.batch = (await ocr.recognizeBatch([dataUrl, dataUrl])).map(x => x.text);
      await ocr.destroy(); out.ms = Math.round(performance.now() - t0); return out;
    }"""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROMIUM, headless=True, args=["--no-sandbox", "--allow-file-access-from-files"])
            page = browser.new_page()
            page.goto("file://" + str(tmp))
            full = page.evaluate(full_js, data_url)
            light = page.evaluate(light_js, data_url)
            browser.close()
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    assert full["caps"] == {"tier": "full", "apiVersion": "1.1.0", "methods": 43, "opts": 9}, full["caps"]
    assert full["rec"]["text"] == "雪" and full["rec"]["slices"] == 1 and full["rec"]["avg"] > 0.9, full["rec"]
    assert full["rec"]["threshold"] == 128 and 1 <= full["rec"]["cands"] <= 5
    assert "threshold" in full["bad"]
    assert full["setParams"] is True and full["getParams"] == 140 and full["reset"] == 128
    assert full["templates"] == 4 and full["quantVariants"] == 9 and full["models"] == 1
    assert full["loadImage"] == {"ok": True, "w": 170, "h": 170, "slices": 1}, full["loadImage"]
    assert full["datasets"] == 9 and full["countsHasText"] and full["samples"] >= 946 and full["saveSample"] and full["last"]
    assert full["teacher"] == {"enabled": False, "ready": False} and full["teacherScoreDefault"] is True
    assert full["recAfter"] == "雪"
    assert light["caps"]["tier"] == "light" and light["caps"]["apiVersion"] == "1.1.0" and light["caps"]["opts"] == 9 and light["caps"]["defaults"] == 128, light["caps"]
    assert light["rec"]["text"] == "雪" and light["rec"]["threshold"] == 128 and light["rec"]["avg"] > 0.9, light["rec"]
    assert "未知识别参数" in light["bad"]
    assert light["batch"] == ["雪", "雪"], light["batch"]
    print("BROWSER DUAL API SELFTEST PASS", json.dumps({"full": full, "light": light}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
