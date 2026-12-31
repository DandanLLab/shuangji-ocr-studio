#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从完整字形模型拆分出分风格通用模型文件（sans / serif / kai），并生成 model/models_manifest.json。
每个分风格模型都可直接被 predict_glyph.py / 网页「加载模型文件」/ glyph_lib.mjs 加载。
用法：python3 tools/split_glyph_models.py
"""
import os, json, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
M = os.path.join(ROOT, 'model')

def main():
    full = json.load(open(os.path.join(M, 'glyph_model.json'), encoding='utf-8'))
    by = full.get('prototypes', {}).get('by_group', {})
    outputs = []
    for g, protos in by.items():
        if not protos: continue
        sub = dict(full)
        sub['name'] = f'{full.get("name", "通用字形模型")} · {g} 单风格模型'
        sub['style'] = g
        sub['prototypes'] = {'centroid': protos, 'by_group': {g: protos}}
        fp = os.path.join(M, f'glyph_model_{g}.json')
        json.dump(sub, open(fp, 'w', encoding='utf-8'), ensure_ascii=False)
        outputs.append({'file': f'glyph_model_{g}.json', 'style': g, 'charset_size': sub.get('charset_size'),
                        'metrics': sub.get('metrics', {}), 'bytes': os.path.getsize(fp)})
    # 清理旧的重复/临时模型文件（保留规范模型）
    keep = {'glyph_model.json', 'glyph_model_sans.json', 'glyph_model_serif.json', 'glyph_model_kai.json',
            'noise_model.json', 'noise_trajectory_model.json', 'metrics.json', 'models_manifest.json'}
    removed = []
    for n in os.listdir(M):
        if n.endswith('.json') and n not in keep:
            try: os.remove(os.path.join(M, n)); removed.append(n)
            except Exception: pass
    manifest = {
        'format': 'snow-glyph-models-manifest', 'version': '1.0', 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'models': [
            {'file': 'glyph_model.json', 'type': 'glyph', 'name': full.get('name'), 'description': '全量通用字形模型：全局质心 + sans/serif/kai 分风格原型（推荐优先加载，验证准确率最高）', 'charset_size': full.get('charset_size'), 'font_count': len(full.get('fonts', [])), 'metrics': full.get('metrics', {}), 'bytes': os.path.getsize(os.path.join(M, 'glyph_model.json'))},
            *[dict(type='glyph', name=f'{g} 单风格模型', description=f'只含 {g} 风格原型的通用字形模型，体积更小，适合已知字体风格时加载', **o) for o, g in zip(outputs, [o['style'] for o in outputs])],
            {'file': 'noise_model.json', 'type': 'noise', 'name': '通用雪花噪点原型模型（32×32 掩码）', 'description': '从噪点样本训练的噪点原型（长图雪花轨迹 / 方形单字雪花），网页「识别框内文字」可加载', 'bytes': os.path.getsize(os.path.join(M, 'noise_model.json'))},
            {'file': 'noise_trajectory_model.json', 'type': 'noise_trajectory', 'name': '去噪轨迹模型', 'description': '按去噪轨迹块匹配并清除噪点，可量化训练/自检', 'bytes': os.path.getsize(os.path.join(M, 'noise_trajectory_model.json'))},
        ],
        'removed_duplicates': removed,
    }
    json.dump(manifest, open(os.path.join(M, 'models_manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('已拆分分风格模型：', ', '.join(o['file'] for o in outputs), '· 清理重复模型:', removed or '无')

if __name__ == '__main__': main()
