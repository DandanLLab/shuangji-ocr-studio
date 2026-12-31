#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全字体库精准冒烟测试：对每个字体库渲染全部中文字符（每字一张 160×160 黑字白底图），
用与前端一致的字形特征对比通用大模型原型，统计 Top-1/Top-5 准确率，并输出报告。"""
import os, sys, json, time, base64
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
FONTS = [
    ('HarmonyOS Sans SC Thin', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Thin.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Light', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Light.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Regular', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Medium', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Medium.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Semibold', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Semibold.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Bold', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Bold.ttf', 0, 'harmonyos'),
    ('HarmonyOS Sans SC Black', 'dataset/fonts/harmonyos/HarmonyOS_SansSC_Black.ttf', 0, 'harmonyos'),
    ('Noto Sans SC Regular', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2, 'public'),
    ('Noto Sans SC Bold', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2, 'public'),
    ('Noto Serif SC Regular', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2, 'public'),
    ('AR PL UKai CN', '/usr/share/fonts/truetype/arphic/ukai.ttc', 0, 'public'),
    ('MiSans Thin', 'dataset/fonts/public_extra/MiSans-Thin.ttf', 0, 'misans'),
    ('MiSans ExtraLight', 'dataset/fonts/public_extra/MiSans-ExtraLight.ttf', 0, 'misans'),
    ('MiSans Light', 'dataset/fonts/public_extra/MiSans-Light.ttf', 0, 'misans'),
    ('MiSans Normal', 'dataset/fonts/public_extra/MiSans-Normal.ttf', 0, 'misans'),
    ('MiSans Regular', 'dataset/fonts/public_extra/MiSans-Regular.ttf', 0, 'misans'),
    ('MiSans Medium', 'dataset/fonts/public_extra/MiSans-Medium.ttf', 0, 'misans'),
    ('MiSans Semibold', 'dataset/fonts/public_extra/MiSans-Semibold.ttf', 0, 'misans'),
    ('MiSans Demibold', 'dataset/fonts/public_extra/MiSans-Demibold.ttf', 0, 'misans'),
    ('MiSans Bold', 'dataset/fonts/public_extra/MiSans-Bold.ttf', 0, 'misans'),
    ('MiSans Heavy', 'dataset/fonts/public_extra/MiSans-Heavy.ttf', 0, 'misans'),
    ('LXGW WenKai', 'dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0, 'open_extra'),
    ('Smiley Sans', 'dataset/fonts/public_extra/SmileySans-Oblique.ttf', 0, 'open_extra'),
    ('ZCOOL XiaoWei', 'dataset/fonts/public_extra/ZCOOLXiaoWei-Regular.ttf', 0, 'open_extra'),
]
N = 20; INNER = N - 4
SIMILAR = '己已巳未末日曰人入千干于土士大太犬木本白百自目且旦刀力九几了子孑孓乌鸟鸣鸡晴睛清请情精'

def feat_from_img(arr, binary):
    """arr 为 160×160 灰度图（背景255黑字0）；与前端/训练 frontend_feature 完全一致的手动双线性特征。"""
    a = 255.0 - arr.astype(np.float32)
    ys, xs = np.where(a > 20)
    if len(xs) == 0: return None
    minX, maxX, minY, maxY = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = maxX - minX + 1, maxY - minY + 1
    sc = min(INNER / bw, INNER / bh)
    nw, nh = max(1, int(round(bw * sc))), max(1, int(round(bh * sc)))
    ox, oy = (N - nw) // 2, (N - nh) // 2
    th = 70 if binary else 20
    def ink(x, y):
        if x < 0 or x >= 160 or y < 0 or y >= 160: return 0.0
        v = float(a[y, x])
        if binary: return 255.0 if v > 70 else 0.0
        return v if v > 20 else 0.0
    grid = np.zeros((N, N), dtype=np.float32)
    for ty in range(nh):
        fy = minY + ((ty + 0.5) * bh / nh) - 0.5; y0 = int(np.floor(fy)); y1 = min(maxY, y0 + 1); wy = fy - y0
        for tx in range(nw):
            fx = minX + ((tx + 0.5) * bw / nw) - 0.5; x0 = int(np.floor(fx)); x1 = min(maxX, x0 + 1); wx = fx - x0
            v00 = ink(x0, y0); v01 = ink(x1, y0); v10 = ink(x0, y1); v11 = ink(x1, y1)
            top = v00 * (1 - wx) + v01 * wx; bot = v10 * (1 - wx) + v11 * wx
            grid[oy + ty, ox + tx] = top * (1 - wy) + bot * wy
    tot = float(grid.sum())
    if tot > 0:
        yy, xx = np.indices((N, N)); cy = float((grid * yy).sum() / tot); cx = float((grid * xx).sum() / tot)
        dy, dx = int(round((N - 1) / 2 - cy)), int(round((N - 1) / 2 - cx))
        if dx or dy:
            g2 = np.zeros_like(grid)
            ys0, ys1 = max(0, dy), min(N, N + dy); xs0, xs1 = max(0, dx), min(N, N + dx)
            g2[ys0:ys1, xs0:xs1] = grid[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]; grid = g2
    nm = float(np.linalg.norm(grid)) or 1.0
    return (grid / nm).ravel()

def load_proto_groups(big, chars):
    D = 400; groups = []
    def to_unit(b):
        v = np.frombuffer(base64.b64decode(b), dtype=np.uint8).astype(np.float32)
        return v / (np.linalg.norm(v) or 1.0)
    base = big['prototypes']['centroid']; B = np.zeros((len(chars), D), dtype=np.float32)
    for i, b in enumerate(base): B[i] = to_unit(b)
    groups.append((None, B, np.arange(len(chars))))
    for e in big['prototypes'].get('extra', []) or []:
        ecs = list(e.get('charset', '')); cmap = {c: i for i, c in enumerate(chars)}
        idxs = np.array([cmap.get(c, -1) for c in ecs], dtype=np.int64)
        mat = np.zeros((len(e['centroid']), D), dtype=np.float32)
        for i, b in enumerate(e['centroid']): mat[i] = to_unit(b)
        keep = idxs >= 0
        groups.append((e.get('name'), mat[keep], idxs[keep]))
    return groups

def main():
    big = json.load(open(os.path.join(ROOT, 'model', 'big_model.json'), encoding='utf-8'))
    chars = list(big['charset']); groups = load_proto_groups(big, chars)
    test_idx = [i for i, c in enumerate(chars) if ord(c) >= 128]
    print('待测字符', len(test_idx), '原型组', len(groups), flush=True)
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--range', default='')
    a = ap.parse_args(); fonts = FONTS
    if a.range and ':' in a.range:
        lo, hi = a.range.split(':'); fonts = FONTS[int(lo):int(hi) if hi else None]
    results = []; t_all = time.time()
    for name, fpath, index, grp in fonts:
        if not os.path.isabs(fpath): fpath = os.path.join(ROOT, fpath)
        if not os.path.isfile(fpath): print('跳过缺失字体:', name, flush=True); continue
        t0 = time.time()
        try: font = ImageFont.truetype(fpath, 110, index=index)
        except Exception as ex: print('字体加载失败', name, ex, flush=True); continue
        Qg = np.zeros((len(test_idx), 400), dtype=np.float32); Qb = np.zeros((len(test_idx), 400), dtype=np.float32)
        valid = []
        for j, ci in enumerate(test_idx):
            im = Image.new('L', (160, 160), 255); ImageDraw.Draw(im).text((24, 18), chars[ci], font=font, fill=0)
            arr = np.asarray(im, dtype=np.float32)
            fg = feat_from_img(arr, False); fb = feat_from_img(arr, True)
            if fg is None or fb is None: continue
            Qg[j] = fg; Qb[j] = fb; valid.append(j)
        Qg = Qg[valid]; Qb = Qb[valid]; t_feat = time.time() - t0
        # 分块对每组原型算 0.85*gray + 0.15*binary，再按字取最大（控制内存、避免大矩阵 OOM）
        C = len(chars); ident = np.arange(C)
        n = len(valid); top1 = np.zeros(n, dtype=np.int64); top5 = np.zeros((n, 5), dtype=np.int64)
        for st in range(0, n, 256):
            ed = min(n, st + 256); qgc = Qg[st:ed]; qbc = Qb[st:ed]
            best = np.full((ed - st, C), -1.0, dtype=np.float32)
            for gname, mat, idxs in groups:
                sc = 0.85 * (qgc @ mat.T) + 0.15 * (qbc @ mat.T)
                if len(idxs) == C and np.array_equal(idxs, ident):
                    best = np.maximum(best, sc)
                elif len(idxs) % C == 0 and np.array_equal(idxs, np.tile(ident, len(idxs) // C)):
                    k = len(idxs) // C
                    best = np.maximum(best, sc.reshape(ed - st, k, C).max(axis=1))
                else:
                    np.maximum.at(best, (slice(None), idxs), sc)
            top1[st:ed] = np.argmax(best, axis=1)
            top5[st:ed] = np.argpartition(-best, 5, axis=1)[:, :5]
        true_idx = np.array([test_idx[j] for j in valid])
        ok1 = int(np.sum(top1 == true_idx)); ok5 = int(np.sum(np.any(top5 == true_idx[:, None], axis=1)))
        # 相似字专项：覆盖常见形近字
        sim_pos = {ch: j for j, ch in enumerate(test_idx) for ch in [chars[ch]] if ch in SIMILAR}
        valid_map = {test_idx[j]: r for r, j in enumerate(valid)}
        sim_chars = [c for c in SIMILAR if chars.index(c) in valid_map] if all(c in chars for c in SIMILAR) else []
        sim_total = len(sim_chars); sim_ok = 0; sim_fails = []
        for ch in sim_chars:
            r = valid_map[chars.index(ch)]; pred = chars[top1[r]]
            if pred == ch: sim_ok += 1
            else: sim_fails.append({'char': ch, 'pred': pred})
        fails = []
        for r in np.where(top1 != true_idx)[0][:30]:
            fails.append({'char': chars[true_idx[r]], 'pred': chars[top1[r]], 'score': 0.0})
        rec = {'font': name, 'group': grp, 'chars_tested': len(valid),
               'top1': ok1, 'top1_rate': round(ok1 / max(1, len(valid)) * 100, 2),
               'top5': ok5, 'top5_rate': round(ok5 / max(1, len(valid)) * 100, 2),
               'similar_set': {'total': sim_total, 'correct': sim_ok, 'rate': round(sim_ok / max(1, sim_total) * 100, 2), 'fails': sim_fails}, 'sample_failures': fails, 'feature_sec': round(t_feat, 1), 'elapsed_sec': round(time.time() - t0, 1)}
        results.append(rec)
        print(json.dumps({'font': name, 'chars': len(valid), 'top1': rec['top1_rate'], 'top5': rec['top5_rate'], 'similar': rec['similar_set']['rate'], 'sec': rec['elapsed_sec']}, ensure_ascii=False), flush=True)
    overall = {'fonts': len(results), 'chars_tested_per_font': len(test_idx),
               'avg_top1_rate': round(sum(r['top1_rate'] for r in results) / max(1, len(results)), 2),
               'avg_top5_rate': round(sum(r['top5_rate'] for r in results) / max(1, len(results)), 2)}
    report = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'charset_size': len(chars), 'overall': overall,
              'total_elapsed_sec': round(time.time() - t_all, 1), 'results': results}
    os.makedirs(os.path.join(ROOT, 'reports'), exist_ok=True)
    os.makedirs(os.path.join(ROOT, 'reports'), exist_ok=True)
    fn = 'all_fonts_smoke.json' if not a.range else ('all_fonts_smoke_' + a.range.replace(':', '_') + '.json')
    json.dump(report, open(os.path.join(ROOT, 'reports', fn), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if a.range:
        json.dump(report['results'], open(os.path.join(ROOT, 'reports', 'font_part_' + a.range.replace(':', '_') + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('总耗时', report['total_elapsed_sec'], 's; 平均 Top-1', overall['avg_top1_rate'], '%', flush=True)

if __name__ == '__main__':
    main()
