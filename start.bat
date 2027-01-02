@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (where python3 >nul 2>nul && set "PY=python3")
if not defined PY (if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe")

if not defined PY (
  echo [shuangji] Python not found. Downloading portable Python 3.12...
  if not exist "runtime" mkdir "runtime"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $ErrorActionPreference='Stop'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile 'runtime\python-embed.zip' -UseBasicParsing; Expand-Archive -Path 'runtime\python-embed.zip' -DestinationPath 'runtime\python' -Force; Write-Host 'Portable Python downloaded.' } catch { Write-Host ('Portable Python download failed: ' + $_.Exception.Message) }"
  if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
)

if defined PY (
  %PY% start.py %*
  exit /b %ERRORLEVEL%
)

where node >nul 2>nul
if not errorlevel 1 (
  echo [shuangji] Python not found; starting frontend-only server with Node.js ^(backend/training unavailable^).
  node "tools\serve_node.mjs" %*
  exit /b %ERRORLEVEL%
)

echo [shuangji] Neither Python nor Node.js was found.
echo [shuangji] Starting fallback PowerShell static server ^(frontend only^).
echo [shuangji] For the full backend, install Python 3.8+ and enable "Add python.exe to PATH".
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\serve_ps.ps1"
exit /b %ERRORLEVEL%
