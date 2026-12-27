@echo off
setlocal
"%~dp0runtime\python.exe" -I -B -X utf8 -m cs2_timing.setup_maps --dest "%~dp0maps" %*
exit /b %ERRORLEVEL%
