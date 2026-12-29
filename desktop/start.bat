@echo off
setlocal
cd /d "%~dp0"
if not exist app\server.py cd ..
if not exist app\server.py goto fail
if exist runtime\python.exe goto bundled
if exist .venv\Scripts\python.exe goto deps
py -3.13 -m venv .venv || goto fail
:deps
if exist .venv\ready goto launch
.venv\Scripts\python.exe -m pip install --only-binary=:all: -r desktop\requirements.txt || goto fail
echo ready>.venv\ready
:launch
.venv\Scripts\python.exe -X utf8 app\server.py || goto fail
exit /b 0
:bundled
runtime\python.exe -X utf8 app\server.py || goto fail
exit /b 0
:fail
echo Extract the entire ZIP, install Python 3.13 x64 with py launcher and check your connection.
pause
exit /b 1
