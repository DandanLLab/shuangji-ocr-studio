#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 model/big_model.json（及 noise_model.json）内嵌成 <script> 可直接加载的 JS 文件，
让网页在 file:// 直接双击打开、不开 HTTP 服务也能默认加载通用大模型。
用法：python3 tools/embed_big_model.py
输出：web/big_model_data.js（与 index.html 同目录，file:// 直接加载；window.__SHUANGJI_BIG_MODEL__ / __SHUANGJI_NOISE_MODEL__）
"""
import os, json, time, gzip, base64, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
M = os.path.join(ROOT, 'model')
def main():
    big = json.load(open(os.path.join(M, 'big_model.json'), encoding='utf-8'))
    noise_p = os.path.join(M, 'noise_model.json')
    noise = json.load(open(noise_p, encoding='utf-8')) if os.path.isfile(noise_p) else None
    traj_p = os.path.join(M, 'noise_trajectory_model.json')
    traj = json.load(open(traj_p, encoding='utf-8')) if os.path.isfile(traj_p) else None
    # 大模型自带：噪点原型 + 噪点轨迹原型 + 已切好片的标本数据包索引（加载大模型即自动加载识别所需全部内容）
    if noise is not None: big['noise_model'] = noise
    if traj is not None: big['trajectory_model'] = traj
    try:
        bi = json.load(open(os.path.join(ROOT, 'dataset', 'dataset_index.json'), encoding='utf-8')) if os.path.isfile(os.path.join(ROOT, 'dataset', 'dataset_index.json')) else None
    except Exception: bi = None
    big['slice_bundles'] = ['长图切片 · 雪花噪点（内置）', '方形单字 · 噪点（内置）', '导入 · llm_synth（237 条）（内置）', '导入 · ddddocr_teacher（571 条）（内置）', '验证码素材 · 整图文字（内置）', '通用数据集（全部合并）']
    # 模型侧规则包：后处理/几何专家/校准规则随大模型一起下发，前端不再硬编码具体规则
    logic_p = os.path.join(M, 'runtime_logic.json')
    if os.path.isfile(logic_p):
        big['runtime_logic'] = json.load(open(logic_p, encoding='utf-8'))
    # 专家模型（MoE）统一编组：所有子模型合并进同一个大模型文件，按专家类型分类，便于统一路由与资源管理
    extras = big.setdefault('prototypes', {}).setdefault('extra', [])
    experts = []
    for i, e in enumerate(extras):
        nm = e.get('name', '')
        if '部首专项专家' in nm: eid, etype, pri = 'radical-specialist', 'radical_specialist', 35
        elif '横线字符专项专家' in nm: eid, etype, pri = 'horizontal-line-specialist', 'horizontal_line', 58
        elif '长文本教师切片反哺专家' in nm: eid, etype, pri = 'teacher-long-text', 'teacher_long_text', 59
        elif '字根结构专家' in nm: eid, etype, pri = 'radical-structure-full', 'radical_structure', 36
        elif '笔画轨迹专家' in nm and '全字符' in nm: eid, etype, pri = 'stroke-sjs3-full', 'stroke', 45
        elif '笔画轨迹专家' in nm: eid, etype, pri = 'stroke-sjs3-common', 'stroke', 44
        elif '扩展字体集专家' in nm: eid, etype, pri = 'extended-font-full', 'extended_font', 54
        elif 'MiSans' in nm: eid, etype, pri = 'font-misans', 'font', 60
        elif 'HarmonyOS' in nm: eid, etype, pri = 'font-harmonyos', 'font', 60
        elif '开源公开字体数据包（分字体原型' in nm: eid, etype, pri = 'font-noto-ukai-split', 'font', 55
        elif '开源公开字体数据包' in nm: eid, etype, pri = 'font-noto-ukai-avg', 'font', 30
        elif '霞鹜文楷' in nm: eid, etype, pri = 'font-other-open', 'font', 50
        elif 'ddddocr' in nm: eid, etype, pri = 'dataset-ddddocr', 'dataset', 70
        elif 'llm_synth' in nm: eid, etype, pri = 'dataset-llm-synth', 'dataset', 70
        elif 'captcha' in nm: eid, etype, pri = 'captcha', 'captcha', 80
        elif '数据集' in nm: eid, etype, pri = 'dataset-extra', 'dataset', 70
        else: eid, etype, pri = 'extra-%d' % i, 'extra', 40
        e['expert_id'] = eid; e['expert_type'] = etype
        experts.append({'id': eid, 'type': etype, 'name': nm, 'extra_index': i, 'priority': pri, 'charset': len(e.get('charset', '')), 'prototypes': len(e.get('centroid') or [])})
    modules = [{'id': 'glyph-base', 'type': 'glyph', 'name': '通用字形基础码表', 'charset': len(big.get('charset', ''))}]
    if big.get('noise_model'):
        _nm = big.get('noise_model') or {}
        _ne = _nm.get('experts') or []
        modules.append({'id': 'noise', 'type': 'noise_experts', 'name': '去噪专家模型（干净守卫/字形保护/彩底归一化/雪花轨迹/方形雪花/星芒/散点/邻域微点）', 'classes': len(_nm.get('labels') or []), 'experts': len(_ne) if _ne else 0,
                        'expert_ids': [e.get('id') for e in _ne] if _ne else []})
    if big.get('trajectory_model'): modules.append({'id': 'trajectory', 'type': 'trajectory', 'name': '噪点轨迹专家', 'classes': len((big.get('trajectory_model') or {}).get('labels') or [])})
    if big.get('slice_bundles'): modules.append({'id': 'slices', 'type': 'slice', 'name': '自动切片/数据集样本专家', 'bundles': len(big.get('slice_bundles') or [])})
    big['experts'] = {'format': 'shuangji-expert-moe-v1', 'note': '所有子模型（字形/字体/数据集/验证码/噪点/轨迹/切片）统一合并到本大模型；按专家分类与优先级统一路由，前端导入图片后自动切片并交给大模型专家处理', 'modules': modules, 'experts': experts}
    raw = json.dumps(big, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    gz_path = os.path.join(ROOT, 'web', 'big_model_data.bin.gz')
    gz_bytes = gzip.compress(raw, 9, mtime=0)
    tmp = gz_path + '.tmp'
    with open(tmp, 'wb') as f: f.write(gz_bytes)
    os.replace(tmp, gz_path)
    out = os.path.join(ROOT, 'web', 'big_model_data.js')
    js = ('// 自动生成：' + time.strftime('%Y-%m-%d %H:%M:%S') + '（由 tools/embed_big_model.py 生成；运行时二进制包由 tools/build_runtime_pack.mjs 生成）\n'
          '// 首选加载独立运行时二进制资源 web/big_model_runtime.bin.gz（未量化 raw 原型的预解码无损包，加速首屏加载）；\n'
          '// 若运行时包不可用则回退 web/big_model_data.bin.gz（原始大模型 JSON 的 gzip 无损包）；\n'
          '// 若环境不支持 fetch/本地文件读取，自动回退加载拆分后的 web/big_model_data_fallback*.js（每片 <100MiB，file:// 双击也能用）。\n'
          '(function(){try{var s=window.__SJ_SCRIPT_BASE_URL__||(document.currentScript&&document.currentScript.src);'
          "window.__SHUANGJI_BIG_MODEL_RUNTIME__=s?new URL('./big_model_runtime.bin.gz',s).href:'./web/big_model_runtime.bin.gz';"
          "window.__SHUANGJI_BIG_MODEL_RESOURCE__=s?new URL('./big_model_data.bin.gz',s).href:'./web/big_model_data.bin.gz';"
          "window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__=s?[new URL('./big_model_data_fallback.js',s).href,new URL('./big_model_data_fallback_2.js',s).href]:['./web/big_model_data_fallback.js','./web/big_model_data_fallback_2.js'];"
          "window.__SHUANGJI_BIG_MODEL_FALLBACK__=window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__[0];"
          'window.__SHUANGJI_BIG_MODEL_SOURCE_SIZE__=' + str(len(gz_bytes)) + ';'
          '}catch(e){window.__SHUANGJI_BIG_MODEL_RUNTIME__=\'./web/big_model_runtime.bin.gz\';window.__SHUANGJI_BIG_MODEL_RESOURCE__=\'./web/big_model_data.bin.gz\';window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__=[\'./web/big_model_data_fallback.js\',\'./web/big_model_data_fallback_2.js\'];window.__SHUANGJI_BIG_MODEL_FALLBACK__=\'./web/big_model_data_fallback.js\';window.__SHUANGJI_BIG_MODEL_SOURCE_SIZE__=' + str(len(gz_bytes)) + ';}})();\n')
    open(out, 'w', encoding='utf-8').write(js)
    # 回退原始状态：base64 拆成多片独立 JS（单片 <100MiB，适配 GitHub 单文件限制），按顺序拼接同一全局字符串
    gz64 = base64.b64encode(gz_bytes).decode('ascii')
    CHUNK = 80_000_000  # 80M 字符（约 76.3MiB）
    parts = [gz64[i:i + CHUNK] for i in range(0, len(gz64), CHUNK)]
    fb_paths = []
    for idx, part in enumerate(parts):
        name = 'big_model_data_fallback.js' if idx == 0 else ('big_model_data_fallback_%d.js' % (idx + 1))
        fp = os.path.join(ROOT, 'web', name)
        fb_paths.append(fp)
        fb = '// 自动生成（回退内嵌状态，分片 %d/%d）：%s\n' % (idx + 1, len(parts), time.strftime('%Y-%m-%d %H:%M:%S'))
        fb += '// 仅当 web/big_model_data.bin.gz 无法通过 fetch 读取（如 file:// 被浏览器限制）时由 app.js 按序动态加载并拼接。\n'
        if idx == 0:
            fb += 'window.__SHUANGJI_BIG_MODEL_GZ_B64__ = "' + part + '";\n'
        else:
            fb += 'window.__SHUANGJI_BIG_MODEL_GZ_B64__ = (window.__SHUANGJI_BIG_MODEL_GZ_B64__ || "") + "' + part + '";\n'
        tmpfb = fp + '.tmp'
        with open(tmpfb, 'w', encoding='utf-8') as f: f.write(fb)
        os.replace(tmpfb, fp)
    # 清理旧的多余分片（例如上次拆成 3 片，这次只有 2 片）
    for stale in range(len(parts) + 1, 16):
        sp = os.path.join(ROOT, 'web', 'big_model_data_fallback_%d.js' % stale)
        if os.path.isfile(sp):
            try: os.remove(sp)
            except Exception: pass
    fb_path = fb_paths[0]
    print('已生成', gz_path, round(os.path.getsize(gz_path) / 1048576, 2), 'MB ;', out, round(os.path.getsize(out) / 1024, 1), 'KB ; 回退分片', [os.path.basename(x) + '=' + str(round(os.path.getsize(x) / 1048576, 2)) + 'MB' for x in fb_paths])
if __name__ == '__main__':
    main()
