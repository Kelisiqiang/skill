@echo off
REM ============================================================
REM  右键「发送到」PDF 去水印 启动器（脱离 Quicker）
REM  用法：把本 bat 的快捷方式放进
REM    %APPDATA%\Microsoft\Windows\SendTo\
REM  资源管理器选中 PDF → 右键 → 发送到 → 此快捷方式
REM  自动定位 Python，对每个选中 PDF 执行去除（--yes 静默）
REM ============================================================
setlocal enabledelayedexpansion
set "DIR=%~dp0"
if "%~1"=="" exit /b

set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY ( where py >nul 2>nul && set "PY=py" )
if not defined PY (
    for %%P in (
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python313\python.exe"
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python312\python.exe"
        "C:\Program Files\Python313\python.exe"
        "C:\Program Files\Python312\python.exe"
    ) do ( if not defined PY ( if exist %%P set "PY=%%P" ) )
)
if not defined PY (
    echo [错误] 未找到 Python，请先安装并勾选 Add to PATH。
    pause
    exit /b 1
)

"%PY%" "%DIR%pdf_watermark_cli.py" %* --yes
endlocal
