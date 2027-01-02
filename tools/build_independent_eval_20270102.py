#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 2027-01-02 独立泛化评测集（P0 数据集扩充）。

- 文本来自仓库内公共领域语料 dataset/context_corpus/*.txt，按长度切块；
- 避开强制门禁与 942 全量基准里已出现的完全相同的 label；
- 新分布覆盖：干净长句、半透明水印、聊天气泡截图、雪花噪点、英文数字混排、多行排版；
- 生成到 dataset/independent_eval_20270102/，manifest 可直接给 headless_all_images 使用；
- 独立评测集只用于评测/错题分析，不自动并入训练集。
"""
import os, json, random, hashlib, re
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'dataset', 'independent_eval_20270102')
IMG = os.path.join(OUT, 'images')
os.makedirs(IMG, exist_ok=True)

FONTS = [
    ('misans_regular', 'dataset/fonts/public_extra/MiSans-Regular.ttf'),
    ('lxgw_wenkai', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf'),
    ('zcool_xiaowei', 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf'),
    ('harmonyos_regular', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf'),
]

TEXTS = [
    ('chushi', 'dataset/context_corpus/chushi_biao.txt'),
    ('lunyu', 'dataset/context_corpus/lunyu.txt'),
    ('sanguo', 'dataset/context_corpus/sanguo_pd.txt'),
]

MIXED = [
    ('mix1', 'Invoice 2027-01-02 Total 138.50 USD'),
    ('mix2', 'Order A7-19B, Qty 24, Code X9K2'),
    ('mix3', 'HTTP 200 OK, latency 12.8 ms'),
]


def load_existing_labels():
    labels = set()
    for rel in ['model/mandatory_benchmark.json', 'reports/bench_manifest/manifest_v25_final.json']:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding='utf-8'))
            recs = d.get('records', d) if isinstance(d, dict) else d
            for r in recs or []:
                if isinstance(r, dict) and r.get('label'):
                    labels.add(str(r['label']).strip())
        except Exception:
            pass
    return labels


def clean_text(s):
    s = re.sub(r'\s+', '', s)
    return s.strip('，。；：、')


def chunks_from_corpus(existing, want_len=14):
    out = []
    for name, rel in TEXTS:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        t = re.sub(r'\s+', '', open(p, encoding='utf-8').read())
        # 去掉开头题解标记
        t = t.replace('三国演义第一回公版节选：', '')
        step = max(8, len(t) // 12)
        for k in range(0, max(1, len(t) - 12), step):
            seg = clean_text(t[k:k + want_len])
            if len(seg) < 8:
                continue
            # 若已精确出现在旧基准中，跳过
            if seg in existing:
                continue
            out.append((name + str(k), seg))
    # 去重，取前 14 段
    seen, res = set(), []
    for n, t in out:
        if t in seen:
            continue
        seen.add(t)
        res.append((n, t))
        if len(res) >= 28:
            break
    return res


def render_text_image(text, font_path, size, width_limit=1280, lines=1, wm=False, shot=False, noise=False, seed=0):
    rnd = random.Random(seed)
    font = ImageFont.truetype(font_path, size)
    dummy = Image.new('RGB', (10, 10))
    d0 = ImageDraw.Draw(dummy)
    if lines > 1:
        # 均匀切成 lines 行
        n = max(lines, 1)
        per = max(1, len(text) // n)
        parts = [text[i * per:(i + 1) * per] for i in range(n - 1)] + [text[(n - 1) * per:]]
        parts = [p for p in parts if p]
    else:
        parts = [text]
    bbs = [d0.textbbox((0, 0), p, font=font) for p in parts]
    max_w = max(bb[2] - bb[0] for bb in bbs)
    line_h = max(bb[3] - bb[1] for bb in bbs) + 12
    # 单行超宽时缩字号
    if max_w + 96 > width_limit:
        size = max(20, int(size * (width_limit - 96) / max_w))
        font = ImageFont.truetype(font_path, size)
        bbs = [d0.textbbox((0, 0), p, font=font) for p in parts]
        max_w = max(bb[2] - bb[0] for bb in bbs)
        line_h = max(bb[3] - bb[1] for bb in bbs) + 12
    pad = 44
    top = 76 if shot else 0
    W = max(220, min(width_limit, max_w + pad * 2))
    H = top + pad * 2 + line_h * len(parts) + (len(parts) - 1) * 8
    im = Image.new('RGB', (W, H), (250, 250, 250))
    dr = ImageDraw.Draw(im)
    if shot:
        dr.rectangle([0, 0, W, top - 4], fill=(235, 244, 255))
        dr.rectangle([0, 0, W, 7], fill=(64, 158, 255))
        dr.ellipse([20, 20, 62, 62], fill=(64, 158, 255))
        dr.text((78, 25), '独立评测截图 · 公共领域文本', font=ImageFont.truetype(font_path, 21), fill=(50, 70, 100))
    y = top + pad
    for p, bb in zip(parts, bbs):
        dr.text((pad - bb[0], y - bb[1]), p, font=font, fill=(22, 22, 22))
        y += line_h + 8
    if wm:
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        wd = ImageDraw.Draw(layer)
        wf = ImageFont.truetype(font_path, max(14, min(22, size // 2)))
        for yy in range(-20, H + 100, 96):
            for xx in range(-30, W + 150, 230):
                wd.text((xx, yy), '独立评测水印 2027', font=wf, fill=(110, 110, 110, 48))
        im = Image.alpha_composite(im.convert('RGBA'), layer).convert('RGB')
    if noise:
        px = im.load()
        for _ in range(max(120, W * H // 900)):
            x = rnd.randrange(W); yy = rnd.randrange(H)
            c = rnd.choice([(180, 180, 180), (210, 210, 210), (60, 60, 60), (230, 230, 230)])
            if px[x, yy][0] > 245:
                px[x, yy] = c
    return im


def main():
    existing = load_existing_labels()
    segs = chunks_from_corpus(existing)
    if len(segs) < 6:
        raise SystemExit('公共领域语料不足或切块失败')
    items = []
    def add(category, fid, tid, text, font_path, **kw):
        seed = int(hashlib.md5((category + fid + tid + text).encode('utf-8')).hexdigest()[:8], 16)
        im = render_text_image(text, font_path, kw.pop('size', 38), seed=seed, **kw)
        name = f'{category}__{fid}__{tid}.png'
        rel = os.path.join('dataset', 'independent_eval_20270102', 'images', name)
        im.save(os.path.join(ROOT, rel))
        items.append({
            'dataset': 'independent_eval_20270102', 'id': f'{category}__{fid}__{tid}',
            'image': os.path.join(ROOT, rel), 'label': text, 'category': category,
            'font_id': fid, 'size': [im.width, im.height], 'image_md5': hashlib.md5(open(os.path.join(ROOT, rel), 'rb').read()).hexdigest(),
        })

    # 1) 干净长句：4 字体 × 3 段
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(2):
            n, t = segs[(fi * 2 + ti) % len(segs)]
            add('clean_long', fid, f't{ti}', t, os.path.join(ROOT, frel))
    # 2) 半透明水印：4 字体 × 2 段
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(2):
            n, t = segs[(fi * 2 + ti + 3) % len(segs)]
            add('watermark', fid, f't{ti}', t, os.path.join(ROOT, frel), wm=True)
    # 3) 聊天气泡截图：4 字体 × 2 段
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(2):
            n, t = segs[(fi * 2 + ti + 5) % len(segs)]
            add('screenshot', fid, f't{ti}', t, os.path.join(ROOT, frel), shot=True)
    # 4) 雪花噪点：4 字体 × 2 段
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(2):
            n, t = segs[(fi * 2 + ti + 7) % len(segs)]
            add('noise', fid, f't{ti}', t, os.path.join(ROOT, frel), noise=True, size=40)
    # 5) 英文数字混排：4 字体 × 2 条
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(1):
            n, t = MIXED[(fi + ti) % len(MIXED)]
            add('mixed_en_digits', fid, f't{ti}', t, os.path.join(ROOT, frel), size=38)
    # 6) 多行排版：4 字体 × 1 段
    for fi, (fid, frel) in enumerate(FONTS):
        for ti in range(1):
            n, t = segs[(fi * 2 + ti + 9) % len(segs)]
            add('multiline', fid, f't{ti}', t, os.path.join(ROOT, frel), size=34, lines=2)

    manifest = {
        'format': 'shuangji-independent-eval-v1', 'name': 'independent_eval_20270102',
        'created': '2027-01-02', 'note': '新增独立泛化评测集（40 张）：公共领域短句 + 新分布（水印/截图/噪点/英文数字/多行，短样本控制无头评测耗时）；仅评测，不进训练集',
        'total': len(items), 'items': items,
    }
    json.dump(manifest, open(os.path.join(OUT, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # headless_all_images 需要顶层数组格式
    json.dump(items, open(os.path.join(OUT, 'bench_manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('independent eval generated:', len(items), '->', OUT)


if __name__ == '__main__':
    main()
