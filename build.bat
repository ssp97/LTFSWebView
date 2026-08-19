@echo off
setlocal

REM Build LTFS WebView Windows exe (frontend + backend)
REM Requires Node.js (scoop install nodejs-lts) and PyInstaller (pip install pyinstaller)

REM Ensure we run from repo root
cd /d "%~dp0"

REM Refresh Scoop PATH if needed (see AGENTS.md)
where node >nul 2>&1
if %errorlevel% neq 0 (
    echo Node not on PATH, trying Scoop prefix...
    for /f "delims=" %%i in ('scoop prefix nodejs-lts 2^>nul') do set "NODEROOT=%%i"
    if defined NODEROOT (
        set "PATH=%NODEROOT%;%NODEROOT%\bin;C:\App\scoop\shims;%PATH%"
    )
)

echo === Building frontend ===
where npm >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: npm not found. Install with: scoop install nodejs-lts
    exit /b 1
)
pushd frontend
call npm run build
if %errorlevel% neq 0 (
    echo Frontend build failed
    popd
    exit /b 1
)
popd
echo Frontend built to frontend\dist

echo === Building exe with PyInstaller ===
python -m PyInstaller --noconfirm --clean LTFSWebView.spec
if %errorlevel% neq 0 (
    echo PyInstaller build failed
    exit /b 1
)

if exist dist\LTFSWebView.exe (
    echo.
    echo Build succeeded: dist\LTFSWebView.exe
    for %%A in (dist\LTFSWebView.exe) do echo Size: %%~zA bytes
    echo Run with: dist\LTFSWebView.exe
) else (
    echo Build finished but dist\LTFSWebView.exe not found
    if exist dist\LTFSWebView\LTFSWebView.exe echo Found onedir: dist\LTFSWebView\LTFSWebView.exe
)

endlocal
