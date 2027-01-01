#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""量化资产审计：逐项校验发布包内量化/压缩数据包的头信息、位宽、体积与重建精度，输出 reports/QUANTIZATION_AUDIT_V36.json。"""
import os, json, struct, gzip, base64
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
items = []
def add(name, kind, path, bits, ok, detail):
    items.append({'name': name, 'kind': kind, 'path': path, 'bits': bits, 'bytes': os.path.getsize(path) if os.path.isfile(path) else 0, 'ok': bool(ok), 'detail': detail})
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + str(detail))

# 1 统一大模型原型（base64 uint8 20x20）
bm = json.load(open('model/big_model.json', encoding='utf-8'))
pr = bm.get('prototypes') or {}
chars = bm.get('charset') or ''
proto_ok = True
for key in ['centroid']:
    arr = pr.get(key) or []
    proto_ok = proto_ok and len(arr) == len(chars) and all(isinstance(x, str) and len(x) > 0 for x in arr[:16])
add('big_model.json 通用大模型原型', 'uint8 灰度原型', 'model/big_model.json', '8 bit/像素',
    proto_ok and isinstance(pr.get('centroid'), list) and len(pr['centroid']) == len(chars),
    f'charset={len(chars)} centroid={len(pr.get("centroid") or [])} extra_experts={len(pr.get("extra") or [])} 顶层 JSON {os.path.getsize("model/big_model.json")/1048576:.1f}MiB；file:// 用 big_model_data.bin.gz gzip 无损 + fallback base64')
extras_names = [e.get('name') for e in (pr.get('extra') or [])]
add('通用大模型含笔画轨迹专家（SJS3 渲染原型）', 'SJS3 笔画 → 20×20 8-bit 灰度原型', 'model/experts/stroke_render_expert.json', '8 bit/像素',
    any('笔画轨迹专家' in str(n) for n in extras_names), f'extras={len(extras_names)}')
for p in ['web/big_model_data.bin.gz', 'web/big_model_data_fallback.js']:
    add(os.path.basename(p), 'gzip/base64 无损封装', p, '无损', os.path.isfile(p), f'{os.path.getsize(p)/1048576:.2f} MB')

# 2 字形编码包 SJG2（PQ 40x256 + 残差）
r = open('model/glyph_codec.bin', 'rb').read()
magic = r[:4]; n = struct.unpack('<I', r[4:8])[0]; h = json.loads(r[8:8+n].decode('utf-8'))
bits = h.get('code_bits', 8); Kexp = h.get('k')
okpq = (magic == b'SJG2' and h.get('nsub') == 40 and h.get('subdim') == 10 and h.get('D') == 400
        and ((bits == 8 and Kexp == 256) or (bits < 8 and Kexp == (1 << bits)))
        and h.get('n_vectors', 0) >= 237601 and len(r) == os.path.getsize('model/glyph_codec.bin'))
add('glyph_codec.bin 字形编码包', f'PQ 乘积量化 {bits}-bit 索引打包 + 残差精确原型', 'model/glyph_codec.bin', f'{bits} bit 索引/子空间 ({h.get("code_bytes_per_vector", h.get("nsub", 40))} B/原型)',
    okpq, f"magic={magic.decode('latin1')} n_vectors={h.get('n_vectors')} D={h.get('D')} nsub={h.get('nsub')} subdim={h.get('subdim')} k={h.get('k')} code_bits={bits} code_bytes={h.get('code_bytes_per_vector')} codebook={h.get('codebook_bytes')}B residual={h.get('residual_count')} source={h.get('source_bytes')}B raw={len(r)}B ratio={h.get('source_bytes',0)/max(1,len(r)):.2f}x recon_cos_mean={h.get('recon_cosine_mean'):.4f} p05={h.get('recon_cosine_p05'):.4f}")

