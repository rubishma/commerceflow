@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist work mkdir work
if exist work\tooling\node_modules\.bin\npm.cmd set "PATH=%CD%\work\tooling\node_modules\.bin;%PATH%"
if not exist .venv\Scripts\python.exe (
  py -3.13 -m venv .venv || goto fail
)
.venv\Scripts\python.exe -c "import fastapi,uvicorn,openpyxl,docx,httpx,defusedxml,dotenv,multipart" 2>nul
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
)
if not exist frontend\dist\index.html (
  pushd frontend
  call npm.cmd ci --no-audit --no-fund || goto fail
  call npm.cmd run build || goto fail
  popd
)
.venv\Scripts\python.exe -m scripts.launch %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo CommerceFlow failed. See docs/09.
if not defined CF_NO_BROWSER pause
exit /b 1
