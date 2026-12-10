@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0ops\start_unoq_dot.ps1" %*
exit /b %errorlevel%