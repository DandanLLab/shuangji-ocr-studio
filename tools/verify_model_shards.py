#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验 web/model_shards/ 分片资产结构完整性（顶层清单 → 模型入口 → 核心索引 → 核心子集/基础片/专家片）。"""
import hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'web' / 'model_shards'


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    errs = []
    top = json.loads((BASE / 'manifest.json').read_text(encoding='utf-8'))
    if top.get('format') != 'shuangji-model-shards-v1':
        errs.append('top format')
    total_bytes = 0
    print('models:', len(top.get('models') or []))
    for ent in top.get('models') or []:
        mid = ent['id']; md = BASE / mid
        mf = json.loads((md / 'manifest.json').read_text(encoding='utf-8'))
        if mf.get('format') != 'shuangji-model-manifest-v1':
            errs.append(mid + ' manifest format')
        idx = json.loads((md / 'index.json').read_text(encoding='utf-8'))
        if idx.get('format') != 'shuangji-model-index-v1':
            errs.append(mid + ' index format')
        C = int(idx.get('charsetSize') or 0)
        # core parts
        roles = {}
        for c in idx.get('coreParts') or []:
            p = md / c['file']
            if not p.is_file():
                errs.append('%s core missing %s' % (mid, c['file'])); continue
            if p.stat().st_size != c.get('bytes') or sha(p) != c.get('sha256'):
                errs.append('%s core hash mismatch %s' % (mid, c['file']))
            roles[c.get('role')] = roles.get(c.get('role'), 0) + 1
            total_bytes += p.stat().st_size
        need_roles = {'charset', 'meta', 'runtime_logic', 'noise_model', 'trajectory_model', 'weights_metrics'}
        if idx.get('kind') == 'quant':
            need_roles |= {'codebook', 'residual_index', 'residual'}
        miss = need_roles - set(roles)
        if miss:
            errs.append('%s missing core roles %s' % (mid, sorted(miss)))
        # blocks contiguous
        blocks = idx.get('blocks') or []
        expect = 0
        for b in blocks:
            if int(b['start']) != expect:
                errs.append('%s block gap at %s != %s' % (mid, b['start'], expect))
            expect = int(b['end'])
            p = md / b['file']
            if not p.is_file():
                errs.append('%s block missing %s' % (mid, b['file'])); continue
            if p.stat().st_size != b.get('bytes') or sha(p) != b.get('sha256'):
                errs.append('%s block hash mismatch %s' % (mid, b['file']))
            total_bytes += p.stat().st_size
        if expect != C:
            errs.append('%s blocks cover %d != charset %d' % (mid, expect, C))
        # experts
        nexp = 0; nsub = 0; nrange = 0
        for ex in idx.get('experts') or []:
            nexp += 1
            Ec = int(ex.get('C') or 0); cov = 0
            for sh in ex.get('shards') or []:
                if int(sh['start']) != cov:
                    errs.append('%s expert %s shard gap' % (mid, ex.get('id')))
                cov = int(sh['end']); nsub += 1
                p = md / sh['file']
                if not p.is_file():
                    errs.append('%s expert shard missing %s' % (mid, sh['file'])); continue
                if p.stat().st_size != sh.get('bytes') or sha(p) != sh.get('sha256'):
                    errs.append('%s expert shard hash mismatch %s' % (mid, sh['file']))
                rng = sh.get('charRanges')
                if rng:
                    nrange += 1
                    last = -1
                    for rg in rng:
                        if (not isinstance(rg, list) or len(rg) != 2 or rg[0] > rg[1]
                                or rg[0] <= last or rg[0] < 0 or rg[1] >= C):
                            errs.append('%s expert %s shard %s bad charRanges' % (mid, ex.get('id'), sh['file']))
                            break
                        last = rg[1]
                total_bytes += p.stat().st_size
            if cov != Ec:
                errs.append('%s expert %s coverage %d != %d' % (mid, ex.get('id'), cov, Ec))
            # 按需分片要求：专家分片必须带字符区间元数据（新构建）；旧分片给出提示性错误
            if any(not sh.get('charRanges') for sh in (ex.get('shards') or [])):
                errs.append('%s expert %s missing charRanges（无法按字符精确按需加载）' % (mid, ex.get('id')))
        print('%-7s kind=%-5s charset=%d blocks=%d experts=%d expertShards=%d rangedShards=%d coreParts=%d roles=%s' % (
            mid, idx.get('kind'), C, len(blocks), nexp, nsub, nrange, len(idx.get('coreParts') or []), ','.join(sorted(roles))))
    print('total shard bytes: %.1f MB' % (total_bytes / 1048576))
    if errs:
        print('ERRORS:', len(errs))
        for e in errs[:30]:
            print(' -', e)
        sys.exit(1)
    print('SHARDS OK')


if __name__ == '__main__':
    main()
