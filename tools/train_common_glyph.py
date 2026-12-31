#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练默认通用文字数据集与字形原型模型（纯本地字体渲染，不依赖外部数据集/OCR）。

流程：
1. 读取字体码表（cmap）：核心简体字体交集生成通用字表（6763 汉字 + 通用 ASCII + 常用中文标点）；
2. 遍历所有常见中文字体（黑体/宋体/楷体全字重），按字体码表判断支持的字，渲染并提取 20×20 归一化灰度笔画特征；
3. 按字体风格写入分组 JSONL：dataset/glyph_sets/{sans,serif,kai}_train.jsonl + val.jsonl + font_manifest.json；
4. 训练按字体风格分组的字形原型模型（余弦相似度最近原型）；
5. 在扰动渲染验证集上评估并保存模型与指标。
"""
import os, sys, json, time, argparse, base64
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
try:
    from fontTools.ttLib import TTFont, TTCollection
except Exception:
    TTFont = TTCollection = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import font_tools
DATASET = os.path.join(ROOT, 'dataset')
MODEL = os.path.join(ROOT, 'model')
FEAT_SIZE = 20
FONTS = [
    # 黑体 / 无衬线：Noto Sans 全字重 + 文泉驿 + Droid
    dict(id='noto-sans-thin', name='Noto Sans CJK SC Thin', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Thin.ttc', index=2),
    dict(id='noto-sans-light', name='Noto Sans CJK SC Light', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Light.ttc', index=2),
    dict(id='noto-sans-demilight', name='Noto Sans CJK SC DemiLight', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-DemiLight.ttc', index=2),
    dict(id='noto-sans-regular', name='Noto Sans CJK SC Regular', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', index=2),
    dict(id='noto-sans-medium', name='Noto Sans CJK SC Medium', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc', index=2),
    dict(id='noto-sans-bold', name='Noto Sans CJK SC Bold', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', index=2),
    dict(id='noto-sans-black', name='Noto Sans CJK SC Black', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc', index=2),
    dict(id='wenquanyi-zenhei', name='WenQuanYi Zen Hei', group='sans', path='/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', index=0),
    dict(id='wenquanyi-zenhei-mono', name='WenQuanYi Zen Hei Mono', group='sans', path='/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', index=1),
    dict(id='droid-sans-fallback', name='Droid Sans Fallback', group='sans', path='/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', index=0),
    # 宋体 / 明体 / 衬线：Noto Serif 全字重 + 文鼎宋体/明体/新细明体
    dict(id='noto-serif-extralight', name='Noto Serif CJK SC ExtraLight', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-ExtraLight.ttc', index=2),
    dict(id='noto-serif-light', name='Noto Serif CJK SC Light', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Light.ttc', index=2),
    dict(id='noto-serif-regular', name='Noto Serif CJK SC Regular', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', index=2),
    dict(id='noto-serif-medium', name='Noto Serif CJK SC Medium', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Medium.ttc', index=2),
    dict(id='noto-serif-semibold', name='Noto Serif CJK SC SemiBold', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-SemiBold.ttc', index=2),
    dict(id='noto-serif-bold', name='Noto Serif CJK SC Bold', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc', index=2),
    dict(id='noto-serif-black', name='Noto Serif CJK SC Black', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Black.ttc', index=2),
    dict(id='arphic-sungti', name='AR PL SungtiL GB 宋体', group='serif', path='/usr/share/fonts/truetype/arphic-gbsn00lp/gbsn00lp.ttf', index=0),
    dict(id='arphic-bsmi', name='AR PL Mingti2L Big5 新細明體', group='serif', path='/usr/share/fonts/truetype/arphic-bsmi00lp/bsmi00lp.ttf', index=0),
    dict(id='arphic-uming', name='AR PL UMing CN 明体', group='serif', path='/usr/share/fonts/truetype/arphic/uming.ttc', index=0),
    # 楷体：文鼎楷体 / UKai / 标楷体
    dict(id='arphic-kaiti', name='AR PL KaitiM GB 楷体', group='kai', path='/usr/share/fonts/truetype/arphic-gkai00mp/gkai00mp.ttf', index=0),
    dict(id='arphic-ukai', name='AR PL UKai CN 楷体', group='kai', path='/usr/share/fonts/truetype/arphic/ukai.ttc', index=0),
    dict(id='arphic-bkai', name='AR PL KaitiM Big5 標楷體', group='kai', path='/usr/share/fonts/truetype/arphic-bkai00mp/bkai00mp.ttf', index=0),
    # 日文 / 等宽补充：Noto CJK JP 面（日文明朝/哥特字形与假名）+ Noto Sans Mono SC
    dict(id='noto-sans-jp-regular', name='Noto Sans CJK JP Regular', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', index=0),
    dict(id='noto-sans-jp-medium', name='Noto Sans CJK JP Medium', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc', index=0),
    dict(id='noto-sans-jp-bold', name='Noto Sans CJK JP Bold', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', index=0),
    dict(id='noto-serif-jp-regular', name='Noto Serif CJK JP Regular', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', index=0),
    dict(id='noto-serif-jp-bold', name='Noto Serif CJK JP Bold', group='serif', path='/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc', index=0),
    dict(id='noto-sans-mono-sc', name='Noto Sans Mono CJK SC', group='sans', path='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', index=7),
]
CORE_FONT_IDS = {
    'noto-sans-regular', 'noto-sans-medium', 'noto-sans-bold', 'noto-serif-regular', 'noto-serif-bold',
    'wenquanyi-zenhei', 'droid-sans-fallback', 'arphic-kaiti', 'arphic-sungti', 'arphic-uming'
}
CJK_PUNCT = '，。、；：？！…—·“”‘’（）【】《》〈〉「」『』〔〕～￥％＋－＝．［］｛｝'
FULLWIDTH_ALNUM = '０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ'
COMMON_SYMBOLS = '°±×÷≈≠≤≥∞√∝∵∴∈∪∩→←↑↓↔※★☆○●◎◇◆□■△▲▽▼′″℃℉№§¶†‡•‰〒'
# 核心字体缺字时，允许这些基础通用字体补充（Noto Sans/Serif SC 等）
SUPPLEMENT_FONT_IDS = {'noto-sans-regular','noto-serif-regular'}
# 日文平假名 / 片假名（含长音符、浊点组合用基础字符）
KANA_RANGES = ((0x3041, 0x3096), (0x30A1, 0x30FA))
_font_cache = {}

def get_font(path, index, size):
    key = (path, index, size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(path, size, index=index)
    return _font_cache[key]

def glyph_feature(ch, font_path, font_index, n=FEAT_SIZE, size=96, angle=0.0, dx=0, dy=0, blur=0.6, noise_seed=None):
    """渲染单字并提取 n×n 归一化灰度笔画特征（保持长宽比、墨迹质心对齐）。"""
    f = get_font(font_path, font_index, size)
    W = 180
    img = Image.new('L', (W, W), 255)
    d = ImageDraw.Draw(img)
    bx = f.getbbox(ch)
    x = (W - (bx[2] - bx[0])) / 2 - bx[0]
    y = (W - (bx[3] - bx[1])) / 2 - bx[1]
    d.text((x, y), ch, font=f, fill=0)
    # 墨迹包围盒（ink=255）
    mask = img.point(lambda p: 255 if p < 250 else 0)
    bb = mask.getbbox()
    if not bb:
        return np.zeros(n * n, dtype=np.float32)
    glyph = img.crop(bb)
    if angle:
        glyph = glyph.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    if blur:
        glyph = glyph.filter(ImageFilter.GaussianBlur(blur))
    inner = n - 4
    w, h = glyph.size
    sc = min(inner / w, inner / h)
    nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
    glyph = glyph.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new('L', (n, n), 255)
    px = max(1, min(n - nw - 1, (n - nw) // 2 + dx)) if nw < n - 1 else 0
    py = max(1, min(n - nh - 1, (n - nh) // 2 + dy)) if nh < n - 1 else 0
    canvas.paste(glyph, (px, py))
    arr = 255 - np.asarray(canvas, dtype=np.float32)
    # 按墨迹质心居中，消除位置偏移/轨迹平移对匹配的影响
    total = float(arr.sum())
    if total > 0:
        yy, xx = np.indices(arr.shape, dtype=np.float32)
        cy = float((arr * yy).sum() / total); cx = float((arr * xx).sum() / total)
        sy = int(round((n - 1) / 2.0 - cy)); sx = int(round((n - 1) / 2.0 - cx))
        if sx or sy:
            aligned = np.zeros_like(arr)
            ys0, ys1 = max(0, sy), min(n, n + sy); xs0, xs1 = max(0, sx), min(n, n + sx)
            aligned[ys0:ys1, xs0:xs1] = arr[ys0 - sy:ys1 - sy, xs0 - sx:xs1 - sx]
            arr = aligned
    if noise_seed is not None and noise_seed % 5 == 0:
        rng = np.random.default_rng(noise_seed)
        arr = np.clip(arr + rng.normal(0, 10, arr.shape), 0, 255)
    v = arr.ravel()
    nm = float(np.linalg.norm(v))
    return (v / nm) if nm > 0 else v.astype(np.float32)

def best_cmap_codes(font):
    if TTCollection is None:
        raise RuntimeError('缺少 fontTools，无法读取字体码表')
    path = font['path']; idx = font['index']
    tt = TTCollection(path).fonts[idx] if path.lower().endswith('.ttc') else TTFont(path)
    cm = set((tt.getBestCmap() or {}).keys()); tt.close()
    return cm

def font_cmap_cjk(font):
    cm = best_cmap_codes(font)
    return {chr(cp) for cp in cm if 0x4E00 <= cp <= 0x9FFF}

def build_charset_from_fonts(selected=False):
    """通用字表：核心简体字体码表交集 CJK 6763 + ASCII + 中文标点 + 日文假名；selected=True 时用当前全部字体的码表交集（适合自定义/奇怪字体）。"""
    cms = {f['id']: best_cmap_codes(f) for f in FONTS}
    if selected:
        inter = set.intersection(*cms.values()) if cms else set()
        cjk = sorted(cp for cp in inter if 0x4E00 <= cp <= 0x9FFF)
        kana = [chr(cp) for lo, hi in KANA_RANGES for cp in range(lo, hi + 1) if cp in inter]
        ascii_cps = sorted(cp for cp in inter if 0x21 <= cp <= 0x7E)
        punct = [ch for ch in CJK_PUNCT if ord(ch) in inter]
        chars = list(dict.fromkeys([chr(cp) for cp in cjk] + [chr(cp) for cp in ascii_cps] + punct + kana))
        meta = {'cjk_common': len(cjk), 'ascii': len(ascii_cps), 'cjk_punctuation': len(punct), 'japanese_kana': len(kana), 'total': len(chars), 'mode': 'selected-font-cmap'}
        return chars, meta
    core = [cms[f['id']] for f in FONTS if f['id'] in CORE_FONT_IDS]
    inter = set.intersection(*core) if core else set.intersection(*cms.values())
    cjk = sorted(cp for cp in inter if 0x4E00 <= cp <= 0x9FFF)
    ascii_sets = [m for m in core if 0x41 in m]
    ascii_cps = sorted(set.intersection(*ascii_sets) & set(range(0x21, 0x7F))) if ascii_sets else []
    punct = [ch for ch in CJK_PUNCT if ord(ch) in inter]
    fullwidth = [ch for ch in FULLWIDTH_ALNUM if ord(ch) in inter]
    supp = set.union(*(cms[fid] for fid in SUPPLEMENT_FONT_IDS if fid in cms)) if any(fid in cms for fid in SUPPLEMENT_FONT_IDS) else set()
    symbols = [ch for ch in COMMON_SYMBOLS if ord(ch) in inter or ord(ch) in supp]
    jp_cm = cms.get('noto-sans-jp-regular', set())
    kana = [chr(cp) for lo, hi in KANA_RANGES for cp in range(lo, hi + 1) if cp in jp_cm and cp in inter]
    chars = list(dict.fromkeys([chr(cp) for cp in cjk] + [chr(cp) for cp in ascii_cps] + fullwidth + punct + symbols + kana))
    meta = {
        'cjk_common': len(cjk), 'ascii': len(ascii_cps), 'fullwidth_alnum': len(fullwidth),
        'cjk_punctuation': len(punct), 'common_symbols': len(symbols), 'japanese_kana': len(kana), 'total': len(chars),
        'core_fonts': sorted(CORE_FONT_IDS), 'cjk_punctuation_chars': ''.join(punct),
        'common_symbol_chars': ''.join(symbols), 'fullwidth_chars': ''.join(fullwidth)
    }
    return chars, meta

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--chars', default='', help='可选：自定义字表文件；默认用核心字体 cmap 码表生成通用字表')
    ap.add_argument('--limit', type=int, default=0, help='仅取前 N 个字（调试）')
    ap.add_argument('--font-file', action='append', default=[], help='额外字体文件：path[:face_index[:sans|serif|kai]]，可重复/逗号分隔；.ttc 自动枚举常用 face')
    ap.add_argument('--font-dir', action='append', default=[], help='额外字体目录（递归扫描 .ttf/.otf/.ttc）')
    ap.add_argument('--all-faces', action='store_true', help='TTC 枚举全部 face（默认只取 SC/JP/英文主 face，跳过 Mono 与 KR/TC/HK）')
    ap.add_argument('--charset-mode', choices=['universal', 'selected'], default='universal', help='universal=既定通用字表(7051字)；selected=用当前字体集合的码表交集（适合奇怪字体）')
    args = ap.parse_args()
    extra_specs = []
    for spec in args.font_file:
        extra_specs += [x.strip() for x in spec.split(',') if x.strip()]
    if extra_specs or args.font_dir:
        extras = font_tools.discover_fonts(extra_specs, args.font_dir, all_faces=args.all_faces)
        if not extras:
            print('没有发现可用额外字体', file=sys.stderr); sys.exit(1)
        FONTS.extend(extras)
        print(f'已载入额外字体 {len(extras)} 个，当前共 {len(FONTS)} 个字体', flush=True)
    os.makedirs(MODEL, exist_ok=True)
    for f in FONTS:
        if not os.path.exists(f['path']):
            print('缺少字体:', f['path'], file=sys.stderr); sys.exit(1)
    if args.chars and os.path.exists(args.chars):
        chars = [ln.strip() for ln in open(args.chars, encoding='utf-8') if ln.strip()]
        charset_source = os.path.basename(args.chars); charset_meta = {'custom': len(chars)}
    else:
        chars, charset_meta = build_charset_from_fonts(selected=(args.charset_mode == 'selected'))
        charset_source = 'selected-font-cmap' if args.charset_mode == 'selected' else 'font-cmap-intersection'
        print('通用字表：CJK ' + str(charset_meta['cjk_common']) + ' + ASCII ' + str(charset_meta['ascii']) + ' + 中文标点 ' + str(charset_meta['cjk_punctuation']) + ' + 日文假名 ' + str(charset_meta['japanese_kana']) + ' = ' + str(charset_meta['total']) + ' 字', flush=True)
        if not chars:
            print('字体码表交集为空：请改用 --charset-mode universal 或 --chars 指定字表', file=sys.stderr); sys.exit(1)
    chars = list(dict.fromkeys(chars))
    if args.limit: chars = chars[:args.limit]
    charset_path = os.path.join(DATASET, 'common_chars_fontcmap.txt')
    with open(charset_path, 'w', encoding='utf-8') as fc:
        fc.write('\n'.join(chars) + '\n')
    json.dump({'source': charset_source, 'counts': charset_meta, 'charset_file': 'common_chars_fontcmap.txt'}, open(os.path.join(DATASET, 'charset_manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('通用字表已写入:', charset_path, '来源:', charset_source, '字数:', len(chars), flush=True)

    groups = ['sans', 'serif', 'kai']
    D = FEAT_SIZE * FEAT_SIZE
    C = len(chars); F = len(FONTS)
    print(f'训练通用字库：{C} 字（汉字/ASCII/标点）× {F} 种通用字体（特征 {FEAT_SIZE}×{FEAT_SIZE}）', flush=True)
    t0 = time.time()
    cent = np.zeros((C, D), dtype=np.float32)
    group_proto = {g: np.zeros((C, D), dtype=np.float32) for g in groups}
    sets_dir = os.path.join(DATASET, 'glyph_sets'); os.makedirs(sets_dir, exist_ok=True)
    ftrains = {g: open(os.path.join(sets_dir, g + '_train.jsonl'), 'w', encoding='utf-8') for g in groups}
    font_cmaps = {f['id']: best_cmap_codes(f) for f in FONTS}
    train_n = 0
    font_catalog = []
    for fi, font in enumerate(FONTS):
        cm = font_cmaps[font['id']]
        supported_idx = [ci for ci, ch in enumerate(chars) if ord(ch) in cm]
        for ci in supported_idx:
            ch = chars[ci]
            v0 = glyph_feature(ch, font['path'], font['index'])
            v1 = glyph_feature(ch, font['path'], font['index'], size=90, angle=2.0, dx=1, dy=-1)
            cent[ci] += v0 + v1
            group_proto[font['group']][ci] += v0 + v1
            rec = {
                'id': f'g{ci+1:04d}-{fi:02d}',
                'dataset': '通用字体码表 · 常见文字与标点（默认训练集）',
                'text': ch, 'label': ch, 'type': 'text', 'category': 'common_glyph',
                'font': font['id'], 'font_name': font['name'], 'font_group': font['group'],
                'charset_index': ci + 1, 'variant': 'base', 'feature_size': FEAT_SIZE,
                'feature_b64': base64.b64encode(np.clip(np.round(v0 / max(1e-6, float(np.max(v0))) * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii'),
                'split': 'train', 'created': 1767225600000
            }
            ftrains[font['group']].write(json.dumps(rec, ensure_ascii=False, separators=(',', ':')) + '\n')
            train_n += 1
        font_catalog.append({k: font[k] for k in ('id', 'name', 'group')} | {
            'path': font['path'], 'index': font['index'],
            'cjk_cmap_count': sum(1 for cp in cm if 0x4E00 <= cp <= 0x9FFF),
            'charset_supported': len(supported_idx), 'train_samples': len(supported_idx)
        })
        print(f'  已渲染 {fi+1}/{F} · {font["id"]} · 支持 {len(supported_idx)}/{C} 字 · 累计 {train_n} 条 · {time.time()-t0:.1f}s', flush=True)
    for fh in ftrains.values(): fh.close()
    json.dump({'fonts': font_catalog, 'font_count': len(font_catalog), 'charset_size': C}, open(os.path.join(sets_dir, 'font_manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    # 归一化原型
    cent /= np.linalg.norm(cent, axis=1, keepdims=True) + 1e-9
    for g in groups:
        group_proto[g] /= np.linalg.norm(group_proto[g], axis=1, keepdims=True) + 1e-9
        if np.allclose(group_proto[g], 0): group_proto[g] = cent

    # 验证集：每字取一种支持它的字体做扰动轨迹渲染
    val_path = os.path.join(sets_dir, 'val.jsonl')
    val_records = []; val_feats = []; val_ci = []
    for ci, ch in enumerate(chars):
        eligible = [f for f in FONTS if ord(ch) in font_cmaps[f['id']]]
        if not eligible: continue
        font = eligible[(ci * 3 + 1) % len(eligible)]
        size = 88 + (ci % 3) * 4; angle = (-2.0, 2.5, -1.5)[ci % 3]; dx = (-1, 0, 1)[ci % 3]; dy = (1, 0, -1)[ci % 3]
        v = glyph_feature(ch, font['path'], font['index'], size=size, angle=angle, dx=dx, dy=dy, blur=0.6, noise_seed=ci)
        val_feats.append(v); val_ci.append(ci)
        val_records.append({
            'id': f'v{ci+1:04d}', 'dataset': '通用字体码表 · 常见文字与标点（默认验证集）',
            'text': ch, 'label': ch, 'type': 'text', 'category': 'common_glyph',
            'font': font['id'], 'font_name': font['name'], 'font_group': font['group'],
            'charset_index': ci + 1, 'variant': 'trajectory', 'angle': angle, 'dx': dx, 'dy': dy,
            'feature_size': FEAT_SIZE,
            'feature_b64': base64.b64encode(np.clip(np.round(v / max(1e-6, float(np.max(v))) * 255), 0, 255).astype(np.uint8).tobytes()).decode('ascii'),
            'split': 'val', 'created': 1767225600000
        })
    with open(val_path, 'w', encoding='utf-8') as fv:
        for r in val_records: fv.write(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n')
    V = np.stack(val_feats).astype(np.float32); y = np.array(val_ci, dtype=np.int32)
    acc_cent = float(((V @ cent.T).argmax(1) == y).mean())
    score_g = None
    for g in groups:
        sg = V @ group_proto[g].T; score_g = sg if score_g is None else np.maximum(score_g, sg)
    acc_group = float((score_g.argmax(1) == y).mean())
    print(f'验证集 Top-1：全局质心={acc_cent:.2%}，分风格原型={acc_group:.2%}（{C} 字）', flush=True)

    def pack(arr):
        mx = np.max(arr, axis=1, keepdims=True) + 1e-9
        return [base64.b64encode(u.tobytes()).decode('ascii') for u in np.clip(np.round(arr / mx * 255), 0, 255).astype(np.uint8)]
    model = {
        'format': 'snow-glyph-prototype-model', 'version': '1.0',
        'name': '通用字体码表 · 常见文字与标点（默认训练集）',
        'charset': ''.join(chars), 'charset_size': C, 'charset_source': charset_source,
        'charset_counts': charset_meta,
        'feature': {'type': 'gray', 'width': FEAT_SIZE, 'height': FEAT_SIZE, 'normalize': 'l2', 'aspect': 'preserve', 'order': 'row-major'},
        'fonts': font_catalog, 'groups': groups,
        'prototypes': {'centroid': pack(cent), 'by_group': {g: pack(group_proto[g]) for g in groups}},
        'metrics': {'charset_size': C, 'font_count': len(FONTS), 'train_samples': train_n, 'val_samples': len(val_records), 'val_top1_centroid': round(acc_cent, 4), 'val_top1_group': round(acc_group, 4)},
        'created_at': '2026-12-31'
    }
    json.dump(model, open(os.path.join(MODEL, 'glyph_model.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    metrics = {
        'charset_size': C, 'charset_source': charset_source, 'charset_manifest': 'dataset/charset_manifest.json',
        'charset_counts': charset_meta, 'font_count': len(FONTS), 'fonts': font_catalog,
        'train_samples': train_n, 'val_samples': len(val_records), 'feature_size': FEAT_SIZE,
        'val_top1_centroid': acc_cent, 'val_top1_group': acc_group, 'elapsed_sec': round(time.time() - t0, 1),
        'dataset_sets': {'sans': 'dataset/glyph_sets/sans_train.jsonl', 'serif': 'dataset/glyph_sets/serif_train.jsonl', 'kai': 'dataset/glyph_sets/kai_train.jsonl', 'val': 'dataset/glyph_sets/val.jsonl', 'manifest': 'dataset/glyph_sets/font_manifest.json'}
    }
    json.dump(metrics, open(os.path.join(MODEL, 'metrics.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('已保存模型:', os.path.join(MODEL, 'glyph_model.json'), '验证 Top-1:', f'{max(acc_cent, acc_group):.2%}', flush=True)

if __name__ == '__main__':
    main()
