@echo off
rem Build complete pip wheel + npm tarball into dist/.
setlocal
set "DIR=%~dp0"
if "%PYTHON%"=="" (set "PYTHON=python") else (set "PYTHON=%PYTHON%")
"%PYTHON%" "%DIR%tools\build_packages.py" --root "%DIR%" %*
exit /b %ERRORLEVEL%
