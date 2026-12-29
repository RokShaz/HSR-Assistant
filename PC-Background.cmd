@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" goto legacy
"runtime\python.exe" tools\pc_background.py
goto done
:legacy
if not exist ".venv\Scripts\python.exe" goto system
".venv\Scripts\python.exe" tools\pc_background.py
goto done
:system
where py >nul 2>&1
if errorlevel 1 goto pathpython
py -3.13 -c "import sys" >nul 2>&1
if errorlevel 1 goto pathpython
py -3.13 tools\pc_background.py
goto done
:pathpython
python -c "import sys; sys.exit(sys.version_info[:2] != (3,13))" >nul 2>&1
if errorlevel 1 goto nopython
python tools\pc_background.py
:done
if errorlevel 1 (
  echo.
  echo PC background launcher failed. Check Python 3.13 and the Windows prompt.
  pause
)
goto end
:nopython
echo Python 3.13 is required. Install it or use the existing HSR-Auto Python environment.
pause
exit /b 2
:end
endlocal
