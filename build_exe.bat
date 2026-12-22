@echo off
chcp 65001 >nul
set PYTHON=C:\Users\LCJ\AppData\Local\Programs\Python\Python312\python.exe
if not exist "%PYTHON%" set PYTHON=python
"%PYTHON%" -m PyInstaller --noconfirm OpenDAPLinkHost.spec
echo.
echo Build finished: dist\OpenDAPLinkHost.exe
pause
