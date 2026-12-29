@echo off
setlocal
cd /d "%~dp0"
if not exist app\desktop_main.py cd ..
if not exist runtime\pythonw.exe goto fail
if not exist mfa\MFAAvalonia.exe goto fail
if not exist dotnet\host\fxr goto fail
start "" "runtime\pythonw.exe" -X utf8 -B "app\desktop_main.py"
exit /b 0
:fail
echo Please extract the complete HSR-Auto-Windows-x64.zip before starting.
pause
exit /b 1
