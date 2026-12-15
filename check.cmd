@echo off
call "%~dp0jarvis\frost\build.cmd"
if errorlevel 1 exit /b %errorlevel%
uv run --locked ruff check .
if errorlevel 1 exit /b %errorlevel%
uv run --locked pyright
if errorlevel 1 exit /b %errorlevel%
uv run --locked pytest -q
exit /b %errorlevel%
