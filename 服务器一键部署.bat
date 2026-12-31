@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import json;c=json.load(open('config.json',encoding='utf-8'));ml=c.setdefault('frontend',{}).setdefault('modelLoad',{});ml['hideLocalModel']=True;json.dump(c,open('config.json','w',encoding='utf-8'),ensure_ascii=False,indent=2);print('傻瓜服务器部署：默认隐藏本地模型（hideLocalModel=true）')" 2>nul
echo 霜迹 · 服务器一键部署（Windows）：监听 0.0.0.0，手机/其他电脑可访问
where py >nul 2>nul && (py -3 一键启动整合包.py --host 0.0.0.0 --no-browser --port 8787 & pause & exit /b)
where python >nul 2>nul && (python 一键启动整合包.py --host 0.0.0.0 --no-browser --port 8787 & pause & exit /b)
echo 未检测到 Python：请安装 https://www.python.org/downloads/ 或改用 Docker 部署
pause
