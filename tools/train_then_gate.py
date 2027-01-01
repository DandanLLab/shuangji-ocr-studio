#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练包装器：执行任意训练命令后，自动运行强制基准门禁（通用数据集 + 易错专项）。

强制基准不通过（通用数据集任意一条识别失败 / 易错专项任意一条失败）时，以退出码 1 结束，
并写入 reports/mandatory_benchmark_result.json 与 web/mandatory_gate_status.js（前端会弹出失败提示）。

用法：
  python3 tools/train_then_gate.py -- python3 tools/weak_pair_drill.py --pairs "噪:雪"
  python3 tools/train_then_gate.py -- node tools/quick_train.mjs dataset/xxx.jsonl --out model/xxx.json
  python3 tools/train_then_gate.py --gate-only                 # 只跑强制基准（同 mandatory_gate.py）
  python3 tools/train_then_gate.py -- python3 tools/xxx.py --port 8795   # 其余参数传给 mandatory_gate 需用 --gate-arg

说明：所有 `--` 之后的参数原样交给训练命令；强制基准默认使用 `python3 tools/mandatory_gate.py` 的默认参数，
如需指定端口/续跑，在 `--gate-arg` 后传入（如 `--gate-arg --resume`）。
"""
import subprocess, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    argv = sys.argv[1:]
    gate_extra = []
    if '--gate-only' in argv:
        train_cmd = []
        argv = [x for x in argv if x != '--gate-only']
    else:
        if '--gate-arg' in argv:
            i = argv.index('--gate-arg')
            gate_extra = argv[i + 1:]
            argv = argv[:i]
        if '--' not in argv:
            sys.exit('用法：python3 tools/train_then_gate.py -- <训练命令...>  （或 --gate-only）')
        i = argv.index('--')
        train_cmd = argv[i + 1:]
        if not train_cmd:
            sys.exit('缺少训练命令')
    if train_cmd:
        print('== 训练开始：' + ' '.join(train_cmd), flush=True)
        r = subprocess.run(train_cmd, cwd=ROOT)
        if r.returncode != 0:
            print('MANDATORY_GATE SKIP：训练命令失败，退出码 %d，强制基准未通过' % r.returncode, flush=True)
            sys.exit(r.returncode)
        print('== 训练完成，开始强制基准门禁（通用数据集 + 易错专项）', flush=True)
    gate = [sys.executable, os.path.join(ROOT, 'tools/mandatory_gate.py')] + gate_extra
    g = subprocess.run(gate, cwd=ROOT)
    if g.returncode != 0:
        print('MANDATORY_GATE FAIL：训练产物未通过强制基准，禁止合并/发布', flush=True)
    sys.exit(g.returncode)


if __name__ == '__main__':
    main()
