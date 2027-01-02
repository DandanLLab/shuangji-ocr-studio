@echo off
rem Shuangji OCR Studio - pip library installer wrapper.
setlocal
set "DIR=%~dp0"
if "%PYTHON%"=="" (set "PYTHON=python") else (set "PYTHON=%PYTHON%")
"%PYTHON%" "%DIR%install_lib.py" python %*
exit /b %ERRORLEVEL%
