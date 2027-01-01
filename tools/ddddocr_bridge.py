#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ddddocr 开源模型桥接：测试 / 蒸馏转换成本包数据集与原型模型。

ddddocr（GitHub: sml2h3/ddddocr，「带带弟弟」通用验证码 OCR，ONNX 推理）是常见开源验证码识别项目；
本工具做两件事：
  1) --test-jsonl dataset/captcha/captcha.jsonl：用 ddddocr 跑本包验证码素材，输出对比报告（不进网页运行时，仅离线对照）；
  2) --export-src <图片目录或JSONL> --name ddddocr_teacher：用 ddddocr 识别生成标签 → 调 convert_opensource.py
     切成单字样本 → 输出本包数据集（dataset/imported_<name>/）和 20×20 原型模型（model/imported_<name>_model.json）。

用法：
  pip install ddddocr
  python3 tools/ddddocr_bridge.py --test-jsonl dataset/captcha/captcha.jsonl
  python3 tools/ddddocr_bridge.py --export-src dataset/captcha/images --name ddddocr_teacher --limit 120
"""
import os, sys, json, time, argparse, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
IMG_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.webp')


def get_ocr():
    try:
        import ddddocr
    except Exception as e:
        raise SystemExit('未安装 ddddocr：请先执行 pip install ddddocr（' + str(e) + '）')
    return ddddocr.DdddOcr(show_ad=False, ocr=True)


def run_test(ocr, jsonl, out_json, out_md):
    recs = [json.loads(l) for l in open(jsonl, encoding='utf-8') if l.strip()]
    by = {}; results = []
    for r in recs:
        label = r.get('label', '')
        try:
            pred = ocr.classification(open(os.path.join(ROOT, r['image']), 'rb').read())
        except Exception:
            pred = ''
        c = sum(1 for i, ch in enumerate(label) if i < len(pred) and pred[i] == ch)
        ok = pred == label
        results.append({'id': r.get('id'), 'type': r.get('type'), 'label': label, 'pred': pred, 'ok': ok, 'char_acc': c / max(1, len(label))})
        t = by.setdefault(r.get('type', 'unknown'), {'total': 0, 'exact': 0, 'chars': 0, 'correct': 0})
        t['total'] += 1; t['exact'] += int(ok); t['chars'] += len(label); t['correct'] += c
    exact = sum(1 for x in results if x['ok']); cok = sum(x['correct'] for x in []) if False else 0
    ctot = sum(len(x['label']) for x in results)
    cok = sum(round(x['char_acc'] * len(x['label'])) for x in results)
    report = {'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': 'ddddocr（开源 ONNX 通用验证码 OCR）',
              'source': 'https://github.com/sml2h3/ddddocr', 'total': len(results), 'exact': exact,
              'exact_rate': round(exact / max(1, len(results)), 4), 'char_acc': round(cok / max(1, ctot), 4),
              'types': {k: {'total': v['total'], 'exact': v['exact'], 'exact_rate': round(v['exact'] / max(1, v['total']), 4),
                            'char_acc': round(v['correct'] / max(1, v['chars']), 4)} for k, v in by.items()},
              'results': results}
    json.dump(report, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    lines = ['# 验证码测试报告 · ddddocr 开源模型对照', '',
             f'- 时间：{report["created"]}', '- 模型：ddddocr（GitHub: sml2h3/ddddocr，开源 ONNX 通用验证码 OCR）',
             f'- 总体整串正确率：**{exact / max(1, len(results)):.1%}**（{exact}/{len(results)}）；单字准确率：**{cok / max(1, ctot):.1%}**（{cok}/{ctot}）',
             '', '| 类型 | 数量 | 整串正确 | 整串准确率 | 单字准确率 |', '|---|---:|---:|---:|---:|']
    for k, v in report['types'].items():
        lines.append(f'| {k} | {v["total"]} | {v["exact"]} | {v["exact_rate"]:.1%} | {v["char_acc"]:.1%} |')
    lines += ['', '> ddddocr 只作为开源对照与离线教师模型，不参与网页运行时；网页仍使用本包自有原型模型（model/）。']
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print(f'ddddocr 测试：整串 {exact}/{len(results)}={exact/max(1,len(results)):.1%}，单字 {cok}/{ctot}={cok/max(1,ctot):.1%}')
    print('报告：', os.path.relpath(out_json, ROOT), '和', os.path.relpath(out_md, ROOT))
    return report


def run_export(ocr, src, name, limit=0, split_mode='slot', no_web=False, out_root=None, model_root=None):
    from convert_opensource import convert
    rows = []
    if os.path.isdir(src):
        files = []
        for root, _, fs in os.walk(src):
            for f in sorted(fs):
                if f.lower().endswith(IMG_EXT): files.append(os.path.join(root, f))
        for p in files[:limit] if limit else files:
            try: pred = ocr.classification(open(p, 'rb').read())
            except Exception: pred = ''
            if pred: rows.append({'image': p, 'label': pred})
    else:
        for line in open(src, encoding='utf-8'):
            line = line.strip()
            if not line: continue
            r = json.loads(line)
            p = r.get('image') or r.get('path')
            if not p: continue
            p2 = p if os.path.isabs(p) else os.path.join(ROOT, p)
            try: pred = ocr.classification(open(p2, 'rb').read())
            except Exception: pred = r.get('label') or ''
            if pred: rows.append({'image': p2, 'label': pred})
            if limit and len(rows) >= limit: break
    if not rows:
        raise SystemExit('没有可用图片供 ddddocr 识别')
    tmp = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
    for r in rows: tmp.write(json.dumps(r, ensure_ascii=False) + '\n')
    tmp.close()
    print(f'ddddocr 教师已标注 {len(rows)} 张图片 → 转换单字数据集与模型 ...')
    out_dir, model_info = convert(tmp.name, name, fmt='jsonl', mode='both', web_json=not no_web,
                                  split_multichar=True, split_mode=split_mode,
                                  out_root=out_root or None, model_root=model_root or None)
    os.remove(tmp.name)
    return out_dir, model_info


def main():
    try:
        sys.path.insert(0, HERE)
        import training_paths as _tp
        _ws = _tp.workspace(create=True)
        _resolve = _tp.resolve_input
    except Exception:
        _ws = {'datasets': os.path.join(ROOT, 'dataset'), 'models': os.path.join(ROOT, 'model')}
        _resolve = lambda p: p if os.path.isabs(p) else os.path.join(ROOT, p)
    ap = argparse.ArgumentParser(description='ddddocr 开源模型桥接：测试 / 教师蒸馏转换（离线教师仅后端训练辅助，不参与前端运行时）')
    ap.add_argument('--test-jsonl', default='', help='用 ddddocr 跑本包 JSONL 测试素材并生成对照报告')
    ap.add_argument('--out-json', default=os.path.join(_ws['datasets'], 'captcha', 'eval_report_ddddocr.json'))
    ap.add_argument('--out-md', default=os.path.join(_ws['datasets'], 'captcha', '测试报告_ddddocr.md'))
    ap.add_argument('--export-src', default='', help='图片目录或 JSONL：用 ddddocr 打标签后转换成本包数据集/模型')
    ap.add_argument('--name', default='ddddocr_teacher')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--split-mode', default='slot', choices=['slot', 'auto'])
    ap.add_argument('--no-web', action='store_true')
    ap.add_argument('--out-root', default='', help='数据集输出根目录（默认使用训练工作区 datasets/）')
    ap.add_argument('--model-root', default='', help='模型输出文件路径（默认使用训练工作区 models/imported_<name>_model.json）')
    a = ap.parse_args()
    if not a.test_jsonl and not a.export_src:
        ap.print_help(); return
    ocr = get_ocr()
    if a.test_jsonl:
        for _p in (a.out_json, a.out_md):
            try: os.makedirs(os.path.dirname(os.path.abspath(_p)), exist_ok=True)
            except Exception: pass
        run_test(ocr, _resolve(a.test_jsonl), a.out_json, a.out_md)
    if a.export_src:
        src = _resolve(a.export_src)
        run_export(ocr, src, a.name, a.limit, a.split_mode, a.no_web, a.out_root, a.model_root)

if __name__ == '__main__':
    main()
