@echo off
setlocal
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"
cd /d "%APP_DIR%"
if exist "%APP_DIR%\dist\YouTubeDownloader.exe" (
    start "" "%APP_DIR%\dist\YouTubeDownloader.exe" --data-dir "%APP_DIR%\data"
) else if exist "%APP_DIR%\.venv\Scripts\pythonw.exe" (
    start "" "%APP_DIR%\.venv\Scripts\pythonw.exe" main.py
) else if exist "%APP_DIR%\.venv\Scripts\python.exe" (
    "%APP_DIR%\.venv\Scripts\python.exe" main.py
) else (
    python main.py
)
