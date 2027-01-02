#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扩展字体集专家：把项目内公开字体（鸿蒙/小米/文楷/站酷/得意黑）从 7,165 常用字扩展到各自 cmap 全量新增字符。

- 只训练原 7,165 字表之外、且字体 cmap 真实支持的字符，避免与已有 7k 多字重专家重复；
- 与前端/大模型同源：20×20 ink-bbox + 质心对齐 + L2，8-bit 灰度原型；
- 输出 model/experts/extended_font_expert.json，可并入大模型 prototypes.extra。
"""
import os, sys, json, base64, gzip, struct, time, argparse, collections
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from train_alnum_captcha_expert import feature_like_frontend

FONTS = [
    ('HarmonyOS Sans SC Regular', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0),
    ('MiSans Regular', 'dataset/fonts/public_extra/MiSans-Regular.ttf', 0),
    ('LXGW WenKai Regular', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
    ('Smiley Sans Oblique', 'dataset/fonts/public_extra/SmileySans-Oblique.ttf', 0),
    ('ZCOOL XiaoWei Regular', 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf', 0),
]

_font_cache = {}


def get_font(path, idx, size):
    key = (path, idx, size)
    f = _font_cache.get(key)
    if f is None:
        f = ImageFont.truetype(path, size, index=idx or 0)
        _font_cache[key] = f
    return f


def load_cmap(path, idx):
    try:
        if path.endswith('.ttc'):
            c = TTCollection(path, lazy=True); f = c.fonts[min(idx or 0, len(c.fonts) - 1)]
            cm = set((f.getBestCmap() or {}).keys()); c.close()
        else:
            f = TTFont(path, lazy=True); cm = set((f.getBestCmap() or {}).keys()); f.close()
        return cm
    except Exception:
        return set()


def render_tile(ch, path, idx, size=44, W=96, H=96):
    try:
        font = get_font(path, idx, size)
        tile = Image.new('L', (W, H), 248)
        d = ImageDraw.Draw(tile)
        bb = d.textbbox((0, 0), ch, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= 0 or th <= 0:
            return None
        if tw > W - 8 or th > H - 8:
            sc = min((W - 8) / tw, (H - 8) / th)
            size2 = max(8, int(size * sc))
            font = get_font(path, idx, size2)
            bb = d.textbbox((0, 0), ch, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if tw <= 0 or th <= 0:
                return None
        d.text(((W - tw) // 2 - bb[0], (H - th) // 2 - bb[1]), ch, font=font, fill=38)
        return tile
    except Exception:
        return None


def quant(feature):
    v = np.asarray(feature, dtype=np.float32)
    n = float(np.linalg.norm(v))
    if n <= 1e-6:
        return None
    m = v / n
    mx = float(np.max(np.abs(m))) or 1.0
    u = np.clip(np.round(m / mx * 255.0), 0, 255).astype(np.uint8)
    if int(u.max()) == 0:
        return None
    return base64.b64encode(u.tobytes()).decode('ascii')


def load_runtime_charset():
    with gzip.open('web/big_model_runtime.bin.gz', 'rb') as f:
        prefix = f.read(12); hlen = struct.unpack('<I', prefix[8:12])[0]
        h = json.loads(f.read(hlen))
        return list(h['meta']['charset'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='model/experts/extended_font_expert.json')
    ap.add_argument('--report', default='reports/extended_font_expert_report.json')
    ap.add_argument('--size', type=int, default=44)
    ap.add_argument('--limit-per-font', type=int, default=0)
    args = ap.parse_args()
    t0 = time.time()
    charset = load_runtime_charset()
    base = set(open('dataset/common_chars_fontcmap.txt', encoding='utf-8').read().replace('\n','').replace('\r',''))
    new_chars = [ch for ch in charset if ch not in base]
    print('charset', len(charset), 'base7165', len(base), 'new_chars', len(new_chars), flush=True)
    proto_chars, cents = [], []
    per_font = {}
    coverage = {}
    for name, rel, idx in FONTS:
        if not os.path.isfile(rel):
            print('missing font', rel, flush=True)
            continue
        cm = load_cmap(rel, idx)
        todo = [ch for ch in new_chars if ord(ch) in cm]
        if args.limit_per_font:
            todo = todo[:args.limit_per_font]
        n0 = len(proto_chars)
        fail = 0
        for i, ch in enumerate(todo):
            tile = render_tile(ch, rel, idx, args.size)
            if tile is None:
                fail += 1; continue
            b64 = quant(feature_like_frontend(tile, 20))
            if b64 is None:
                fail += 1; continue
            proto_chars.append(ch); cents.append(b64)
            if (len(proto_chars) - n0) % 5000 == 0:
                print(name, len(proto_chars) - n0, '/', len(todo), 'elapsed', round(time.time() - t0, 1), flush=True)
        per_font[name] = {'file': rel, 'cmap_in_charset': sum(1 for ch in charset if ord(ch) in cm),
                          'new_supported': len(todo), 'added_prototypes': len(proto_chars) - n0, 'failed': fail,
                          'covered_chars': len(set(proto_chars[n0:]))}
        coverage[name] = per_font[name]
        print('FONT', name, per_font[name], flush=True)
    out = {
        'name': '扩展字体集专家 · 鸿蒙/小米/文楷/站酷/得意黑 新增字符同源覆盖（20×20）',
        'expert_type': 'extended_font', 'expert_id': 'extended-font-full', 'priority': 54,
        'weight': 1.0,
        'charset': ''.join(proto_chars), 'centroid': cents,
        'same_source_feature': True,
        'feature': {'width': 20, 'height': 20, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True},
        'metrics': {'chars': len(set(proto_chars)), 'prototypes': len(proto_chars), 'target_new_chars': len(new_chars),
                    'base_charset': len(base), 'fonts': per_font,
                    'note': '仅训练原 7165 常用字表之外的新增字符；原 7k 多字重字体专家保持不变'},
        'note': '扩展字体集专家：鸿蒙/小米/文楷/站酷/得意黑在 7,165 常用字表之外的新增字符（各自 cmap 真实支持范围），与前端同源 20×20 灰度原型。'
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    rep = {'format': 'shuangji-extended-font-expert-report', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'chars': len(set(proto_chars)), 'prototypes': len(proto_chars), 'target_new_chars': len(new_chars),
           'per_font': per_font, 'elapsed_s': round(time.time() - t0, 1), 'bytes': os.path.getsize(args.out)}
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    json.dump(rep, open(args.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('WROTE', args.out, round(os.path.getsize(args.out) / 1048576, 2), 'MB', 'prototypes', len(proto_chars), 'covered', len(set(proto_chars)), flush=True)


if __name__ == '__main__':
    main()
