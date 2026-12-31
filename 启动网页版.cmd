@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title BBB - Youyun
if not exist ".auction-libs\ortools\sat\python\cp_model.py" (
  py -3.13 -m pip install --target .auction-libs --only-binary=:all: -r requirements-web.txt
  if errorlevel 1 goto fail
)
py -3.13 -B -X utf8 webapp.py
if not errorlevel 1 exit /b 0
:fail
pause
exit /b 1
