"""
Kinora: actualizaciones automáticas desde las versiones publicadas en GitHub.

Al abrir la ventana (una vez al día como mucho) pregunta a GitHub cuál es la última
versión publicada. Si hay una más nueva, la ventana lo avisa; al aceptar, se descarga el
zip portable, se cierra Kinora, se copian los archivos nuevos encima (tus datos, en
la carpeta datos\\, no se tocan) y se vuelve a abrir.

Solo funciona en el ejecutable (Kinora.exe). Con Python, se actualiza con git.

Antes de llamarse Kinora, la app era «Cine Joyas»: su ejecutable era «Cine Joyas.exe» y
su zip CineJoyas-<versión>-windows-portable.zip. Para no dejar atrás a nadie:
- el paquete nuevo lleva también una copia idéntica de Kinora.exe llamada «Cine Joyas.exe»,
  que es lo que buscan y vuelven a abrir las copias 1.5.0 y anteriores al actualizarse
  (y lo que abren los accesos directos antiguos);
- esta versión acepta los dos nombres de zip y de ejecutable.
A GitHub solo se le pregunta por la última versión: no se envía nada tuyo.

Uso en la consola:
    python actualizar.py        -> dice si hay una versión nueva
"""
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import date
from pathlib import Path

import requests

import config

REPOSITORIO = "juanjomoranmoran-lang/cine-joyas"
API = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
SUFIJO_ZIP = "-windows-portable.zip"
EXE = "Kinora.exe"
EXE_ANTIGUO = "Cine Joyas.exe"      # el nombre de antes (ver arriba)
CARPETA = config.CARPETA_APP / "datos" / "actualizacion"


class ErrorActualizacion(Exception):
    pass


