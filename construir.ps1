# Cine Joyas: prepara la versión portable para Windows.
#
# Uso (en PowerShell, dentro de la carpeta del proyecto y con el entorno activado):
#     .\.venv\Scripts\Activate.ps1
#     .\construir.ps1
#
# Resultado: dist\CineJoyas-<versión>-windows-portable.zip, listo para subir a GitHub.
# Dentro va la carpeta «Cine Joyas» con «Cine Joyas.exe»: se descomprime y se abre, sin
# instalar Python. Tus datos (datos\, .env, cache\) NO se incluyen nunca.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$version = (python -c "import config; print(config.VERSION)").Trim()
Write-Host "Construyendo Cine Joyas $version..." -ForegroundColor Cyan

python -m pip install --quiet --upgrade pyinstaller pillow pywebview pystray
if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar PyInstaller." }

# Tu clave de TMDb va dentro del ejecutable, para que quien lo descargue no tenga que
# conseguir la suya. Se escribe en clave_incluida.py solo mientras se construye y se borra
# al terminar; ese archivo está en .gitignore y nunca se sube a GitHub.
function Leer-Env($nombre) {
    Get-Content .env -ErrorAction SilentlyContinue |
        Where-Object { $_ -match "^\s*$nombre\s*=" } |
        ForEach-Object { ($_ -split '=', 2)[1].Trim().Trim('"').Trim("'") } |
        Select-Object -First 1
}
$token = Leer-Env "TMDB_TOKEN"
# Igual con la app de Google para la copia en Drive (si la has creado)
$googleId = Leer-Env "GOOGLE_CLIENT_ID"
$googleSecreto = Leer-Env "GOOGLE_CLIENT_SECRET"
if ($token -or $googleId) {
    Set-Content -Encoding UTF8 clave_incluida.py @(
        "TMDB_TOKEN = `"$token`"",
        "GOOGLE_CLIENT_ID = `"$googleId`"",
        "GOOGLE_CLIENT_SECRET = `"$googleSecreto`"")
    if ($token) { Write-Host "Clave de TMDb incluida en el ejecutable (no se sube a GitHub)." }
    if ($googleId) { Write-Host "App de Google incluida: la copia en Drive funciona sin configurar nada." }
} else {
    Write-Host "Sin TMDB_TOKEN en .env: el ejecutable pedirá la clave a cada usuario." -ForegroundColor Yellow
    Remove-Item -Force clave_incluida.py -ErrorAction SilentlyContinue
}

# Limpieza de construcciones anteriores
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
Remove-Item -Force *.spec -ErrorAction SilentlyContinue

# Los scripts que la aplicación lanza aparte (gestor, Wikidata, TMDb...) van dentro del .exe
$scripts = @("gestor_descargas", "wikidata", "completar_tmdb", "completar_creditos",
             "completar_colecciones", "relaciones_wikidata", "jellyfin", "nube", "config",
             "conectar_fa", "estrenos", "votar_fa")
$scripts += @("bandeja", "pystray._win32")
if ($token -or $googleId) { $scripts += "clave_incluida" }

flet pack cine_joyas.py `
    --name "Cine Joyas" `
    --onedir `
    --icon icono.ico `
    --product-name "Cine Joyas" `
    --product-version $version `
    --file-version "$version.0" `
    --file-description "Cine Joyas: recomendador de cine para FilmAffinity" `
    --company-name "Juan José Morán Morán" `
    --copyright "© 2026 Juan José Morán Morán. Licencia MIT." `
    --hidden-import $scripts `
    --yes
$resultado = $LASTEXITCODE
Remove-Item -Force clave_incluida.py -ErrorAction SilentlyContinue
if ($resultado -ne 0) { throw "flet pack ha fallado." }

$carpeta = "dist\Cine Joyas"
if (-not (Test-Path "$carpeta\Cine Joyas.exe")) { throw "No encuentro $carpeta\Cine Joyas.exe" }

# Archivos que van junto al ejecutable
Copy-Item traducciones.csv, icono.ico, LEEME.txt, LICENSE $carpeta

# Por si acaso: nada personal dentro del paquete
foreach ($privado in @(".env", "datos", "cache", "almas.txt", "estado_gestor.json",
                       "registro_gestor.csv")) {
    if (Test-Path "$carpeta\$privado") { Remove-Item -Recurse -Force "$carpeta\$privado" }
}

# Comprimir. Se usa el compresor de .NET, que no falla si el antivirus está analizando
# algún archivo recién creado; aun así, se reintenta unas veces.
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = "dist\CineJoyas-$version-windows-portable.zip"
$rutaZip = Join-Path $PSScriptRoot $zip
$rutaCarpeta = Join-Path $PSScriptRoot $carpeta
for ($intento = 1; $intento -le 5; $intento++) {
    try {
        if (Test-Path $rutaZip) { Remove-Item -Force $rutaZip }
        [System.IO.Compression.ZipFile]::CreateFromDirectory(
            $rutaCarpeta, $rutaZip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
        break
    } catch {
        if ($intento -eq 5) { throw "No se pudo crear el zip: $($_.Exception.Message)" }
        Write-Host "Un archivo está ocupado (¿el antivirus?); reintento en 10 s..."
        Start-Sleep -Seconds 10
    }
}
$megas = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Listo: $zip ($megas MB)" -ForegroundColor Green
Write-Host "Pruébalo: descomprímelo en otra carpeta y abre «Cine Joyas.exe»."
