@echo off
title Servidor Web - Area de Alimentos (Puerto 8008)

:loop
cls
echo ================================================================
echo   Sistema Area de Alimentos - Comuna de Fighiera
echo   Iniciando Servidor Web en: http://localhost:8008
echo.
echo   - Panel de Control:   http://localhost:8008/
echo   - Guia Ciudadana:     http://localhost:8008/informacion
echo   - Consulta Publica:   http://localhost:8008/consulta
echo ================================================================
echo.

python -m uvicorn main:app --host 0.0.0.0 --port 8008

echo.
echo ================================================================
echo   El servidor se ha detenido.
echo   Presiona [R] y luego Enter para REINICIAR el servidor.
echo   Presiona cualquier otra tecla y Enter para SALIR.
echo ================================================================
set /p opt="Opcion: "
if /i "%opt%"=="r" goto loop
pause
