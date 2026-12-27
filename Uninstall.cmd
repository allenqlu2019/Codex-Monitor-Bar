@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
title ChatGPT - Status Bar
rem The installed copy of this batch file may be removed during this call.
set "setup=%~dp0scripts\install_windows.ps1"
cd /d "%SystemRoot%"
(
    "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%setup%" -Remove
    if errorlevel 1 (
        pause
        exit /b 1
    )
    pause
    exit /b 0
)
