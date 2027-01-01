#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""霜迹自动量化 / 发布工作流（一键）。

顺序：
  1. build_quant_variants.py --sample 8000   由当前 model/big_model.json + runtime_logic.json 重建全部 8 档 PQ 编码包（默认 pq8-40）
  2. embed_big_model.py                      重建 raw 回退（big_model_data.bin.gz + fallback）
  3. sync_config.py + build_standalone.py    同步 config 与根目录轻量入口 霜迹.html
  4. audit_quantization.py + check_runtime_chains.py 静态审计
  5. mandatory_gate.py（默认执行）            强制基准：通用 820 + 易错 25，任意失败即不通过（--no-gate 可跳过，仅限本地调试）
  6. --package                              打包 ../霜迹文字识别工坊.zip 并写 reports/release_manifest.json

用法：
  python3 tools/auto_quantize_publish.py --sample 8000 --package
  python3 tools/auto_quantize_publish.py --no-gate --package
  python3 tools/auto_quantize_publish.py --resume-gate        # 强制基准断点续跑
"""
import argparse, hashlib, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd, fatal=True, cwd=None):
    print('>>> ' + ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=cwd or ROOT)
    if fatal and r.returncode != 0:
        sys.exit('[auto_quantize_publish] 步骤失败：%s (exit %d)' % (' '.join(cmd), r.returncode))
    return r.returncode


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sample', type=int, default=8000)
    ap.add_argument('--no-gate', action='store_true', help='跳过强制基准（仅本地调试；发布/合并禁止跳过）')
    ap.add_argument('--resume-gate', action='store_true', help='强制基准断点续跑')
    ap.add_argument('--package', action='store_true', help='打包发布 zip 并写 reports/release_manifest.json')
    ap.add_argument('--zip-out', default='', help='发布 zip 路径（默认 ../霜迹文字识别工坊.zip）')
    ap.add_argument('--skip-quant', action='store_true', help='不重建量化，只做嵌入/配置/审计/门禁/打包')
    ap.add_argument('--zip-only', action='store_true', help='资产已构建且强制门禁已通过，只打包并刷新 release_manifest.json')
    a = ap.parse_args()

    py = sys.executable
    t0 = time.time()
    steps = []
    gate_result = None
    gp = os.path.join(ROOT, 'reports/mandatory_benchmark_result.json')
    if a.zip_only:
        if not os.path.exists(gp):
            sys.exit('--zip-only 需要已存在的强制基准结果 reports/mandatory_benchmark_result.json')
        gate_result = json.load(open(gp, encoding='utf-8'))
        if not gate_result.get('passed'):
            sys.exit('--zip-only 拒绝打包：最近一次强制基准未通过')
        steps.append('reuse_passed_gate')
    else:
        if not a.skip_quant:
            run([py, 'tools/build_quant_variants.py', '--sample', str(a.sample)])
            steps.append('quant_variants')
        run([py, 'tools/embed_big_model.py'])
        steps.append('embed_big_model')
        run([py, 'tools/sync_config.py'])
        run([py, 'tools/build_standalone.py'])
        steps += ['sync_config', 'build_standalone']
        run([py, 'tools/audit_quantization.py'])
        run([py, 'tools/check_runtime_chains.py'])
        steps += ['audit_quantization', 'check_runtime_chains']

        if not a.no_gate:
            gate_cmd = [py, 'tools/mandatory_gate.py'] + (['--resume'] if a.resume_gate else [])
            rc = run(gate_cmd, fatal=False)
            if os.path.exists(gp):
                gate_result = json.load(open(gp, encoding='utf-8'))
            if rc != 0 or not gate_result or not gate_result.get('passed'):
                print('[auto_quantize_publish] 强制基准不通过，终止发布流程')
                sys.exit(1)
            steps.append('mandatory_gate')
        else:
            print('!! --no-gate：已跳过强制基准（仅本地调试，禁止用于发布）')

    ver_path = os.path.join(ROOT, 'VERSION')
    version = open(ver_path, encoding='utf-8').read().strip() if os.path.exists(ver_path) else 'V38.3'
    if not version.upper().startswith('V'):
        version = 'V' + version
    out = {'format': 'shuangji-release-manifest', 'version': version, 'time': time.strftime('%Y-%m-%d %H:%M:%S'),
           'steps': steps, 'gate': gate_result, 'quant': None, 'package': None}
    mp = os.path.join(ROOT, 'model/quant_variants_manifest.json')
    if os.path.exists(mp):
        m = json.load(open(mp, encoding='utf-8'))
        out['quant'] = {'default_id': m.get('default_id'), 'variants': [
            {'id': v.get('id'), 'bits': v.get('bits'), 'nsub': v.get('nsub'), 'k': v.get('k'),
             'bytes': v.get('bytes'), 'js_bytes': v.get('js_bytes'), 'file': v.get('file'),
             'recon_cosine_mean': v.get('recon_cosine_mean'), 'recon_cosine_p05': v.get('recon_cosine_p05')}
            for v in m.get('variants', [])]}

    if a.package:
        zip_out = a.zip_out or os.path.join(os.path.dirname(ROOT), '霜迹文字识别工坊.zip')
        if os.path.exists(zip_out):
            os.remove(zip_out)
        # 打包 shuangji-ocr-studio 目录（排除缓存与临时工作目录）
        if os.path.abspath(zip_out).startswith(ROOT + os.sep):
            ex = ['*/__pycache__/*', '*.pyc', '*/.git/*', './reports/mandatory_work/*', './reports/v377_requant_work/*',
                  './reports/codec_backup_v36/*', './reports/hd28_cache/*', './model/*.bak',
                  './model/big_model.before_captcha_style.json']
            run(['zip', '-rq', zip_out, '.', '-x'] + ex)
        else:
            base = os.path.basename(ROOT)
            ex = ['*/__pycache__/*', '*.pyc', '*/.git/*', base + '/reports/mandatory_work/*',
                  base + '/reports/v377_requant_work/*', base + '/reports/codec_backup_v36/*',
                  base + '/reports/hd28_cache/*', base + '/model/*.bak',
                  base + '/model/big_model.before_captcha_style.json']
            run(['zip', '-rq', zip_out, base, '-x'] + ex, cwd=os.path.dirname(ROOT))
        if not os.path.exists(zip_out):
            sys.exit('打包失败：' + zip_out)
        out['package'] = {'path': zip_out, 'bytes': os.path.getsize(zip_out), 'sha256': sha256(zip_out)}
        steps.append('package')

    # 资源指纹（审计/发布留痕）
    files = ['model/quant_variants_manifest.json', 'model/glyph_codec.bin', 'web/glyph_codec_data.js',
             'web/big_model_data.bin.gz', 'web/big_model_data_fallback.js', '霜迹.html']
    out['assets'] = {}
    for rel in files:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            out['assets'][rel] = {'bytes': os.path.getsize(p), 'sha256': sha256(p)}
    os.makedirs(os.path.join(ROOT, 'reports'), exist_ok=True)
    rp = os.path.join(ROOT, 'reports/release_manifest.json')
    json.dump(out, open(rp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('AUTO_QUANTIZE_PUBLISH OK steps=%s elapsed=%.1fs manifest=%s' % (','.join(steps), time.time() - t0, rp), flush=True)


if __name__ == '__main__':
    main()
