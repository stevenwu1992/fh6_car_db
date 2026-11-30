@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
echo 启动 FH6 车辆数据库更新工具…
py -3 tools\updater\app.py
if errorlevel 1 python tools\updater\app.py
if errorlevel 1 pause
