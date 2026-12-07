@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto launcher
python -m sofia serve
goto end
:launcher
py -3 -m sofia serve
:end
pause
