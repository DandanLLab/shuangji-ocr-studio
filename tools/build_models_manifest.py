#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 model/ 下全部训练好的 / 转换好的模型，生成 model/models_manifest.json。"""
import os, json, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)

DESC = {
    'glyph_model.json': ('glyph', '通用字形模型（全量）', '通用字表 7165 字 × 29 字体，全局质心 + sans/serif/kai 分风格原型'),
    'glyph_model_sans.json': ('glyph', 'sans 单风格模型', '只含 sans 风格原型'),
    'glyph_model_serif.json': ('glyph', 'serif 单风格模型', '只含 serif 风格原型'),
    'glyph_model_kai.json': ('glyph', 'kai 单风格模型', '只含 kai 风格原型'),
    'captcha_model.json': ('glyph', '验证码专用字形模型', '106 字符（字母数字 + 常用验证码汉字 + 算术符号），旋转/干扰线/噪点/JPEG 合成训练'),
    'noise_model.json': ('noise', '噪点原型模型', '32×32 掩码原型，2 类雪花噪点'),
    'noise_trajectory_model.json': ('noise_trajectory', '去噪轨迹模型', '轨迹原型模型，用于去噪轨迹匹配'),
}

def main():
    md = os.path.join(ROOT, 'model'); out = []
    for fn in sorted(os.listdir(md)):
        if not fn.endswith('.json') or fn in ('models_manifest.json', 'metrics.json', 'open_source_whitelist.json', 'quant_variants_manifest.json', 'mandatory_benchmark.json', 'stroke_brush_profiles.json', 'builtin_dataset_trajectories.json') or '.before' in fn or '.bak' in fn: continue
        p = os.path.join(md, fn)
        try: m = json.load(open(p, encoding='utf-8'))
        except Exception: continue
        fmt = m.get('format', '')
        if fn == 'big_model.json' and fmt == 'snow-glyph-prototype-model':
            typ, name, desc = 'glyph_big', '通用大模型（全部小模型合并）', '默认加载：由全部小模型合并生成的通用大模型'
        elif fn.startswith('small_model_') and fmt == 'snow-glyph-prototype-model':
            typ, name, desc = 'glyph_small', m.get('name', fn), '对应数据包/范围训练出的小模型，会自动并入通用大模型'
        elif (fn.startswith('imported_') or fn == 'glyph_model.json' and False) and fmt == 'snow-glyph-prototype-model':
            typ, name, desc = 'glyph_imported', m.get('name', fn), '开源模型蒸馏/数据转换得到的 20×20 原型模型（可直接加载或 predict_glyph.py）'
        elif fn == 'noise_model.json':
            typ, name, desc = DESC[fn]
        elif fn == 'noise_trajectory_model.json':
            typ, name, desc = DESC[fn]
        elif fn in DESC:
            typ, name, desc = DESC[fn]
        else:
            typ, name, desc = ('model', m.get('name', fn), m.get('note', ''))
        entry = {'file': fn, 'type': typ, 'format': fmt, 'name': name, 'description': desc, 'bytes': os.path.getsize(p)}
        if 'charset_size' in m: entry['charset_size'] = m['charset_size']
        if 'font_count' in m: entry['font_count'] = m['font_count']
        if 'metrics' in m: entry['metrics'] = m['metrics'] if not isinstance(m['metrics'], list) else {'raw': len(m['metrics'])}
        if 'prototypes' in m and isinstance(m['prototypes'], dict) and 'centroid' in m['prototypes']:
            entry['prototypes'] = len(m['prototypes']['centroid'])
        out.append(entry)
    # 排序：通用/专用/转换/噪点/轨迹
    order = {'glyph_big': 0, 'glyph': 1, 'glyph_small': 2, 'glyph_imported': 3, 'noise': 4, 'noise_trajectory': 5, 'model': 6}
    out.sort(key=lambda x: (order.get(x['type'], 9), x['file']))
    manifest = {'format': 'snow-glyph-models-manifest', 'version': '2.0', 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'count': len(out), 'models': out,
                'note': '全部为本地训练/转换产物；网页「通用模型加载」可加载 glyph / noise / noise_trajectory 模型文件，predict_glyph.py / test_captcha.py 可加载任意 snow-glyph-prototype-model。'}
    json.dump(manifest, open(os.path.join(md, 'models_manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f'已生成 model/models_manifest.json：{len(out)} 个模型')
    for e in out: print(' -', e['file'], e.get('charset_size', ''), e['type'])
if __name__ == '__main__': main()
