#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用自有字形模型测试验证码素材（通用 + 特殊），输出准确率与样例。
用法：
  python3 tools/test_captcha.py --jsonl dataset/captcha/captcha.jsonl
  python3 tools/test_captcha.py --type snow_heavy --show 5
"""
import os, sys, json, argparse, time
import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from predict_glyph import load_model, feature_from_image, otsu_threshold

ALNUM = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789'
DIGITS = '0123456789'
CHINESE = '雪花噪点清晰识别文字图片验证安全登录注册成功数据模型轨迹测试样本信号密码网络系统验证码输入汉字字母数字'
MATH = '0123456789+-×=?'

def allowed_chars(charset):
    return {'alnum': ALNUM, 'digits': DIGITS, 'chinese': CHINESE, 'math': MATH}.get(charset, ALNUM + DIGITS)

def segment_chars(img, n_expected, bg='light', fill_holes=False, min_area=4):
    """二值化 + 去干扰线 + 连通域 + 列投影切分；返回 n_expected 个 PIL 灰度图（黑字白底）。"""
    gray = np.asarray(img.convert('L')).astype(np.uint8)
    H, W = gray.shape
    th = otsu_threshold(gray)
    if bg == 'dark':
        mask = gray >= th
    else:
        mask = gray <= th
    # 去掉太小的孤立噪点，先用连通域
    lab, n = ndimage.label(mask)
    keep = np.zeros_like(mask)
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        if len(xs) < min_area: continue
        bw = xs.max() - xs.min() + 1; bh = ys.max() - ys.min() + 1
        # 长干扰线：横贯或竖贯且很细
        if bw > W * 0.72 and bh <= max(4, H * 0.10): continue
        if bh > H * 0.82 and bw <= max(3, W * 0.03): continue
        # 碰到左右边框且很扁的弧线/横线
        if (xs.min() <= 0 or xs.max() >= W - 1) and bh <= H * 0.14: continue
        # 纯边框
        if bw > W * 0.95 or bh > H * 0.95: continue
        keep[ys, xs] = True
    if keep.sum() < 8:
        keep = mask
    if fill_holes:
        try: keep = ndimage.binary_fill_holes(keep)
        except Exception: pass
    # 轻微闭运算，让空心/断裂笔画连起来
    try:
        keep = ndimage.binary_closing(keep, structure=np.ones((2, 2)), iterations=1)
    except Exception:
        pass
    cols = keep.any(axis=0)
    runs = []
    x = 0
    while x < W:
        if not cols[x]: x += 1; continue
        x0 = x
        while x < W and cols[x]: x += 1
        runs.append([x0, x - 1])
    # 合并非常近的列段（断裂字符）
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] <= max(2, int(W * 0.012)):
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    # 去掉过窄的杂点
    merged = [r for r in merged if (r[1] - r[0] + 1) >= max(2, int(W * 0.015))]
    if not merged: merged = [[0, W - 1]]
    def col_ink(r):
        return int(keep[:, r[0]:r[1] + 1].sum())
    merged = [r for r in merged if col_ink(r) >= 3] or merged
    # 合并相邻段：优先合并间隙最小 / 墨迹最少的，直到数量合适
    while len(merged) > n_expected:
        best = None
        for i in range(len(merged) - 1):
            gap = merged[i + 1][0] - merged[i][1]
            # 如果某段很窄/墨迹少，优先并入邻居
            score = gap - (0.25 * min(col_ink(merged[i]), col_ink(merged[i + 1])))
            if best is None or score < best[0]: best = (score, i)
        i = best[1]
        merged[i][1] = merged[i + 1][1]
        merged.pop(i + 1)
    # 拆分最宽的段
    while len(merged) < n_expected:
        widths = [r[1] - r[0] + 1 for r in merged]
        i = int(np.argmax(widths))
        a, b = merged[i]
        if b - a < 2: break
        # 在中间附近找投影最小（谷）处切
        sub = keep[:, a:b + 1].sum(axis=0).astype(float)
        lo = int(len(sub) * 0.3); hi = int(len(sub) * 0.7)
        cut = lo + int(np.argmin(sub[lo:hi])) if hi > lo else len(sub) // 2
        cut = max(1, min(len(sub) - 1, cut))
        merged[i:i + 1] = [[a, a + cut - 1], [a + cut, b]]
    boxes = []
    for (x0, x1) in merged[:n_expected]:
        rows = np.where(keep[:, x0:x1 + 1].any(axis=1))[0]
        if len(rows) == 0: y0, y1 = 0, H - 1
        else: y0, y1 = int(rows.min()), int(rows.max())
        padx = max(1, int((x1 - x0 + 1) * 0.08)); pady = max(1, int((y1 - y0 + 1) * 0.08))
        x0p = max(0, x0 - padx); x1p = min(W - 1, x1 + padx)
        y0p = max(0, y0 - pady); y1p = min(H - 1, y1 + pady)
        crop_mask = keep[y0p:y1p + 1, x0p:x1p + 1]
        # 用原图裁剪后的墨迹掩码生成黑字白底（丢掉残留噪点）
        arr = np.where(crop_mask, 0, 255).astype(np.uint8)
        boxes.append(Image.fromarray(arr, 'L'))
    return boxes, keep


def clean_mask(img, bg='light', fill_holes=False, min_area=4):
    gray = np.asarray(img.convert('L')).astype(np.uint8)
    H, W = gray.shape
    th = otsu_threshold(gray)
    mask = gray >= th if bg == 'dark' else gray <= th
    lab, n = ndimage.label(mask)
    keep = np.zeros_like(mask)
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        if len(xs) < min_area: continue
        bw = xs.max() - xs.min() + 1; bh = ys.max() - ys.min() + 1
        if bw > W * 0.72 and bh <= max(4, H * 0.10): continue
        if bh > H * 0.82 and bw <= max(3, W * 0.03): continue
        if (xs.min() <= 0 or xs.max() >= W - 1) and bh <= H * 0.14: continue
        if bw > W * 0.95 or bh > H * 0.95: continue
        keep[ys, xs] = True
    if keep.sum() < 8: keep = mask
    if fill_holes:
        try: keep = ndimage.binary_fill_holes(keep)
        except Exception: pass
    return keep

def segment_slots(img, n_expected, bg='light', fill_holes=False, min_area=4):
    """按等宽槽位切分（验证码字符均匀排布时的基线，用于定位是切分还是识别的问题）。"""
    keep = clean_mask(img, bg, fill_holes, min_area)
    H, W = keep.shape
    usable = W * 0.86; x0 = (W - usable) / 2; slot = usable / max(1, n_expected)
    boxes = []
    for k in range(n_expected):
        a = max(0, int(round(x0 + k * slot))); b = min(W, int(round(x0 + (k + 1) * slot)))
        sub = keep[:, a:b]
        rows = np.where(sub.any(axis=1))[0]; cols = np.where(sub.any(axis=0))[0]
        if len(rows) == 0 or len(cols) == 0:
            boxes.append(Image.new('L', (8, 8), 255)); continue
        y0, y1 = int(rows.min()), int(rows.max())
        xa, xb = int(cols.min()), int(cols.max())
        cm = sub[y0:y1 + 1, xa:xb + 1]
        boxes.append(Image.fromarray(np.where(cm, 0, 255).astype(np.uint8), 'L'))
    return boxes, keep

def predict_char(model, cent, groups, char_img, allowed_idx):
    n = model['feature']['width']
    v = feature_from_image(char_img, n)
    score = cent @ v
    for g, prot in groups.items():
        score = np.maximum(score, prot @ v)
    sub = score[allowed_idx]
    j = int(np.argmax(sub))
    return model['charset'][allowed_idx[j]], float(sub[j])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jsonl', default=os.path.join(ROOT, 'dataset', 'captcha', 'captcha.jsonl'))
    ap.add_argument('--model', default=os.path.join(ROOT, 'model', 'glyph_model.json'))
    ap.add_argument('--type', default='', help='只测某个类型')
    ap.add_argument('--show', type=int, default=3, help='每类展示样例数')
    ap.add_argument('--segment', default='auto', choices=['auto', 'slot'], help='auto=自动切分；slot=等宽槽位基线（需要已知字数）')
    ap.add_argument('--out', default=os.path.join(ROOT, 'dataset', 'captcha', 'eval_report.json'))
    ap.add_argument('--md', default=os.path.join(ROOT, 'dataset', 'captcha', '测试报告.md'))
    a = ap.parse_args()
    model, cent, groups = load_model(a.model)
    chars = model['charset']; ci = {c: i for i, c in enumerate(chars)}
    recs = []
    with open(a.jsonl, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line: recs.append(json.loads(line))
    if a.type: recs = [r for r in recs if r['type'] == a.type]
    by_type = {}
    results = []
    for r in recs:
        img = Image.open(os.path.join(ROOT, r['image']))
        label = r['label']
        n_expected = len(label)
        allowed = allowed_chars(r.get('charset', 'alnum'))
        allowed_idx = [ci[c] for c in allowed if c in ci]
        rtype = r.get('type', '')
        if a.segment == 'slot':
            boxes, _ = segment_slots(img, n_expected, r.get('bg', 'light'),
                                      fill_holes=(rtype == 'hollow_dark'),
                                      min_area=(18 if rtype == 'snow_heavy' else 4))
        else:
            boxes, _ = segment_chars(img, n_expected, r.get('bg', 'light'),
                                      fill_holes=(rtype == 'hollow_dark'),
                                      min_area=(18 if rtype == 'snow_heavy' else 4))
        pred = ''
        confs = []
        for b in boxes:
            try:
                ch, sc = predict_char(model, cent, groups, b, allowed_idx)
            except Exception:
                ch, sc = '?', 0.0
            pred += ch; confs.append(sc)
        if len(boxes) < n_expected: pred += '?' * (n_expected - len(boxes))
        pred = pred[:max(n_expected, len(pred))]
        ok = pred == label
        char_ok = sum(1 for i, c in enumerate(label) if i < len(pred) and pred[i] == c)
        item = {'id': r['id'], 'type': r['type'], 'group': r.get('group'), 'label': label,
                'pred': pred, 'ok': ok, 'char_acc': char_ok / max(1, len(label)),
                'avg_conf': round(float(np.mean(confs)) if confs else 0.0, 4),
                'charset': r.get('charset'), 'difficulty': r.get('difficulty'), 'image': r['image']}
        results.append(item)
        t = by_type.setdefault(r['type'], {'total': 0, 'exact': 0, 'chars': 0, 'correct': 0, 'conf': [], 'samples': []})
        t['total'] += 1; t['exact'] += int(ok); t['chars'] += len(label); t['correct'] += char_ok
        t['conf'].append(item['avg_conf'])
        if len(t['samples']) < a.show: t['samples'].append(item)
    report = {'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': os.path.relpath(a.model, ROOT), 'segment': a.segment,
              'total': len(results), 'types': {}, 'results': results}
    print(f'模型：{os.path.relpath(a.model, ROOT)}  测试数：{len(results)}')
    print(f'{"类型":<16}{"数量":>4}{"整串正确":>8}{"整串准确率":>10}{"单字准确率":>10}{"平均置信":>8}')
    for k, t in by_type.items():
        exact_rate = t['exact'] / max(1, t['total'])
        char_rate = t['correct'] / max(1, t['chars'])
        avg_conf = float(np.mean(t['conf'])) if t['conf'] else 0
        report['types'][k] = {'total': t['total'], 'exact': t['exact'], 'exact_rate': round(exact_rate, 4),
                              'char_acc': round(char_rate, 4), 'avg_conf': round(avg_conf, 4),
                              'samples': t['samples']}
        print(f'{k:<16}{t["total"]:>4}{t["exact"]:>8}{exact_rate:>10.1%}{char_rate:>10.1%}{avg_conf:>8.1%}')
    total = len(results); exact = sum(1 for x in results if x['ok'])
    cok = sum(1 for x in results for i, c in enumerate(x['label']) if i < len(x['pred']) and x['pred'][i] == c)
    ctot = sum(len(x['label']) for x in results)
    report['overall'] = {'total': total, 'exact': exact, 'exact_rate': round(exact / max(1, total), 4),
                         'char_acc': round(cok / max(1, ctot), 4)}
    print(f'总计：整串正确 {exact}/{total} = {exact / max(1, total):.1%}，单字准确率 {cok}/{ctot} = {cok / max(1, ctot):.1%}')
    json.dump(report, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    lines = ['# 验证码识别测试报告', '',
             f'- 生成时间：{report["created"]}', f'- 测试模型：`{report["model"]}`',
             f'- 测试素材：`dataset/captcha/captcha.jsonl`（{total} 张，通用 + 特殊）',
             f'- 总体整串正确率：**{exact / max(1, total):.1%}**（{exact}/{total}）；单字准确率：**{cok / max(1, ctot):.1%}**（{cok}/{ctot}）',
             '', '| 类型 | 数量 | 整串正确 | 整串准确率 | 单字准确率 | 平均置信 |', '|---|---:|---:|---:|---:|---:|']
    for k, v in report['types'].items():
        lines.append(f'| {k} | {v["total"]} | {v["exact"]} | {v["exact_rate"]:.1%} | {v["char_acc"]:.1%} | {v["avg_conf"]:.1%} |')
    lines.append('')
    lines.append('## 样例（每类前几条）')
    for k, v in report['types'].items():
        lines.append(f'### {k}')
        for s in v['samples']:
            mark = '正确' if s['ok'] else '错误'
            lines.append(f'- `{s["label"]}` → `{s["pred"]}`（{mark}，单字 {s["char_acc"]:.0%}，置信 {s["avg_conf"]:.0%}）')
    lines.append('')
    lines.append('> 说明：素材由 `tools/make_captcha_dataset.py` 合成，仅用于本地模型识别效果回归测试；切分按标签字数对齐，整串准确率受切分与字形模型共同影响。')
    open(a.md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('已输出：', os.path.relpath(a.out, ROOT), '和', os.path.relpath(a.md, ROOT))

if __name__ == '__main__':
    main()
