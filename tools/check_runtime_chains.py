#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全链路静态审计：入口脚本、模型数据包、笔画码表、字体对齐/耦合、规则包与基准清单一致性。"""
import os, re, json, gzip, struct, base64, glob, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
res = []
def add(name, ok, detail=''):
    res.append({'name': name, 'ok': bool(ok), 'detail': str(detail)})
    print(('PASS ' if ok else 'FAIL ') + name + (' :: ' + str(detail) if detail else ''))

# 1 入口脚本引用存在
for html in ['霜迹.html', 'web/index.html']:
    s = open(html, encoding='utf-8').read()
    srcs = re.findall(r'<script\s+src="([^"]+)"', s)
    base = os.path.dirname(html)
    missing = [x for x in srcs if not os.path.isfile(os.path.normpath(os.path.join(base, x)))]
    add(f'{html} 脚本引用完整', len(srcs) >= 12 and not missing, f'{len(srcs)} scripts; missing={missing}')
    add(f'{html} 无旧校准脚本引用', 'builtin_calib' not in s and 'font_align_data.js' not in s)
# 2 旧资源已清理
old = ['web/builtin_calib.js','web/font_align_data.js','web/font_align.js','web/glyph_codec_m40.js','web/targeted_reranker_all.js','model/big_model.json.before_same_source.bak','model/glyph_codec_m40.bin']
left = [x for x in old if os.path.exists(x)]
add('废弃旧资源已清理', not left, f'left={left}')
# 3 前端旧查表分支清理
app = open('web/app.js', encoding='utf-8').read()
bad = [k for k in ['__SHUANGJI_BUILTIN_CALIB__','builtinSeedCalib','datasetAssistForSlice','__legacyBestGlyphModelMatch','activeImageRecord'] if k in app]
add('前端旧查表/死代码已清除', not bad, f'found={bad}')
add('前端规则由模型 runtime_logic 驱动', 'window.__SJ_RUNTIME_LOGIC__' in app and 'runtimeLogic()' in app and 'long_sentence_fixes' in app and 'weak_pair' in app)
rl_src = json.load(open('model/runtime_logic.json', encoding='utf-8'))
add('模型规则包包含精排/弱项字对/长句规则', bool(rl_src.get('recognition')) and bool((rl_src.get('context') or {}).get('weak_pair')) and len(((rl_src.get('post_rules') or {}).get('long_sentence_fixes') or [])) >= 10, f"recognition={len(rl_src.get('recognition') or {})} post_rules={len(((rl_src.get('post_rules') or {}).get('long_sentence_fixes') or []))}")
# 4 大模型包与运行时脚本一致
bigp = 'web/big_model_data.bin.gz'
big = json.load(gzip.open(bigp, 'rt', encoding='utf-8'))
rl = big.get('runtime_logic') or {}
add('大模型包含 runtime_logic 规则包', rl.get('format') == 'shuangji-runtime-logic' and rl.get('version'), f"fixes={len((rl.get('context') or {}).get('phrase_fixes') or [])} geom={len(rl.get('geometry_experts') or [])}")
add('大模型包含轨迹模型并已接入前端', bool(big.get('trajectory_model')) and '__SHUANGJI_TRAJ_MODEL__' in app and 'loadTrajModel' in app, f"patterns={len((big.get('trajectory_model') or {}).get('patterns') or [])}")
add('大模型包含噪点模型', bool(big.get('noise_model')))
mp = 'model/runtime_logic.json'
add('模型侧规则源文件存在且与大模型包同步', os.path.isfile(mp) and json.load(open(mp, encoding='utf-8')) == rl)
# 5 笔画码表 SJS3
raw = open('model/stroke_codex.bin', 'rb').read()
magic = raw[:4]
add('笔画码表 magic=SJS3', magic == b'SJS3', magic.decode('latin1'))
if magic == b'SJS3':
    hlen = struct.unpack('<I', raw[4:8])[0]; hdr = json.loads(raw[8:8+hlen].decode('utf-8'))
    add('笔画码表版本 3.0 且 11 语言', str(hdr.get('version')) == '3.0' and len(hdr.get('languages') or []) == 11, f"langs={len(hdr.get('languages') or [])}")
