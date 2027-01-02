#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全量汉字字根拆解（IDS）构建器。

输入：CHISE IDS 的 IDS-UCS-*.txt（或等价 TSV：U+XXXX<TAB>字符<TAB>IDS）
输出：model/radical_decomposition.json + reports/radical_decomposition_report.json

口径：
- 覆盖当前项目 69,427 字字符表里的全部 CJK 统一表意文字（Basic + Ext A-J）。
- 非 CJK 字符（拉丁、假名、谚文、标点、符号等）是独立字符，不参与汉字字根拆解，按原子字处理。
- 每个汉字给出：原始 IDS、结构树、一级部件、递归到原子的字根序列、霜迹字根码（按字频排序的根码）。
- 未编码的 CDP 部件以「◇」占位并计入 unresolved；不伪造具体字根。
- IDS 数据来自 CHISE/CHISE-IDS（GPL-2.0-or-later），本输出作为独立数据文件附来源与许可说明。
"""
import argparse
import glob
import gzip
import hashlib
import json
import os
import re
import time
from collections import Counter

IDC_ARITY = {
    '⿰': 2, '⿱': 2, '⿲': 3, '⿳': 3, '⿴': 2, '⿵': 2,
    '⿶': 2, '⿷': 2, '⿸': 2, '⿹': 2, '⿺': 2, '⿻': 2,
    # Newer Unicode IDCs (U+2FFC..U+2FFF); all take two operands.
    '⿼': 2, '⿽': 2, '⿾': 2, '⿿': 2,
}
TOKEN_RE = re.compile(r'&[^;\s]+;|.')
# CHISE uses entity references for IDCs / Unicode components (e.g. &U-i001+2FF1;)
# and for unencoded CDP/GT glyph components (e.g. &CDP-8BBF;, &GT-00154;).
ENTITY_HEX_RE = re.compile(r'\+([0-9A-Fa-f]{4,6})$')
CODE_RE = re.compile(r'^U[+-]([0-9A-Fa-f]+)$')
PLACEHOLDER = '◇'

CJK_RANGES = [
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0x20000, 0x2A6DF),
    (0x2A700, 0x2B73F), (0x2B740, 0x2B81F), (0x2B820, 0x2CEAF),
    (0x2CEB0, 0x2EBEF), (0x2EBF0, 0x2EE5F), (0x30000, 0x323AF),
]


def is_cjk(ch):
    cp = ord(ch)
    return any(a <= cp <= b for a, b in CJK_RANGES)


def load_charset(path):
    if path.endswith('.gz'):
        s = gzip.open(path, 'rb').read().decode('utf-8')
    else:
        s = open(path, encoding='utf-8').read()
    return s


def load_ids(ids_dir):
    ids = {}
    files = []
    for fn in sorted(glob.glob(os.path.join(ids_dir, 'IDS-UCS-*.txt'))):
        files.append(fn)
        for line in open(fn, encoding='utf-8', errors='ignore'):
            if not line.strip() or line.startswith(';') or line.startswith('#'):
                continue
            p = line.rstrip('\n').split('\t')
            if len(p) < 3:
                continue
            m = CODE_RE.match(p[0])
            if not m:
                continue
            try:
                ch = chr(int(m.group(1), 16))
            except ValueError:
                continue
            expr = p[2]
            if ch not in ids or (len(expr) > 1 and len(expr) >= len(ids[ch])):
                ids[ch] = expr
    return ids, files


def decode_entity(tok):
    body = tok[1:-1] if tok.startswith('&') and tok.endswith(';') else tok
    m = ENTITY_HEX_RE.search(body)
    if m:
        try:
            cp = int(m.group(1), 16)
            if cp <= 0x10FFFF and not (0xD800 <= cp <= 0xDFFF):
                return chr(cp)
        except ValueError:
            pass
    return PLACEHOLDER


def tokenize(expr):
    out = []
    for t in TOKEN_RE.findall(expr or ''):
        if t.startswith('&') and t.endswith(';'):
            out.append(decode_entity(t))
        else:
            out.append(t)
    return out


def parse_expr(tokens, i=0):
    """Parse IDS prefix expression -> (tree, next_index). Raises ValueError when malformed."""
    if i >= len(tokens):
        raise ValueError('unexpected end')
    t = tokens[i]
    if t in IDC_ARITY:
        arity = IDC_ARITY[t]
        node = [t]
        j = i + 1
        for _ in range(arity):
            child, j = parse_expr(tokens, j)
            node.append(child)
        return node, j
    return t, i + 1


def load_wubi(wubi_dir):
    """Load FlyingOE/UnicodeCJK-WuBi style CSV: U+XXXX,char,86,98,06,strokes_cn,strokes_tw."""
    rows = {}
    if not wubi_dir:
        return rows
    for fn in sorted(glob.glob(os.path.join(wubi_dir, '*.txt'))):
        base = os.path.basename(fn)
        if base in ('CJKStrokes.txt', 'KangxiRadicals.txt', 'CJKRadicalsSupplement.txt'):
            continue
        for line in open(fn, encoding='utf-8', errors='ignore'):
            p = line.rstrip('\n').split(',')
            if len(p) < 5 or not p[0].startswith('U+'):
                continue
            m = CODE_RE.match(p[0])
            if not m:
                continue
            try:
                ch = chr(int(m.group(1), 16))
            except ValueError:
                continue
            rows[ch] = {'86': p[2].strip(), '98': p[3].strip(), '06': p[4].strip()}
    return rows


# ---------------------------------------------------------------------------
# 未解析字根补全：
# CHISE 的 IDS-UCS-*.txt 对部分字使用了未编码的 CDP/GT 实体（&CDP-xxxx;）。
# 仅当这些实体没有被 CHISE 定义时，才回退到另外两份有明确公开来源的 IDS：
#   1) CJKVI-ids 的 ids.txt（GPLv2，去除 [GTKJV] 来源标记后若表达式完全由
#      Unicode 部件与 IDC 构成即可用）；
#   2) BabelStone IDS.TXT（Unicode 16.0，仅在表达式无 {nn}/? 占位时可用）。
# 回退只在主拆解含 ◇ 时触发；基础独体部件仍按原子字保留，不强行拆成笔画。
# 仍无干净来源的 98 个字保留 ◇，绝不伪造字根。
# ---------------------------------------------------------------------------
FALLBACK_RANGES = (
    (0x2FF0, 0x2FFF), (0x3400, 0x9FFF), (0x20000, 0x323AF),
    (0x2E80, 0x2FDF), (0x31C0, 0x31EF), (0xF900, 0xFAFF),
    (0x3000, 0x303F), (0xFF00, 0xFFEF),
)


def fallback_char_ok(ch):
    cp = ord(ch)
    if ch in '&◇?？{}[]':
        return False
    if cp in (0x3007, 0x3022, 0x3023):
        return True
    return any(a <= cp <= b for a, b in FALLBACK_RANGES)


def fallback_expr_clean(expr):
    if not expr or not isinstance(expr, str):
        return False
    return all(fallback_char_ok(c) for c in expr)


def load_legacy_ids(path):
    """CJKVI-ids ids.txt: U+XXXX<TAB>char<TAB>IDS[GTKJV]."""
    out = {}
    if not path:
        return out
    for line in open(path, encoding='utf-8', errors='ignore'):
        if not line.strip() or line.startswith('#'):
            continue
        p = line.rstrip('\n').split('\t')
        if len(p) < 3 or not p[0].startswith('U+'):
            continue
        try:
            ch = chr(int(p[0][2:], 16))
        except ValueError:
            continue
        expr = re.sub(r'\[[GTKJV]+\]', '', p[2]).strip()
        if expr and ch not in out:
            out[ch] = expr
    return out


def load_babelstone_ids(path):
    """BabelStone IDS.TXT: U+XXXX<TAB>char<TAB>^IDS$(tags)[<TAB>alternates...]."""
    out = {}
    if not path:
        return out
    for line in open(path, encoding='utf-8-sig', errors='ignore'):
        if not line.startswith('U+'):
            continue
        p = line.rstrip('\r\n').split('\t')
        if len(p) < 3:
            continue
        try:
            ch = chr(int(p[0][2:], 16))
        except ValueError:
            continue
        seqs = out.setdefault(ch, [])
        for cell in p[2:]:
            seq = cell.lstrip('^').split('$')[0].strip()
            if seq and seq not in seqs:
                seqs.append(seq)
    return out


def build(ids_dir, charset_path, out_path, report_path, wubi_dir=None, js_out=None,
          legacy_ids_path=None, babelstone_ids_path=None, handdrawn_path=None):
    charset = load_charset(charset_path)
    ids, files = load_ids(ids_dir)
    wubi = load_wubi(wubi_dir)
    legacy_expr = load_legacy_ids(legacy_ids_path)
    babel_exprs = load_babelstone_ids(babelstone_ids_path)
    hand_meta = None
    hand_map = {}
    if handdrawn_path:
        hand_meta = json.load(open(handdrawn_path, encoding='utf-8'))
        hand_map = {tok: it['code'] for tok, it in (hand_meta.get('components') or {}).items()}
    cjk_chars = [c for c in charset if is_cjk(c)]
    non_cjk = len(charset) - len(cjk_chars)

    # Direct structure parse for every CJK char.
    raw_by_char = {}
    parse_fail = []
    cdp_entities = 0
    for ch in cjk_chars:
        expr = ids.get(ch, ch)
        if not expr:
            expr = ch
        if '&' in expr:
            cdp_entities += 1
        raw_by_char[ch] = expr
        if ch in ids and expr != ch:
            try:
                tree, nxt = parse_expr(tokenize(expr))
                if nxt != len(tokenize(expr)):
                    raise ValueError('trailing tokens')
            except Exception as e:
                parse_fail.append((ch, expr, str(e)))

    # Fallback-aware recursive expansion. Primary CHISE expression is tried
    # first; only if it would leave ◇ do we consult CJKVI/BabelStone expressions.
    def parse_primary(expr):
        toks = tokenize(expr or '')
        if len(toks) == 1 and toks[0] == expr:
            return None
        try:
            tree, nxt = parse_expr(toks)
            if nxt != len(toks):
                raise ValueError('trailing')
            return tree
        except Exception:
            return None

    fb_tree_cache = {}

    def fallback_trees(tok):
        if tok in fb_tree_cache:
            return fb_tree_cache[tok]
        out = []
        cand = []
        e = legacy_expr.get(tok)
        if e:
            cand.append(('cjkvi-ids', e))
        for s in babel_exprs.get(tok, []):
            cand.append(('babelstone', s))
        for tag, fexpr in cand:
            if not fallback_expr_clean(fexpr):
                continue
            toks = tokenize(fexpr)
            if len(toks) == 1 and toks[0] == fexpr:
                continue
            try:
                tree, nxt = parse_expr(toks)
                if nxt != len(toks):
                    continue
            except Exception:
                continue
            out.append((tag, fexpr, tree))
        fb_tree_cache[tok] = out
        return out

    memo = {}

    def expand_tree(tree, stack):
        out = []

        def walk(node):
            if isinstance(node, str):
                if node in IDC_ARITY:
                    return
                if node == PLACEHOLDER:
                    out.append(PLACEHOLDER)
                    return
                r, _src = resolve(node, stack)
                # Keep multiplicity in reading order (森 = 木木木).
                out.extend(r)
                return
            for child in node[1:]:
                walk(child)

        walk(tree)
        return out

    def resolve(tok, stack, top=False):
        if tok == PLACEHOLDER or tok in IDC_ARITY:
            return [PLACEHOLDER], 'placeholder'
        if tok in stack:
            return [tok], 'cycle'
        if not top and tok in memo:
            return memo[tok]
        expr = raw_by_char.get(tok)
        if expr and expr != tok:
            tree = parse_primary(expr)
            if tree is not None:
                prim = expand_tree(tree, stack | {tok})
                if PLACEHOLDER not in prim:
                    if not top:
                        memo[tok] = (prim, 'chise')
                    return prim, 'chise'
                for tag, _fexpr, ftree in fallback_trees(tok):
                    out = expand_tree(ftree, stack | {tok})
                    if out and PLACEHOLDER not in out:
                        if not top:
                            memo[tok] = (out, tag)
                        return out, tag
                if not top:
                    # A real Unicode subcomponent with no further clean split:
                    # keep it as an atomic root instead of propagating ◇.
                    memo[tok] = ([tok], 'atomic-fallback')
                    return memo[tok]
                return prim, 'chise-unresolved'
        if not top:
            memo[tok] = ([tok], 'chise')
        return [tok], 'chise'

    def render_part(node):
        if isinstance(node, str):
            return node
        return node[0] + ''.join(render_part(x) for x in node[1:])

    # Count root frequencies first, so codes are assigned by frequency.
    freq = Counter()
    entries_tmp = {}
    upstream_unresolved_count = 0
    for ch in cjk_chars:
        expr = raw_by_char[ch]
        toks = tokenize(expr)
        roots, src = resolve(ch, set(), top=True)
        if len(toks) == 1 and toks[0] == ch:
            tree = ch
            parts = [ch]
        else:
            tree = parse_primary(expr)
            if tree is None:
                tree = ch
                parts = [ch]
            else:
                parts = [render_part(p) for p in tree[1:]]
        if src in ('cjkvi-ids', 'babelstone'):
            # Use the fallback IDS as this entry's primary description so
            # ids/tree/parts/roots stay internally consistent.
            for tag, fexpr, ftree in fallback_trees(ch):
                if tag == src and expand_tree(ftree, {ch}) == roots:
                    expr, tree, parts = fexpr, ftree, [render_part(p) for p in ftree[1:]]
                    break
        hand_used = []
        had_placeholder = PLACEHOLDER in roots
        if hand_map and PLACEHOLDER in roots:
            # 仅对仍含 ◇ 的条目，把手绘内部根码替换进 tree/roots；
            # 原始 ids 文本保持上游写法，不伪造 Unicode 字符。
            ph_tokens = [t for t in re.findall(r'&[^;\s]+;', expr) if decode_entity(t) == PLACEHOLDER]
            mapped = [hand_map.get(t) for t in ph_tokens]
            if mapped and all(mapped):
                it_tree = iter(mapped)
                def repl_tree(node):
                    if isinstance(node, str):
                        if node == PLACEHOLDER:
                            return next(it_tree, PLACEHOLDER)
                        return node
                    return [node[0]] + [repl_tree(x) for x in node[1:]]
                tree = repl_tree(tree)
                it_roots = iter(mapped)
                roots = [next(it_roots, PLACEHOLDER) if r == PLACEHOLDER else r for r in roots]
                if PLACEHOLDER not in roots:
                    hand_used = list(mapped)
                    if isinstance(tree, list):
                        parts = [render_part(p) for p in tree[1:]]
        if had_placeholder:
            upstream_unresolved_count += 1
        if not roots:
            roots = [ch]
        entries_tmp[ch] = (expr, tree, parts, roots, src, hand_used)
        for r in roots:
            freq[r] += 1

    # Stable root code table: R + 3 base36 digits, sorted by frequency then codepoint.
    def base36(n, width=3):
        digits = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        s = ''
        while n:
            s = digits[n % 36] + s
            n //= 36
        return s.rjust(width, '0')

    sorted_roots = sorted(freq, key=lambda r: (-freq[r], 0 if len(r) == 1 else 1, r))
    root_codes = {r: 'R' + base36(i + 1) for i, r in enumerate(sorted_roots)}

    def code_for(roots):
        sel = roots if len(roots) <= 4 else roots[:3] + [roots[-1]]
        return '-'.join(root_codes.get(r, root_codes.get(PLACEHOLDER, 'R000')) for r in sel)

    entries = {}
    unresolved_chars = 0
    handdrawn_resolved = 0
    source_counts = Counter()
    upstream_unresolved_chars = upstream_unresolved_count
    for ch in cjk_chars:
        expr, tree, parts, roots, src, hand_used = entries_tmp[ch]
        source_counts[src] += 1
        if PLACEHOLDER in roots:
            unresolved_chars += 1
        elif hand_used:
            handdrawn_resolved += 1
        w = wubi.get(ch, {})
        w86, w98, w06 = w.get('86', ''), w.get('98', ''), w.get('06', '')
        entry = {
            'ids': expr,
            'tree': tree,
            'parts': parts,
            'roots': roots,
            'code': code_for(roots),
            'wubi86': w86,
            'wubi98': w98,
            'wubi06': w06,
            # 统一回退：优先 06（当前 100% 覆盖）→ 98 → 86；都没有时保持空串。
            'wubi': w06 or w98 or w86,
        }
        if src != 'chise':
            entry['decomp_source'] = src
        if hand_used:
            entry['handdrawn_roots'] = hand_used
        entries[ch] = entry

    # Count how many entries needed fallback (primary CHISE-only roots had ◇).
    prim_ph_cache = {}

    def primary_has_placeholder(tok, stack):
        if tok == PLACEHOLDER:
            return True
        if tok in stack:
            return False
        if tok in prim_ph_cache:
            return prim_ph_cache[tok]
        expr = raw_by_char.get(tok)
        res = False
        if expr and expr != tok:
            tree = parse_primary(expr)
            if tree is not None:
                def walk(node):
                    nonlocal res
                    if res:
                        return
                    if isinstance(node, str):
                        if node in IDC_ARITY:
                            return
                        if node == PLACEHOLDER:
                            res = True
                        else:
                            res = primary_has_placeholder(node, stack | {tok})
                        return
                    for child in node[1:]:
                        walk(child)
                walk(tree)
        prim_ph_cache[tok] = res
        return res

    raw_unresolved_chars = sum(1 for ch in cjk_chars if primary_has_placeholder(ch, set()))
    structured = sum(1 for ch in cjk_chars if isinstance(entries[ch]['tree'], list))
    atomic = len(cjk_chars) - structured
    wubi_stats = {
        'source': 'FlyingOE/UnicodeCJK-WuBi (full CJK 86/98/06 tables; see docs/THIRD_PARTY_NOTICES.md)',
        '86_covered': sum(1 for ch in cjk_chars if entries[ch]['wubi86']),
        '98_covered': sum(1 for ch in cjk_chars if entries[ch]['wubi98']),
        '06_covered': sum(1 for ch in cjk_chars if entries[ch]['wubi06']),
        'any_covered': sum(1 for ch in cjk_chars if entries[ch]['wubi']),
    }
    source_files = [
        {'name': os.path.basename(f), 'sha256': hashlib.sha256(open(f, 'rb').read()).hexdigest(), 'role': 'primary'}
        for f in files
    ]
    if legacy_ids_path:
        source_files.append({
            'name': os.path.basename(legacy_ids_path),
            'sha256': hashlib.sha256(open(legacy_ids_path, 'rb').read()).hexdigest(),
            'role': 'fallback-cjkvi-ids',
        })
    if babelstone_ids_path:
        source_files.append({
            'name': os.path.basename(babelstone_ids_path),
            'sha256': hashlib.sha256(open(babelstone_ids_path, 'rb').read()).hexdigest(),
            'role': 'fallback-babelstone-ids',
        })
    out = {
        'format': 'shuangji-radical-decomposition-v1',
        'version': 1,
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'source': ('CHISE/CHISE-IDS IDS-UCS-*.txt (CHISE project); '
                   'fallback IDS for unresolved entities: CJKVI-ids ids.txt (GPLv2) and BabelStone IDS.TXT (Unicode 16.0); '
                   'Wubi codes: FlyingOE/UnicodeCJK-WuBi 86/98/06'),
        'source_license': ('IDS data GPL-2.0-or-later; CJKVI-ids ids.txt GPLv2; BabelStone IDS free-use factual data (see header); '
                           'Wubi table: see upstream README (no explicit license file), attribution retained; review before redistribution'),
        'note': ('CJK ideographs full decomposition; non-CJK characters are atomic. Unresolved entities are resolved where possible '
                 'via CJKVI-ids / BabelStone fallback; remaining truly unencoded components are marked with hand-drawn internal root codes HD-xx '
                 '(handdrawn_components metadata; not Unicode characters, ids text unchanged), and ◇ remains only if unmapped. '
                 'wubi is 06→98→86 fallback.'),
        'stats': {
            'charset_total': len(charset),
            'cjk_total': len(cjk_chars),
            'non_cjk_atomic': non_cjk,
            'ids_covered': sum(1 for c in cjk_chars if c in ids),
            'structured': structured,
            'atomic_single': atomic,
            'parse_failed': len(parse_fail),
            'raw_unresolved_chars_before_fallback': raw_unresolved_chars,
            'resolved_by_fallback': raw_unresolved_chars - upstream_unresolved_chars,
            'upstream_unresolved_after_fallback': upstream_unresolved_chars,
            'handdrawn_resolved_chars': handdrawn_resolved,
            'handdrawn_components': len(hand_map),
            'unresolved_cdp_chars': unresolved_chars,
            'cdp_entities': cdp_entities,
            'decomp_sources': dict(source_counts),
            'unique_roots': len(sorted_roots),
            'wubi': wubi_stats,
        },
        'source_files': source_files,
        'root_codes': root_codes,
        'entries': entries,
    }
    if hand_meta:
        out['handdrawn'] = {
            'format': hand_meta.get('format'),
            'note': hand_meta.get('note'),
            'count': hand_meta.get('count', len(hand_map)),
            'components': hand_meta.get('components', {}),
        }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    if js_out:
        os.makedirs(os.path.dirname(js_out), exist_ok=True)
        with open(js_out, 'w', encoding='utf-8') as f:
            f.write('/* 霜迹全量字根拆解数据（由 tools/build_radical_decomposition.py 生成；按需加载，不进主首屏） */\n')
            f.write('window.__SJ_RADICAL_DECOMPOSITION__=')
            json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
            f.write(';\n')

    report = {
        'format': 'shuangji-radical-decomposition-report',
        'time': out['generated_at'],
        'stats': out['stats'],
        'parse_fail_sample': parse_fail[:20],
        'top_roots': [{'root': r, 'code': root_codes[r], 'count': freq[r]} for r in sorted_roots[:50]],
        'samples': {c: entries[c] for c in '地花好森字根你测试龙鑫龘' if c in entries},
        'output_bytes': os.path.getsize(out_path),
    }
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return out, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ids-dir', required=True, help='directory containing CHISE IDS-UCS-*.txt')
    ap.add_argument('--charset', default='web/model_shards/raw/core/charset.bin.gz')
    ap.add_argument('--out', default='model/radical_decomposition.json')
    ap.add_argument('--report', default='reports/radical_decomposition_report.json')
    ap.add_argument('--wubi-dir', default='', help='directory containing UnicodeCJK-WuBi CJK*.txt full 86/98/06 tables')
    ap.add_argument('--legacy-ids', default='', help='optional CJKVI-ids ids.txt fallback for unresolved CHISE entities')
    ap.add_argument('--babelstone-ids', default='', help='optional BabelStone IDS.TXT fallback for unresolved CHISE entities')
    ap.add_argument('--js-out', default='', help='optional JS data file for on-demand browser lookup page')
    ap.add_argument('--handdrawn', default='', help='optional handdrawn_components.json: replace remaining ◇ by internal HD-xx codes')
    args = ap.parse_args()
    out, report = build(args.ids_dir, args.charset, args.out, args.report, args.wubi_dir or None, args.js_out or None,
                        args.legacy_ids or None, args.babelstone_ids or None, args.handdrawn or None)
    print(json.dumps(report['stats'], ensure_ascii=False))
    print('output', args.out, report['output_bytes'], 'bytes')
    print('report', args.report)


if __name__ == '__main__':
    main()
