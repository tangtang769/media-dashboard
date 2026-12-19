@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 媒体日更看板
echo ============================================================
echo   媒体日更看板 - 正在启动
echo ============================================================
echo.
echo   * 启动后本机浏览器会自动打开
echo   * 其它电脑/手机（连同一 WiFi）请用下方「局域网访问」地址
echo   * 关闭此窗口即停止服务
echo.
start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & start "" http://127.0.0.1:8899"
"C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe" server.py 8899
pause
