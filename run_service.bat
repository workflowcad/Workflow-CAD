@echo off
REM Start the SolidWorks HTTP service on http://localhost:5100/ (Ctrl+C to stop).
REM Start SolidWorks first, as a normal (non-administrator) user.
setlocal
set "EXE=%~dp0sw_service\bin\Debug\Chapter1.ConnectToSw.exe"
if not exist "%EXE%" (
    echo [error] %EXE% not found; run build_service.bat first.
    exit /b 1
)
tasklist /fi "imagename eq SLDWORKS.exe" 2>nul | find /i "SLDWORKS.exe" >nul
if %errorlevel% neq 0 echo [warn] SolidWorks is not running; start SolidWorks first.
echo [info] %EXE%
"%EXE%"
endlocal
