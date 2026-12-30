@echo off
setlocal
cd /d "%~dp0"
set "CF_AI_MODE=offline"
set "CF_AI_KEY="
set "CF_AI_CHECK=0"
set "PYTHON_DOTENV_DISABLED=1"
set "CF_DB=%CD%\work\demo-v130.db"
set "CF_PORT=18763"
call start.bat %*
exit /b %errorlevel%
