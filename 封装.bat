@echo off
:: 1. 强制切换当前 cmd 窗口的编码为 UTF-8
chcp 65001 >nul

:: 2. 设置 Python 环境为标准的 UTF-8
set PYTHONIOENCODING=utf-8

:: 3. 清除乱码缓存痕迹
cls

echo ===================================================
echo   Starting Safe Packaging Process ... 
echo ===================================================

:: 4. 基础文件检查
if not exist "main.py" (
    echo [Error] Cannot find main.py
    goto :error
)
if not exist "logo.png" (
    echo [Error] Cannot find logo.png
    goto :error
)

:: 5. 核心巧妙逻辑：通过复制文件方式避开 cmd 的中文文本解析 Bug
:: 在硬盘上临时创建一个纯正的中文名脚本文件
copy "main.py" "Heic-Heif-RAW格式转换工具.py" >nul

:: 6. 执行全英文安全打包命令
if exist "logo.ico" (
    echo [Status] Found logo.ico, packaging with icon...
    python -m PyInstaller --noconfirm --onefile --windowed --add-data "logo.png;." --icon="logo.ico" "Heic-Heif-RAW格式转换工具.py"
) else (
    echo [Status] No logo.ico found, packaging with default icon...
    python -m PyInstaller --noconfirm --onefile --windowed --add-data "logo.png;." "Heic-Heif-RAW格式转换工具.py"
)

:: 7. 善后处理：打包结束，静默删除刚才生成的临时 `.py` 文件和缓存配置文件
if exist "Heic-Heif-RAW格式转换工具.py" del /f /q "Heic-Heif-RAW格式转换工具.py"
if exist "Heic-Heif-RAW格式转换工具.spec" del /f /q "Heic-Heif-RAW格式转换工具.spec"

echo.
echo ===================================================
echo   Done! The standard exe file is inside the "dist" folder.
echo ===================================================
pause
exit

:error
echo.
echo Packaging terminated due to errors.
pause