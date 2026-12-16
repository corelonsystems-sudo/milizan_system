@echo off
echo ================================================================
echo   DATABASE RESET - This will DELETE ALL DATA!
echo ================================================================
echo.
echo This script will:
echo   1. Delete the current database (db.sqlite3)
echo   2. Delete database lock files
echo   3. Create a fresh database
echo   4. Run all migrations
echo   5. Create a superuser account
echo.
echo ================================================================
pause

echo.
echo [STEP 1/5] Stopping any Python processes...
taskkill /F /IM python.exe 2>nul
timeout /t 2 /nobreak >nul

echo [STEP 2/5] Deleting old database files...
if exist db.sqlite3 (
    del /F db.sqlite3
    echo    - Deleted db.sqlite3
) else (
    echo    - db.sqlite3 not found (already deleted)
)

if exist db.sqlite3-shm (
    del /F db.sqlite3-shm
    echo    - Deleted db.sqlite3-shm
)

if exist db.sqlite3-wal (
    del /F db.sqlite3-wal
    echo    - Deleted db.sqlite3-wal
)

if exist db.sqlite3-journal (
    del /F db.sqlite3-journal
    echo    - Deleted db.sqlite3-journal
)

echo.
echo [STEP 3/5] Creating fresh database...
python manage.py migrate
if %errorlevel% neq 0 (
    echo    ERROR: Migration failed!
    pause
    exit /b 1
)

echo.
echo [STEP 4/5] Enabling WAL mode for better performance...
python enable_wal_mode.py
if %errorlevel% neq 0 (
    echo    WARNING: WAL mode setup failed (non-critical)
)

echo.
echo [STEP 5/5] Creating superuser account...
echo    You will be prompted to create an admin account.
echo.
python manage.py createsuperuser

echo.
echo ================================================================
echo   DATABASE RESET COMPLETE!
echo ================================================================
echo.
echo Next steps:
echo   1. Start the development server: python manage.py runserver
echo   2. Login with your new superuser account
echo   3. Create test data (customers, products, etc.)
echo.
pause
