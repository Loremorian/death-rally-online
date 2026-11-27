@echo off
setlocal
pushd "%~dp0Client" || exit /b 1
DreeRally.exe -window --quick-race %*
set "result=%errorlevel%"
popd
exit /b %result%
