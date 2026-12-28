@echo off
title Laboratorio de Backtesting - Dashboard Local
cd /d "%~dp0"
echo Iniciando dashboard en http://127.0.0.1:8000 ...
echo Esperando a que el servidor responda antes de abrir el navegador...
echo Presiona Ctrl+C para detener el servidor.
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$d=(Get-Date).AddSeconds(30); while((Get-Date) -lt $d){ try{ if((Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200){ Start-Process 'http://127.0.0.1:8000'; exit 0 } }catch{}; Start-Sleep -Milliseconds 300 }"
python -m uvicorn laboratorio.web.app:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
    echo.
    echo ERROR: No se pudo iniciar el servidor en http://127.0.0.1:8000.
    echo Verifica que Python este instalado, que las dependencias esten listas y que el puerto 8000 este libre.
)
pause
