@echo off
echo ============================================
echo   Milizan System - Server Restart Script
echo ============================================
echo.

echo Step 1: Killing any existing Python processes...
taskkill /F /IM python.exe /T 2>nul
if %ERRORLEVEL% EQU 0 (
    echo    - Stopped existing Python processes
) else (
    echo    - No Python processes found
)
echo.

echo Step 2: Waiting for processes to close...
timeout /t 3 /nobreak >nul
echo.

echo Step 3: Cleaning up database connections...
python close_db_connections.py
echo.

echo Step 4: Checking for lock files...
if exist db.sqlite3-journal (
    echo    - Found db.sqlite3-journal - deleting...
    del /F db.sqlite3-journal
)
if exist db.sqlite3-wal (
    echo    - Found db.sqlite3-wal - deleting...
    del /F db.sqlite3-wal
)
echo    - Lock files cleaned
echo.

echo Step 5: Starting Django server...
echo ============================================
echo   Server is starting...
echo   Press Ctrl+C to stop
echo ============================================
echo.
python manage.py runserver

pause
