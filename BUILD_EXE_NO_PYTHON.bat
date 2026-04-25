@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM JieLiaoAI - Windows build helper (NO pre-installed Python required)
REM - Downloads Python embeddable
REM - Bootstraps pip
REM - Installs dependencies
REM - Builds a GUI EXE via PyInstaller

cd /d "%~dp0"

set "ROOT=%CD%"
set "RUNTIME=%ROOT%\runtime"
set "PY_DIR=%RUNTIME%\python"
set "BUILD_DIR=%ROOT%\build"
set "DIST_DIR=%ROOT%\dist"

echo [1/6] Prepare runtime folders...
if not exist "%RUNTIME%" mkdir "%RUNTIME%"
if not exist "%BUILD_DIR%" mkdir "%BUILD_DIR%"
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"

echo [2/6] Download Python embeddable (no curl required)...
set "PYVER=3.11.9"
set "PYZIP=%RUNTIME%\python-embed.zip"
set "PYURL=https://www.python.org/ftp/python/%PYVER%/python-%PYVER%-embed-amd64.zip"

powershell -NoProfile -ExecutionPolicy Bypass -Command "try{Invoke-WebRequest -UseBasicParsing -Uri '%PYURL%' -OutFile '%PYZIP%'}catch{Write-Host 'Download failed:' $_.Exception.Message; exit 1}"
if errorlevel 1 goto :fail

echo [3/6] Extract Python embeddable...
if exist "%PY_DIR%" rmdir /s /q "%PY_DIR%"
mkdir "%PY_DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Force -Path '%PYZIP%' -DestinationPath '%PY_DIR%'"
if errorlevel 1 goto :fail

echo [4/6] Configure python311._pth (enable pip / site-packages)...
for %%F in ("%PY_DIR%\python*._pth") do (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$p='%%~fF'; $content=@('python311.zip','.', 'Lib', 'Lib\\site-packages', 'import site'); Set-Content -LiteralPath $p -Value ($content -join [Environment]::NewLine) -Encoding ASCII"
)

echo [5/6] Install pip + dependencies...
set "GETPIP=%RUNTIME%\get-pip.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try{Invoke-WebRequest -UseBasicParsing -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%GETPIP%'}catch{Write-Host 'get-pip download failed:' $_.Exception.Message; exit 1}"
if errorlevel 1 goto :fail

"%PY_DIR%\python.exe" "%GETPIP%" --no-warn-script-location
if errorlevel 1 goto :fail

"%PY_DIR%\python.exe" -m pip install --no-warn-script-location -U pip setuptools wheel
if errorlevel 1 goto :fail

"%PY_DIR%\python.exe" -m pip install --no-warn-script-location -r "%ROOT%\requirements.txt"
if errorlevel 1 goto :fail

echo [6/6] Build EXE (GUI)...
set "NAME=Splicing-Inspector-GUI"
"%PY_DIR%\python.exe" -m PyInstaller --noconfirm --clean --name "%NAME%" --windowed --distpath "%DIST_DIR%" --workpath "%BUILD_DIR%" --specpath "%BUILD_DIR%" ^
  --add-data "%ROOT%\templates;templates" ^
  "%ROOT%\main_gui.py"
if errorlevel 1 goto :fail

echo.
echo BUILD OK.
echo Output: %DIST_DIR%\%NAME%\%NAME%.exe
pause
exit /b 0

:fail
echo.
echo BUILD FAILED.
pause
exit /b 1
