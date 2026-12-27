@echo off
setlocal
if /I "%~1"=="--help" goto run
if /I "%~1"=="--version" goto run
"%~dp0runtime\python.exe" -I -B -X utf8 -m cs2_timing.setup_maps --dest "%~dp0maps"
if errorlevel 1 exit /b 1
:run
set "AWPY_DATA_DIR=%~dp0maps"
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0calculator_demo\__main__.py" %*
exit /b %ERRORLEVEL%
