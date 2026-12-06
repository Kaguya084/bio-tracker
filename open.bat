@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   Bio-tracker · 本地服务器
echo ============================================
echo.
echo 正在启动本地服务器，端口 8765 ...
echo 请勿关闭此窗口（关闭即停止服务）
echo.
start "" "http://localhost:8765/index.html"
python -m http.server 8765 --bind 127.0.0.1
pause