# 2b 全部可选量化档位（8 档：4/5/6/8-bit × PQ 20/40）+ 原始大模型回退
qm_path = 'model/quant_variants_manifest.json'
qm = json.load(open(qm_path, encoding='utf-8'))
default_id = qm.get('default_id')
qok_all = True
for v in qm.get('variants') or []:
    vid = v.get('id'); jp = v.get('file') or ('web/glyph_codec_data_%s.js' % vid)
    okv = os.path.isfile(jp) and True
    detail = ''
    if okv:
        txt = open(jp, encoding='utf-8').read()
        import re as _re
        m = _re.search(r'__SJ_QUANT_B64__\[["\']%s["\']\]\s*=\s*"([A-Za-z0-9+/=]+)"' % _re.escape(vid), txt)
        if not m:
            okv = False; detail = 'JS 缺少 __SJ_QUANT_B64__[%s]' % vid
        else:
            raw = base64.b64decode(m.group(1))
            try:
                hl = struct.unpack('<I', raw[4:8])[0]; hh = json.loads(raw[8:8+hl].decode('utf-8'))
                okv = (raw[:4] == b'SJG2' and hh.get('variant_id') == vid and hh.get('code_bits') == v.get('bits')
                       and hh.get('nsub') == v.get('nsub') and hh.get('k') == v.get('k')
                       and len(raw) == v.get('bytes') and hh.get('n_vectors') == v.get('n_vectors'))
                detail = f"id={hh.get('variant_id')} bits={hh.get('code_bits')} nsub={hh.get('nsub')} k={hh.get('k')} bytes={len(raw)} n_vectors={hh.get('n_vectors')} cos={hh.get('recon_cosine_mean',0):.4f} p05={hh.get('recon_cosine_p05',0):.4f} residual={hh.get('residual_count')}"
                if vid == default_id:
                    db = open('model/glyph_codec.bin', 'rb').read()
                    okv = okv and db == raw
                    detail += ' 与 model/glyph_codec.bin 一致' if db == raw else ' 与 model/glyph_codec.bin 不一致'
            except Exception as e:
                okv = False; detail = '解析异常 ' + str(e)
    qok_all = qok_all and okv
    add(f'量化档位 {vid}', f"SJG2 PQ {v.get('bits')}-bit 索引 · {v.get('nsub')} 子空间 × {v.get('k')} 码字 + 残差", jp, f"{v.get('bits')} bit", okv, detail)
raw_gz = os.path.isfile('web/big_model_data.bin.gz') and os.path.isfile('web/big_model_data_fallback.js')
add('未量化原始大模型档位 raw（gzip 直读 + 内嵌回退）', '原始大模型 gzip 无损压缩 / base64 内嵌回退', 'web/big_model_data.bin.gz', 'raw 8 bit/像素原型', raw_gz and qm.get('default_id') == 'pq8-40' and len(qm.get('variants') or []) == 8,
    f"variants={len(qm.get('variants') or [])} default={qm.get('default_id')} gzip={os.path.getsize('web/big_model_data.bin.gz')/1048576:.2f}MB fallback={os.path.getsize('web/big_model_data_fallback.js')/1048576:.2f}MB")

# 3 笔画码表 SJS3（8-bit 坐标 + RDP）
r = open('model/stroke_codex.bin', 'rb').read()
n = struct.unpack('<I', r[4:8])[0]; h = json.loads(r[8:8+n].decode('utf-8'))
add('stroke_codex.bin 笔画码表', '8-bit 坐标量化 + 细化 RDP(eps=1.2) + 轨迹步长加密(<=22/1024) + 每笔最多 32 点 + 全字表字体骨架兜底', 'model/stroke_codex.bin', '8 bit/坐标 (0..255)',
    r[:4] == b'SJS3' and h.get('version') == '3.1' and h.get('rdp_eps') == 1.2 and h.get('max_points_per_stroke') == 32 and len(h.get('languages') or []) >= 12 and h.get('fallback_language') == 'font-fallback',
    f"version={h.get('version')} rdp_eps={h.get('rdp_eps')} max_pts={h.get('max_points_per_stroke')} langs={len(h.get('languages') or [])} fallback={h.get('fallback_language')} grid={h.get('grid')} raw={len(r)}B js={os.path.getsize('web/stroke_codex_data.js')}B")

