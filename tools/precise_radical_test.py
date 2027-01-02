#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部首专项全面精准测试：对 dataset/radical_test 的每张干净图跑浏览器无头识别，与 GT 精确比对。
- 覆盖全部目标部首、竖线中英混合单字/整行、含部首常见整字保护回归
- 支持断点续跑 /tmp/shuangji_radical_test_raw.json、每 N 张重建页面防崩溃、--limit/--category 子集、--assemble-only
输出 reports/radical_precise_test_report.json。"""
import os, sys, json, time, argparse
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
DS = 'dataset/radical_test'
RAW = os.path.join(ROOT, 'reports/radical_precise_test_raw.json')
REPORT = 'reports/radical_precise_test_report.json'

def norm(s): return ''.join(ch for ch in str(s or '') if not ch.isspace())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--max-todo', type=int, default=0)
    ap.add_argument('--category', default='')
    ap.add_argument('--assemble-only', action='store_true')
    ap.add_argument('--page', default='http://127.0.0.1:8765/web/index.html?embed=1')
    args = ap.parse_args()
    manifest = json.load(open(DS + '/manifest.json', encoding='utf-8'))
    images = manifest['images']
    if args.category: images = [r for r in images if r['category'] in args.category.split(',')]
    if args.limit: images = images[:args.limit]
    raw = {}
    if os.path.exists(RAW):
        try: raw = json.load(open(RAW, encoding='utf-8'))
        except Exception: raw = {}
    if not args.assemble_only:
        from playwright.sync_api import sync_playwright
        todo = [r for r in images if r['id'] not in raw]
        if args.max_todo > 0: todo = todo[:args.max_todo]
        print('images', len(images), 'todo', len(todo), flush=True)
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path='/usr/local/bin/chromium', headless=True, args=['--no-sandbox'])
            ctx = b.new_context(viewport={'width': 1280, 'height': 900})
            def new_page():
                pg = ctx.new_page()
                pg.goto(args.page, wait_until='domcontentloaded', timeout=120000)
                pg.wait_for_function("()=>{var e=document.getElementById('modelStatus');return e&&e.textContent.indexOf('已就绪')>=0}", timeout=180000)
                return pg
            page = new_page()
            rec_eval = """async ({W,H,rgba})=>{
                  const local = await window.__SJ_HEADLESS_RECOGNIZE__(W,H,rgba);
                  const lr = window.__SJ_LAST_RECOGNITION_DATA__ || {};
                  return {text:local.text||'', error:local.error||'', slices:local.slices||0,
                    detail:(local.detail||[]).map(d=>({label:d.label||'',score:d.score||0,modelName:d.modelName||d.model||'',rule:d.rule||''})),
                    guards: (lr.slices||[]).map(s=>s.best&&s.best.modelName||'')};
                }"""
            t0 = time.time()
            for k, rec in enumerate(todo):
                im = Image.open(DS + '/' + rec['image']).convert('L')
                W, H = im.size; rgba = []
                for v in im.tobytes(): rgba.extend((v, v, v, 255))
                out = None; last = None
                for attempt in range(2):
                    try:
                        out = page.evaluate(rec_eval, {'W':W,'H':H,'rgba':rgba}); break
                    except Exception as e:
                        last = e
                        try: page.close()
                        except Exception: pass
                        try: page = new_page()
                        except Exception as e2: last = e2
                if out is None:
                    print('skip failed', rec['id'], str(last)[:160], flush=True); continue
                out['meta'] = rec; out['ts'] = time.time(); raw[rec['id']] = out
                json.dump(raw, open(RAW, 'w', encoding='utf-8'), ensure_ascii=False)
                if (k+1) % 10 == 0 or k == len(todo)-1:
                    print('done', k+1, '/', len(todo), 'elapsed', round(time.time()-t0, 1), flush=True)
                if (k+1) % 60 == 0 and k != len(todo)-1:
                    try: page.close()
                    except Exception: pass
                    try: page = new_page()
                    except Exception as e: print('reload fail', str(e)[:120], flush=True)
            try: b.close()
            except Exception: pass
    # ===== assemble =====
    from collections import defaultdict
    total = ok = 0; by_cat = defaultdict(lambda: {'total':0,'ok':0,'wrong':[]}); wrong_all = []
    gaps = []
    for rec in images:
        r = raw.get(rec['id'])
        if not r: gaps.append(rec['id']); continue
        gt = norm(rec['gt']); pred = norm(r.get('text', '')); good = pred == gt
        total += 1; ok += int(good)
        c = by_cat[rec['category']]; c['total'] += 1; c['ok'] += int(good)
        if not good:
            item = {'id':rec['id'], 'category':rec['category'], 'gt':gt, 'pred':pred, 'font':rec.get('font'), 'size':rec.get('size'),
                    'slices':r.get('slices'), 'detail':r.get('detail') or []}
            if len(c['wrong']) < 40: c['wrong'].append(item)
            if len(wrong_all) < 160: wrong_all.append(item)
    summary = {
        'format':'shuangji-radical-precise-test-report', 'created':time.strftime('%Y-%m-%d %H:%M:%S'),
        'total':total, 'ok':ok, 'accuracy': round(ok / total, 4) if total else 0,
        'missing': gaps, 'by_category': {k: {'total':v['total'], 'ok':v['ok'], 'accuracy': round(v['ok']/v['total'],4) if v['total'] else 0, 'wrong':v['wrong']} for k,v in by_cat.items()},
        'wrong_examples': wrong_all[:80],
        'note': 'GT 精确逐字比对；单图为干净方块字，竖线混合行为整行文本比对；真实浏览器无头识别，诚实口径不查表不硬编码。'
    }
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    json.dump(summary, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('TOTAL', total, 'OK', ok, 'ACC', summary['accuracy'], 'missing', len(gaps))
    for k,v in summary['by_category'].items(): print(' ', k, v['ok'], '/', v['total'], v['accuracy'])
    if wrong_all[:5]: print('wrong examples', json.dumps(wrong_all[:5], ensure_ascii=False)[:800])

if __name__ == '__main__': main()
