@echo off
setlocal
for %%I in ("%~dp0..") do set "PROJECT_DIR=%%~fI"
cd /d "%PROJECT_DIR%"
set "PYTHONDONTWRITEBYTECODE=1"

where py >nul 2>nul
if errorlevel 1 (
	echo Python 3.12 or newer is required to build the app.
	pause
	exit /b 1
)

py -3 -m pip install -r "%~dp0requirements-build.txt"
if errorlevel 1 (
	echo Could not install the build tools.
	pause
	exit /b 1
)

if not exist "build" mkdir "build"
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name "Censor's Checker Program" --paths "Checker Programs" --hidden-import Gens --hidden-import Colleges --hidden-import Roster_Comparison --hidden-import Directorate_Groups --distpath . --workpath "build\pyinstaller" --specpath "build" "App Files\main_menu.py"
if errorlevel 1 (
	echo The standalone app could not be built.
	pause
	exit /b 1
)

echo Built Censor's Checker Program.exe in this folder.
pause
