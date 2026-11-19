@echo off
REM Build the SolidWorks HTTP service (sw_service) from the command line.
REM Usage: build_service.bat [SolidWorksInstallDir]
REM   The optional argument overrides the SolidWorks install directory that holds api\redist
REM   (auto-detected from the registry for SOLIDWORKS 2024-2026).
setlocal
set "ROOT=%~dp0"
set "PROJ=%ROOT%sw_service\Chapter1.ConnectToSw.csproj"
set "PKG=%ROOT%sw_service\packages"
set "TOOLS=%ROOT%sw_service\.tools"

REM ---- MSBuild (Visual Studio 2022+ or Build Tools) ----
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
    echo [error] vswhere.exe not found. Install Visual Studio 2022+ or Build Tools with ".NET desktop development".
    exit /b 1
)
set "MSBUILD="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.Component.MSBuild -find MSBuild\**\Bin\MSBuild.exe`) do set "MSBUILD=%%i"
if not defined MSBUILD (
    echo [error] MSBuild.exe not found by vswhere.
    exit /b 1
)
echo [info] MSBuild: %MSBUILD%

REM ---- NuGet restore (Xarial.XCad 0.8.3, ships the SolidWorks interop assemblies) ----
set "NUGET=nuget.exe"
where nuget.exe >nul 2>nul
if errorlevel 1 (
    set "NUGET=%TOOLS%\nuget.exe"
    if not exist "%TOOLS%\nuget.exe" (
        echo [info] downloading nuget.exe from dist.nuget.org
        if not exist "%TOOLS%" mkdir "%TOOLS%"
        powershell -NoProfile -Command "Invoke-WebRequest https://dist.nuget.org/win-x86-commandline/latest/nuget.exe -OutFile '%TOOLS%\nuget.exe'"
        if errorlevel 1 exit /b 1
    )
)
"%NUGET%" restore "%ROOT%sw_service\packages.config" -PackagesDirectory "%PKG%" -NonInteractive
if errorlevel 1 exit /b 1

REM ---- the exe cannot be overwritten while the service is running ----
tasklist /fi "imagename eq Chapter1.ConnectToSw.exe" 2>nul | find /i "Chapter1.ConnectToSw.exe" >nul
if %errorlevel%==0 (
    echo [warn] Chapter1.ConnectToSw.exe is running; close run_service.bat first or the build will fail.
)

set "SWDIR_ARG="
if not "%~1"=="" set "SWDIR_ARG=/p:SolidWorksInstallDir=%~1"
"%MSBUILD%" "%PROJ%" /p:Configuration=Debug /t:Rebuild /v:minimal /nologo %SWDIR_ARG%
if errorlevel 1 (
    echo [error] build failed
    exit /b 1
)
echo.
echo [ok] %ROOT%sw_service\bin\Debug\Chapter1.ConnectToSw.exe
endlocal
