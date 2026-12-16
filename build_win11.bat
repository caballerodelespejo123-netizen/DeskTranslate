@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

echo ============================================
echo   DeskTranslate Windows 11 一键打包脚本
echo ============================================

cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ (https://www.python.org/downloads/)
    pause
    exit /b 1
)

if not exist ".venv_win" (
    echo [1/4] 创建独立打包虚拟环境 .venv_win ...
    python -m venv .venv_win
)

call .venv_win\Scripts\activate.bat

echo [2/4] 安装依赖 (PyQt5 / requests / pyinstaller) ...
pip install --upgrade pip >nul
pip install -r requirements.txt pyinstaller

echo [3/4] 正在使用 PyInstaller 打包 DeskTranslate.exe ...
pyinstaller --clean --noconfirm DeskTranslate.spec
if errorlevel 1 (
    echo [错误] PyInstaller 打包失败！
    pause
    exit /b 1
)

echo [4/4] 整理发布包 dist\DeskTranslate-Win11 ...
set "REL_DIR=dist\DeskTranslate-Win11"
if exist "%REL_DIR%" rmdir /s /q "%REL_DIR%"
mkdir "%REL_DIR%"

copy /y "dist\DeskTranslate.exe" "%REL_DIR%\" >nul
xcopy /e /i /y "browser_extension" "%REL_DIR%\browser_extension\" >nul
copy /y "README.md" "%REL_DIR%\使用说明.md" >nul

powershell -NoProfile -Command "Compress-Archive -Path '%REL_DIR%\*' -DestinationPath 'dist\DeskTranslate-Win11.zip' -Force"

echo.
echo ============================================
echo   打包完成！
echo   可执行文件: dist\DeskTranslate-Win11\DeskTranslate.exe
echo   完整压缩包: dist\DeskTranslate-Win11.zip
echo ============================================
pause
