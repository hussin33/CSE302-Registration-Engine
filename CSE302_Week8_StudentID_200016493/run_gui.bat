@echo off
cd /d "%~dp0"
if not exist "regsys.db" python -m regsys.cli init
if not exist "regsys.db" py -m regsys.cli init
python -m regsys.gui
if errorlevel 1 py -m regsys.gui
pause
