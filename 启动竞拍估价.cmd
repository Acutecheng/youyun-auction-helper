@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title BBB - Auction Predictor
py -3.13 -B -X utf8 analyze.py --boost
if errorlevel 1 (
    pause
    exit /b 1
)
