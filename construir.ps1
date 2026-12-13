# Kinora: prepara la versión portable para Windows.
#
# Uso (en PowerShell, dentro de la carpeta del proyecto y con el entorno activado):
#     .\.venv\Scripts\Activate.ps1
#     .\construir.ps1
#
# Resultado: dist\Kinora-<versión>-windows-portable.zip, listo para subir a GitHub.
# Dentro va la carpeta «Kinora» con «Kinora.exe»: se descomprime y se abre, sin
# instalar Python. Tus datos (datos\, .env, cache\) NO se incluyen nunca.
# Lleva también «Cine Joyas.exe», una copia idéntica de Kinora.exe: es el ejecutable que
# buscan las copias 1.5.0 y anteriores al actualizarse solas (y el de los accesos directos
# antiguos). No lo quites mientras quede alguien con una versión de antes de Kinora.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$version = (python -c "import config; print(config.VERSION)").Trim()
Write-Host "Construyendo Kinora $version..." -ForegroundColor Cyan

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

# Si has usado el ejecutable de dist\Kinora (o el de dist\Cine Joyas, de antes del cambio
# de nombre), ahí están tus datos (votos, sesión de FilmAffinity, copia de Google...): se
# apartan antes de limpiar y se devuelven al final, ya en dist\Kinora.
# Si Kinora está abierta (o su gestor sigue descargando), esto falla sin borrar nada.
$anterior = if (Test-Path "dist\Kinora") { "dist\Kinora" } else { "dist\Cine Joyas" }
$apartados = "datos_de_dist_apartados"
$privados = @("datos", ".env", "cache", "estado_gestor.json", "registro_gestor.csv")
if (Test-Path $apartados) {
    throw "Ya existe la carpeta $apartados (de una construcción que no terminó): devuelve su contenido a $anterior antes de seguir."
}
$hayPrivados = $privados | Where-Object { Test-Path "$anterior\$_" }
if ($hayPrivados) {
    if (Get-Process -Name "Kinora", "Cine Joyas" -ErrorAction SilentlyContinue) {
        throw "Kinora está abierta (o su gestor sigue descargando). Ciérrala del todo (también el icono junto al reloj) y vuelve a construir."
    }
    New-Item -ItemType Directory $apartados | Out-Null
    foreach ($p in $hayPrivados) { Move-Item "$anterior\$p" $apartados }
    Write-Host "Tus datos de $anterior quedan apartados en $apartados mientras se construye."
}

# Limpieza de construcciones anteriores
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
Remove-Item -Force *.spec -ErrorAction SilentlyContinue

# Los scripts que la aplicación lanza aparte (gestor, Wikidata, TMDb...) van dentro del .exe
$scripts = @("gestor_descargas", "wikidata", "completar_tmdb", "completar_creditos",
             "completar_colecciones", "relaciones_wikidata", "jellyfin", "nube", "config",
             "conectar_fa", "estrenos", "votar_fa", "completar_estilo", "donde_ver")
$scripts += @("bandeja", "pystray._win32")
if ($token -or $googleId) { $scripts += "clave_incluida" }

# flet/PyInstaller escriben avisos por stderr: con «Stop», PowerShell los tomaría por un
# error (si la salida se redirige a un archivo) y cortaría aquí sin devolver tus datos
$ErrorActionPreference = "Continue"
flet pack cine_joyas.py `
    --name "Kinora" `
    --onedir `
    --icon icono.ico `
    --product-name "Kinora" `
    --product-version $version `
    --file-version "$version.0" `
    --file-description "Kinora: recomendador de cine para FilmAffinity" `
    --company-name "Juan José Morán Morán" `
    --copyright "© 2026 Juan José Morán Morán. Licencia MIT." `
    --hidden-import $scripts `
    --yes
$resultado = $LASTEXITCODE
$ErrorActionPreference = "Stop"
Remove-Item -Force clave_incluida.py -ErrorAction SilentlyContinue
if ($resultado -ne 0) {
    if (Test-Path $apartados) { Write-Host "Tus datos siguen en $apartados." -ForegroundColor Yellow }
    throw "flet pack ha fallado."
}

$carpeta = "dist\Kinora"
if (-not (Test-Path "$carpeta\Kinora.exe")) { throw "No encuentro $carpeta\Kinora.exe" }
# Copia con el nombre de antes, para las actualizaciones desde la 1.5.0 (ver arriba)
Copy-Item "$carpeta\Kinora.exe" "$carpeta\Cine Joyas.exe"

# Archivos que van junto al ejecutable
Copy-Item traducciones.csv, icono.ico, tmdb_logo.png, LEEME.txt, LICENSE $carpeta
# Fuentes, auroras y logotipos de la marca Kinora (la ventana los busca en assets\)
Copy-Item -Recurse assets $carpeta

# Por si acaso: nada personal dentro del paquete
foreach ($privado in @(".env", "datos", "cache", "almas.txt", "estado_gestor.json",
                       "registro_gestor.csv")) {
    if (Test-Path "$carpeta\$privado") { Remove-Item -Recurse -Force "$carpeta\$privado" }
}

# Comprimir. Se usa el compresor de .NET, que no falla si el antivirus está analizando
# algún archivo recién creado; aun así, se reintenta unas veces.
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = "dist\Kinora-$version-windows-portable.zip"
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
# Tus datos vuelven junto al ejecutable nuevo (después del zip: nunca van dentro)
if (Test-Path $apartados) {
    Get-ChildItem -Force $apartados | Move-Item -Destination $carpeta
    Remove-Item $apartados
    Write-Host "Tus datos vuelven a estar en $carpeta."
}
$megas = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Listo: $zip ($megas MB)" -ForegroundColor Green
Write-Host "Pruébalo: descomprímelo en otra carpeta y abre «Kinora.exe»."
