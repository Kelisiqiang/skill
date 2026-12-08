@echo off
REM ============================================================
REM  PDF 去水印 Quicker 启动器
REM  用法: quicker_pdf.bat <detect|remove|combo> <文件1> [文件2] ...
REM  - detect : 仅检测是否含水印/推广
REM  - remove : 直接去除水印, 生成 原名_去水印.pdf
REM  - combo  : 检测->询问->去除 (推荐)
REM  依赖: 系统 Python 3.8+, 并执行 pip install PyMuPDF numpy scipy Pillow
REM ============================================================
setlocal enabledelayedexpansion
set "DIR=%~dp0"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=combo"
shift

REM 收集其余参数(文件路径), 逐个加引号防空格
set "ARGS="
:collect
if "%~1"=="" goto locate_py
set "ARGS=!ARGS! "%~1""
shift
goto collect

:locate_py
REM 依次探测可用 Python（含已知安装路径兜底，避免 PATH 无 python 时失效）
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY ( where py >nul 2>nul && set "PY=py" )
if not defined PY (
    for %%P in (
        "C:\Users\kelis\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python313\python.exe"
        "C:\Users\%USERNAME%\AppData\Local\Programs\Python\Python312\python.exe"
        "C:\Program Files\Python313\python.exe"
        "C:\Program Files\Python312\python.exe"
    ) do (
        if not defined PY ( if exist %%P set "PY=%%P" )
    )
)
if not defined PY (
    echo [错误] 未找到 Python. 请安装 Python 3.8+ 并勾选 "Add to PATH".
    echo         下载: https://www.python.org/downloads/
    pause
    exit /b 1
)

set "SCRIPT=%DIR%quicker_pdf_%MODE%.py"
if not exist "%SCRIPT%" (
    echo [错误] 找不到脚本: %SCRIPT%
    echo         请确认 quicker_pdf_detect.py / quicker_pdf_remove.py / quicker_pdf_combo.py 与本 bat 在同一目录.
    pause
    exit /b 1
)

REM 不强制 --yes: combo 模式由脚本弹原生确认框询问用户; 需要批量静默处理时
REM 可在 Quicker 参数里显式追加 --yes（如: combo "%选中文件%" --yes）
set "EXTRA="

%PY% "%SCRIPT%" %ARGS% %EXTRA%
set "RC=%errorlevel%"
if not "%RC%"=="0" (
    echo.
    echo [出错 rc=%RC%] 若为缺少依赖, 请运行: %PY% -m pip install PyMuPDF numpy scipy Pillow
    pause
)
endlocal
