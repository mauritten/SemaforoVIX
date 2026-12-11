@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   SEMAFORO VIX - Iniciando aplicacion...
echo ============================================================

where python >nul 2>nul
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        set "PY_CMD=py"
    ) else (
        echo [ERROR] No se encontro Python instalado en el sistema.
        echo Descargalo desde https://www.python.org/downloads/ y marca "Add Python to PATH".
        pause
        exit /b 1
    )
)

%PY_CMD% -c "import streamlit, plotly, pandas, requests, tzdata" >nul 2>nul
if %errorlevel% neq 0 (
    echo Instalando dependencias desde requirements.txt...
    %PY_CMD% -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [ERROR] Fallo la instalacion de dependencias.
        pause
        exit /b 1
    )
)

echo Abriendo Semáforo VIX en el navegador...
%PY_CMD% -m streamlit run app.py
pause