def _numeros(texto):
    """«v1.2.10» -> (1, 2, 10), para comparar versiones."""
    partes = []
    for trozo in str(texto).lstrip("vV").split("."):
        digitos = "".join(c for c in trozo if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    return tuple(partes + [0] * (3 - len(partes)))


def es_mas_nueva(version):
    return _numeros(version) > _numeros(config.VERSION)


def puede_instalar():
    """Solo el ejecutable de Windows se reemplaza solo."""
    return config.CONGELADA and os.name == "nt"


SUFIJO_APK = "-android.apk"           # el del móvil (el -android-x86_64.apk es del emulador)


def comprobar(forzar=False, sufijo=SUFIJO_ZIP, clave="actualizacion_mirada"):
    """La última versión publicada si es más nueva que esta: {"version", "notas", "url",
    "tamano"}; None si no hay nada nuevo (o si ya se miró hoy y no se fuerza).
    sufijo: qué archivo de la versión interesa (el zip de Windows o el APK del móvil)."""
    hoy = date.today().isoformat()
    if not forzar and config.leer(clave) == hoy:
        return None
    try:
        r = requests.get(API, timeout=15, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Kinora/{config.VERSION}"})
    except requests.RequestException as error:
        raise ErrorActualizacion(f"No he podido preguntar a GitHub ({error}).")
    if r.status_code == 404:
        raise ErrorActualizacion("Todavía no hay ninguna versión publicada.")
    if r.status_code != 200:
        raise ErrorActualizacion(f"GitHub ha contestado con un error ({r.status_code}).")
    datos = r.json()
    version = (datos.get("tag_name") or "").lstrip("vV")
    if not version or not es_mas_nueva(version):
        config.guardar(clave, hoy)
        return None
    zips = [a for a in datos.get("assets", []) if a.get("name", "").endswith(sufijo)]
    if zips:
        # Si la versión aún no tiene el archivo (se está construyendo), se vuelve a mirar
        # la próxima vez en vez de esperar a mañana
        config.guardar(clave, hoy)
    # Kinora-<versión>-... (nuevo) antes que CineJoyas-<versión>-... (antiguo)
    zips.sort(key=lambda a: not a.get("name", "").lower().startswith("kinora"))
    zip_ = zips[0] if zips else None
    if not zip_:
        return None
    return {"version": version, "notas": (datos.get("body") or "").strip(),
            "url": zip_["browser_download_url"], "tamano": zip_.get("size") or 0}


def descargar(info, avisar=lambda texto, fraccion=None: None):
    """Baja y descomprime la versión nueva. Devuelve la carpeta que contiene el .exe."""
    if CARPETA.exists():
        shutil.rmtree(CARPETA, ignore_errors=True)
    CARPETA.mkdir(parents=True)
    archivo = CARPETA / f"Kinora-{info['version']}.zip"
    try:
        with requests.get(info["url"], stream=True, timeout=30,
                          headers={"User-Agent": f"Kinora/{config.VERSION}"}) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length") or info.get("tamano") or 0)
            hecho = 0
            with open(archivo, "wb") as salida:
                for trozo in r.iter_content(1024 * 256):
                    salida.write(trozo)
                    hecho += len(trozo)
                    if total:
                        avisar(f"Descargando la versión {info['version']}... "
                               f"{hecho * 100 // total} %", hecho / total)
    except requests.RequestException as error:
        raise ErrorActualizacion(f"No he podido descargarla ({error}).")
    avisar("Descomprimiendo...", None)
    destino = CARPETA / "nueva"
    try:
        with zipfile.ZipFile(archivo) as z:
            z.extractall(destino)
    except zipfile.BadZipFile:
        raise ErrorActualizacion("El archivo descargado está dañado.")
    archivo.unlink(missing_ok=True)
    for nombre in (EXE, EXE_ANTIGUO):
        for exe in destino.rglob(nombre):
            return exe.parent
    raise ErrorActualizacion("El paquete descargado no trae «Kinora.exe».")


def instalar(carpeta_nueva):
    """Deja preparado el relevo: un pequeño guion que espera a que se cierre Kinora,
    copia los archivos nuevos encima y la vuelve a abrir. Después hay que cerrar la app."""
    if not puede_instalar():
        raise ErrorActualizacion("Solo el ejecutable de Windows se actualiza solo.")
    destino = config.CARPETA_APP
    pid = os.getpid()
    guion = Path(tempfile.gettempdir()) / "kinora_actualizar.cmd"
    # Se vuelve a abrir Kinora.exe si el paquete lo trae; si no (un paquete antiguo),
    # el ejecutable de antes
    nuevo = EXE if (Path(carpeta_nueva) / EXE).exists() else EXE_ANTIGUO
    guion.write_text(f"""@echo off
chcp 65001 >nul
rem Kinora: termina la actualización cuando la ventana se ha cerrado
set /a vueltas=0
:espera
tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul
if not errorlevel 1 (
  set /a vueltas+=1
  if %vueltas% lss 60 (ping -n 2 127.0.0.1 >nul & goto espera)
)
ping -n 3 127.0.0.1 >nul
robocopy "{carpeta_nueva}" "{destino}" /E /R:20 /W:1 /NFL /NDL /NJH /NJS /NP >nul
start "" "{destino / nuevo}"
rmdir /s /q "{CARPETA}" >nul 2>&1
del "%~f0"
""", encoding="utf-8")
    base = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    orden = ["cmd", "/c", str(guion)]
    try:
        # Fuera del «trabajo» de la ventana, para que siga vivo cuando ella se cierre
        subprocess.Popen(orden, close_fds=True,
                         creationflags=base | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    except OSError:
        subprocess.Popen(orden, close_fds=True, creationflags=base)


def main():
    try:
        info = comprobar(forzar=True)
    except ErrorActualizacion as error:
        print(error)
        return
    if info:
        print(f"Hay una versión nueva: {info['version']} (tienes la {config.VERSION}).")
        if info["notas"]:
            print(info["notas"])
    else:
        print(f"Tienes la última versión ({config.VERSION}).")


if __name__ == "__main__":
    main()
