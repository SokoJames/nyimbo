@echo off
REM build_windows.bat - Build standalone Nyimbo application for Windows

set APP_NAME=nyimbo
set VERSION=1.0.0
set BUILD_DIR=dist

echo =========================================
echo   Building %APP_NAME% v%VERSION% for Windows
echo =========================================
echo.

echo [1/5] Cleaning previous builds...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
for %%f in (*.spec) do del /q "%%f"

echo [2/5] Installing build dependencies...
pip install --upgrade pip
pip install pyinstaller PyQt6 mutagen miniaudio sounddevice numpy scipy opencv-python moviepy

echo [3/5] Building executable...
pyinstaller ^
    --name="%APP_NAME%" ^
    --windowed ^
    --onefile ^
    --add-data="assets;assets" ^
    --add-data="version.txt;." ^
    --add-data="LICENSE;." ^
    --hidden-import=PyQt6 ^
    --hidden-import=PyQt6.QtCore ^
    --hidden-import=PyQt6.QtGui ^
    --hidden-import=PyQt6.QtWidgets ^
    --hidden-import=mutagen ^
    --hidden-import=mutagen.mp3 ^
    --hidden-import=mutagen.id3 ^
    --hidden-import=mutagen.flac ^
    --hidden-import=mutagen.mp4 ^
    --hidden-import=miniaudio ^
    --hidden-import=sounddevice ^
    --hidden-import=scipy.signal ^
    --hidden-import=cv2 ^
    --hidden-import=numpy ^
    --hidden-import=moviepy ^
    --hidden-import=PIL ^
    --collect-all=PyQt6 ^
    --collect-all=moviepy ^
    --collect-all=sounddevice ^
    --icon="assets/icons/logo.png" ^
    main.py

if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Build failed!
    pause
    exit /b 1
)

echo [4/5] Creating release package...
set PACKAGE_DIR=%BUILD_DIR%\%APP_NAME%-%VERSION%-windows

mkdir "%PACKAGE_DIR%" 2>nul
mkdir "%PACKAGE_DIR%\assets" 2>nul
mkdir "%PACKAGE_DIR%\assets\icons" 2>nul

copy /Y "dist\%APP_NAME%.exe" "%PACKAGE_DIR%\"
xcopy /E /I /Y "assets\icons" "%PACKAGE_DIR%\assets\icons"
copy /Y "version.txt" "%PACKAGE_DIR%\"
copy /Y "LICENSE" "%PACKAGE_DIR%\" 2>nul

echo [5/5] Creating archive...
powershell Compress-Archive -Path "%PACKAGE_DIR%" -DestinationPath "%BUILD_DIR%\%APP_NAME%-%VERSION%-windows-portable.zip" -Force

if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Archive creation failed!
    pause
    exit /b 1
)

rmdir /s /q "%PACKAGE_DIR%"

echo.
echo =========================================
echo   Build complete!
echo   Output: %BUILD_DIR%\%APP_NAME%-%VERSION%-windows-portable.zip
echo =========================================
pause