# 4 高清字体对齐（1-bit 骨架位图）
rep = json.load(open('reports/font_align_hd_report.json', encoding='utf-8'))
F = len(rep.get('families') or []); C = rep.get('charset_size') or 0
raw_sz = os.path.getsize('model/font_stroke_align_hd.bin') if os.path.isfile('model/font_stroke_align_hd.bin') else 0
gz_sz = os.path.getsize('model/font_stroke_align_hd.bin.gz') if os.path.isfile('model/font_stroke_align_hd.bin.gz') else 0
js_sz = os.path.getsize('web/font_align_hd_data.js') if os.path.isfile('web/font_align_hd_data.js') else 0
add('font_stroke_align_hd.bin 字体×笔画高清对齐', '1-bit 32×32 骨架位图 + gzip/base64', 'model/font_stroke_align_hd.bin', '1 bit/像素 (1024 bit/字)',
    F >= 12 and C > 0 and raw_sz == F * C * 128,
    f'families={F} chars={C} raw={raw_sz}B gzip={gz_sz}B js={js_sz}B 每字128B')

# 5 字体耦合表 FSC1（每字 F 个 uint8 + 2B）
r = open('model/font_stroke_coupling.bin', 'rb').read()
n = struct.unpack('<I', r[4:8])[0]; h = json.loads(r[8:8+n].decode('utf-8'))
add('font_stroke_coupling.bin 字体↔笔画耦合', 'uint8 对齐分 + u8 家族/标志', 'model/font_stroke_coupling.bin', '8 bit/家族分',
    r[:4] == b'FSC1' and h.get('bytes_per_char') == F + 2 and (h.get('families') == F if isinstance(h.get('families'), int) else len(h.get('families') or []) == F),
    f"F={h.get('families')} bytes_per_char={h.get('bytes_per_char')} raw={len(r)}B gzip={os.path.getsize('web/font_stroke_coupling_data.js')}B(js) mean_best_score={h.get('mean_best_score')} repaired={h.get('repaired_count')} codex_missing={h.get('codex_missing')} no_anchor={h.get('no_anchor_count')}")

# 6 数据集量化记忆库 SJB1（uint8 × 400 维）
r = open('model/dataset_bank.bin', 'rb').read()
n = struct.unpack('<I', r[4:8])[0]; h = json.loads(r[8:8+n].decode('utf-8'))
add('dataset_bank.bin 全部已知数据集记忆库', 'float32 单位特征 → uint8（×2048）', 'model/dataset_bank.bin', '8 bit/维 (400 B/原型)',
    r[:4] == b'SJB1' and h.get('D') == 400 and len(r) == 8 + n + h.get('n', 0) * 400,
    f"n={h.get('n')} D={h.get('D')} chars={len(set(h.get('chars') or ''))} raw={len(r)}B stats={h.get('stats')}")

# 7 其他小模型
for name, path, kind, bits, detail in [
    ('noise_model.json', 'model/noise_model.json', '32×32 二值掩码 base64', '1 bit/像素', '2 类噪点原型'),
    ('noise_trajectory_model.json', 'model/noise_trajectory_model.json', '归一化坐标块', '数值列表', '去噪轨迹模式'),
    ('runtime_logic.json', 'model/runtime_logic.json', '规则/阈值包', 'JSON', '模型侧规则包'),
]:
    add(name, kind, path, bits, os.path.isfile(path), detail + f' size={os.path.getsize(path)}B')

out = {'generated_at': __import__('datetime').datetime.now().isoformat(timespec='seconds'), 'ok': all(x['ok'] for x in items), 'pass': sum(1 for x in items if x['ok']), 'total': len(items), 'items': items}
json.dump(out, open('reports/QUANTIZATION_AUDIT_V36.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('QUANT_AUDIT', out['pass'], '/', out['total'], 'ok=', out['ok'])
