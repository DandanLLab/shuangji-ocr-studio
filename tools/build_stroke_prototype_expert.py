#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 SJS3 高清笔画码表渲染 20×20 笔画骨架原型，作为「笔画轨迹专家」并入通用大模型。
目的：通用大模型除字体字形原型外，也直接拥有按笔画中线渲染的原型（尤其覆盖非字体风格/缺笔画字形）。
"""
import os, json, struct, base64, math, gzip
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
G = 20
raw = open('model/stroke_codex.bin', 'rb').read()
assert raw[:4] == b'SJS3'
hlen = struct.unpack('<I', raw[4:8])[0]
hdr = json.loads(raw[8:8+hlen].decode('utf-8'))
base = 8 + hlen
# 取 zh-Hans 为主，其余语言补充 big_model 里可能出现的非简体字符
langs = {x['id']: x for x in hdr['languages']}
# 内存友好：从运行时包头部读取字符表与质心原型，避免直接解析 300MB+ big_model.json 触发 OOM
def load_runtime_meta():
    with gzip.open('web/big_model_runtime.bin.gz', 'rb') as f:
        prefix = f.read(12)
        hlen = struct.unpack('<I', prefix[8:12])[0]
        h = json.loads(f.read(hlen))
        cs = h['meta']['charset']
        lists = h['model']['lists']
        l0 = next((x for x in lists if x['name'] == 'centroid'), lists[0])
        f.seek(12 + hlen + int(l0['offsetBytes']))
        raw = f.read(int(l0['lenBytes']))
    return cs, raw
model_chars, centroid_raw = load_runtime_meta()
charset_need = list(dict.fromkeys(model_chars))
D = G * G
if len(centroid_raw) < len(charset_need) * D:
    raise SystemExit('runtime pack centroid size mismatch')
centroid_by_char = {ch: centroid_raw[i*D:(i+1)*D] for i, ch in enumerate(charset_need)}

def parse_lang(hl):
    off = hl.get('offset', 0); nbytes = hl.get('bytes', 0)
    body = raw[base+off:base+off+nbytes]
    chars = list(hl.get('chars', '')); idx = {}; p = 0
    for i, ch in enumerate(chars):
        idx[ch] = p
        ns = body[p] if p < len(body) else 0; p += 1
        for _ in range(ns):
            np = body[p] if p < len(body) else 0; p += 1 + np * 2
    return chars, idx, body

parsed = {lid: parse_lang(hl) for lid, hl in langs.items()}
order = ['zh-Hans', 'zh-Hant', 'ja', 'ja-Kana', 'ko', 'ko-Jamo', 'zh-Bopomofo', 'latin', 'greek', 'cyrillic', 'symbols', 'font-fallback', 'font-ext']

def strokes_of(ch):
    for lid in order:
        t = parsed.get(lid)
        if not t or ch not in t[1]: continue
        chars, idx, body = t; p = idx[ch]
        ns = body[p]; p += 1; strokes = []
        for _ in range(ns):
            np = body[p]; p += 1; st = []
            for _ in range(np):
                st.append((body[p], body[p+1])); p += 2
            strokes.append(st)
        return strokes
    return None

def render(ch, G=20):
    strokes = strokes_of(ch)
    if not strokes: return None
    pts = [p for st in strokes for p in st]
    if not pts: return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    minX, maxX, minY, maxY = min(xs), max(xs), min(ys), max(ys)
    bw = max(1, maxX - minX); bh = max(1, maxY - minY)
    sc = min((G - 4) / bw, (G - 4) / bh)
    ox = (G - bw * sc) / 2.0; oy = (G - bh * sc) / 2.0
    out = np.zeros((G, G), dtype=np.float32)
    def plot(x, y):
        ix = max(0, min(G-1, int(math.floor((x - minX) * sc + ox))))
        iy = max(0, min(G-1, int(math.floor((y - minY) * sc + oy))))
        out[iy, ix] = 1.0
    for st in strokes:
        if not st: continue
        if len(st) == 1: plot(st[0][0], st[0][1]); continue
        for i in range(1, len(st)):
            x0, y0 = st[i-1]; x1, y1 = st[i]
            dx, dy = x1 - x0, y1 - y0
            steps = max(1, int(math.ceil(math.hypot(dx, dy) * sc * 1.5)))
            for k in range(steps + 1):
                plot(x0 + dx * k / steps, y0 + dy * k / steps)
    # 3×3 轻模糊，贴近字形原型的抗锯齿灰度
    k = np.array([[1,2,1],[2,4,2],[1,2,1]], dtype=np.float32) / 16.0
    pad = np.pad(out, 1, mode='constant')
    blur = np.zeros_like(out)
    for dy in range(3):
        for dx in range(3):
            blur += k[dy, dx] * pad[dy:dy+G, dx:dx+G]
    blur = np.clip(blur / max(1e-6, blur.max()) * 255.0, 0, 255)
    return np.rint(blur).astype(np.uint8)

cosines = []
chars_out = []; cents_out = []; used_lang = {}
missing = []
for ch in charset_need:
    m = render(ch)
    if m is None or float(m.max()) < 1:
        missing.append(ch); continue
    chars_out.append(ch)
    cents_out.append(base64.b64encode(m.tobytes()).decode('ascii'))
    a = np.frombuffer(centroid_by_char[ch], dtype=np.uint8).astype(np.float32)
    b = m.reshape(-1).astype(np.float32)
    den = (np.linalg.norm(a) * np.linalg.norm(b)) or 1
    cosines.append(float(a @ b / den))
cs = np.array(cosines)
print('stroke expert chars', len(chars_out), 'missing', len(missing), 'coverage cosine mean %.3f median %.3f p10 %.3f' % (cs.mean(), np.median(cs), np.percentile(cs, 10)), flush=True)
out = {'name': '笔画轨迹专家 · SJS3 全字符 20×20 渲染骨架（含 font-ext/font-fallback 扩展覆盖）', 'expert_type': 'stroke', 'expert_id': 'sjs3_render20_full', 'priority': 45,
       'charset': ''.join(chars_out), 'centroid': cents_out, 'same_source_feature': True,
       'feature': {'width': G, 'height': G, 'crop': 'ink-bbox', 'inner': 16, 'centroid_align': True},
       'metrics': {'chars': len(chars_out), 'target_chars': len(charset_need), 'missing_chars': ''.join(missing),
                   'languages': order, 'mean_cos_to_glyph_centroid': round(float(cs.mean()), 4),
                   'median_cos_to_glyph_centroid': round(float(np.median(cs)), 4), 'p10_cos_to_glyph_centroid': round(float(np.percentile(cs, 10)), 4),
                   'render': 'SJS3 20×20 2格边距 + 3×3 模糊 | 8-bit 灰度'}}
os.makedirs('model/experts', exist_ok=True)
json.dump(out, open('model/experts/stroke_render_expert.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
rep = {'format': 'shuangji-stroke-render-expert-report', 'created': __import__('time').strftime('%Y-%m-%d %H:%M:%S'),
       'chars': len(chars_out), 'target': len(charset_need), 'missing': ''.join(missing),
       'cosine_mean': round(float(cs.mean()), 4), 'cosine_median': round(float(np.median(cs)), 4), 'cosine_p10': round(float(np.percentile(cs, 10)), 4),
       'bytes': os.path.getsize('model/experts/stroke_render_expert.json')}
os.makedirs('reports', exist_ok=True)
json.dump(rep, open('reports/stroke_render_expert_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('wrote model/experts/stroke_render_expert.json', os.path.getsize('model/experts/stroke_render_expert.json'))
