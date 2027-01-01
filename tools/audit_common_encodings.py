#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""常见字符编码库覆盖审计：逐编码统计码表字符，与大模型 charset 比对覆盖率。

覆盖：Unicode 系（utf-8/16/32 同一码表）、中文系（gb2312/gbk/gb18030/big5/big5hkscs）、
日文系（shift_jis/euc_jp/iso2022_jp）、韩文系（euc_kr/cp949/johab）、西文单字节系
（latin_1/cp1252/cp1250/cp1251/cp1253/cp1254/cp1255/cp1256/cp1257/cp1258/koi8_r/koi8_u/cp866/mac_roman/tis_620）。
用法：python3 tools/audit_common_encodings.py [--json reports/common_encodings_coverage.json]
"""
import os, sys, json, argparse, codecs

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
BIG = os.path.join(ROOT, 'model', 'big_model.json')

ENCODINGS = [
    ('gb2312', 'gb2312'), ('gbk', 'gbk'), ('gb18030', 'gb18030'),
    ('big5', 'big5'), ('big5hkscs', 'big5hkscs'),
    ('shift_jis', 'shift_jis'), ('euc_jp', 'euc_jp'), ('iso2022_jp', 'iso2022_jp'),
    ('euc_kr', 'euc_kr'), ('cp949', 'cp949'), ('johab', 'johab'),
    ('latin_1', 'latin_1'), ('cp1252', 'cp1252'), ('cp1250', 'cp1250'), ('cp1251', 'cp1251'),
    ('cp1253', 'cp1253'), ('cp1254', 'cp1254'), ('cp1255', 'cp1255'), ('cp1256', 'cp1256'),
    ('cp1257', 'cp1257'), ('cp1258', 'cp1258'), ('koi8_r', 'koi8_r'), ('koi8_u', 'koi8_u'),
    ('cp866', 'cp866'), ('mac_roman', 'mac_roman'), ('tis_620', 'tis_620'),
]


def charset_of(enc, limit=0x10000):
    """枚举该编码在 BMP(0..0xFFFF) 内可编码的字符。"""
    out = set()
    try:
        codecs.lookup(enc)
    except LookupError:
        return out
    for cp in range(0x20, limit):
        ch = chr(cp)
        try:
            ch.encode(enc)
            out.add(ch)
        except Exception:
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=os.path.join(ROOT, 'reports', 'common_encodings_coverage.json'))
    a = ap.parse_args()
    big = json.load(open(BIG, encoding='utf-8'))
    cs = set(big['charset'])
    rep = {'charset_len': len(cs), 'encodings': {}}
    for name, enc in ENCODINGS:
        s = charset_of(enc)
        miss = sorted(s - cs)
        rep['encodings'][name] = {
            'codec': enc, 'chars': len(s), 'covered': len(s) - len(miss),
            'coverage': round((len(s) - len(miss)) / max(1, len(s)), 4),
            'missing': len(miss), 'missing_sample': ''.join(miss[:40]),
        }
        print('%-12s chars=%-6d covered=%-6d %.2f%% missing=%d %s' % (
            name, len(s), len(s) - len(miss), 100 * (len(s) - len(miss)) / max(1, len(s)),
            len(miss), ''.join(miss[:16])))
    os.makedirs(os.path.dirname(a.json), exist_ok=True)
    json.dump(rep, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    tot_miss = sum(v['missing'] for v in rep['encodings'].values())
    print('TOTAL missing across codecs:', tot_miss, '->', a.json)


if __name__ == '__main__':
    main()
