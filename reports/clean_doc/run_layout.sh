#!/bin/bash
cd /home/user/Doubao/chats/65814121438978/sj_repo || exit 1
export NODE_PATH=/opt/vm/preinstall/npm-global/lib/node_modules
LOG=reports/clean_doc/layout_run.log
: > reports/clean_doc/layout_status.txt
for i in $(seq 1 12); do
  echo "=== iter $i $(date +%H:%M:%S) ===" >> "$LOG"
  timeout 280 node --max-old-space-size=1200 --expose-gc tools/eval_clean_doc_layout.mjs --out reports/clean_doc/eval_v001_layout_baseline.json --resume --batch 6 >> "$LOG" 2>&1
  rc=$?
  echo "iter $i rc $rc $(date +%H:%M:%S)" >> reports/clean_doc/layout_status.txt
  if [ $rc -eq 0 ]; then echo DONE rc=0 >> reports/clean_doc/layout_status.txt; break; fi
  if [ $rc -ne 3 ]; then echo "ERR rc=$rc" >> reports/clean_doc/layout_status.txt; break; fi
done
