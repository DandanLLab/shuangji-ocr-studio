#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复并训练去噪专家模型（多专家拆分）：
- 原型专家：长图雪花轨迹 / 方形单字雪花 / 六角星芒雪花 / 细碎散点(椒盐)
  （来自内置噪点样本 32×32 掩码 + 几何增广 + 合成雪花/散点补强；每个专家单独 k-means 多原型，不再揉成一个均值模糊原型）
- 规则专家：干净图守卫 / 字形·部首·标点保护 / 彩底多底色归一化 / 孤立微点邻域去噪
输出：model/denoise_experts/*.json（每专家独立）、model/noise_model.json（聚合兼容旧格式 + experts[]）、
同时把干净守卫/细碎噪点场/字形保护开关写入 model/runtime_logic.json 的 denoise_experts。"""
import os, json, base64, time, math, random
import numpy as np
from PIL import Image, ImageDraw
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT_DIR = 'model/denoise_experts'

def unpack_b64(b64):
    raw = np.frombuffer(base64.b64decode(b64), dtype=np.uint8)
    return np.unpackbits(raw)[:1024].reshape(32, 32).astype(np.float32)

def pack_b64(mask):
    bits = (np.asarray(mask, dtype=np.float32).reshape(-1) > 0.45).astype(np.uint8)
    return base64.b64encode(np.packbits(bits).tobytes()).decode('ascii')

def augment(m):
    out = [m]
    out.append(np.roll(m, 1, axis=1)); out.append(np.roll(m, -1, axis=0))
    out.append(np.rot90(m)); out.append(m[::-1, :]); out.append(m[:, ::-1])
    for k in (1, -1):
        r = np.roll(m, k, axis=0); r = np.roll(r, -k, axis=1); out.append(r)
    return out

def synth_crystal(seed, arms=6, r0=5, r1=15, branch=True):
    rnd = random.Random(seed)
    im = Image.new('L', (32, 32), 0); d = ImageDraw.Draw(im)
    cx, cy = 16 + rnd.uniform(-1.2, 1.2), 16 + rnd.uniform(-1.2, 1.2)
    L = rnd.randint(r0, r1); ang0 = rnd.uniform(0, math.pi)
    for a in range(arms):
        th = ang0 + a * 2 * math.pi / arms
        x1, y1 = cx + math.cos(th) * L, cy + math.sin(th) * L
        d.line([(cx, cy), (x1, y1)], fill=255, width=rnd.choice([1, 1, 2]))
        if branch and L >= 8:
            for frac in (0.45, 0.68):
                bx, by = cx + math.cos(th) * L * frac, cy + math.sin(th) * L * frac
                bl = L * rnd.uniform(0.18, 0.34)
                for da in (-0.75, 0.75):
                    d.line([(bx, by), (bx + math.cos(th + da) * bl, by + math.sin(th + da) * bl)], fill=255, width=1)
    # 少量伴随小点
    for _ in range(rnd.randint(0, 5)):
        x, y = rnd.randint(0, 31), rnd.randint(0, 31); d.point((x, y), fill=255)
    a = np.asarray(im, dtype=np.float32) / 255.0
    if rnd.random() < 0.5: a = np.roll(a, rnd.choice([-2, -1, 1, 2]), axis=0)
    return a

def synth_speck(seed, n=None):
    rnd = random.Random(seed)
    a = np.zeros((32, 32), np.float32)
    cnt = n if n is not None else rnd.randint(14, 48)
    for _ in range(cnt):
        x, y = rnd.randint(0, 31), rnd.randint(0, 31)
        a[y, x] = 1
        if rnd.random() < 0.35:
            for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                if rnd.random() < 0.5 and 0 <= x + dx < 32 and 0 <= y + dy < 32: a[y + dy, x + dx] = 1
    return (a > 0.5).astype(np.float32)

def kmeans_protos(vecs, k=4, iters=12, seed=7):
    vecs = [v.ravel().astype(np.float32) for v in vecs if v.sum() > 0]
    if not vecs: return []
    X = np.stack(vecs)
    rng = np.random.default_rng(seed)
    k = min(k, len(X))
    # k-means++ 初始化
    centers = [X[rng.integers(0, len(X))]]
    for _ in range(1, k):
        d2 = np.min([np.sum((X - c) ** 2, axis=1) for c in centers], axis=0)
        probs = d2 / max(1e-9, d2.sum())
        centers.append(X[rng.choice(len(X), p=probs)])
    C = np.stack(centers)
    for _ in range(iters):
        D = ((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
        lab = D.argmin(axis=1)
        for j in range(k):
            if (lab == j).any(): C[j] = X[lab == j].mean(axis=0)
    protos = []
    for j in range(k):
        if not (lab == j).any(): continue
        m = (C[j].reshape(32, 32) > 0.24).astype(np.float32)
        if m.sum() == 0: continue
        protos.append({'label': f'原型{j+1}', 'count': int((lab == j).sum()), 'b64': pack_b64(m)})
    return protos

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    seeds = [json.loads(l) for l in open('dataset/noise.jsonl', encoding='utf-8') if l.strip()]
    long_masks, sq_masks = [], []
    for r in seeds:
        if not r.get('mask32_b64'): continue
        m = unpack_b64(r['mask32_b64'])
        (long_masks if (r.get('image_width') or 0) > (r.get('image_height') or 0) * 2 else sq_masks).append(m)
    # 增广：平移/翻转/旋转
    long_aug = []; sq_aug = []
    for m in long_masks: long_aug += augment(m)
    for m in sq_masks: sq_aug += augment(m)
    # 旧版均值原型也作为一个补强原型（兼容原有数据）
    def mean_proto(ms):
        if not ms: return None
        a = np.mean(ms, axis=0); a = (a.reshape(32, 32) > 0.18).astype(np.float32)
        return a
    for name, ms in (('轨迹', long_masks), ('方形', sq_masks)):
        mp = mean_proto(ms)
        if mp is not None and mp.sum() > 0: (long_aug if name == '轨迹' else sq_aug).append(mp)
    crystals = [synth_crystal(1000 + i) for i in range(36)]
    specks = [synth_speck(2000 + i) for i in range(36)]
    p_traj = kmeans_protos(long_aug, k=4, seed=11)
    p_sq = kmeans_protos(sq_aug, k=4, seed=12)
    p_cry = kmeans_protos(crystals, k=4, seed=13)
    p_spk = kmeans_protos(specks, k=4, seed=14)
    def num(lbl, proto):
        proto = list(proto); proto.insert(0, {'label': lbl, 'count': proto[0]['count'] if proto else 0}); return proto[:4]
    # 给原型带清晰标签
    def relabel(ps, prefix):
        out = []
        for i, p in enumerate(ps): out.append({'label': f'{prefix} {i+1}', 'count': p['count'], 'b64': p['b64']})
        return out
    experts = [
        {'id': 'clean_guard', 'name': '无噪点/干净图守卫专家', 'type': 'clean_guard', 'priority': 95, 'weight': 1.0, 'enabled': True,
         'params': {'skip_unless_evidence': True, 'protect_glyph_parts': True, 'force_clean_density_for_noise_free': True, 'note': '白底/彩底无噪点图、干净单字/长行：无轨迹/记忆/模型命中且无细碎噪点场时不擦任何像素，密度直接记为 clean'},
         'prototypes': [], 'metrics': {'rule_only': True, 'samples': 0}},
        {'id': 'glyph_protect', 'name': '字形/部首/标点保护专家', 'type': 'glyph_protect', 'priority': 92, 'weight': 1.0, 'enabled': True,
         'params': {'max_small_parts_single_square': 3, 'min_part_area_ratio': 0.18, 'near_glyph_px': 2, 'promote_largest_when_no_glyph': True, 'note': '单片无大字连通域时保留最大连通域为字形；≤3 个有效大小分离笔画视作同一小字/标点保护；残余密度统计排除字形像素'},
         'prototypes': [], 'metrics': {'rule_only': True}},
        {'id': 'color_bg', 'name': '彩底/多底色归一化专家', 'type': 'color_bg', 'priority': 90, 'weight': 1.0, 'enabled': True,
         'params': {'colored_ratio_threshold': 0.45, 'small_image_colored_ratio_threshold': 0.30, 'chroma_threshold': 28, 'min_pixel_threshold': 42, 'max_palette_colors': 3, 'note': '蓝底白字/红绿黄粉等彩底、蓝白双拼等多底色，边界 k-means 提取 1~3 个底色，色差 Otsu 归一化为白底黑字；纯白/纯黑不触发'},
         'prototypes': [], 'metrics': {'rule_only': True}},
        {'id': 'snow_trajectory', 'name': '长图雪花轨迹专家', 'type': 'snow_trajectory', 'priority': 70, 'weight': 1.0, 'enabled': True,
         'params': {'min_score': 0.78, 'min_slices': 2, 'clean_trajectory_min_slices': 2},
         'prototypes': relabel(p_traj, '长图雪花轨迹'), 'metrics': {'samples': len(long_aug), 'prototypes': len(p_traj), 'feature': '32x32 binary mask L2 cosine'}},
        {'id': 'snow_square', 'name': '方形单字雪花专家', 'type': 'snow_square', 'priority': 68, 'weight': 1.0, 'enabled': True,
         'params': {'min_score': 0.82, 'note': '方形单字/角落雪花；仅在干净守卫放行的细碎噪点场或轨迹命中时参与清理'},
         'prototypes': relabel(p_sq, '方形单字雪花'), 'metrics': {'samples': len(sq_aug), 'prototypes': len(p_sq), 'feature': '32x32 binary mask L2 cosine'}},
        {'id': 'snow_crystal', 'name': '六角星芒雪花专家', 'type': 'snow_crystal', 'priority': 66, 'weight': 0.96, 'enabled': True,
         'params': {'min_score': 0.84},
         'prototypes': relabel(p_cry, '六角星芒雪花'), 'metrics': {'samples': len(crystals), 'prototypes': len(p_cry), 'synthetic': True}},
        {'id': 'snow_speck', 'name': '细碎散点/椒盐噪点专家', 'type': 'snow_speck', 'priority': 64, 'weight': 0.98, 'enabled': True,
         'params': {'min_score': 0.86, 'tiny_field_min_count': 4, 'tiny_field_min_with_many': 3, 'tiny_field_min_candidates': 5, 'note': '至少 4 个孤立微点（或 3 个微点且候选≥5）才认为是细碎噪点场；干净图的点画/标点/偏旁不触发'},
         'prototypes': relabel(p_spk, '细碎散点'), 'metrics': {'samples': len(specks), 'prototypes': len(p_spk), 'synthetic': True}},
        {'id': 'neighbor_isolated', 'name': '孤立微点/邻域去噪专家', 'type': 'neighbor_isolated', 'priority': 60, 'weight': 0.95, 'enabled': True,
         'params': {'require_noise_evidence': True, 'neighbor_denoise_min_level': 1, 'forbid_hollow': True, 'note': '仅当本图存在噪点证据时启用邻域微点清理；干净图/无噪点证据不启用'},
         'prototypes': [], 'metrics': {'rule_only': True}},
    ]
    flat_labels, flat_protos = [], []
    weights = {}; export_experts = []
    for ex in experts:
        ep = dict(ex)
        ep['created_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        json.dump(ep, open(os.path.join(OUT_DIR, ex['id'] + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        weights[ex['id']] = ex['weight']
        ex2 = {k: v for k, v in ex.items() if k != 'prototypes'}
        ex2['prototypes'] = ex['prototypes']
        export_experts.append(ex2)
        for p in ex['prototypes']:
            flat_labels.append(ex['name'] + ' · ' + p['label'])
            flat_protos.append({'label': flat_labels[-1], 'expert_id': ex['id'], 'expert_name': ex['name'], 'count': p['count'], 'b64': p['b64']})
    agg = {
        'format': 'snow-noise-prototype-model', 'version': '2.0',
        'name': '去噪专家原型模型（多专家：轨迹/方形/星芒/散点 + 干净守卫/字形保护/彩底归一化/邻域微点）',
        'mask_size': 32, 'labels': flat_labels, 'prototypes': flat_protos,
        'experts': export_experts,
        'metrics': {'samples': len(seeds), 'augmented_samples': len(long_aug) + len(sq_aug) + len(crystals) + len(specks),
                    'classes': len(flat_protos), 'experts': len(export_experts), 'prototype_experts': sum(1 for e in export_experts if e['prototypes']),
                    'rule_experts': sum(1 for e in export_experts if not e['prototypes']), 'feature': '32x32 binary mask, per-expert prototypes, expert-weighted cosine'},
        'samples': [{'id': r.get('id'), 'label': r.get('label'), 'image_id': r.get('image_id'), 'mask32_b64': r.get('mask32_b64')} for r in seeds],
        'created_at': time.strftime('%Y-%m-%d'),
    }
    json.dump(agg, open('model/noise_model.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # runtime_logic 去噪专家配置
    rl = json.load(open('model/runtime_logic.json', encoding='utf-8'))
    rl['denoise_experts'] = {
        'enabled': True, 'mode': 'experts',
        'order': ['clean_guard', 'glyph_protect', 'color_bg', 'snow_trajectory', 'snow_square', 'snow_crystal', 'snow_speck', 'neighbor_isolated'],
        'clean_guard': {'enabled': True, 'skip_unless_evidence': True, 'protect_glyph_parts': True, 'force_clean_density_for_noise_free': True},
        'glyph_protect': {'enabled': True, 'max_small_parts_single_square': 3, 'min_part_area_ratio': 0.18, 'near_glyph_px': 2},
        'snow_speck': {'enabled': True, 'tiny_field_min_count': 4, 'tiny_field_min_with_many': 3, 'tiny_field_min_candidates': 5},
        'snow_trajectory': {'enabled': True, 'min_score': 0.78, 'clean_trajectory_min_slices': 2},
        'snow_square': {'enabled': True, 'min_score': 0.82},
        'snow_crystal': {'enabled': True, 'min_score': 0.84},
        'color_bg': {'enabled': True, 'colored_ratio_threshold': 0.45, 'small_image_colored_ratio_threshold': 0.30, 'chroma_threshold': 28, 'min_pixel_threshold': 42, 'max_palette_colors': 3},
        'neighbor_isolated': {'enabled': True, 'require_noise_evidence': True, 'neighbor_denoise_min_level': 1, 'forbid_hollow': True},
        'weights': weights,
        'experts': [{'id': e['id'], 'name': e['name'], 'type': e['type'], 'priority': e['priority'], 'weight': e['weight'], 'enabled': True} for e in export_experts],
        'note': '去噪拆分为独立专家：干净守卫/字形保护/彩底归一化/长图轨迹/方形/星芒/散点/邻域微点；干净图无噪点证据不做任何擦除'
    }
    json.dump(rl, open('model/runtime_logic.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    rep = {'format': 'shuangji-denoise-experts-report', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'experts': [{'id': e['id'], 'name': e['name'], 'type': e['type'], 'priority': e['priority'], 'weight': e['weight'], 'prototypes': len(e['prototypes']), 'rule_only': not bool(e['prototypes']), 'metrics': e['metrics']} for e in export_experts],
           'aggregate_prototypes': len(flat_protos), 'out_dir': OUT_DIR,
           'note': '去噪拆分为 8 个独立专家并全部注册；原型类 4 个专家各 4 原型（共16），规则类 4 个专家；旧版 2 均值原型兼容保留在聚合文件'}
    os.makedirs('reports', exist_ok=True)
    json.dump(rep, open('reports/denoise_experts_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('saved denoise experts', len(export_experts), 'prototypes', len(flat_protos), 'by', [(e['id'], len(e['prototypes'])) for e in export_experts])

if __name__ == '__main__': main()
