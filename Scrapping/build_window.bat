@echo off
REM ---------------------------------------------------------------
REM Builds LeadScraperPro.exe from gui.py. Run this on a Windows
REM machine (PyInstaller cannot cross-compile from Linux/Mac).
REM ---------------------------------------------------------------

echo Installing/upgrading build tools...
pip install --upgrade pyinstaller
if errorlevel 1 goto :error

echo.
echo Installing Chromium for Playwright (needed for the YellowPages source)...
playwright install chromium
if errorlevel 1 goto :error

echo.
echo Building LeadScraperPro.exe ...
pyinstaller --onefile --windowed --name "LeadScraperPro" gui.py
if errorlevel 1 goto :error

echo.
echo Done. Find your exe at dist\LeadScraperPro.exe
echo Remember to test it on a clean machine before shipping.
pause
goto :eof

:error
echo.
echo Build failed — see the error above.
pause