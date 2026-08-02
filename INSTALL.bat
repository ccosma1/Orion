@echo off
title Grok Crypto Trader — Install
cd /d "%~dp0"
echo.
echo  Installing Grok Crypto Trader on your PC...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
if errorlevel 1 (
  echo.
  echo  Install failed. Press any key to close.
  pause >nul
  exit /b 1
)
echo.
echo  Press any key to close this window.
pause >nul
