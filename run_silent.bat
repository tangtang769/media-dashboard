@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 用无窗口方式后台静默运行（适合加入计划任务）
"C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\pythonw.exe" monitor.py
