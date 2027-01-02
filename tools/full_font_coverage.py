#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全量字形覆盖：把大模型 4 个基础列表里全零占位的新字符补齐为真实字体原型。

背景：expand_utf8_full_charset.py 扩充 62,262 个新字符时，只训练了 centroid 主原型，
by_group 的 sans / serif / kai 三个风格组追加的是 400 字节全零占位（norm=1），
导致 sans/serif/kai 三个列表对 62,262 字实际为空。本脚本按风格选字体补渲染真实原型，
不增加字符表、不增加列表长度，只把零占位替换成真实字形，实现 69,427 字 4 原型全量覆盖。

用法：python3 tools/full_font_coverage.py [--dry-run] [--styles sans,serif,kai] [--limit N] [--workers 2]
"""
import argparse, base64, json, os, shutil, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont, TTCollection

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from train_alnum_captcha_expert import feature_like_frontend

BIG = ROOT / 'model' / 'big_model.json'
PRIVATE_REPORT = Path('/home/user/Doubao/chats/38463293741099778/full_font_coverage_report_20270102.json')
ZERO_B64 = base64.b64encode(bytes(400)).decode('ascii')

# 每档按优先级排列；{ROOT} 相对仓库根。TTC 第三项是字体索引。
STYLE_FONTS = {
    'sans': [
        ('{ROOT}/dataset/fonts/harmonyos/HarmonyOS_SansSC_Regular.ttf', 0),
        ('{ROOT}/dataset/fonts/public_extra/MiSans-Regular.ttf', 0),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont_upper.ttf', 0),
        ('/usr/share/fonts/truetype/freefont/FreeSerif.ttf', 0),
        ('{ROOT}/dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
    ],
    'serif': [
        ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2),
        ('/usr/share/fonts/truetype/arphic/uming.ttc', 0),
        ('/usr/share/fonts/truetype/freefont/FreeSerif.ttf', 0),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont_upper.ttf', 0),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
        ('{ROOT}/dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
    ],
    'kai': [
        ('{ROOT}/dataset/fonts/public_extra/LXGWWenKai-Regular.ttf', 0),
        ('/usr/share/fonts/truetype/arphic/ukai.ttc', 0),
        ('/usr/share/fonts/truetype/arphic-gkai00mp/gkai00mp.ttf', 0),
        ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc', 2),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
        ('/usr/share/fonts/truetype/freefont/FreeSerif.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont.ttf', 0),
        ('/usr/share/fonts/truetype/unifont/unifont_upper.ttf', 0),
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0),
    ],
}

_FONT_CACHE = {}
_CMAP_CACHE = {}


def _font(path, idx, size):
    key = (path, idx, size)
    f = _FONT_CACHE.get(key)
    if f is None:
        f = ImageFont.truetype(path, size, index=idx or 0)
        _FONT_CACHE[key] = f
    return f


def _cmap(path, idx):
    key = (path, idx)
    cm = _CMAP_CACHE.get(key)
    if cm is None:
        try:
            if path.endswith('.ttc'):
                c = TTCollection(path, lazy=True)
                f = c.fonts[min(idx or 0, len(c.fonts) - 1)]
                cm = set(f.getBestCmap().keys()); c.close()
            else:
                f = TTFont(path, lazy=True); cm = set(f.getBestCmap().keys()); f.close()
        except Exception:
            cm = set()
        _CMAP_CACHE[key] = cm
    return cm


def _render(ch, path, idx, size=44, W=96, H=96):
    try:
        font = _font(path, idx, size)
        tile = Image.new('L', (W, H), 248)
        d = ImageDraw.Draw(tile)
        bb = d.textbbox((0, 0), ch, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= 0 or th <= 0:
            return None
        if tw > W - 8 or th > H - 8:
            sc = min((W - 8) / tw, (H - 8) / th)
            size2 = max(8, int(size * sc))
            font = _font(path, idx, size2)
            bb = d.textbbox((0, 0), ch, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if tw <= 0 or th <= 0:
                return None
        d.text(((W - tw) // 2 - bb[0], (H - th) // 2 - bb[1]), ch, font=font, fill=38)
        return tile
    except Exception:
        return None


def _quant(feature):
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


def gen_chunk(args):
    style, chars = args
    fonts = [(p.replace('{ROOT}', str(ROOT)), idx) for p, idx in STYLE_FONTS[style]]
    out = []
    used = {}
    for ch in chars:
        cp = ord(ch)
        got = ZERO_B64
        used_name = None
        for path, idx in fonts:
            if not os.path.isfile(path):
                continue
            if cp not in _cmap(path, idx):
                continue
            tile = _render(ch, path, idx)
            if tile is None:
                continue
            b64 = _quant(feature_like_frontend(tile, 20))
            if b64:
                got = b64
                used_name = path
                break
        if used_name:
            used[used_name] = used.get(used_name, 0) + 1
        out.append(got)
    return out, used


def is_zero_proto(s):
    if not isinstance(s, str) or not s or s == ZERO_B64:
        return True
    try:
        b = base64.b64decode(s)
        return len(b) < 400 or not any(b)
    except Exception:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--styles', default='sans,serif,kai')
    ap.add_argument('--limit', type=int, default=0, help='每档只补前 N 个（调试）')
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--chunk', type=int, default=300)
    a = ap.parse_args()
    styles = [s.strip() for s in a.styles.split(',') if s.strip()]
    t0 = time.time()
    print('loading', BIG, '...', flush=True)
    big = json.load(open(BIG, encoding='utf-8'))
    charset = big['charset']
    C = len(charset)
    proto = big.setdefault('prototypes', {})
    by = proto.setdefault('by_group', {})
    print('charset', C, 'size', round(os.path.getsize(BIG) / 1048576, 1), 'MB', flush=True)

    summary = {'started_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'charset_size': C, 'styles': {}}
    for style in styles:
        if style not in STYLE_FONTS:
            raise SystemExit('未知风格: ' + style)
        arr = by.get(style)
        if not isinstance(arr, list):
            arr = []
        if len(arr) < C:
            arr = list(arr) + [ZERO_B64] * (C - len(arr))
        missing = [i for i, s in enumerate(arr) if is_zero_proto(s)]
        print('[%s] missing prototypes: %d / %d' % (style, len(missing), C), flush=True)
        st = {'missing': len(missing), 'filled': 0, 'failed': 0, 'fonts_used': {}, 'time_s': 0}
        if a.dry_run or not missing:
            summary['styles'][style] = st
            continue
        work = missing[:a.limit] if a.limit else missing
        chunks = []
        for k in range(0, len(work), a.chunk):
            idxs = work[k:k + a.chunk]
            chunks.append((idxs, ''.join(charset[i] for i in idxs)))
        ts = time.time()
        done = 0
        if a.workers and a.workers > 1:
            with ProcessPoolExecutor(max_workers=a.workers) as ex:
                results = ex.map(gen_chunk, [(style, cs) for _, cs in chunks])
                for (idxs, _), (vals, used) in zip(chunks, results):
                    for i, v in zip(idxs, vals):
                        if is_zero_proto(v):
                            st['failed'] += 1
                        else:
                            arr[i] = v; st['filled'] += 1
                    for f, n in used.items():
                        st['fonts_used'][f] = st['fonts_used'].get(f, 0) + n
                    done += len(idxs)
                    if done % 3000 < a.chunk or done == len(work):
                        print('  [%s] %d/%d filled=%d failed=%d %.1fs' % (style, done, len(work), st['filled'], st['failed'], time.time() - ts), flush=True)
        else:
            for idxs, cs in chunks:
                vals, used = gen_chunk((style, cs))
                for i, v in zip(idxs, vals):
                    if is_zero_proto(v):
                        st['failed'] += 1
                    else:
                        arr[i] = v; st['filled'] += 1
                for f, n in used.items():
                    st['fonts_used'][f] = st['fonts_used'].get(f, 0) + n
                done += len(idxs)
                if done % 3000 < a.chunk or done == len(work):
                    print('  [%s] %d/%d filled=%d failed=%d %.1fs' % (style, done, len(work), st['filled'], st['failed'], time.time() - ts), flush=True)
        st['time_s'] = round(time.time() - ts, 1)
        by[style] = arr
        summary['styles'][style] = st
        if a.dry_run:
            continue
        # 每档完成后立即写盘（先备份一次），避免后续风格失败白做
        bak = BIG.with_suffix('.json.bak_before_full_coverage')
        if not bak.exists():
            shutil.copy2(BIG, bak)
        tmp = BIG.with_suffix('.json.tmp_fullcov')
        print('  saving', BIG, '...', flush=True)
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(big, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, BIG)
        print('  [%s] saved, size %.1f MB' % (style, os.path.getsize(BIG) / 1048576), flush=True)

    summary['elapsed_s'] = round(time.time() - t0, 1)
    summary['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if not a.dry_run:
        try:
            PRIVATE_REPORT.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
            print('private report ->', PRIVATE_REPORT)
        except Exception as e:
            print('report write failed', e)


if __name__ == '__main__':
    main()
