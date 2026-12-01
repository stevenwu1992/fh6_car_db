@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0..\.."
set "LOG=tools\updater\启动错误.log"
set "TRACE=tools\updater\启动日志.txt"
if exist "%LOG%" del "%LOG%" >nul 2>&1
>"%TRACE%" echo [%date% %time%] 启动目录=%CD%
echo 启动 FH6 车辆数据库更新工具...

if not exist "tools\updater\app.py" (
  echo [错误] 找不到 tools\updater\app.py，请确认脚本位于项目的 tools\updater 目录内。
  >>"%TRACE%" echo [错误] app.py 不存在
  pause
  exit /b 1
)

set "PY="
py -3 -c "import tkinter, PIL" >>"%TRACE%" 2>&1
if not errorlevel 1 set "PY=py -3"

if not defined PY (
  py -3.11 -c "import tkinter, PIL" >>"%TRACE%" 2>&1
  if not errorlevel 1 set "PY=py -3.11"
)

if not defined PY (
  python -c "import tkinter, PIL" >>"%TRACE%" 2>&1
  if not errorlevel 1 set "PY=python"
)

if not defined PY (
  if exist "%LocalAppData%\Programs\Python\Python311\python.exe" (
    "%LocalAppData%\Programs\Python\Python311\python.exe" -c "import tkinter, PIL" >>"%TRACE%" 2>&1
    if not errorlevel 1 set "PY=%LocalAppData%\Programs\Python\Python311\python.exe"
  )
)

if not defined PY (
  echo.
  echo [错误] 没有找到带 tkinter 与 Pillow 的 Python。
  echo 请安装 Python 3.11+（勾选 tcl/tk 与 pip），然后重新运行。
  >>"%TRACE%" echo [错误] 未找到可用 Python
  pause
  exit /b 1
)

>>"%TRACE%" echo 使用解释器：%PY%
%PY% tools\updater\app.py 2>>"%LOG%"
if errorlevel 1 (
  echo.
  echo 启动失败，错误信息：
  if exist "%LOG%" type "%LOG%"
  echo 详细日志：%TRACE%
  pause
  exit /b 1
)
if exist "%LOG%" for %%A in ("%LOG%") do if %%~zA==0 del "%LOG%" >nul 2>&1
endlocal
