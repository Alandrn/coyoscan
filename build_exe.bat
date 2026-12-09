@echo off
REM Genera CoyoScan.exe en la carpeta dist\ (requiere: pip install pyinstaller)
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name CoyoScan --icon assets\coyoscan.ico --add-data "dtc_extra.csv;." --add-data "assets;assets" --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets main.py
echo.
echo Listo: dist\CoyoScan\CoyoScan.exe
pause
