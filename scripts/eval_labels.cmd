@echo off
setlocal
cd /d "%~dp0.."
if "%~1"=="" (
    echo Drop an exported JSON file onto this script to run local evaluation.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m scripts.family_eval run --labels "%~f1"
if errorlevel 1 (
    echo Evaluation failed. Check the message above.
    pause
    exit /b 1
)
echo Evaluation complete. See the report path above.
pause
