@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Extractor de UBI de Mapeos - compilar .exe
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: no se encontro Python en el PATH.
    echo Instala Python 3.10 o superior desde https://www.python.org/downloads/
    pause
    exit /b 1
)

python -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
    echo Instalando PyInstaller...
    python -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo ERROR: no se pudo instalar PyInstaller.
        pause
        exit /b 1
    )
)

if not exist "assets\icon.ico" (
    echo Aviso: no existe assets\icon.ico, se compilara sin icono.
    set ICONO=
) else (
    set ICONO=--icon assets\icon.ico --add-data "assets\icon.ico;assets"
)

echo.
echo Compilando...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name ExtractorUBI %ICONO% --version-file version_info.txt app.py

if errorlevel 1 (
    echo.
    echo ERROR: la compilacion fallo.
    pause
    exit /b 1
)

echo.
echo Listo. El ejecutable esta en: dist\ExtractorUBI.exe
echo.
pause
