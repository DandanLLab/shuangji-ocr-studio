#!/usr/bin/env bash
# 霜迹 · Docker 傻瓜一键部署（服务器只需装了 Docker）
set -e
cd "$(dirname "$0")" || exit 1
if ! command -v docker >/dev/null 2>&1; then echo "未检测到 Docker，请先安装：curl -fsSL https://get.docker.com | sh"; exit 1; fi
touch backend/runtime_auth.json 2>/dev/null || true
python3 - <<'PYCFG' 2>/dev/null || true
import json
c=json.load(open('config.json',encoding='utf-8'))
ml=c.setdefault('frontend',{}).setdefault('modelLoad',{})
ml['hideLocalModel']=True
json.dump(c,open('config.json','w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('傻瓜服务器部署：默认隐藏本地模型（hideLocalModel=true）')
PYCFG
if docker compose version >/dev/null 2>&1; then docker compose up -d --build
elif command -v docker-compose >/dev/null 2>&1; then docker-compose up -d --build
else echo "缺少 docker compose 插件"; exit 1; fi
sleep 2
echo "容器已启动。访问与 Key："
docker logs shuangji-ocr 2>&1 | grep -E "API Key|http://" | head -6 || true
IP=$(hostname -I 2>/dev/null | awk '{print $1}'); echo "服务器访问地址：http://${IP:-<服务器IP>}:8787/"
echo "查看日志：docker logs -f shuangji-ocr  停止：docker compose down"
