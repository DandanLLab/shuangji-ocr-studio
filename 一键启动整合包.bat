@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY ( where python3 >nul 2>nul && set "PY=python3" )
if not defined PY ( if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe" )
if not defined PY (
  echo 未检测到 Python，正在尝试自动下载便携版 Python 3.12...
  if not exist "runtime" mkdir "runtime"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $ErrorActionPreference='Stop'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile 'runtime\python-embed.zip' -UseBasicParsing; Expand-Archive -Path 'runtime\python-embed.zip' -DestinationPath 'runtime\python' -Force; Write-Host '便携 Python 下载完成' } catch { Write-Host ('便携 Python 下载失败: ' + $_.Exception.Message) }"
  if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
)
if defined PY (
  %PY% 一键启动整合包.py
  pause
  exit /b
)
where node >nul 2>nul
if not errorlevel 1 (
  echo 未检测到 Python，但检测到 Node.js：用 Node.js 启动纯前端本地服务器（离线识别可用，后端训练不可用）。
  node "tools\serve_node.mjs"
  pause
  exit /b
)
echo 既无 Python 也无 Node.js：改用 PowerShell 自带能力启动纯前端本地服务器（离线识别可用，后端训练不可用）。
echo 想要完整后端，请安装 Python 3.8+：https://www.python.org/downloads/ （安装时勾选 Add python.exe to PATH）
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\serve_ps.ps1"
pause
