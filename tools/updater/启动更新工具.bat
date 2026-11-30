@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0..\.."
set "LOG=tools\updater\启动错误.log"
if exist "%LOG%" del "%LOG%" >nul 2>&1

echo 启动 FH6 车辆数据库更新工具...

set "PY="
py -3 -c "import tkinter, PIL" >nul 2>&1
if not errorlevel 1 set "PY=py -3"

if not defined PY (
  python -c "import tkinter, PIL" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)

if not defined PY (
  if exist "%LocalAppData%\Programs\Python\Python311\python.exe" (
    "%LocalAppData%\Programs\Python\Python311\python.exe" -c "import tkinter, PIL" >nul 2>&1
    if not errorlevel 1 set "PY=%LocalAppData%\Programs\Python\Python311\python.exe"
  )
)

if not defined PY (
  echo.
  echo [错误] 没有找到带 tkinter 与 Pillow 的 Python。
  echo 请安装 Python 3.11 或更高版本（安装时勾选 tcl/tk），然后重新运行本脚本。
  pause
  exit /b 1
)

%PY% tools\updater\app.py 2>"%LOG%"
if errorlevel 1 (
  echo.
  echo 启动失败，错误信息如下：
  if exist "%LOG%" type "%LOG%"
  pause
  exit /b 1
)
if exist "%LOG%" for %%A in ("%LOG%") do if %%~zA==0 del "%LOG%" >nul 2>&1
endlocal
