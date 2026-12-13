@echo off
rem Trae la ultima version desde GitHub (git pull) y corre las pruebas.
setlocal
cd /d "%~dp0.."
title Actualizar Calcampo
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
echo Version actual:
git log -1 --oneline || goto error
git pull --ff-only || goto error
echo Version nueva:
git log -1 --oneline
if exist ".venv\Scripts\python.exe" (
  where uv >nul 2>nul && uv pip install --python .venv\Scripts\python.exe -q -r requirements.txt
)
echo Probando...
%PY% -m pytest -q || goto error
echo.
echo Listo. Si Calcampo estaba abierto, cierre su ventana y vuelva a abrirlo.
pause
exit /b 0
:error
echo.
echo La actualizacion no se completo: revise el mensaje de arriba. La version anterior sigue intacta.
pause
exit /b 1
