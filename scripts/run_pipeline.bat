@echo off
REM Set script directory to current path
set SCRIPT_DIR=%~dp0
echo --- Justice Lab Pipeline Runner ---

REM --- 1. VIRTUAL ENVIRONMENT ACTIVATION ---
set VENV_ACTIVATE="%SCRIPT_DIR%\..\_.\venv\Scripts\activate"

echo Activating virtual environment...
if not exist %VENV_ACTIVATE% (
    echo ERROR: Virtual environment not found at %VENV_ACTIVATE%
    goto :error_exit
)
call %VENV_ACTIVATE%
if errorlevel 1 goto :error_venv

echo Venv activated successfully.

REM --- 2. RUN VALIDATOR ---
echo.
echo Running validator.py...
python validator.py
if errorlevel 1 goto :error_validator

REM --- 3. RUN CONVERTER ---
echo.
echo Running converter.py...
python converter.py
if errorlevel 1 goto :error_converter

REM --- 4. CLEANUP AND SUCCESS ---
echo.
echo Deactivating virtual environment...
deactivate

echo.
echo --- Pipeline Complete! ---
goto :eof

:error_venv
echo.
echo ERROR: VIRTUAL ENVIRONMENT ACTIVATION FAILED. Check venv path or setup.
goto :error_exit

:error_validator
echo.
echo ERROR: VALIDATOR SCRIPT FAILED. Check logs for details.
deactivate
goto :error_exit

:error_converter
echo.
echo ERROR: CONVERTER SCRIPT FAILED. Check logs for details.
deactivate
goto :error_exit

:error_exit
echo.
echo --- Pipeline Failed ---
pause
exit /b 1