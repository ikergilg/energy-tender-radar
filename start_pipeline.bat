@echo off
echo ============================================
echo   Energy Tenders Intelligence
echo ============================================
echo.
cd /d "%~dp0"
echo Iniciando servidor del dashboard...
echo Abre tu navegador en: http://localhost:8501
echo Pulsa Ctrl+C para detener.
echo.
venv\Scripts\python src\dashboard\app.py
