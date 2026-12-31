#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据实际文件与模型指标重建 dataset/stats.json。"""
import os, json, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
D = os.path.join(ROOT, 'dataset')

def nlines(p):
    return sum(1 for l in open(p, encoding='utf-8') if l.strip()) if os.path.exists(p) else 0

def main():
    st = json.load(open(os.path.join(D, 'stats.json'), encoding='utf-8'))
    metrics = json.load(open(os.path.join(ROOT, 'model', 'metrics.json'), encoding='utf-8'))
    cm = json.load(open(os.path.join(D, 'charset_manifest.json'), encoding='utf-8'))
    st['common_glyph_dataset'] = {
        'dataset': '通用字体码表 · 常见文字与标点（默认训练集）',
        'charset_size': metrics.get('charset_size'),
        'charset_source': metrics.get('charset_source'),
        'charset_counts': cm.get('counts', {}),
        'fonts': metrics.get('font_count'),
        'train_samples': metrics.get('train_samples'),
        'val_samples': metrics.get('val_samples'),
        'train_files': ['glyph_sets/sans_train.jsonl', 'glyph_sets/serif_train.jsonl', 'glyph_sets/kai_train.jsonl'],
        'val_file': 'glyph_sets/val.jsonl',
        'font_manifest': 'glyph_sets/font_manifest.json',
        'feature': '20x20 gray, aspect preserved, ink-centroid aligned, L2 normalized',
        'val_top1_centroid': metrics.get('val_top1_centroid'),
        'val_top1_group': metrics.get('val_top1_group'),
        'elapsed_sec': metrics.get('elapsed_sec'),
        'model': '../model/glyph_model.json',
        'style_models': ['../model/glyph_model_sans.json', '../model/glyph_model_serif.json', '../model/glyph_model_kai.json'],
        'noise_model': '../model/noise_model.json',
        'noise_trajectory_model': '../model/noise_trajectory_model.json',
    }
    st['noise_trajectory_samples'] = nlines(os.path.join(D, 'noise_trajectories.jsonl'))
    st['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    json.dump(st, open(os.path.join(D, 'stats.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('已更新 dataset/stats.json')

if __name__ == '__main__': main()
