@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src;%~dp0build\server-deps"
python -m drmp.server --bind 0.0.0.0 %*
if errorlevel 1 pause
