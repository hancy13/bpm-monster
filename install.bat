@echo off
setlocal
title BPM Monster - install
cd /d "%~dp0"
echo.
echo  BPM Monster - install
echo  =====================
echo.

py -3.13 --version >nul 2>&1
if errorlevel 1 (
  echo  Python 3.13 was not found.
  echo  A download page will open. Install the latest 3.13.x "Windows installer (64-bit)",
  echo  tick "Add python.exe to PATH", then double-click install.bat again.
  start "" "https://www.python.org/downloads/windows/"
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo  Creating the app environment...
  py -3.13 -m venv .venv || goto :failed
)

echo  Installing BPM Monster and its libraries. The first time this takes a few minutes...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet --disable-pip-version-check
".venv\Scripts\python.exe" -m pip install -e . --prefer-binary --quiet --disable-pip-version-check || goto :failed

echo  Adding a BPM Monster icon to your desktop...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'BPM Monster.lnk')); $s.TargetPath='%~dp0.venv\Scripts\bpmmonster-ui.exe'; $s.WorkingDirectory='%~dp0'; $s.Description='BPM Monster'; $s.IconLocation='%~dp0src\bpmmonster\ui\assets\icon.ico,0'; $s.Save()"

echo.
echo  Done! Double-click "BPM Monster" on your desktop to start.
echo.
start "" ".venv\Scripts\bpmmonster-ui.exe"
pause
exit /b 0

:failed
echo.
echo  Something went wrong (see the messages above).
echo  Check your internet connection and try again.
pause
exit /b 1
