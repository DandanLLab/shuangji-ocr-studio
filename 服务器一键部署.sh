#!/usr/bin/env bash
# 霜迹 · 服务器傻瓜一键部署（Linux / macOS）：自动找 Python、检查环境、后台/前台启动，打印公网/内网访问地址与随机 Key
set -e
cd "$(dirname "$0")" || exit 1
PORT="8787"; HOST="0.0.0.0"; INSTALL_SERVICE=0; NO_BG=0
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift 2;;
    --public) sed -i.bak 's/"enabled": true/"enabled": false/' config.json 2>/dev/null || true; echo "已关闭鉴权（公开服务），如需恢复请把 config.json → backend.auth.enabled 改回 true"; shift;;
    --install-service) INSTALL_SERVICE=1; shift;;
    --foreground) NO_BG=1; shift;;
    *) echo "用法: bash 服务器一键部署.sh [--port 8787] [--public] [--install-service] [--foreground]"; exit 1;;
  esac
done
PY=""
for c in python3 python; do command -v $c >/dev/null 2>&1 && PY="$c" && break; done
if [ -n "$PY" ]; then
  $PY - <<'PYCFG'
import json
c=json.load(open('config.json',encoding='utf-8'))
ml=c.setdefault('frontend',{}).setdefault('modelLoad',{})
ml['hideLocalModel']=True
json.dump(c,open('config.json','w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('傻瓜服务器部署：已默认隐藏本地模型（hideLocalModel=true，前端不暴露权重；模型只允许通过带 Key 的后端接口加载）')
PYCFG
fi
if [ -z "$PY" ]; then echo "未检测到 Python 3。请先安装：Ubuntu/Debian: sudo apt update && sudo apt install -y python3"; exit 1; fi
echo "使用 Python: $($PY --version 2>&1)"
$PY 一键环境检测.py --check >/dev/null 2>&1 || echo "提示：环境检测未全部通过（不影响纯标准库后端启动）"
if [ "$INSTALL_SERVICE" = "1" ]; then
  if command -v systemctl >/dev/null 2>&1 && [ "$(id -u)" = "0" ]; then
    cat > /etc/systemd/system/shuangji.service <<UNIT
[Unit]
Description=Shuangji OCR Backend
After=network.target
[Service]
Type=simple
WorkingDirectory=$(pwd)
ExecStart=$(command -v $PY) $(pwd)/backend/server.py --host $HOST --port $PORT
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload; systemctl enable shuangji; systemctl restart shuangji
    echo "已安装并启动 systemd 服务 shuangji（开机自启，日志：journalctl -u shuangji -f）"
    sleep 1; $PY - <<'PYEOF'
import json,os,glob
rf='backend/runtime_auth.json'
if os.path.isfile(rf):
    k=json.load(open(rf,encoding='utf-8')).get('apiKey','')
    print('本次 API Key：',k)
PYEOF
    exit 0
  else
    echo "非 root 或无 systemd：跳过服务安装，改为直接启动"
  fi
fi
echo "正在启动霜迹服务器（$HOST:$PORT）… 按 Ctrl+C 停止"
echo "本机/内网访问：http://<服务器IP>:$PORT/  （用手机/电脑打开后后端地址填 http://<服务器IP>:$PORT）"
echo "API Key 会打印在下方日志中；也可先看 backend/runtime_auth.json"
if [ "$NO_BG" = "1" ]; then exec $PY backend/server.py --host "$HOST" --port "$PORT"; else
  nohup $PY backend/server.py --host "$HOST" --port "$PORT" > server.log 2>&1 &
  echo $! > server.pid; sleep 1.5; cat server.log
  IP=$(hostname -I 2>/dev/null | awk '{print $1}'); [ -z "$IP" ] && IP="<服务器公网或内网IP>"
  echo ""
  echo "已后台启动（PID $(cat server.pid)，日志 server.log，停止：kill \$(cat server.pid)）"
  echo "服务器访问地址：http://$IP:$PORT/"
  echo "手机/前端连接时：后端地址填 http://$IP:$PORT ，API Key 填上面日志里的随机 Key（自动保存在后端，不暴露前端）"
fi