# 6 高清字体对齐与耦合
rep_hd = json.load(open('reports/font_align_hd_report.json', encoding='utf-8'))
F = len(rep_hd.get('families') or []); C = rep_hd.get('charset_size') or 0
sz = os.path.getsize('model/font_stroke_align_hd.bin'); jsz = os.path.getsize('web/font_align_hd_data.js')
add('高清字体对齐表家族数/尺寸一致（28 家族）', F >= 28 and C > 0 and sz == F * C * 128, f'families={F} chars={C} raw={sz} js={jsz}')
qa_p = 'reports/QUANTIZATION_AUDIT_V36.json'
qa = json.load(open(qa_p, encoding='utf-8')) if os.path.isfile(qa_p) else {}
add('量化资产审计报告通过', bool(qa.get('ok')) and qa.get('pass',0) == qa.get('total',-1), f"pass={qa.get('pass')}/{qa.get('total')}")
cr = open('model/font_stroke_coupling.bin', 'rb').read()
cm = cr[:4]; hlen = struct.unpack('<I', cr[4:8])[0]; ch = json.loads(cr[8:8+hlen].decode('utf-8'))
fh = ch.get('families'); fhn = fh if isinstance(fh, int) else len(fh or [])
add('耦合表 FSC1 家族数与对齐表一致', cm == b'FSC1' and fhn == F and ch.get('bytes_per_char') == F + 2, f"F={fhn} bytes_per_char={ch.get('bytes_per_char')}")
# 6b 前端量化档位选择器与全部量化脚本
qm = json.load(open('model/quant_variants_manifest.json', encoding='utf-8'))
qfiles = ['web/' + os.path.basename(v.get('file') or ('web/glyph_codec_data_%s.js' % v.get('id'))) for v in (qm.get('variants') or [])]
qmissing = [f for f in qfiles if not os.path.isfile(f)]
add('全部量化档位 JS 存在（8 档）', len(qfiles) == 8 and not qmissing and os.path.isfile('web/glyph_codec_data.js'), f'files={len(qfiles)} missing={qmissing}')
add('前端接入量化档位选择器与按需加载', all(k in app for k in ['quantVariantSelect','applyQuantBtn','ensureQuantCodecLoaded','__SJ_QUANT_B64__','quantModels']) and '量化模型档位' in open('web/index.html', encoding='utf-8').read(), f"default={qm.get('default_id')} variants={len(qm.get('variants') or [])}")
# 7 JS 语法（轻量静态：括号不校验，调用 node --check）
import subprocess
jsfiles = ['web/app.js','web/glyph_codec.js','web/stroke_codex.js','web/font_align_hd.js','web/font_stroke_coupling.js','web/dataset_bank.js','web/targeted_reranker.js','web/context_model.js','web/custom_model_adapters.js']
badj = []
for f in jsfiles:
    if subprocess.run(['node','--check',f],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode != 0: badj.append(f)
add('前端核心 JS 语法检查', not badj, badj)
# 8 清单与基准报告
man = json.load(open('reports/bench_manifest/manifest.json', encoding='utf-8'))
imgs = [x.get('image') for x in man]
missing = [p for p in imgs if not os.path.isfile(p)]
add('基准清单无重复图片且文件齐全', len(imgs) == len(set(imgs)) and not missing, f'entries={len(man)} unique={len(set(imgs))} missing={len(missing)}')
bs = json.load(open('reports/full_benchmark_honest_v377_summary.json', encoding='utf-8'))
add('全量诚实基准报告完整', bs.get('labeled',0) >= 1700 and not bs.get('fails'), f"n={bs.get('labeled')} strict_exact={bs.get('strict_exact')} rate={bs.get('strict_rate')}%")
# 9 参考脚本文件
for f in ['tools/build_font_stroke_align.py','tools/build_font_stroke_align_hd.py','tools/couple_font_stroke.py','tools/embed_big_model.py','tools/run_honest_benchmark.mjs','tools/summarize_honest_benchmark.py']:
    add('构建/基准脚本存在 '+f, os.path.isfile(f))
out = {'generated_at': __import__('datetime').datetime.now().isoformat(timespec='seconds'), 'ok': all(x['ok'] for x in res), 'pass': sum(1 for x in res if x['ok']), 'total': len(res), 'checks': res}
json.dump(out, open('reports/RUNTIME_CHAIN_AUDIT_V36.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
print('AUDIT', out['pass'], '/', out['total'], 'ok=', out['ok'])
sys.exit(0 if out['ok'] else 1)
