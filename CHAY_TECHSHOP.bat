@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ========================================
echo          TECHSHOP PC - START
echo ========================================
if not exist ".venv\Scripts\python.exe" (
  echo [1/2] Tao moi moi truong Python...
  py -3 -m venv .venv
  if errorlevel 1 goto error
)
echo [2/2] Cai dat thu vien va khoi dong...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
".venv\Scripts\python.exe" run.py
pause
exit /b 0
:error
echo Co loi khi cai dat hoac khoi dong. Hay kiem tra Python 3 da duoc cai dat.
pause
exit /b 1
