#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用准确率评测：用指定模型在数据集 JSONL 上跑 Top-1 / 整串准确率并输出报告。
用法：python3 tools/eval_accuracy.py --model model/big_model.json --dataset dataset/imported_llm_synth [--limit 500]
"""
import os, sys, json, argparse
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from predict_glyph import load_model, predict
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--model', default=os.path.join(ROOT, 'model', 'big_model.json'))
    ap.add_argument('--dataset', default=os.path.join(ROOT, 'dataset', 'imported_llm_synth')); ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    model, cent, groups = load_model(a.model)
    jl = os.path.join(a.dataset, 'dataset.jsonl')
    if not os.path.isfile(jl):
        for cand in os.listdir(a.dataset):
            if cand.endswith('.jsonl'): jl = os.path.join(a.dataset, cand); break
    recs = []
    for line in open(jl, encoding='utf-8'):
        line = line.strip()
        if line:
            try: recs.append(json.loads(line))
            except Exception: pass
    if a.limit: recs = recs[:a.limit]
    total = correct = string_ok = 0; wrong = []
    for r in recs:
        lab = str(r.get('label') or r.get('text') or '').strip()
        if not lab: continue
        ip = r.get('image', '')
        if not os.path.isabs(ip): ip = os.path.join(a.dataset, ip)
        if not os.path.isfile(ip): continue
        im = Image.open(ip).convert('RGB')
        x, y, w, h = [int(v) for v in r.get('bbox', [0, 0, im.width, im.height])]
        crop = im.crop((max(0, x), max(0, y), min(im.width, x + w), min(im.height, y + h)))
        try: res = predict(model, cent, groups, crop, 1); pred = res[0][0] if res else '?'
        except Exception: pred = '?'
        total += 1
        if len(lab) == 1:
            if pred == lab: correct += 1
            elif len(wrong) < 15: wrong.append((lab, pred))
        else:
            if pred == lab: string_ok += 1
    acc = correct / total * 100 if total else 0
    print(f'模型：{os.path.basename(a.model)} · 数据集：{os.path.basename(a.dataset)} · 样本 {total} · Top-1 准确率 {acc:.2f}%')
    if wrong: print('错误示例（真值→预测）：', ' '.join(f'{x}→{y}' for x, y in wrong))
    report = {'model': os.path.basename(a.model), 'dataset': os.path.basename(a.dataset), 'samples': total, 'top1_acc': round(acc, 2), 'wrong_examples': wrong}
    out = os.path.join(a.dataset, 'accuracy_report_' + os.path.splitext(os.path.basename(a.model))[0] + '.json')
    try: json.dump(report, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except Exception: pass
if __name__ == '__main__': main()
