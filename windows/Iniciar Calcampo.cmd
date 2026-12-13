@echo off
rem Inicia Calcampo con el Python oficial (sin .exe propio) y abre el navegador.
setlocal
cd /d "%~dp0.."
title Calcampo
set "PY="
rem Orden: Python portatil incluido (python\), entorno .venv de instalar.ps1, Python del sistema.
if exist "python\python.exe" set "PY=python\python.exe -E -s"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo No se encontro Python. Ejecute windows\instalar.ps1 o instale Python desde python.org.
  pause
  exit /b 1
)
echo Iniciando Calcampo. Deje esta ventana abierta; cierrela para detener la app.
%PY% -m calcampo.web --abrir %*
if errorlevel 1 pause
