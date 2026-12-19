@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   媒体日更监控 - 手动运行
echo ============================================
"C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe" monitor.py
echo.
echo 完成。按任意键关闭。
pause >nul
