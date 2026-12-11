@echo off
setlocal
rem Notice Studio uninstaller. Your data is kept unless you choose to delete it.
if exist "%LOCALAPPDATA%\NoticeStudio\Uninstall-NoticeStudio.ps1" if "%~1"=="" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\NoticeStudio\Uninstall-NoticeStudio.ps1"
  exit /b %errorlevel%
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\Uninstall-NoticeStudio.ps1" %*
exit /b %errorlevel%
