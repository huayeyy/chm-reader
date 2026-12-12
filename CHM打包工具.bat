@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  if not "%~1"=="" (
    start "" pythonw "%~dp0build.py" --gui --auto-start "%~1"
  ) else (
    start "" pythonw "%~dp0build.py" --gui
  )
  exit /b 0
)
where pyw >nul 2>nul
if %errorlevel%==0 (
  if not "%~1"=="" (
    start "" pyw "%~dp0build.py" --gui --auto-start "%~1"
  ) else (
    start "" pyw "%~dp0build.py" --gui
  )
  exit /b 0
)
if not "%~1"=="" (
  python "%~dp0build.py" --gui --auto-start "%~1"
) else (
  python "%~dp0build.py" --gui
)
if errorlevel 1 pause
