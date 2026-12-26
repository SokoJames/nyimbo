@echo off
setlocal
cd /d "%~dp0"

set "APP_NAME=Nyimbo"
set "APP_EXE=nyimbo.exe"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PYTHON=venv\Scripts\python.exe"
set "VERSION="
for /f "usebackq delims=" %%V in ("version.txt") do if not defined VERSION set "VERSION=%%V"
if defined VERSION set "VERSION=%VERSION: =%"
if defined VERSION if /i "%VERSION:~0,1%"=="v" set "VERSION=%VERSION:~1%"
if not defined VERSION (
    echo ERROR: version.txt is empty.
    exit /b 1
)

for /f "tokens=1,* delims==" %%A in ('powershell -NoProfile -ExecutionPolicy Bypass -File "build_metadata.ps1" -PythonPath "%PYTHON%"') do set "%%A=%%B"
if errorlevel 1 (
    echo ERROR: Could not detect the current build metadata.
    exit /b 1
)

if not defined BUILD_DATE (
    echo ERROR: Could not detect the build date.
    exit /b 1
)
if not defined BUILD_OS (
    echo ERROR: Could not detect the current Windows version.
    exit /b 1
)
if /i "%PYTHON_ARCH%"=="amd64" set "BUILD_ARCH=x64"
if /i "%PYTHON_ARCH%"=="x86_64" set "BUILD_ARCH=x64"
if /i "%PYTHON_ARCH%"=="x86" set "BUILD_ARCH=x86"
if /i "%PYTHON_ARCH%"=="i386" set "BUILD_ARCH=x86"
if /i "%PYTHON_ARCH%"=="arm64" set "BUILD_ARCH=arm64"
if not defined BUILD_ARCH (
    echo ERROR: Unsupported Python build architecture: %PYTHON_ARCH%
    exit /b 1
)

set "BUILD_STEM=%APP_NAME%-v%VERSION%-%BUILD_DATE%-%BUILD_OS%-%BUILD_ARCH%"
set "PYI_DIST=dist\windows-build"
set "PYI_APP_DIR=%PYI_DIST%\nyimbo"
set "PYI_WORK=build\windows-build"
set "PACKAGE_DIR=dist\%BUILD_STEM%-portable"
set "PACKAGE_ZIP=dist\%BUILD_STEM%-portable.zip"
set "BUILD_METADATA=build\installer_metadata.iss"

echo =========================================
echo   Building %BUILD_STEM%
echo =========================================
echo.

echo [1/4] Installing build dependencies...
"%PYTHON%" -m pip install -r requirements.txt pyinstaller moviepy
if errorlevel 1 exit /b 1

echo [2/4] Building executable...
"%PYTHON%" -m PyInstaller --clean --noconfirm --distpath "%PYI_DIST%" --workpath "%PYI_WORK%" nyimbo.spec
if errorlevel 1 (
    echo ERROR: Executable build failed.
    exit /b 1
)
if not exist "%PYI_APP_DIR%\%APP_EXE%" (
    echo ERROR: Expected executable was not created: %PYI_APP_DIR%\%APP_EXE%
    exit /b 1
)

echo [3/4] Preparing metadata for manual Inno Setup compilation...
(
    echo #define MyAppVersion "%VERSION%"
    echo #define BuildDate "%BUILD_DATE%"
    echo #define BuildOS "%BUILD_OS%"
    echo #define BuildArchitecture "%BUILD_ARCH%"
    echo #define MyAppExePath "%PYI_APP_DIR%\%APP_EXE%"
    echo #define MyAppBundlePath "%PYI_APP_DIR%\*"
) > "%BUILD_METADATA%"
if errorlevel 1 (
    echo ERROR: Could not write installer metadata.
    exit /b 1
)

echo [4/4] Creating portable archive...
if not exist "%PACKAGE_DIR%" mkdir "%PACKAGE_DIR%"
xcopy /E /I /Y "%PYI_APP_DIR%\*" "%PACKAGE_DIR%\" >nul
if errorlevel 1 (
    echo ERROR: Could not copy the portable application bundle.
    exit /b 1
)
powershell -NoProfile -Command "Compress-Archive -Path '%PACKAGE_DIR%\*' -DestinationPath '%PACKAGE_ZIP%' -Force"
if errorlevel 1 (
    echo ERROR: Portable archive creation failed.
    exit /b 1
)

rmdir /s /q "%PACKAGE_DIR%"
echo.
echo Portable: %PACKAGE_ZIP%
echo To create the installer, open installer.iss in Inno Setup and compile it manually.
echo The build metadata is available in %BUILD_METADATA%.
exit /b 0