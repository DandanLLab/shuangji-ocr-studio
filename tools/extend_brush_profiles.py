#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全字表笔锋/粗细参考画像补全（69,427 字）。

背景：V38.1 大模型字表从 7,165 扩到 69,427，原 `model/stroke_brush_profiles.json`
只覆盖核心 7,165 字，`tools/audit_trajectory_coverage.py` 报 brush_profiles 缺口 62,262。
做法：对缺字按原 `build_font_stroke_align_hd.hd_mask()`（64×64 墨迹 → Zhang-Suen 细化 → 质心居中 → 32×32 骨架）
与 `build_stroke_brush_profiles.profile_from()`（同一公式 + 64×64 EDT）求画像；与核心 7,165 字同一口径
（抽样 300 核心字回算：平均绝对差 width 0.05 / cv 0.53 / tip 0.64 / peak 0.68 / len 0.36，P90 全 0）。
字体顺序：核心 4 字体（HarmonyOS/Noto/Droid/NotoSans Bold）→ Unifont / Unifont Upper / FreeSerif / DejaVuSans
（覆盖扩展区、符号、多文种）；豆腐块（墨迹填充>0.48）跳过，全部不可渲染时记默认画像并计入 fallback_default。

输出：
  - model/stroke_brush_profiles.json（charset_size=69427）
  - web/stroke_brush_data.js
  - reports/stroke_brush_profile_report.json（保留 core / extended 分段统计）
"""
import os, sys, json, time, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'backend'))

from PIL import ImageFont


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EXTRA_FONTS = [
    '/usr/share/fonts/truetype/unifont/unifont.ttf',
    '/usr/share/fonts/truetype/unifont/unifont_upper.ttf',
    '/usr/share/fonts/truetype/freefont/FreeSerif.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
]


def main():
    t0 = time.time()
    bsp = _load('bsp', os.path.join(HERE, 'build_stroke_brush_profiles.py'))
    hd = _load('hd', os.path.join(HERE, 'build_font_stroke_align_hd.py'))
    jp = os.path.join(ROOT, 'model', 'stroke_brush_profiles.json')
    old = json.load(open(jp, encoding='utf-8'))
    prof = dict(old.get('profiles') or {})
    core = set(prof.keys())
    PART = os.path.join(ROOT, 'reports', 'dbg', 'brush_ext_partial.json')
    partial = {}
    if os.path.isfile(PART):
        try:
            partial = json.load(open(PART, encoding='utf-8'))
        except Exception:
            partial = {}
        print('  resume partial', len(partial), flush=True)
    big = json.load(open(os.path.join(ROOT, 'model', 'big_model.json'), encoding='utf-8'))
    charset = ''.join(dict.fromkeys(big.get('charset', [])))
    fonts = bsp.load_fonts()
    for p in EXTRA_FONTS:
        if os.path.isfile(p):
            try:
                fonts.append((ImageFont.truetype(p, 110), p))
            except Exception:
                pass
    if not fonts:
        raise SystemExit('no usable fonts')
    default = [9, 36, 86, 145, 100]
    missing = [c for c in charset if c not in prof]
    cov = 0; fallback = 0; t1 = time.time()
    for i, ch in enumerate(missing):
        if ch in partial:
            prof[ch] = partial[ch]
            continue
        p = None
        for font, _ in fonts:
            try:
                ink = bsp.render_ink(font, ch)
            except Exception:
                ink = None
            if ink is None or not ink.any():
                continue
            fill = float(ink.mean())
            if fill > 0.48 and ch not in '口回田目日曰國国':
                continue  # 跳过豆腐块
            sk = hd.hd_mask(font, ch)
            if sk is None or not sk.any():
                continue
            p = bsp.profile_from(sk, ink)
            if p is not None:
                cov += 1
                break
        if p is None:
            fallback += 1; p = default
        prof[ch] = p
        partial[ch] = p
        if (i + 1) % 2000 == 0:
            json.dump(partial, open(PART, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
            rss = 0
            try:
                for ln in open('/proc/self/status'):
                    if ln.startswith('VmRSS'): rss = int(ln.split()[1]) // 1024
            except Exception:
                pass
            print('  extended %d/%d cov=%d fb=%d %.1fs rss=%dMB' % (i + 1, len(missing), cov, fallback, time.time() - t1, rss), flush=True)

    cov = sum(1 for ch in missing if list(prof[ch]) != default)
    fallback = len(missing) - cov
    out = dict(old)
    out['charset_size'] = len(charset)
    out['covered'] = len(core) + cov
    out['fallback_default'] = int(old.get('fallback_default') or 0) + fallback
    out['profiles'] = prof
    try:
        os.remove(PART)
    except Exception:
        pass
    out['extended'] = {'from': 'hd_mask 32×32 骨架 + 字体墨迹 64×64 EDT（与核心 7,165 字同口径 profile_from）',
                       'fonts': [os.path.basename(f[1]) for f in fonts],
                       'core_chars': len(core), 'extended_chars': len(missing), 'extended_covered': cov,
                       'extended_fallback_default': fallback,
                       'charset_size': len(charset), 'covered_total': len(core) + cov}
    json.dump(out, open(jp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    js = ('/* 霜迹全字表笔锋/粗细参考画像（%d 字 · 像素笔宽/粗细变化/起收笔锋 · 归一化相对字高点） */\n'
          'window.__SJ_STROKE_BRUSH_DATA__ = %s;\n') % (len(charset), json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    wp = os.path.join(ROOT, 'web', 'stroke_brush_data.js')
    open(wp, 'w', encoding='utf-8').write(js)
    rep = {'format': out.get('format'), 'charset_size': len(charset), 'covered': out['covered'],
           'fallback_default': out['fallback_default'], 'core_chars': len(core), 'extended_chars': len(missing),
           'extended_covered': cov, 'extended_fallback': fallback,
           'bytes_json': os.path.getsize(jp), 'js_chars': len(js), 'elapsed_sec': round(time.time() - t0, 1),
           'samples': {c: prof.get(c) for c in ['一', '十', '口', '日', '曰', '土', '士', '未', '末', '人', '入', '雪', 'r', 'A', '1', '𠀀', '龘'] if c in prof}}
    json.dump(rep, open(os.path.join(ROOT, 'reports', 'stroke_brush_profile_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False)[:1200])


if __name__ == '__main__':
    main()
