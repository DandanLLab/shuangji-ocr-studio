#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三元对比：本地 OCR vs Tesseract 教师 OCR vs 填入的正确答案(GT)。
- 逐张干净长文本图跑本地无头识别 + 前端 Tesseract 教师（含 words/lines/symbols 几何框）
- Levenshtein 逐字对齐，输出逐图/逐字三元对比 JSONL、汇总报告、教师切片反哺数据集
- 教师符号 bbox 先按行框/行高做合法性校验，避免 Tesseract 对细横线给出错框污染训练数据
- 支持 --assemble-only 从断点 /tmp/shuangji_three_way_raw.json 重新汇总
"""
import os, sys, json, time, argparse, shutil
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
RAW = '/tmp/shuangji_three_way_raw.json'
DS = 'dataset/teacher_long_text'
SLICE_DS = 'dataset/teacher_long_text_slices'

def norm(s):
    return ''.join(ch for ch in str(s or '') if not ch.isspace())

def align_gt_to_pred(gt, pred):
    """返回 (map: gt_idx -> (pred_idx, char) or None, ops, extras)。"""
    n, m = len(gt), len(pred)
    dp = [[0]*(m+1) for _ in range(n+1)]
    for i in range(n+1): dp[i][0] = i
    for j in range(m+1): dp[0][j] = j
    for i in range(1, n+1):
        gi = gt[i-1]
        for j in range(1, m+1):
            dp[i][j] = min(dp[i-1][j-1] + (0 if gi == pred[j-1] else 1), dp[i-1][j] + 1, dp[i][j-1] + 1)
    ops = []; i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dp[i][j] == dp[i-1][j-1] + (0 if gt[i-1] == pred[j-1] else 1):
            ops.append(('eq' if gt[i-1] == pred[j-1] else 'sub', i-1, j-1)); i -= 1; j -= 1
        elif i > 0 and dp[i][j] == dp[i-1][j] + 1:
            ops.append(('del_gt', i-1, j)); i -= 1
        else:
            ops.append(('ins_pred', i, j-1)); j -= 1
    ops.reverse()
    mp = {}
    for op, ii, jj in ops:
        if op in ('eq','sub'): mp[ii] = (jj, pred[jj])
    extras = [op[2] for op in ops if op[0] == 'ins_pred']
    return mp, ops, extras

def teacher_bbox_valid(t, bb):
    """教师符号框合法性：必须落在教师行框内（允许 1px 抗锯齿），且不超行高比例。"""
    if not bb or not all(k in bb for k in ('x0','y0','x1','y1')): return False
    w = bb['x1'] - bb['x0']; h = bb['y1'] - bb['y0']
    if w < 1 or h < 1: return False
    lines = t.get('lines') or []
    lb = (lines[0] or {}).get('bbox') if lines else None
    if not lb or not all(k in lb for k in ('x0','y0','x1','y1')): return True
    lh = max(1, lb['y1'] - lb['y0'])
    if bb['y0'] < lb['y0'] - 2 or bb['y1'] > lb['y1'] + 2: return False
    if h > lh * 1.6 or w > max(lh * 2.4, 8): return False
    return True

def build_symbol_map(gt, symbols):
    """教师 symbols 单字框对齐到 GT：返回 gi -> {char,bbox,conf,pj,valid}。"""
    chars = []; boxes = []
    for s in symbols or []:
        tx = norm(s.get('text', ''))
        bb = s.get('bbox') or {}
        if len(tx) != 1 or not all(k in bb for k in ('x0','y0','x1','y1')): continue
        chars.append(tx)
        boxes.append({'bbox':[bb['x0'], bb['y0'], bb['x1']-bb['x0'], bb['y1']-bb['y0']], 'raw_bbox':bb, 'conf':s.get('confidence')})
    pred = ''.join(chars)
    mp, ops, extras = align_gt_to_pred(gt, pred)
    out = {}
    for gi, (pj, ch) in mp.items():
        out[gi] = dict(boxes[pj], char=ch, pj=pj, valid=teacher_bbox_valid({'lines': []}, boxes[pj]['raw_bbox']))
    return out, chars, boxes

def map_local_chars_to_slices(loc_text, local_slices):
    """本地预测字符下标 -> 切片；优先按切片标签顺序映射，不等长则用编辑距离对齐。"""
    labels = [(s.get('label') or '') for s in local_slices]
    sl_text = ''.join(labels)
    out = {}
    if sl_text == loc_text:
        for j, s in enumerate(local_slices): out[j] = s
        return out
    mp, ops, extras = align_gt_to_pred(loc_text, sl_text)
    for gi, (pj, ch) in mp.items():
        if 0 <= pj < len(local_slices): out[gi] = local_slices[pj]
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--assemble-only', action='store_true')
    ap.add_argument('--page', default='http://127.0.0.1:8765/web/index.html?embed=1')
    args = ap.parse_args()
    manifest = json.load(open(DS + '/manifest.json', encoding='utf-8'))
    images = manifest['images'][:args.limit] if args.limit else manifest['images']
    raw = {}
    if os.path.exists(RAW):
        try: raw = json.load(open(RAW, encoding='utf-8'))
        except Exception: raw = {}
    if not args.assemble_only:
        from playwright.sync_api import sync_playwright
        todo = [r for r in images if r['id'] not in raw]
        print('images', len(images), 'todo', len(todo), flush=True)
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path='/usr/local/bin/chromium', headless=True, args=['--no-sandbox'])
            ctx = b.new_context(viewport={'width': 1280, 'height': 900})
            errs = []
            def new_page():
                pg = ctx.new_page()
                pg.on('pageerror', lambda e: errs.append(str(e)))
                pg.goto(args.page, wait_until='domcontentloaded', timeout=120000)
                pg.wait_for_function("()=>{var e=document.getElementById('modelStatus');return e&&e.textContent.indexOf('已就绪')>=0}", timeout=180000)
                pg.evaluate("()=>{ try{ localStorage.setItem('shuangji_tesseract_teacher','1'); }catch(e){} }")
                return pg
            page = new_page()
            rec_eval = """async ({W,H,rgba})=>{
                  const local = await window.__SJ_HEADLESS_RECOGNIZE__(W,H,rgba);
                  const lr = window.__SJ_LAST_RECOGNITION_DATA__ || {};
                  const slices = (lr.slices || []).map((s,i)=>({i, index:s.index, cell:s.cell, geoms:s.geoms||null, geom:s.geom||null,
                    label:(local.detail&&local.detail[i]&&local.detail[i].label)||'', score:(local.detail&&local.detail[i]&&local.detail[i].score)||0,
                    rule:(local.detail&&local.detail[i]&&local.detail[i].rule)||'',
                    candidates:(local.detail&&local.detail[i]&&local.detail[i].candidates)||[]}));
                  const cv=document.createElement('canvas'); cv.width=W; cv.height=H; const g=cv.getContext('2d');
                  const id=g.createImageData(W,H); id.data.set(rgba); g.putImageData(id,0,0);
                  let teacher=null, terr=null;
                  try { teacher = await window.__SJ_TESSERACT_AUX__.recognize(cv); }
                  catch(e){ terr = String((e&&e.message)||e); }
                  return {local:{text:local.text||'', error:local.error||'', slices:local.slices||0, detail:(local.detail||[]).map(d=>({i:d.i,label:d.label,score:d.score,modelName:d.modelName,rule:d.rule,candidates:(d.candidates||[]).slice(0,6)}))}, slices, teacher, terr};
                }"""
            t0 = time.time()
            for k, rec in enumerate(todo):
                im = Image.open(DS + '/' + rec['image']).convert('L')
                W, H = im.size
                rgba = []
                for v in im.tobytes(): rgba.extend((v, v, v, 255))
                out = None; last_err = None
                for attempt in range(2):
                    try:
                        out = page.evaluate(rec_eval, {'W':W,'H':H,'rgba':rgba})
                        break
                    except Exception as e:
                        last_err = e
                        print('retry after error', rec['id'], str(e)[:160], flush=True)
                        try: page.close()
                        except Exception: pass
                        try: page = new_page()
                        except Exception as e2:
                            last_err = e2
                if out is None:
                    print('skip failed', rec['id'], str(last_err)[:200], flush=True)
                    continue
                out['meta'] = rec
                out['ts'] = time.time()
                raw[rec['id']] = out
                json.dump(raw, open(RAW,'w',encoding='utf-8'), ensure_ascii=False)
                if (k+1) % 5 == 0 or k == len(todo)-1:
                    print('done', k+1, '/', len(todo), 'elapsed', round(time.time()-t0,1), 'teacher_err', bool(out.get('terr')), flush=True)
                # 定期重建页面释放 WASM/大模型识别内存，避免无头 Chromium 长时间运行崩溃
                if (k+1) % 5 == 0 and k != len(todo)-1:
                    try: page.close()
                    except Exception: pass
                    try: page = new_page()
                    except Exception as e: print('reload failed', str(e)[:160], flush=True)
            print('pageerrors', len(errs), errs[:2], flush=True)
            try: b.close()
            except Exception: pass

    # ===== assemble =====
    summary = {'format':'shuangji-teacher-three-way','created':time.strftime('%Y-%m-%d %H:%M:%S'),
        'images':0,'chars':0,'local_ok':0,'teacher_ok':0,'all_ok':0,'local_wrong_teacher_ok':0,
        'teacher_wrong_local_ok':0,'both_wrong':0,'local_missing':0,'teacher_missing':0,
        'teacher_bbox_invalid':0,'teacher_errors':[],'teacher_corrections':[],'local_corrections':[],'both_wrong_examples':[]}
    by_font = {}; img_rows = []; slice_entries = []; slice_id = 0
    os.makedirs(DS, exist_ok=True)
    os.makedirs(SLICE_DS + '/images', exist_ok=True)
    for rec in images:
        r = raw.get(rec['id'])
        if not r: continue
        meta = r['meta']; gt = norm(meta['gt'])
        local = r.get('local') or {}; loc_text = norm(local.get('text',''))
        t = r.get('teacher') or {}; t_text = norm(t.get('normText') or t.get('text') or '')
        lmap, lops, lextra = align_gt_to_pred(gt, loc_text)
        tmap, tops, textra = align_gt_to_pred(gt, t_text)
        local_slices = r.get('slices') or []
        char_to_slice = map_local_chars_to_slices(loc_text, local_slices)
        tsym, tchars, tboxes = build_symbol_map(gt, t.get('symbols') or [])
        tconfs = t.get('charConfs') or []
        # 重算教师 symbol 合法性（带行框）
        for gi, tb in list(tsym.items()):
            tb['valid'] = teacher_bbox_valid(t, tb.get('raw_bbox') or {})
        chars = []
        for gi, gch in enumerate(gt):
            lpair = lmap.get(gi); tpair = tmap.get(gi)
            lch = lpair[1] if lpair else ''
            tch = tpair[1] if tpair else ''
            sl = char_to_slice.get(lpair[0]) if lpair else None
            lcell = sl.get('cell') if sl else None
            tb = tsym.get(gi)
            tconf = None
            if tpair and tpair[0] < len(tconfs): tconf = tconfs[tpair[0]]
            if tb and not tb.get('valid'): summary['teacher_bbox_invalid'] += 1
            col = {'gi':gi,'gt':gch,'local':lch,'teacher':tch,
                   'local_ok': lch == gch,'teacher_ok': tch == gch,
                   'teacher_conf': tconf,
                   'local_score': sl.get('score') if sl else None,
                   'local_rule': sl.get('rule') if sl else '',
                   'local_cell': lcell,
                   'teacher_bbox': tb.get('bbox') if tb else None,
                   'teacher_bbox_valid': bool(tb and tb.get('valid')),
                   'teacher_symbol_char': tb.get('char') if tb else None}
            chars.append(col)
            summary['chars'] += 1
            if lch == gch: summary['local_ok'] += 1
            if tch == gch: summary['teacher_ok'] += 1
            if lch == gch and tch == gch: summary['all_ok'] += 1
            elif tch == gch and lch != gch: summary['local_wrong_teacher_ok'] += 1
            elif lch == gch and tch != gch: summary['teacher_wrong_local_ok'] += 1
            elif lch and tch: summary['both_wrong'] += 1
            if not lch: summary['local_missing'] += 1
            if not tch: summary['teacher_missing'] += 1
            rec_corr = {'id':meta['id'],'image':meta['image'],'font':meta['font'],'size':meta['size'],
                        'gi':gi,'gt':gch,'local':lch,'teacher':tch,'teacher_conf':tconf,
                        'teacher_bbox':tb.get('bbox') if tb else None,'teacher_bbox_valid':bool(tb and tb.get('valid')),
                        'local_cell':lcell}
            if tch == gch and lch != gch and len(summary['teacher_corrections']) < 120:
                summary['teacher_corrections'].append(rec_corr)
            if lch == gch and tch != gch and len(summary['local_corrections']) < 120:
                summary['local_corrections'].append(rec_corr)
            if tch != gch and tch and len(summary['teacher_errors']) < 120:
                summary['teacher_errors'].append({'image':meta['image'],'id':meta['id'],'gi':gi,'gt':gch,'teacher':tch,'local':lch,'teacher_conf':tconf})
            if lch and tch and lch != gch and tch != gch and len(summary['both_wrong_examples']) < 120:
                summary['both_wrong_examples'].append(rec_corr)
            # 切片反哺数据集：优先本地正确切片的整格（经验证与 GT 一致），否则用教师正确且合法符号框
            bb = None; src = ''
            if lch == gch and lcell and lcell.get('w',0) >= 2 and lcell.get('h',0) >= 2:
                bb = [lcell.get('x',0), lcell.get('y',0), lcell.get('w',0), lcell.get('h',0)]; src = 'local_slice'
            elif tch == gch and tb and tb.get('valid') and tb.get('bbox'):
                bb = tb['bbox']; src = 'teacher_symbol'
            if bb and len(gch) == 1:
                x, y, w, h = [int(round(v)) for v in bb]
                x = max(0, x); y = max(0, y)
                w = min(int(meta['width']) - x, w); h = min(int(meta['height']) - y, h)
                if w >= 2 and h >= 2:
                    slice_id += 1
                    slice_entries.append({
                        'id': f'tchslice-{slice_id:05d}', 'dataset':'教师反哺 · 长文本教师切片（三元校对）',
                        'image': 'images/' + os.path.basename(meta['image']), 'image_id': meta['id'],
                        'image_width': meta['width'], 'image_height': meta['height'],
                        'bbox':[x,y,w,h], 'bbox_format':'xywh', 'text':gch, 'label':gch,
                        'type':'text_sample', 'category':'long_text_slice',
                        'tags':['教师反哺','Tesseract教师','长文本切分','三元对比','clean'],
                        'three_way': {'gt':gch,'local':lch,'teacher':tch,'local_ok':lch==gch,'teacher_ok':tch==gch,
                                      'teacher_conf':tconf,'source':src,'font':meta['font'],'size':meta['size']},
                        'note': f'三元对比校对通过的切片（{src}；字体 {meta["font"]} {meta["size"]}px）',
                    })
        bf = by_font.setdefault(meta['font'], {'n':0,'chars':0,'local_ok':0,'teacher_ok':0,'all_ok':0})
        bf['n'] += 1; bf['chars'] += len(gt)
        for c in chars:
            if c['local_ok']: bf['local_ok'] += 1
            if c['teacher_ok']: bf['teacher_ok'] += 1
            if c['local_ok'] and c['teacher_ok']: bf['all_ok'] += 1
        img_rows.append({'id':meta['id'],'image':meta['image'],'font':meta['font'],'size':meta['size'],'gt':gt,
            'gt_len':len(gt),'local_text':loc_text,'teacher_text':t_text,
            'teacher_conf':t.get('effectiveConfidence'),
            'local_ok':sum(1 for c in chars if c['local_ok']),
            'teacher_ok':sum(1 for c in chars if c['teacher_ok']),
            'local_slices':len(local_slices),'teacher_symbols':len(t.get('symbols') or []),
            'teacher_error': r.get('terr'),'chars':chars})
        summary['images'] += 1
    summary['local_acc'] = round(summary['local_ok']/max(1,summary['chars']),4)
    summary['teacher_acc'] = round(summary['teacher_ok']/max(1,summary['chars']),4)
    summary['all_acc'] = round(summary['all_ok']/max(1,summary['chars']),4)
    summary['by_font'] = by_font
    summary['slice_samples'] = len(slice_entries)
    summary['slice_by_source'] = {}
    for e in slice_entries:
        s = e['three_way']['source']; summary['slice_by_source'][s] = summary['slice_by_source'].get(s,0) + 1
    summary['teacher_errors_count'] = len(summary['teacher_errors'])
    summary['teacher_corrections_count'] = summary['local_wrong_teacher_ok']
    summary['local_corrections_count'] = summary['teacher_wrong_local_ok']
    summary['both_wrong_count'] = summary['both_wrong']
    with open(DS + '/three_way.jsonl', 'w', encoding='utf-8') as f:
        for x in img_rows: f.write(json.dumps(x, ensure_ascii=False) + '\n')
    json.dump(summary, open('reports/teacher_long_text_three_way_report.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
    seen_imgs = sorted(set(e['image'] for e in slice_entries))
    for rel in seen_imgs:
        src = DS + '/images/' + os.path.basename(rel); dst = SLICE_DS + '/' + rel
        if os.path.exists(src) and not os.path.exists(dst): shutil.copyfile(src, dst)
    with open(SLICE_DS + '/dataset.jsonl', 'w', encoding='utf-8') as f:
        for x in slice_entries: f.write(json.dumps(x, ensure_ascii=False) + '\n')
    json.dump({'format':'shuangji-teacher-long-text-slices','version':'1.0','created':summary['created'],
      'name':'教师反哺 · 长文本教师切片（三元校对）','samples':len(slice_entries),'images':len(seen_imgs),
      'fields':['image','image_width','image_height','bbox','text','label','three_way'],
      'note':'由 teacher_three_way_compare.py 生成：本地/Tesseract教师/GT 三元对齐后保留校对正确的切片；教师符号框已做行框合法性校验，用于长文本专项训练反哺。'},
      open(SLICE_DS + '/manifest.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
    short = {k:v for k,v in summary.items() if k not in ('teacher_errors','teacher_corrections','local_corrections','both_wrong_examples')}
    print('SUMMARY', json.dumps(short, ensure_ascii=False), flush=True)

if __name__ == '__main__': main()
