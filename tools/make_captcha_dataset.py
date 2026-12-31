#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成验证码识别测试素材（通用 + 特殊类型，带 JSONL 标签）。
用法：python3 tools/make_captcha_dataset.py [--out dataset/captcha] [--per-type 12]

输出：
  dataset/captcha/images/*.png
  dataset/captcha/captcha.jsonl          每行 {id,type,label,image,width,height,charset,bg,difficulty,noise,tags}
  dataset/captcha/general_captcha.jsonl  通用验证码子集
  dataset/captcha/special_captcha.jsonl  特殊验证码子集
  dataset/captcha/manifest.json
  dataset/captcha/preview_general.png / preview_special.png  带标签预览图
"""
import os, json, math, random, argparse, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

LATIN_FONTS = [
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf',
    '/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf',
    '/usr/share/fonts/truetype/lato/Lato-Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf',
]
CJK_FONTS = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/arphic/ukai.ttc',
    '/usr/share/fonts/truetype/arphic/uming.ttc',
]

ALNUM = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789'
DIGITS = '0123456789'
CHINESE = '雪花噪点清晰识别文字图片验证安全登录注册成功数据模型轨迹测试样本信号密码网络系统验证码输入汉字字母数字'
MATH_OPS = '+-×'

def pick_font(paths, size, rng):
    for p in paths:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: pass
    return ImageFont.load_default()

def rand_color(rng, lo=20, hi=110):
    return tuple(int(rng.integers(lo, hi)) for _ in range(3))

def light_background(w, h, rng, snow=0.0):
    """浅色渐变/纸纹底，可选雪花噪点底（白底上的浅灰/淡彩小点）。"""
    base = rng.integers(238, 255)
    yy = np.linspace(0, 1, h)[:, None]
    arr = np.ones((h, w, 3), dtype=np.float32) * base
    tint = np.array([rng.integers(-6, 7), rng.integers(-6, 7), rng.integers(-4, 7)], dtype=np.float32)
    arr += yy[..., None] * tint[None, None, :]
    if snow > 0:
        n = int(w * h * snow)
        ys = rng.integers(0, h, n); xs = rng.integers(0, w, n)
        arr[ys, xs] = rng.integers(140, 225, (n, 1))
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, 'RGB').convert('RGBA')

def dark_background(w, h, rng):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        t = y / max(1, h - 1)
        arr[y, :, :] = [int(10 + 18 * t), int(18 + 26 * t), int(30 + 34 * t)]
    return Image.fromarray(arr, 'RGB').convert('RGBA')

def draw_char_layer(w, h, text, fonts, rng, size, color_mode='dark', jitter=4, rotate=12, spacing=1.0, outline=False):
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    n = len(text)
    usable = w * 0.86
    slot = usable / max(1, n)
    x = (w - usable) / 2
    for ch in text:
        fs = int(size * rng.uniform(0.88, 1.08))
        font = pick_font(fonts, fs, rng)
        tile = Image.new('RGBA', (fs * 2, fs * 2), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        if color_mode == 'light':
            col = (int(rng.integers(220, 256)), int(rng.integers(220, 256)), int(rng.integers(220, 256)), 255)
        else:
            col = rand_color(rng, 15, 105) + (255,)
        try:
            bbox = td.textbbox((0, 0), ch, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        except Exception:
            tw, th = fs, fs
        ox = (fs * 2 - tw) // 2 - bbox[0]
        oy = (fs * 2 - th) // 2 - bbox[1]
        if outline:
            for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                td.text((ox + dx, oy + dy), ch, font=font, fill=col)
            td.text((ox, oy), ch, font=font, fill=(20, 20, 20, 255))
        else:
            td.text((ox, oy), ch, font=font, fill=col)
        ang = float(rng.uniform(-rotate, rotate))
        tile = tile.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
        cx = x + slot * (rng.uniform(-0.06, 0.06) + 0.0) + (slot - fs * 2) / 2
        cy = (h - fs * 2) / 2 + rng.uniform(-jitter, jitter)
        layer.alpha_composite(tile, (int(cx), int(cy)))
        x += slot * spacing
    return layer

def add_lines(img, rng, n_lines=3, dark=True, curved=True):
    w, h = img.size
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n_lines):
        if dark: col = rand_color(rng, 70, 170) + (int(rng.integers(90, 190)),)
        else: col = tuple(int(v) for v in rng.integers(120, 230, 3)) + (int(rng.integers(80, 170)),)
        y0 = rng.uniform(2, h - 2); y1 = rng.uniform(2, h - 2)
        if curved:
            pts = []
            for t in np.linspace(0, 1, 12):
                px = t * w
                py = y0 * (1 - t) + y1 * t + math.sin(t * math.pi * rng.uniform(0.8, 2.4)) * rng.uniform(-h * 0.14, h * 0.14)
                pts.append((px, py))
            d.line(pts, fill=col, width=int(rng.integers(1, 3)))
        else:
            d.line([(0, y0), (w, y1)], fill=col, width=int(rng.integers(1, 3)))
    return Image.alpha_composite(img, layer)

def add_dots(img, rng, count=120, dark=True):
    w, h = img.size
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x = rng.uniform(0, w); y = rng.uniform(0, h)
        r = float(rng.uniform(0.5, 1.8))
        if dark: col = rand_color(rng, 70, 180) + (int(rng.integers(90, 190)),)
        else: col = tuple(int(v) for v in rng.integers(120, 240, 3)) + (int(rng.integers(80, 180)),)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    return Image.alpha_composite(img, layer)

def add_arcs(img, rng, count=2, dark=True):
    w, h = img.size
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x0 = rng.uniform(-w * 0.2, w * 0.7); y0 = rng.uniform(-h * 0.4, h * 0.6)
        x1 = x0 + rng.uniform(w * 0.3, w * 0.8); y1 = y0 + rng.uniform(h * 0.5, h * 1.4)
        col = rand_color(rng, 70, 150) + (int(rng.integers(80, 170)),)
        d.arc([x0, y0, x1, y1], rng.uniform(0, 180), rng.uniform(190, 360), fill=col, width=int(rng.integers(1, 3)))
    return Image.alpha_composite(img, layer)

def add_snow_specks(img, rng, density=0.004, long_tracks=0, dark=True):
    w, h = img.size
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    n = int(w * h * density)
    for _ in range(n):
        x = rng.uniform(0, w); y = rng.uniform(0, h)
        r = float(rng.uniform(0.6, 2.3))
        lv = int(rng.integers(80, 190)) if dark else int(rng.integers(150, 235))
        col = (lv, lv, lv, int(rng.integers(110, 200)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    for _ in range(long_tracks):
        x = rng.uniform(0, w) if rng.random() < 0.5 else rng.choice([rng.uniform(0, w * 0.15), rng.uniform(w * 0.85, w)])
        y = rng.uniform(0, h)
        for k in range(int(rng.integers(4, 9))):
            r = float(rng.uniform(0.8, 2.2))
            lv = int(rng.integers(100, 190)) if dark else int(rng.integers(170, 240))
            d.ellipse([x - r, y - r, x + r, y + r], fill=(lv, lv, lv, int(rng.integers(100, 180))))
            x += rng.uniform(-10, 10); y += rng.uniform(-10, 10)
    return Image.alpha_composite(img, layer)

def distort_wave(img, rng, amp=3.0, freq=0.035):
    arr = np.asarray(img.convert('RGB'))
    h, w = arr.shape[:2]
    out = np.empty_like(arr)
    phase = rng.uniform(0, math.pi * 2); phase2 = rng.uniform(0, math.pi * 2)
    for y in range(h):
        dy = int(round(amp * math.sin(y * freq * 2.2 + phase)))
        row = np.roll(arr[y], dy, axis=0)
        out[y] = row
    for x in range(w):
        dx = int(round(amp * 0.55 * math.sin(x * freq + phase2)))
        out[:, x] = np.roll(out[:, x], dx, axis=0)
    return Image.fromarray(out, 'RGB').convert('RGBA')

def finish(img, rng, jpeg=False, blur=0.0):
    img = img.convert('RGB')
    if blur > 0: img = img.filter(ImageFilter.GaussianBlur(blur))
    if jpeg:
        import io
        buf = io.BytesIO(); img.save(buf, format='JPEG', quality=int(rng.integers(55, 86)))
        buf.seek(0); img = Image.open(buf).convert('RGB')
    return img

def gen_one(kind, rng):
    """返回 (PIL.Image, label, charset, bg, difficulty, noise_desc, is_special)"""
    if kind == 'general_mixed':
        w, h = 190, 60; n = int(rng.integers(4, 6))
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(34, 42)), color_mode='dark', jitter=4, rotate=int(rng.integers(0, 16)), spacing=float(rng.uniform(0.92, 1.04)))
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(2, 5)), dark=True)
        img = add_dots(img, rng, count=int(rng.integers(60, 180)), dark=True)
        img = add_arcs(img, rng, count=int(rng.integers(0, 3)))
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.5)))
        return img, text, 'alnum', 'light', 'normal', 'lines+dots+arcs+jpeg', False
    if kind == 'general_digits':
        w, h = 150, 52; n = 4
        text = ''.join(rng.choice(list(DIGITS)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(30, 38)), color_mode='dark', jitter=3, rotate=int(rng.integers(0, 12)), spacing=float(rng.uniform(0.96, 1.08)))
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(1, 4)), dark=True)
        img = add_dots(img, rng, count=int(rng.integers(40, 130)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.45)))
        return img, text, 'digits', 'light', 'easy', 'lines+dots', False
    if kind == 'general_clean':
        w, h = 160, 54; n = int(rng.integers(4, 6))
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(32, 40)), color_mode='dark', jitter=1, rotate=3, spacing=1.0)
        img = Image.alpha_composite(canvas, layer)
        img = add_dots(img, rng, count=int(rng.integers(0, 20)), dark=True)
        img = finish(img, rng)
        return img, text, 'alnum', 'light', 'easy', 'clean', False
    if kind == 'long_strip':
        n = int(rng.integers(8, 11)); w, h = 76 * n, 78
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = light_background(w, h, rng, snow=0.002)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(40, 50)), color_mode='dark', jitter=5, rotate=int(rng.integers(0, 14)), spacing=1.0)
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(1, 4)), dark=True, curved=True)
        img = add_snow_specks(img, rng, density=0.0018, long_tracks=int(rng.integers(2, 7)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.4)))
        return img, text, 'alnum', 'light', 'normal', 'long strip + snow specks', True
    if kind == 'chinese':
        n = 4; w, h = 190, 64
        text = ''.join(rng.choice(list(CHINESE)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, CJK_FONTS, rng, size=int(rng.integers(38, 46)), color_mode='dark', jitter=3, rotate=int(rng.integers(0, 8)), spacing=1.0)
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(1, 4)), dark=True)
        img = add_dots(img, rng, count=int(rng.integers(50, 150)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.35)))
        return img, text, 'chinese', 'light', 'hard', 'chinese 4 chars + lines', True
    if kind == 'math':
        a = int(rng.integers(1, 10)); b = int(rng.integers(1, 10)); op = str(rng.choice(list(MATH_OPS)))
        text = f'{a}{op}{b}=?'
        w, h = 180, 62
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(34, 42)), color_mode='dark', jitter=3, rotate=5, spacing=0.98)
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(0, 3)), dark=True)
        img = add_dots(img, rng, count=int(rng.integers(30, 120)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.4)))
        return img, text, 'math', 'light', 'special', 'arithmetic expression', True
    if kind == 'hollow_dark':
        n = 4; w, h = 170, 58
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = dark_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(34, 42)), color_mode='light', jitter=3, rotate=int(rng.integers(0, 10)), spacing=1.0, outline=True)
        img = Image.alpha_composite(canvas, layer)
        img = add_lines(img, rng, n_lines=int(rng.integers(1, 4)), dark=False)
        img = add_dots(img, rng, count=int(rng.integers(50, 150)), dark=False)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.35)))
        return img, text, 'alnum', 'dark', 'hard', 'hollow outline on dark bg', True
    if kind == 'snow_heavy':
        n = 4; w, h = 180, 58
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(34, 42)), color_mode='dark', jitter=3, rotate=int(rng.integers(0, 10)), spacing=1.0)
        img = Image.alpha_composite(canvas, layer)
        img = add_snow_specks(img, rng, density=0.012, long_tracks=int(rng.integers(8, 16)), dark=True)
        img = add_lines(img, rng, n_lines=int(rng.integers(0, 2)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.4)))
        return img, text, 'alnum', 'light', 'hard', 'heavy snow specks/trajectories', True
    if kind == 'wavy':
        n = 5; w, h = 200, 64
        text = ''.join(rng.choice(list(ALNUM)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(34, 42)), color_mode='dark', jitter=6, rotate=int(rng.integers(4, 16)), spacing=0.94)
        img = Image.alpha_composite(canvas, layer)
        img = distort_wave(img, rng, amp=float(rng.uniform(1.5, 4.0)))
        img = add_lines(img, rng, n_lines=int(rng.integers(2, 4)), dark=True)
        img = add_dots(img, rng, count=int(rng.integers(50, 150)), dark=True)
        img = finish(img, rng, jpeg=True, blur=float(rng.uniform(0, 0.35)))
        return img, text, 'alnum', 'light', 'hard', 'wave distortion + rotation', True
    if kind == 'tiny':
        n = 4; w, h = 100, 34
        text = ''.join(rng.choice(list(DIGITS)) for _ in range(n))
        canvas = light_background(w, h, rng)
        layer = draw_char_layer(w, h, text, LATIN_FONTS, rng, size=int(rng.integers(20, 26)), color_mode='dark', jitter=2, rotate=5, spacing=0.98)
        img = Image.alpha_composite(canvas, layer)
        img = add_dots(img, rng, count=int(rng.integers(20, 70)), dark=True)
        img = finish(img, rng, jpeg=True, blur=0.25)
        return img, text, 'digits', 'light', 'hard', 'tiny low-res 100x34', True
    raise ValueError(kind)

KINDS = [
    ('general_mixed', 'general'), ('general_digits', 'general'), ('general_clean', 'general'),
    ('long_strip', 'special'), ('chinese', 'special'), ('math', 'special'), ('hollow_dark', 'special'),
    ('snow_heavy', 'special'), ('wavy', 'special'), ('tiny', 'special'),
]

def contact_sheet(recs, out_path, cols=4, cell_w=240, cell_h=112):
    rows = int(math.ceil(len(recs) / cols))
    sheet = Image.new('RGB', (cols * cell_w, rows * cell_h), (245, 247, 250))
    d = ImageDraw.Draw(sheet)
    font = pick_font(LATIN_FONTS, 13, None)
    for i, r in enumerate(recs):
        im = Image.open(os.path.join(ROOT, r['image'])).convert('RGB')
        im.thumbnail((cell_w - 16, cell_h - 34), Image.Resampling.LANCZOS)
        cx = (i % cols) * cell_w; cy = (i // cols) * cell_h
        sheet.paste(im, (cx + 8, cy + 6))
        d.text((cx + 8, cy + cell_h - 24), r['type'] + '  ->  ' + r['label'], fill=(30, 41, 59), font=font)
    sheet.save(out_path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'dataset', 'captcha'))
    ap.add_argument('--per-type', type=int, default=12)
    ap.add_argument('--seed', type=int, default=20261231)
    a = ap.parse_args()
    out = a.out
    img_dir = os.path.join(out, 'images')
    os.makedirs(img_dir, exist_ok=True)
    for fn in os.listdir(img_dir):
        if fn.endswith('.png'): os.remove(os.path.join(img_dir, fn))
    rng = np.random.default_rng(a.seed)
    random.seed(a.seed)
    recs = []
    preview_by_kind = {}
    for kind, group in KINDS:
        for i in range(a.per_type):
            img, label, charset, bg, difficulty, noise, special = gen_one(kind, rng)
            sid = f'{kind}-{i+1:03d}'
            rel = f'dataset/captcha/images/{sid}.png'
            img.save(os.path.join(ROOT, rel))
            rec = {
                'id': sid, 'type': kind, 'group': group, 'label': label,
                'image': rel, 'width': img.width, 'height': img.height,
                'charset': charset, 'bg': bg, 'difficulty': difficulty,
                'noise': noise, 'special': special,
                'tags': ['captcha', '验证码', kind, '通用验证码' if group == 'general' else '特殊验证码'],
            }
            recs.append(rec)
            if len(preview_by_kind.setdefault(kind, [])) < 6:
                preview_by_kind[kind].append(rec)
    all_jsonl = os.path.join(out, 'captcha.jsonl')
    with open(all_jsonl, 'w', encoding='utf-8') as f:
        for r in recs: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    gen = [r for r in recs if r['group'] == 'general']
    spe = [r for r in recs if r['group'] == 'special']
    for name, arr in [('general_captcha.jsonl', gen), ('special_captcha.jsonl', spe)]:
        with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
            for r in arr: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    manifest = {
        'name': '雪花噪点实验 · 验证码识别测试素材',
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'total': len(recs), 'general': len(gen), 'special': len(spe),
        'types': {k: sum(1 for r in recs if r['type'] == k) for k, _ in KINDS},
        'charset_rules': {
            'alnum': 'A-Z a-z 0-9（去掉易混淆的 I/O/l/0/1 等）', 'digits': '0-9',
            'chinese': '常用验证码汉字池', 'math': '0-9 + - × = ?',
        },
        'files': {
            'images': 'dataset/captcha/images/', 'all': 'dataset/captcha/captcha.jsonl',
            'general': 'dataset/captcha/general_captcha.jsonl', 'special': 'dataset/captcha/special_captcha.jsonl',
            'preview_general': 'dataset/captcha/preview_general.png', 'preview_special': 'dataset/captcha/preview_special.png',
            'eval_script': 'tools/test_captcha.py',
        },
        'note': '合成测试素材，仅用于本地识别效果验证与模型训练测试，不含任何真实网站验证码。',
    }
    json.dump(manifest, open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    contact_sheet([r for k, _ in KINDS if _ == 'general' for r in preview_by_kind[k]], os.path.join(out, 'preview_general.png'))
    contact_sheet([r for k, _ in KINDS if _ == 'special' for r in preview_by_kind[k]], os.path.join(out, 'preview_special.png'))
    print(f'生成完成：{len(recs)} 张（通用 {len(gen)} / 特殊 {len(spe)}），目录：{out}')

if __name__ == '__main__':
    main()
