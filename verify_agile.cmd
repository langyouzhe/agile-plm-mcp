@echo off
title Agile MCP - Revision Check
setlocal
chcp 65001 >nul
set "AGILE_VERIFY_LOG=%TEMP%\agile-verify-%RANDOM%-%RANDOM%.log"
echo launcher-started > "%AGILE_VERIFY_LOG%"
"%~dp0.venv\Scripts\python.exe" -X utf8 "%~dp0agile_revision_mcp.py" --verify
set "verify_exit=%errorlevel%"
echo exit-code=%verify_exit% >> "%AGILE_VERIFY_LOG%"
echo.
echo Exit code: %verify_exit%
echo Log: "%AGILE_VERIFY_LOG%"
pause
exit /b %verify_exit%
