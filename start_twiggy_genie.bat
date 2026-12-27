@echo off
title Twiggy Genie Server
cd /d "%~dp0"
echo.
echo ==========================================
echo   Starting Twiggy Genie on port 8000...
echo   App:     http://127.0.0.1:8000
echo   Swagger: http://127.0.0.1:8000/docs
echo   MCP:     http://127.0.0.1:8000/mcp
echo ==========================================
echo.
echo Press Ctrl+C to stop the server.
echo.
start "" "http://127.0.0.1:8000"
backend\.venv\Scripts\python.exe backend\main.py
pause
