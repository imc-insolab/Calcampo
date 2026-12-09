# Instala Calcampo en un computador nuevo, sin .exe: Git, uv (que trae su propio Python),
# el repositorio desde GitHub, las dependencias en .venv y los accesos directos.
# Uso (PowerShell):  powershell -ExecutionPolicy Bypass -File instalar.ps1 [-Carpeta C:\Calcampo]
# Requisitos: Windows 10/11 con winget, acceso al repositorio en GitHub (pedirá iniciar sesión
# la primera vez) y el SDK OceanDirect de Ocean instalado para usar el espectrómetro.
param(
    [string]$Carpeta = (Join-Path $env:USERPROFILE "Calcampo"),
    [string]$Rama = "claude/project-thread-z813eh",  # pasar a "main" cuando se fusione el PR
    [string]$Repo = "https://github.com/imc-insolab/Calcampo.git"
)
$ErrorActionPreference = "Stop"

function Refrescar-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "Instalando Git..."
    winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
    Refrescar-Path
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Instalando uv (gestor de Python)..."
    winget install --id astral-sh.uv -e --source winget --accept-package-agreements --accept-source-agreements
    Refrescar-Path
}

if (Test-Path (Join-Path $Carpeta ".git")) {
    Write-Host "Ya existe ${Carpeta}: se actualiza."
    git -C $Carpeta pull --ff-only
} else {
    Write-Host "Descargando Calcampo en $Carpeta..."
    git clone --branch $Rama $Repo $Carpeta
}

Write-Host "Preparando Python y dependencias..."
uv venv --python 3.12 (Join-Path $Carpeta ".venv")
uv pip install --python (Join-Path $Carpeta ".venv\Scripts\python.exe") -r (Join-Path $Carpeta "requirements.txt")
& (Join-Path $Carpeta ".venv\Scripts\python.exe") -m pytest -q (Join-Path $Carpeta "tests")
if ($LASTEXITCODE -ne 0) { throw "Las pruebas fallaron: revise los mensajes de arriba." }

& (Join-Path $Carpeta "windows\crear_accesos.ps1")
if (-not (Test-Path "C:\Program Files\Ocean Optics\OceanDirect SDK\Python")) {
    Write-Warning "No se encontró el SDK OceanDirect: instálelo para usar el espectrómetro (el modo simulado funciona sin él)."
}
Write-Host "Listo: abra Calcampo con el acceso directo del escritorio."
