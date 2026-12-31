#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tesseract 开源 OCR 桥接：离线测试 / 教师标签转换成本包数据集与原型模型。
依赖系统已安装 tesseract 与 chi_sim / eng 语言包（Linux: apt install tesseract-ocr tesseract-ocr-chi-sim）。
用法：
  python3 tools/tesseract_bridge.py --test-jsonl dataset/captcha/captcha.jsonl
  python3 tools/tesseract_bridge.py --export-src dataset/captcha/images --name tesseract_teacher --limit 120
"""
import os, sys, json, time, argparse, subprocess, tempfile, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
IMG_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.webp')

def ocr_image(p, lang='eng'):
    try:
        out = subprocess.run(['tesseract', p, 'stdout', '--psm', '7', '-l', lang],
                             capture_output=True, text=True, timeout=20)
        txt = out.stdout.strip().splitlines()[0] if out.stdout.strip() else ''
        txt = re.sub(r'[\s"\'“”‘’]+', '', txt)
        return txt
    except Exception:
        return ''

def run_test(jsonl, out_json, out_md):
    recs = [json.loads(l) for l in open(jsonl, encoding='utf-8') if l.strip()]
    by = {}; results = []
    for r in recs:
        label = r.get('label', '')
        pred = ocr_image(os.path.join(ROOT, r['image']))
        c = sum(1 for i, ch in enumerate(label) if i < len(pred) and pred[i] == ch)
        ok = pred == label
        results.append({'id': r.get('id'), 'type': r.get('type'), 'label': label, 'pred': pred, 'ok': ok})
        t = by.setdefault(r.get('type', 'unknown'), {'total': 0, 'exact': 0, 'chars': 0, 'correct': 0})
        t['total'] += 1; t['exact'] += int(ok); t['chars'] += len(label); t['correct'] += c
    exact = sum(1 for x in results if x['ok']); ctot = sum(len(x['label']) for x in results)
    cok = sum(v['correct'] for v in by.values())
    report = {'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': 'Tesseract OCR（开源，eng）',
              'source': 'https://github.com/tesseract-ocr/tesseract', 'total': len(results), 'exact': exact,
              'exact_rate': round(exact / max(1, len(results)), 4), 'char_acc': round(cok / max(1, ctot), 4),
              'types': {k: {'total': v['total'], 'exact': v['exact'], 'exact_rate': round(v['exact'] / max(1, v['total']), 4),
                            'char_acc': round(v['correct'] / max(1, v['chars']), 4)} for k, v in by.items()}, 'results': results}
    json.dump(report, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    lines = ['# 验证码测试报告 · Tesseract 开源 OCR 对照', '',
             f'- 时间：{report["created"]}', '- 模型：Tesseract OCR（GitHub: tesseract-ocr/tesseract，eng 语言包）',
             f'- 总体整串正确率：**{exact / max(1, len(results)):.1%}**（{exact}/{len(results)}）；单字准确率：**{cok / max(1, ctot):.1%}**（{cok}/{ctot}）',
             '', '| 类型 | 数量 | 整串正确 | 整串准确率 | 单字准确率 |', '|---|---:|---:|---:|---:|']
    for k, v in report['types'].items():
        lines.append(f'| {k} | {v["total"]} | {v["exact"]} | {v["exact_rate"]:.1%} | {v["char_acc"]:.1%} |')
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print(f'Tesseract 测试：整串 {exact}/{len(results)}={exact/max(1,len(results)):.1%}，单字 {cok}/{ctot}={cok/max(1,ctot):.1%}')

def run_export(src, name, limit=0, split_mode='slot'):
    from convert_opensource import convert
    rows = []
    files = []
    if os.path.isdir(src):
        for root, _, fs in os.walk(src):
            for f in sorted(fs):
                if f.lower().endswith(IMG_EXT): files.append(os.path.join(root, f))
    for p in files[:limit] if limit else files:
        txt = ocr_image(p)
        if txt: rows.append({'image': p, 'label': txt})
        if limit and len(rows) >= limit: break
    if not rows: raise SystemExit('Tesseract 没有识别出任何标签')
    tmp = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
    for r in rows: tmp.write(json.dumps(r, ensure_ascii=False) + '\n')
    tmp.close()
    print(f'Tesseract 教师已标注 {len(rows)} 张图片 → 转换单字数据集与模型 ...')
    out_dir, model_info = convert(tmp.name, name, fmt='jsonl', mode='both', web_json=True,
                                  split_multichar=True, split_mode=split_mode)
    os.remove(tmp.name)
    return out_dir, model_info

def main():
    ap = argparse.ArgumentParser(description='Tesseract 开源 OCR 桥接')
    ap.add_argument('--test-jsonl', default='')
    ap.add_argument('--out-json', default=os.path.join(ROOT, 'dataset', 'captcha', 'eval_report_tesseract.json'))
    ap.add_argument('--out-md', default=os.path.join(ROOT, 'dataset', 'captcha', '测试报告_tesseract.md'))
    ap.add_argument('--export-src', default='')
    ap.add_argument('--name', default='tesseract_teacher')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--split-mode', default='slot', choices=['slot', 'auto'])
    a = ap.parse_args()
    if a.test_jsonl: run_test(a.test_jsonl if os.path.isabs(a.test_jsonl) else os.path.join(ROOT, a.test_jsonl), a.out_json, a.out_md)
    if a.export_src:
        src = a.export_src if os.path.isabs(a.export_src) else os.path.join(ROOT, a.export_src)
        run_export(src, a.name, a.limit, a.split_mode)

if __name__ == '__main__':
    main()
