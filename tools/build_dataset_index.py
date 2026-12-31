#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 dataset/ 与 model/，生成 dataset/datasets_index.json，列出包内全部数据集/模型/工具。"""
import os, json, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)

def size_of(p):
    return os.path.getsize(p) if os.path.exists(p) else 0

def main():
    di = os.path.join(ROOT, 'dataset'); mi = os.path.join(ROOT, 'model')
    defs = [
        ('dataset/dataset.jsonl', '雪花/噪点/文字示例数据集（JSONL，18 条）', 'snow-glyph-dataset-jsonl'),
        ('dataset/text_samples.jsonl', '示例文字样本（雪 花 噪 点 清 字）', 'snow-glyph-dataset-jsonl'),
        ('dataset/noise.jsonl', '示例雪花噪点样本', 'snow-glyph-dataset-jsonl'),
        ('dataset/noise_trajectories.jsonl', '去噪轨迹数据集样例（由示例噪点派生，可用于训练轨迹模型）', 'snow-noise-trajectory-dataset'),
        ('dataset/web_export_full.json', '网页工具可直接导入的完整数据集（3 个页面数据集）', 'web-export'),
        ('dataset/common_chars_fontcmap.txt', '通用字表（汉字 6763 + ASCII 94 + 全角字母数字 62 + 中文标点 30 + 常见符号 47 + 日文假名 169 = 7165）', 'charset'),
        ('dataset/charset_manifest.json', '通用字表来源与分类统计', 'charset-manifest'),
        ('dataset/glyph_sets/sans_train.jsonl', '黑体/无衬线字体组训练集', 'snow-glyph-dataset-jsonl'),
        ('dataset/glyph_sets/serif_train.jsonl', '宋体/明体/衬线字体组训练集', 'snow-glyph-dataset-jsonl'),
        ('dataset/glyph_sets/kai_train.jsonl', '楷体字体组训练集', 'snow-glyph-dataset-jsonl'),
        ('dataset/glyph_sets/val.jsonl', '通用验证集（随机字体 + 轨迹扰动）', 'snow-glyph-dataset-jsonl'),
        ('dataset/glyph_sets/font_manifest.json', '全部字体清单（29 种：黑/宋/楷/日文/等宽，含码表字数）', 'font-manifest'),
        ('model/glyph_model.json', '已训练全量字形原型模型（全局质心 + sans/serif/kai 分风格原型）', 'snow-glyph-prototype-model'),
        ('model/glyph_model_sans.json', '已训练黑体单风格字形模型', 'snow-glyph-prototype-model'),
        ('model/glyph_model_serif.json', '已训练宋体单风格字形模型', 'snow-glyph-prototype-model'),
        ('model/glyph_model_kai.json', '已训练楷体单风格字形模型', 'snow-glyph-prototype-model'),
        ('model/noise_model.json', '已训练噪点原型模型（32×32 掩码）', 'snow-noise-prototype-model'),
        ('model/models_manifest.json', '模型清单（类型/描述/大小/指标）', 'snow-glyph-models-manifest'),
        ('model/metrics.json', '字形模型训练/验证指标', 'metrics'),
        ('model/noise_trajectory_model.json', '去噪轨迹模型（CLI 训练产物）', 'snow-noise-trajectory-model'),
    ]
    defs += [
        ('model/captcha_model.json', '验证码专用字形模型（106 字符：字母数字 + 常用验证码汉字 + 算术符号）', 'snow-glyph-prototype-model'),
        ('model/imported_ddddocr_teacher_model.json', '开源模型蒸馏转换模型（ddddocr 教师标签 → 本包 20×20 原型模型）', 'snow-glyph-prototype-model'),
        ('dataset/captcha/captcha.jsonl', '验证码测试素材（120 张合成：通用 36 + 特殊 84，含标签）', 'captcha-dataset-jsonl'),
        ('dataset/captcha/general_captcha.jsonl', '通用验证码素材子集（36 张）', 'captcha-dataset-jsonl'),
        ('dataset/captcha/special_captcha.jsonl', '特殊验证码素材子集（84 张：长条雪花/汉字/算术/深色空心/重雪花/波浪/超小）', 'captcha-dataset-jsonl'),
        ('dataset/captcha/preview_general.png', '通用验证码素材带标签预览图', 'preview-image'),
        ('dataset/captcha/preview_special.png', '特殊验证码素材带标签预览图', 'preview-image'),
        ('dataset/imported_ddddocr_teacher/dataset.jsonl', 'ddddocr 蒸馏转换数据包（571 条单字样本，含 mask32/裁剪图）', 'snow-glyph-dataset-jsonl'),
        ('dataset/imported_ddddocr_teacher/web_import.json', 'ddddocr 蒸馏数据包（网页数据集管理可直接导入）', 'web-export'),
        ('dataset/imported_ddddocr_teacher/manifest.json', 'ddddocr 蒸馏转换清单', 'imported-package-manifest'),
        ('tools/convert_opensource.py', '开源数据包转换工具（folder/jsonl/txt/csv/coco/idx/zip → 本包数据集+模型）', 'tool'),
        ('tools/ddddocr_bridge.py', 'ddddocr 开源模型桥接：测试 + 教师蒸馏转换（演示范例）', 'tool'),
        ('tools/tesseract_bridge.py', 'Tesseract 开源 OCR 桥接：测试 + 教师蒸馏转换（同理可用，文档已写）', 'tool'),
        ('tools/make_captcha_dataset.py', '合成验证码测试素材生成器', 'tool'),
        ('tools/test_captcha.py', '验证码素材识别测试（自动切分 / 等宽槽位）', 'tool'),
        ('tools/train_captcha_model.py', '训练验证码专用原型模型', 'tool'),
        ('tools/build_models_manifest.py', '扫描 model/ 生成全部模型清单', 'tool'),
        ('model/imported_llm_synth_model.json', '大模型语料合成训练的原型模型（79 字）', 'snow-glyph-prototype-model'),
        ('tools/llm_train_helper.py', '大模型辅助训练工具（提示词 / 造语料 / VLM 打标 / 标签转换 / 合成训练）', 'tool'),
        ('dataset/llm_templates/prompt_pack.json', '大模型提示词包（VLM 打标 / LLM 造语料 / 质检）', 'llm-prompt-pack'),
        ('dataset/llm_templates/vlm_label_prompt.md', '视觉大模型打标提示词模板', 'llm-prompt'),
        ('dataset/llm_templates/llm_generate_text_prompt.md', '大模型造语料提示词模板', 'llm-prompt'),
        ('dataset/llm_templates/llm_review_prompt.md', '大模型质检提示词模板', 'llm-prompt'),
        ('dataset/llm_generated/text_corpus.jsonl', '大模型语料（内置生成 120 条：中英日数字符号）', 'llm-text-corpus'),
        ('dataset/imported_llm_synth/dataset.jsonl', '大模型语料合成字形数据包（237 条样本）', 'snow-glyph-dataset-jsonl'),
        ('dataset/imported_llm_synth/web_import.json', '大模型语料合成数据包（网页可直接导入）', 'web-export'),
    ]
    seen = set()
    merged = []
    for rel, desc, fmt in defs:
        if rel in seen: continue
        seen.add(rel); merged.append((rel, desc, fmt))
    defs = merged
    entries = []
    for rel, desc, fmt in defs:
        p = os.path.join(ROOT, rel)
        entries.append({'path': rel, 'description': desc, 'format': fmt, 'exists': os.path.exists(p), 'bytes': size_of(p)})
    # 额外自动收录 model/ 下未列出的模型
    for fn in sorted(os.listdir(os.path.join(ROOT, 'model'))):
        rel = 'model/' + fn
        if fn.endswith('.json') and fn not in ('models_manifest.json', 'metrics.json') and not any(e['path'] == rel for e in entries):
            entries.append({'path': rel, 'description': '模型文件', 'format': 'snow-glyph-prototype-model', 'exists': True, 'bytes': size_of(os.path.join(ROOT, rel))})
    tools = []
    for n in sorted(os.listdir(os.path.join(ROOT, 'tools'))):
        if n.endswith(('.py', '.mjs')) and not n.startswith('__'):
            tools.append({'path': 'tools/' + n, 'description': (open(os.path.join(ROOT, 'tools', n), encoding='utf-8').read().split('"""')[1].strip().splitlines()[0] if n.endswith('.py') and '"""' in open(os.path.join(ROOT, 'tools', n), encoding='utf-8').read() else 'Node.js 工具')})
    index = {'format': 'snow-glyph-package-index', 'version': '2.0', 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
             'datasets_and_models': entries, 'tools': tools,
             'notes': ['所有数据集与模型均为独立实验模块产物；不绑定任何阅读插件站点/碎片/章节。',
                       '字体渲染源来自构建环境系统字体，字体清单见 dataset/glyph_sets/font_manifest.json；可用 tools/font_tools.py / --font-file 追加自定义或奇怪字体。']}
    json.dump(index, open(os.path.join(di, 'datasets_index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('已生成 dataset/datasets_index.json：', len(entries), '项数据/模型，', len(tools), '个工具')

if __name__ == '__main__': main()
