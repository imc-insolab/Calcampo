# Crea en el escritorio los accesos directos "Calcampo" y "Actualizar Calcampo".
# Uso: powershell -ExecutionPolicy Bypass -File windows\crear_accesos.ps1
$ErrorActionPreference = "Stop"
$carpeta = Split-Path -Parent $PSScriptRoot          # raíz del repositorio
$escritorio = [Environment]::GetFolderPath("Desktop") # también funciona con el escritorio en OneDrive
$shell = New-Object -ComObject WScript.Shell
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
$venv = Join-Path $carpeta ".venv\Scripts\python.exe"
if (Test-Path $venv) { $python = $venv }
$portatil = Join-Path $carpeta "python\python.exe"
if (Test-Path $portatil) { $python = $portatil }

$accesos = @(
    @{ Nombre = "Calcampo"; Script = "Iniciar Calcampo.cmd"; Icono = if ($python) { "$python,0" } else { "shell32.dll,13" };
       Descripcion = "Verificación de calibración del espectrómetro (abre la app en el navegador)" },
    @{ Nombre = "Actualizar Calcampo"; Script = "Actualizar Calcampo.cmd"; Icono = "shell32.dll,238";
       Descripcion = "Trae la última versión de Calcampo desde GitHub" }
)
# Sin Git (versión portátil) no se puede actualizar desde GitHub: no se crea ese acceso.
if (-not (Test-Path (Join-Path $carpeta ".git"))) { $accesos = @($accesos[0]) }
foreach ($a in $accesos) {
    $lnk = $shell.CreateShortcut((Join-Path $escritorio "$($a.Nombre).lnk"))
    $lnk.TargetPath = Join-Path $PSScriptRoot $a.Script
    $lnk.WorkingDirectory = $carpeta
    $lnk.IconLocation = $a.Icono
    $lnk.Description = $a.Descripcion
    $lnk.Save()
    Write-Host "Acceso directo creado: $($a.Nombre)"
}
