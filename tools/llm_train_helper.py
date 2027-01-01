#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""大模型（LLM / VLM）辅助训练工具：生成提示词、调用 OpenAI 兼容接口打标/造数据、合成字形样本并一键训练成本包数据集与模型。

用法：
  python3 tools/llm_train_helper.py prompt                       # 生成大模型提示词模板到 dataset/llm_templates/
  python3 tools/llm_train_helper.py generate-text --count 160    # 生成中英日数字符号语料（无 API Key 用内置语料，有 Key 可调用大模型）
  python3 tools/llm_train_helper.py label-images --src dataset/captcha/images --limit 30 --model gpt-4o-mini --api-key-env OPENAI_API_KEY
  python3 tools/llm_train_helper.py label-images --src images/ --dry-run   # 不联网，只导出待发请求 JSONL
  python3 tools/llm_train_helper.py convert-labels --labels labels.jsonl --name vlm_labels  # 外部大模型输出 JSONL → 本包数据集+模型
  python3 tools/llm_train_helper.py synthesize --text dataset/llm_generated/text_corpus.jsonl --name llm_synth --per-char 4
"""
import os, sys, json, time, base64, argparse, io, tempfile, random, shutil, urllib.request, urllib.error, re
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from make_captcha_dataset import LATIN_FONTS, CJK_FONTS, pick_font, ALNUM, DIGITS, CHINESE, add_lines, add_dots, add_snow_specks, light_background, draw_char_layer, finish, distort_wave
from convert_opensource import convert
import training_paths as _tp

IMG_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.webp')

# ---------------- 提示词模板 ----------------
VLM_LABEL_PROMPT = """你是 OCR 数据标注助手。请识别图片中所有可见文字，并严格只输出 JSON：
{"label": "识别出的完整文字（按从左到右、从上到下顺序）", "chars": ["逐字拆分"], "confidence": 0.0~1.0, "noise": "是否有噪点/干扰线/扭曲，简述"}
规则：
1. 单字图 label 只填该字；长条/多字图按顺序连续填写，不要空格、不要加解释；
2. 中文、英文大小写、数字、日文假名、常见符号照原样输出；
3. 看不清的字符用 ? 占位，confidence 相应降低；
4. 一次只输出一行合法 JSON，不要 Markdown 代码块。"""

LLM_TEXT_PROMPT = """你是 OCR 训练语料生成助手。请生成用于训练中英日文字识别模型的字符/短语样本，严格输出 JSONL（每行一个 JSON）：
{"text": "训练文本（单字或连续短语）", "category": "zh|en|ja|digits|symbols|mixed", "difficulty": "easy|normal|hard"}
要求：
1. 覆盖常用简体汉字、英文大小写、数字 0-9、日文平假名/片假名、常见标点与符号 + - × = ? @ # % &；
2. 多生成容易混淆的字形组合（如 0/O、1/l/I、己/已/巳）；
3. 不要涉及政治敏感、隐私、真实网站验证码；每行只输出 JSON。"""

LLM_REVIEW_PROMPT = """你是 OCR 数据质检助手。输入是若干条 {"id","image","label"} 或 {"id","label","pred"} 记录。
请逐条判断标签是否正确；错误时给出修正，输出 JSONL（每行一个）：
{"id": "原 id", "label": "修正后的 label", "keep": true, "reason": "简短原因"}
只输出 JSONL，不要解释。"""

PROMPTS = {
    'vlm_label_prompt.md': VLM_LABEL_PROMPT,
    'llm_generate_text_prompt.md': LLM_TEXT_PROMPT,
    'llm_review_prompt.md': LLM_REVIEW_PROMPT,
}

def _ws():
    return _tp.workspace(create=True)


def _resolve_in(p):
    if not p: return p
    if os.path.isabs(p): return p
    q = _tp.resolve_input(p)
    return q


def cmd_prompt(args):
    out = os.path.join(_ws()['datasets'], 'llm_templates'); os.makedirs(out, exist_ok=True)
    for name, txt in PROMPTS.items():
        open(os.path.join(out, name), 'w', encoding='utf-8').write(txt + '\n')
    schema = {'dataset_jsonl': {'image': '图片路径', 'label': '文字标签', 'bbox': '[x,y,w,h] 可选'},
              'labels_jsonl_for_convert': {'image': '图片路径', 'label': '完整文字（多字将按 --split-multichar 切分）'},
              'output_to_web_import': 'python3 tools/llm_train_helper.py convert-labels --labels labels.jsonl --name vlm_labels',
              'supported_api': 'OpenAI 兼容 /v1/chat/completions（视觉模型需传 image_url: data:image/png;base64,...）'}
    json.dump(schema, open(os.path.join(out, 'llm_dataset_schema.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    pack = {'format': 'snow-glyph-llm-prompt-pack', 'version': '1.0', 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
            'prompts': PROMPTS, 'schema': schema,
            'usage': ['把 vlm_label_prompt.md 作为 system/user 提示发给视觉大模型，图片以 base64 data URL 传入',
                      '把模型返回的 JSONL 保存为 labels.jsonl，执行 convert-labels 转成本包数据集+模型',
                      '造语料用 llm_generate_text_prompt.md，把返回 JSONL 保存为 text_corpus.jsonl 再跑 synthesize']}
    json.dump(pack, open(os.path.join(out, 'prompt_pack.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print('已生成大模型提示词模板：%s（vlm_label / llm_generate_text / llm_review / prompt_pack.json）' % out)

# ---------------- OpenAI 兼容调用 ----------------
def call_llm(messages, model, api_key, base_url, timeout=90):
    url = (base_url or 'https://api.openai.com/v1').rstrip('/') + '/chat/completions'
    payload = json.dumps({'model': model, 'messages': messages, 'temperature': 0.2}).encode('utf-8')
    req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + api_key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        obj = json.loads(r.read().decode('utf-8'))
    return obj['choices'][0]['message']['content']

def data_url_for(p):
    im = Image.open(p).convert('RGB'); buf = io.BytesIO(); im.save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()

# ---------------- 生成语料 ----------------
def builtin_corpus(count=160, seed=20261231):
    rng = random.Random(seed)
    zh = '的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严龙飞'
    ja = 'あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン日本語文字認識雪花噪点試験'
    en = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz'
    dg = '0123456789'; sy = '+-×=?@#%&()[]{}<>_.,:;!'
    cats = {'zh': zh, 'ja': ja, 'en': en, 'digits': dg, 'symbols': sy}
    rows = []
    for i in range(count):
        cat = rng.choice(list(cats.keys()) + ['mixed'])
        if cat == 'mixed':
            pool = rng.choice([zh, ja, en, dg]); n = rng.choice([2, 3, 4, 5])
            txt = ''.join(rng.choice(pool) for _ in range(n))
        elif cat == 'symbols':
            txt = ''.join(rng.choice(sy) for _ in range(rng.randint(1, 3)))
        else:
            n = rng.choice([1, 1, 2, 3, 4]) if cat in ('zh', 'ja') else rng.randint(2, 6)
            txt = ''.join(rng.choice(cats[cat]) for _ in range(n))
        rows.append({'id': f'llm-txt-{i+1:04d}', 'text': txt, 'chars': list(txt), 'category': cat,
                     'difficulty': 'hard' if len(txt) > 3 else 'normal', 'source': 'builtin-corpus'})
    return rows

def cmd_generate_text(args):
    out = os.path.join(_ws()['datasets'], 'llm_generated'); os.makedirs(out, exist_ok=True)
    rows = []
    key = os.environ.get(args.api_key_env, '')
    if key and not args.offline:
        prompt = LLM_TEXT_PROMPT + f'\n请生成 {args.count} 行，覆盖 zh/en/ja/digits/symbols/mixed。'
        try:
            txt = call_llm([{'role': 'system', 'content': '只输出 JSONL。'}, {'role': 'user', 'content': prompt}], args.model, key, args.base_url)
            for i, line in enumerate(txt.splitlines()):
                line = line.strip().strip('`')
                if not line.startswith('{'): continue
                try:
                    r = json.loads(line)
                    if r.get('text'): rows.append({'id': f'llm-txt-{len(rows)+1:04d}', 'text': str(r['text']), 'category': r.get('category', 'mixed'), 'difficulty': r.get('difficulty', 'normal'), 'source': 'api:' + args.model})
                except Exception: pass
        except Exception as e:
            print('大模型 API 调用失败，退回内置语料：', e)
    if not rows:
        rows = builtin_corpus(args.count)
        if key and not args.offline: print('使用内置语料（API 返回为空）')
        else: print('使用内置语料（未配置 API Key 或 --offline）')
    path = os.path.join(out, 'text_corpus.jsonl')
    with open(path, 'w', encoding='utf-8') as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'已生成语料 {len(rows)} 条：{path}')

# ---------------- 图片打标（VLM） ----------------
def collect_images(src, limit=0):
    files = []
    if os.path.isdir(src):
        for root, _, fs in os.walk(src):
            for f in sorted(fs):
                if f.lower().endswith(IMG_EXT): files.append(os.path.join(root, f))
    elif src.endswith('.jsonl'):
        base = os.path.dirname(os.path.abspath(src))
        for line in open(src, encoding='utf-8'):
            if line.strip():
                r = json.loads(line); p = r.get('image') or r.get('path')
                if p:
                    if os.path.isabs(p):
                        files.append(p)
                    elif os.path.exists(os.path.join(base, p)):
                        files.append(os.path.join(base, p))
                    elif os.path.exists(p):
                        files.append(os.path.abspath(p))
                    else:
                        files.append(os.path.join(ROOT, p))
    return files[:limit] if limit else files

def cmd_label_images(args):
    src = _resolve_in(args.src)
    files = collect_images(src, args.limit)
    if not files: raise SystemExit('没有找到图片：' + src)
    out_dir = os.path.join(_ws()['datasets'], 'llm_generated'); os.makedirs(out_dir, exist_ok=True)
    key = os.environ.get(args.api_key_env, '')
    if args.dry_run or not key:
        # 导出请求 JSONL（可直接发给大模型/批处理）
        req_path = os.path.join(out_dir, 'vlm_requests.jsonl')
        with open(req_path, 'w', encoding='utf-8') as f:
            for p in files:
                msg = {'model': args.model, 'messages': [
                    {'role': 'system', 'content': VLM_LABEL_PROMPT},
                    {'role': 'user', 'content': [{'type': 'text', 'text': '请识别这张图并只输出一行 JSON。'},
                                                  {'type': 'image_url', 'image_url': {'url': data_url_for(p)}}]}]}
                f.write(json.dumps({'image': p, 'request': msg}, ensure_ascii=False) + '\n')
        print(f'未联网打标：已导出 {len(files)} 条大模型请求到 {req_path}（配置 {args.api_key_env} 后去掉 --dry-run 可直接调用）')
        return
    labels = []
    for i, p in enumerate(files):
        try:
            msg = [{'role': 'system', 'content': VLM_LABEL_PROMPT},
                   {'role': 'user', 'content': [{'type': 'text', 'text': '请识别这张图并只输出一行 JSON。'},
                                                  {'type': 'image_url', 'image_url': {'url': data_url_for(p)}}]}]
            txt = call_llm(msg, args.model, key, args.base_url)
            m = re.search(r'\{.*\}', txt, re.S); obj = json.loads(m.group(0)) if m else {'label': txt.strip()}
            lb = str(obj.get('label', '')).strip()
            if lb: labels.append({'image': p, 'label': lb, 'confidence': obj.get('confidence'), 'source': 'vlm:' + args.model})
        except Exception as e:
            print('跳过', os.path.basename(p), str(e)[:80])
        if (i + 1) % 10 == 0: print(f'  已标注 {i+1}/{len(files)}')
    lp = os.path.join(out_dir, 'labels_from_vlm.jsonl')
    with open(lp, 'w', encoding='utf-8') as f:
        for r in labels: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'已生成标签 {len(labels)} 条：{lp}')
    if args.convert and labels:
        cmd_convert_labels(argparse.Namespace(labels=lp, name=args.name, split_multichar=True, split_mode=args.split_mode, no_web=False, limit=args.limit))

def cmd_convert_labels(args):
    lp = _resolve_in(args.labels)
    tmp_rows = []
    for line in open(lp, encoding='utf-8'):
        line = line.strip()
        if not line: continue
        try: r = json.loads(line)
        except Exception: continue
        ip = r.get('image') or r.get('path')
        lb = r.get('label') or r.get('text') or ''
        if not ip or not lb: continue
        if os.path.isabs(ip):
            p = ip
        elif os.path.exists(ip):
            p = os.path.abspath(ip)
        elif os.path.exists(os.path.join(ROOT, ip)):
            p = os.path.join(ROOT, ip)
        else:
            p = None
        if not p: continue
        tmp_rows.append({'image': p, 'label': lb})
    if not tmp_rows: raise SystemExit('标签文件里没有可用记录（需要 image/label）')
    tmp = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
    for r in tmp_rows[:args.limit] if args.limit else tmp_rows: tmp.write(json.dumps(r, ensure_ascii=False) + '\n')
    tmp.close()
    convert(tmp.name, args.name, fmt='jsonl', mode='both', web_json=not args.no_web,
            split_multichar=args.split_multichar, split_mode=args.split_mode)
    os.remove(tmp.name)

# ---------------- 语料合成字形数据 + 训练 ----------------
def cmd_synthesize(args):
    tp = _resolve_in(args.text) if args.text else os.path.join(_ws()['datasets'], 'llm_generated', 'text_corpus.jsonl')
    rows = [json.loads(l) for l in open(tp, encoding='utf-8') if l.strip()]
    chars = []
    for r in rows:
        for ch in str(r.get('text', '')):
            if not ch.isspace() and ch not in chars: chars.append(ch)
    if args.max_chars: chars = chars[:args.max_chars]
    if not chars: raise SystemExit('语料里没有可合成字符')
    tmpdir = tempfile.mkdtemp(prefix='llm_synth_')
    rng = np.random.default_rng(args.seed); random.seed(args.seed)
    per = max(1, args.per_char)
    labels = []
    idx = 0
    for ch in chars:
        is_cjk = ord(ch) > 127
        fonts = CJK_FONTS if is_cjk else LATIN_FONTS
        for k in range(per):
            size = 64 if not is_cjk else 72
            fs = int(rng.integers(int(size * 0.55), int(size * 0.78)))
            font = pick_font(fonts, fs, rng)
            tile = Image.new('RGBA', (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(tile)
            col = tuple(int(rng.integers(10, 95)) for _ in range(3)) + (255,)
            try:
                bb = d.textbbox((0, 0), ch, font=font); tw, th = bb[2] - bb[0], bb[3] - bb[1]
            except Exception:
                bb = (0, 0, fs, fs); tw, th = fs, fs
            d.text(((size - tw) // 2 - bb[0], (size - th) // 2 - bb[1]), ch, font=font, fill=col)
            tile = tile.rotate(float(rng.uniform(-12, 12)), resample=Image.Resampling.BICUBIC, expand=False)
            bg = Image.new('RGBA', (size, size), (int(rng.integers(242, 255)),) * 3 + (255,))
            img = Image.alpha_composite(bg, tile)
            if rng.random() < 0.6: img = add_lines(img, rng, n_lines=int(rng.integers(0, 2)), dark=True)
            if rng.random() < 0.5: img = add_dots(img, rng, count=int(rng.integers(0, 16)), dark=True)
            if args.snow and rng.random() < 0.35: img = add_snow_specks(img, rng, density=0.005, long_tracks=1, dark=True)
            img = img.convert('RGB')
            if rng.random() < 0.3: img = img.filter(ImageFilter.GaussianBlur(float(rng.uniform(0.1, 0.45))))
            idx += 1
            fn = f's_{idx:05d}.png'; img.save(os.path.join(tmpdir, fn))
            labels.append({'image': os.path.join(tmpdir, fn), 'label': ch})
    csvp = os.path.join(tmpdir, 'labels.csv')
    with open(csvp, 'w', encoding='utf-8') as f:
        f.write('image,label\n')
        for r in labels: f.write(os.path.basename(r['image']) + ',' + r['label'].replace(',', '') + '\n')
    out_dir, model_info = convert(csvp, args.name, fmt='csv', mode='both', web_json=True,
                                  split_multichar=False, split_mode='slot')
    shutil.rmtree(tmpdir, ignore_errors=True)
    print(f'大模型语料合成完成：{len(chars)} 个字符 × {per} = {idx} 张样本 → {out_dir}')

def main():
    ap = argparse.ArgumentParser(description='大模型（LLM/VLM）辅助训练工具')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('prompt'); p.set_defaults(func=cmd_prompt)
    p = sub.add_parser('generate-text')
    p.add_argument('--count', type=int, default=160); p.add_argument('--model', default='gpt-4o-mini')
    p.add_argument('--base-url', default=os.environ.get('OPENAI_BASE_URL', '')); p.add_argument('--api-key-env', default='OPENAI_API_KEY')
    p.add_argument('--offline', action='store_true'); p.set_defaults(func=cmd_generate_text)
    p = sub.add_parser('label-images')
    p.add_argument('--src', required=True); p.add_argument('--limit', type=int, default=0)
    p.add_argument('--model', default='gpt-4o-mini'); p.add_argument('--base-url', default=os.environ.get('OPENAI_BASE_URL', ''))
    p.add_argument('--api-key-env', default='OPENAI_API_KEY'); p.add_argument('--dry-run', action='store_true')
    p.add_argument('--convert', action='store_true'); p.add_argument('--name', default='vlm_labels')
    p.add_argument('--split-mode', default='slot', choices=['slot', 'auto']); p.set_defaults(func=cmd_label_images)
    p = sub.add_parser('convert-labels')
    p.add_argument('--labels', required=True); p.add_argument('--name', default='vlm_labels')
    p.add_argument('--split-multichar', action='store_true', default=True); p.add_argument('--split-mode', default='slot', choices=['slot', 'auto'])
    p.add_argument('--no-web', action='store_true'); p.add_argument('--limit', type=int, default=0); p.set_defaults(func=cmd_convert_labels)
    p = sub.add_parser('synthesize')
    p.add_argument('--text', default=''); p.add_argument('--name', default='llm_synth')
    p.add_argument('--per-char', type=int, default=4); p.add_argument('--max-chars', type=int, default=0)
    p.add_argument('--snow', action='store_true'); p.add_argument('--seed', type=int, default=20261231); p.set_defaults(func=cmd_synthesize)
    a = ap.parse_args()
    if not getattr(a, 'func', None): ap.print_help(); return
    a.func(a)

if __name__ == '__main__':
    main()
