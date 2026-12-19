@echo off
setlocal
title BPM Monster - update
cd /d "%~dp0"
echo.
echo  BPM Monster - update
echo  ====================
echo  Close BPM Monster before continuing. Your library and settings are kept.
echo.
pause

if exist ".git" (
  where git >nul 2>&1 && (
    echo  Getting the latest version with git...
    git pull --ff-only || goto :failed
    goto :install
  )
)

echo  Downloading the latest version...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop'; $repo='hancy13/bpm-monster';" ^
  "try { $url=(Invoke-RestMethod \"https://api.github.com/repos/$repo/releases/latest\").zipball_url } catch { $url=\"https://github.com/$repo/archive/refs/heads/master.zip\" };" ^
  "$tmp=Join-Path $env:TEMP ('bpmmonster-update-'+[guid]::NewGuid()); New-Item -ItemType Directory $tmp | Out-Null;" ^
  "Invoke-WebRequest $url -OutFile (Join-Path $tmp 'u.zip'); Expand-Archive (Join-Path $tmp 'u.zip') (Join-Path $tmp 'x');" ^
  "$src=(Get-ChildItem (Join-Path $tmp 'x') -Directory | Select-Object -First 1).FullName;" ^
  "robocopy $src '%~dp0.' /E /XD .venv .git /NFL /NDL /NJH /NJS /NP | Out-Null; if ($LASTEXITCODE -ge 8) { exit 1 };" ^
  "Remove-Item $tmp -Recurse -Force" || goto :failed

:install
:waitclose
tasklist /FI "IMAGENAME eq bpmmonster-ui.exe" 2>nul | find /I "bpmmonster-ui.exe" >nul
if not errorlevel 1 (
  echo  BPM Monster is still open. Close its window, then press a key.
  pause >nul
  goto :waitclose
)
if not exist ".venv\Scripts\python.exe" (
  echo  The app environment is missing - running the installer instead.
  call install.bat
  exit /b
)
echo  Installing updates...
".venv\Scripts\python.exe" -m pip install -e . --prefer-binary --quiet --disable-pip-version-check || goto :failed
rem refresh the desktop icon (picks up a new icon or location)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'BPM Monster.lnk')); $s.TargetPath='%~dp0.venv\Scripts\bpmmonster-ui.exe'; $s.WorkingDirectory='%~dp0'; $s.Description='BPM Monster'; $s.IconLocation='%~dp0src\bpmmonster\ui\assets\icon.ico,0'; $s.Save()"
echo.
echo  Updated! Start BPM Monster from your desktop icon.
echo.
pause
exit /b 0

:failed
echo.
echo  The update didn't finish (see the messages above). Your library is untouched.
echo  Make sure BPM Monster is closed and you're online, then try again.
pause
exit /b 1
