#!/bin/bash
# 单进程跑完逐行基线（脚本每行落盘，可中断后 --resume），避免每批重启 Node 重复加载模型/脚本/字体。
cd /home/user/Doubao/chats/65814121438978/sj_repo || exit 1
export NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules
LOG=reports/clean_doc/lines_run.log
echo "=== single-process start $(date +%H:%M:%S) ===" >> "$LOG"
node --max-old-space-size=1500 --expose-gc tools/eval_clean_doc_lines.mjs --out reports/clean_doc/eval_v001_line_ocr_baseline.json --per-page 1 --resume >> "$LOG" 2>&1
rc=$?
echo "single-process rc=$rc $(date +%H:%M:%S)" >> reports/clean_doc/lines_status.txt
if [ $rc -eq 0 ]; then echo DONE rc=0 >> reports/clean_doc/lines_status.txt; fi
