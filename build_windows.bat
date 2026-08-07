@echo off
REM 一致性检查 Windows exe 构建脚本
REM 前置：Windows 已安装 Python 3.10+（勾选 Add to PATH），或在 cmd 中先 conda activate 你的环境
cd /d %~dp0

python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name 一致性检查 ^
    --collect-data docx ^
    --exclude-module pdfplumber --exclude-module pdfminer --exclude-module fitz ^
    --exclude-module PIL --exclude-module PyQt5.QtDBus ^
    consistency_app.py

echo.
echo 构建完成：dist\一致性检查.exe
pause
