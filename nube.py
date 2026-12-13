"""
Cine Joyas: copia de seguridad y sincronización con Google Drive (como WhatsApp).

Guarda dos cosas en una carpeta oculta de TU Google Drive (appDataFolder), que solo
ve esta aplicación y no aparece entre tus archivos ni ocupa sitio a la vista:
  - cine.db.gz:            copia completa de la base de datos (la hace el ordenador
                           después de sincronizar con FilmAffinity).
  - cambios-<equipo>.json: los votos y marcas que has hecho en cada dispositivo.
                           Se mezclan entre todos: gana el cambio más reciente.

La aplicación solo pide permiso para esa carpeta propia: no puede ver ni tocar el
resto de tu Drive.

Uso en la consola:
    python nube.py conectar      -> abre el navegador para dar permiso (una vez)
    python nube.py estado        -> cuenta conectada y última copia
    python nube.py cambios       -> intercambia votos y marcas con tus otros equipos
    python nube.py copia         -> sube una copia completa
    python nube.py restaurar     -> baja la copia y sustituye la base de datos local
    python nube.py desconectar   -> olvida la cuenta en este equipo
"""

import base64
import gzip
import hashlib
import http.server
import json
import os
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import requests

import diario
import config
from descargar_votos import RUTA_BD

RUTA_TOKEN = Path("datos") / "google_token.json"
RUTA_ENV = Path(".env")

AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3"
SUBIDA = "https://www.googleapis.com/upload/drive/v3"
PERMISOS = "openid email https://www.googleapis.com/auth/drive.appdata"

NOMBRE_COPIA = "cine.db.gz"
TROZO = 8 * 1024 * 1024          # la copia se sube en trozos de 8 MB (múltiplo de 256 KB)
ESPERA_PERMISO = 300             # segundos para aceptar en el navegador


class ErrorNube(Exception):
    pass


def _nada(texto, fraccion=None):
    pass


# ---------- configuración y permiso ----------

def credenciales_app():
    """GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET, del entorno o del archivo .env."""
    valores = {}
    try:
        for linea in RUTA_ENV.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                clave, valor = linea.split("=", 1)
                valores[clave.strip()] = valor.strip().strip('"').strip("'")
    except OSError:
        pass
    ident = os.environ.get("GOOGLE_CLIENT_ID") or valores.get("GOOGLE_CLIENT_ID")
    secreto = os.environ.get("GOOGLE_CLIENT_SECRET") or valores.get("GOOGLE_CLIENT_SECRET")
    if not ident and config.google_incluida():
        ident, secreto = config.google_incluida()
    if not ident:
        raise ErrorNube("Falta GOOGLE_CLIENT_ID en el archivo .env.")
    return ident, secreto


def configurada():
    try:
        credenciales_app()
        return True
    except ErrorNube:
        return False


def conectada():
    return RUTA_TOKEN.exists()


def _leer_token():
    try:
        return json.loads(RUTA_TOKEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _guardar_token(datos):
    RUTA_TOKEN.parent.mkdir(exist_ok=True)
    RUTA_TOKEN.write_text(json.dumps(datos, indent=1), encoding="utf-8")


def _correo_de(id_token):
    try:
        carga = id_token.split(".")[1]
        carga += "=" * (-len(carga) % 4)
        return json.loads(base64.urlsafe_b64decode(carga)).get("email")
    except Exception:
        return None


def cuenta():
    datos = _leer_token()
    return datos.get("correo") if datos else None


def abrir_delante(url):
    """Abre el navegador y deja que se ponga delante de la ventana de Cine Joyas.
    Windows solo cede el primer plano si quien lo tiene lo permite: sin esto, el
    navegador se quedaba parpadeando en naranja en la barra de tareas."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)     # ASFW_ANY
        except Exception:
            pass
        try:
            os.startfile(url)
            return
        except OSError:
            pass
    webbrowser.open(url)


def conectar(avisar=_nada, abrir=None, volver=None):
    """Abre el navegador para que des permiso. Espera la respuesta en este equipo.
    volver: enlace para volver a la aplicación al terminar (en el móvil, kinora://...):
    la página de «Listo» lo abre sola y además lo pone en un botón."""
    ident, secreto = credenciales_app()
    verificador = secrets.token_urlsafe(64)
    reto = base64.urlsafe_b64encode(
        hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    marca = secrets.token_urlsafe(16)
    resultado = {}

    class Receptor(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            datos = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            if "code" not in datos and "error" not in datos:
                self.send_response(404)
                self.end_headers()
                return
            resultado.update(datos)
            bien = "code" in datos and datos.get("state") == marca
            texto = ("Listo: Kinora ya puede guardar sus copias en tu Google Drive. "
                     "Puedes cerrar esta pestaña." if bien else
                     "No se ha dado el permiso. Puedes cerrar esta pestaña.")
            if volver and bien:
                texto = "Listo: ya puedes volver a Kinora, que trae tus datos."
                extra = (f"<p><a href='{volver}' style='display:inline-block;padding:14px "
                         f"22px;background:#FFAA1F;color:#0B0B0C;border-radius:14px;"
                         f"text-decoration:none;font-weight:bold'>Volver a Kinora</a></p>"
                         f"<script>setTimeout(function(){{location.href='{volver}'}},300)"
                         f"</script>")
            else:
                extra = ""
            cuerpo = (f"<html><meta charset='utf-8'><meta name='viewport' "
                      f"content='width=device-width,initial-scale=1'><body style='font-family:"
                      f"sans-serif;padding:40px'><h2>Kinora</h2><p>{texto}</p>{extra}"
                      f"</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(cuerpo.encode("utf-8"))

        def log_message(self, *args):
            pass

    servidor = http.server.HTTPServer(("127.0.0.1", 0), Receptor)
    servidor.timeout = 1
    redireccion = f"http://127.0.0.1:{servidor.server_address[1]}"
    url = AUTORIZAR + "?" + urllib.parse.urlencode({
        "client_id": ident, "redirect_uri": redireccion, "response_type": "code",
        "scope": PERMISOS, "access_type": "offline", "prompt": "consent",
        "code_challenge": reto, "code_challenge_method": "S256", "state": marca})
    avisar("Se ha abierto el navegador: elige tu cuenta de Google y acepta.")
    (abrir or abrir_delante)(url)
    limite = time.time() + ESPERA_PERMISO
    try:
        while not resultado and time.time() < limite:
            servidor.handle_request()
    finally:
        servidor.server_close()
    if not resultado:
        raise ErrorNube("No llegó la respuesta del navegador a tiempo.")
    if resultado.get("state") != marca or "code" not in resultado:
        raise ErrorNube("No se ha dado permiso en Google.")
    r = requests.post(TOKEN, data={
        "client_id": ident, "client_secret": secreto or "", "code": resultado["code"],
        "code_verifier": verificador, "grant_type": "authorization_code",
        "redirect_uri": redireccion}, timeout=30)
    if r.status_code != 200:
        raise ErrorNube(f"Google no aceptó el permiso ({r.status_code}).")
    datos = r.json()
    if "refresh_token" not in datos:
        raise ErrorNube("Google no devolvió un permiso duradero. Vuelve a intentarlo.")
    _guardar_token({
        "refresh_token": datos["refresh_token"], "access_token": datos["access_token"],
        "caduca": time.time() + datos.get("expires_in", 3600) - 60,
        "correo": _correo_de(datos.get("id_token", ""))})
    return cuenta()


# ---------- enlazar el móvil con un QR (sin iniciar sesión en el móvil) ----------

ESQUEMA_ENLACE = "kinora://enlazar?c="


def codigo_enlace():
    """El permiso de Google de este equipo, empaquetado para pasarlo al móvil en un QR.
    Solo da acceso a la carpeta oculta de Kinora en tu Drive (drive.appdata)."""
    datos = _leer_token()
    if not datos or not datos.get("refresh_token"):
        raise ErrorNube("Primero conecta tu cuenta de Google en este equipo.")
    carga = json.dumps({"v": 1, "r": datos["refresh_token"], "e": datos.get("correo")},
                       separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(carga).decode().rstrip("=")


def enlace_movil():
    return ESQUEMA_ENLACE + codigo_enlace()


def enlazar(codigo):
    """Guarda en este equipo el permiso que trae un QR de «Enlazar móvil» y comprueba que
    Google lo acepta. Admite el enlace entero (kinora://enlazar?c=...) o solo el código."""
    codigo = (codigo or "").strip()
    if "c=" in codigo:
        codigo = codigo.split("c=", 1)[1].split("&", 1)[0]
    try:
        carga = json.loads(base64.urlsafe_b64decode(codigo + "=" * (-len(codigo) % 4)))
        permiso = carga["r"]
    except Exception:
        raise ErrorNube("Ese código de enlace no es válido. Vuelve a mostrar el QR en el "
                        "ordenador.")
    anterior = _leer_token()
    _guardar_token({"refresh_token": permiso, "access_token": "", "caduca": 0,
                    "correo": carga.get("e"), "enlazado": True})
    try:
        Drive()._acceso()
    except Exception:
        if anterior:
            _guardar_token(anterior)
        else:
            RUTA_TOKEN.unlink(missing_ok=True)
        raise
    return cuenta()


def desconectar():
    datos = _leer_token()
    # Un equipo enlazado con QR comparte el permiso del ordenador: retirarlo en Google
    # dejaría también al ordenador sin copia. Ahí solo se olvida.
    if datos and not datos.get("enlazado"):
        try:
            requests.post("https://oauth2.googleapis.com/revoke",
                          data={"token": datos["refresh_token"]}, timeout=15)
        except requests.RequestException:
            pass
    try:
        RUTA_TOKEN.unlink()
    except OSError:
        pass


# ---------- Drive ----------

class Drive:
    def __init__(self):
        self.datos = _leer_token()
        if not self.datos:
            raise ErrorNube("No hay ninguna cuenta de Google conectada.")
        self.sesion = requests.Session()

    def _acceso(self):
        if time.time() >= self.datos.get("caduca", 0):
            ident, secreto = credenciales_app()
            r = requests.post(TOKEN, data={
                "client_id": ident, "client_secret": secreto or "",
                "refresh_token": self.datos["refresh_token"],
                "grant_type": "refresh_token"}, timeout=30)
            if r.status_code in (400, 401):
                raise ErrorNube("Google ha retirado el permiso. Vuelve a conectar la cuenta.")
            r.raise_for_status()
            nuevo = r.json()
            self.datos["access_token"] = nuevo["access_token"]
            self.datos["caduca"] = time.time() + nuevo.get("expires_in", 3600) - 60
            _guardar_token(self.datos)
        return self.datos["access_token"]

    def pedir(self, metodo, url, **opciones):
        for intento in range(4):
            cabeceras = dict(opciones.pop("headers", {}) or {})
            cabeceras["Authorization"] = f"Bearer {self._acceso()}"
            try:
                r = self.sesion.request(metodo, url, headers=cabeceras, timeout=(15, 90),
                                        **opciones)
            except requests.RequestException as error:
                if intento == 3:
                    raise ErrorNube(f"Sin conexión con Google Drive ({error.__class__.__name__}).")
                time.sleep(2 ** intento)
                opciones["headers"] = cabeceras
                continue
            if r.status_code == 401 and intento == 0:
                self.datos["caduca"] = 0       # el permiso caducó antes de tiempo
            elif r.status_code in (429, 500, 502, 503, 504) and intento < 3:
                time.sleep(2 ** intento)
            else:
                if r.status_code >= 400 and r.status_code != 308:
                    raise ErrorNube(f"Google Drive respondió {r.status_code}.")
                return r
            opciones["headers"] = cabeceras
        raise ErrorNube("Google Drive no responde ahora mismo.")

    def archivos(self):
        r = self.pedir("GET", f"{API}/files", params={
            "spaces": "appDataFolder", "pageSize": 1000,
            "fields": "files(id,name,size,modifiedTime,appProperties)"})
        return {a["name"]: a for a in r.json().get("files", [])}

    def subir_pequeno(self, nombre, contenido, existente=None):
        """Sube un archivo pequeño (hasta unos pocos MB) de una vez."""
        metadatos = {"name": nombre}
        if not existente:
            metadatos["parents"] = ["appDataFolder"]
        frontera = "cinejoyas" + secrets.token_hex(8)
        cuerpo = (f"--{frontera}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                  f"{json.dumps(metadatos)}\r\n--{frontera}\r\n"
                  f"Content-Type: application/octet-stream\r\n\r\n").encode() + contenido + \
            f"\r\n--{frontera}--".encode()
        if existente:
            url, metodo = f"{SUBIDA}/files/{existente['id']}", "PATCH"
        else:
            url, metodo = f"{SUBIDA}/files", "POST"
        self.pedir(metodo, url, params={"uploadType": "multipart"}, data=cuerpo,
                   headers={"Content-Type": f"multipart/related; boundary={frontera}"})

    def subir_grande(self, nombre, ruta, propiedades, existente=None, avisar=_nada):
        """Sube un archivo grande por trozos, avisando del progreso."""
        tamano = ruta.stat().st_size
        metadatos = {"name": nombre, "appProperties": propiedades}
        if existente:
            url, metodo = f"{SUBIDA}/files/{existente['id']}", "PATCH"
        else:
            url, metodo = f"{SUBIDA}/files", "POST"
            metadatos["parents"] = ["appDataFolder"]
        r = self.pedir(metodo, url, params={"uploadType": "resumable"}, json=metadatos,
                       headers={"X-Upload-Content-Type": "application/gzip",
                                "X-Upload-Content-Length": str(tamano)})
        destino = r.headers["Location"]
        enviado = 0
        with open(ruta, "rb") as archivo:
            while enviado < tamano:
                archivo.seek(enviado)
                trozo = archivo.read(TROZO)
                fin = enviado + len(trozo) - 1
                r = self.pedir("PUT", destino, data=trozo, headers={
                    "Content-Range": f"bytes {enviado}-{fin}/{tamano}"})
                if r.status_code == 308:
                    rango = r.headers.get("Range")
                    enviado = int(rango.split("-")[1]) + 1 if rango else 0
                else:
                    enviado = tamano
                avisar(f"Subiendo copia: {enviado * 100 // tamano} %", enviado / tamano)

    def bajar(self, archivo, destino, avisar=_nada):
        r = self.pedir("GET", f"{API}/files/{archivo['id']}", params={"alt": "media"},
                       stream=True)
        total = int(archivo.get("size") or 0)
        recibido = 0
        with open(destino, "wb") as salida:
            for trozo in r.iter_content(256 * 1024):
                salida.write(trozo)
                recibido += len(trozo)
                if total:
                    avisar(f"Bajando copia: {recibido * 100 // total} %", recibido / total)

    def leer(self, archivo):
        return self.pedir("GET", f"{API}/files/{archivo['id']}", params={"alt": "media"}).content


# ---------- lo que usa la aplicación ----------

def _abrir_bd(ruta):
    bd = sqlite3.connect(ruta, timeout=30)
    diario.preparar(bd)
    return bd


# Una sola tarea de Drive a la vez: la automática (al terminar «Sincronizar») y la que
# pides con el botón se pisaban y se quedaban esperándose la una a la otra
_UNA_A_LA_VEZ = threading.Lock()
RUTA_REGISTRO = Path("datos") / "nube.log"
RUTA_VISTOS = Path("datos") / "nube_vistos.json"     # qué archivos de Drive ya se mezclaron


def registrar(texto):
    """Deja constancia de cada paso en datos/nube.log, para saber dónde se atasca."""
    try:
        RUTA_REGISTRO.parent.mkdir(exist_ok=True)
        with open(RUTA_REGISTRO, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%d/%m %H:%M:%S} {texto}\n")
    except OSError:
        pass


def apuntar_fallo(error):
    registrar(f"fallo: {error.__class__.__name__}: {error}")


class _Turno:
    """with _Turno(avisar): espera su turno (como mucho 10 minutos)."""
    def __init__(self, avisar, que):
        self.avisar, self.que = avisar, que

    def __enter__(self):
        if not _UNA_A_LA_VEZ.acquire(blocking=False):
            self.avisar("Espero a que termine el intercambio con Drive que ya estaba en "
                        "marcha...", None)
            registrar(f"{self.que}: espero turno")
            if not _UNA_A_LA_VEZ.acquire(timeout=600):
                raise ErrorNube("Drive sigue ocupado con otra tarea. Vuelve a intentarlo "
                                "en un rato.")
        registrar(f"{self.que}: empiezo")
        self.inicio = time.time()

    def __exit__(self, tipo, valor, _):
        registrar(f"{self.que}: " + (f"error {tipo.__name__}: {valor}" if tipo else "bien")
                  + f" ({time.time() - self.inicio:.1f} s)")
        _UNA_A_LA_VEZ.release()


def intercambiar_cambios(ruta=RUTA_BD, avisar=_nada):
    """Sube tus votos y marcas de este equipo, baja los de los demás y los mezcla.
    Devuelve cuántos cambios nuevos han llegado."""
    with _Turno(avisar, "intercambio"):
        return _intercambiar(ruta, avisar)


def _intercambiar(ruta, avisar):
    drive = Drive()
    avisar("Intercambiando votos: miro qué hay en tu Drive...", None)
    archivos = drive.archivos()
    registrar(f"  {len(archivos)} archivos en Drive")
    bd = _abrir_bd(ruta)
    try:
        mio = f"cambios-{diario.dispositivo()}.json"
        # Solo se bajan los que han cambiado desde la última vez (cada archivo es un
        # equipo, o una instalación anterior de este mismo ordenador)
        try:
            vistos = json.loads(RUTA_VISTOS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            vistos = {}
        # Tras restaurar una copia (o en una instalación nueva) puede faltar aquí algo de lo
        # que este mismo equipo ya subió: la copia la hizo otro equipo, quizá antes de
        # mezclarlo. Se recupera de Drive antes de subir, para no pisarlo con menos.
        if mio in archivos and mio not in vistos:
            try:
                propias = json.loads(drive.leer(archivos[mio]).decode("utf-8"))
                antes = bd.total_changes
                bd.executemany("INSERT OR IGNORE INTO diario VALUES (?, ?, ?, ?, ?)",
                               [tuple(e) for e in propias])
                if bd.total_changes > antes:
                    registrar(f"  recuperados {bd.total_changes - antes} cambios propios")
                    diario.reconstruir(bd)
            except ValueError:
                pass
        contenido = json.dumps(diario.mis_entradas(bd), ensure_ascii=False).encode("utf-8")
        bd.commit()                       # sin dejar nada a medias mientras se sube
        avisar("Intercambiando votos: subo los de este equipo...", None)
        drive.subir_pequeno(mio, contenido, archivos.get(mio))
        vistos[mio] = "propio"
        registrar(f"  subidos {len(contenido) // 1024} KB")
        lotes = []
        otros = [(n, a) for n, a in archivos.items() if n.startswith("cambios-") and n != mio
                 and vistos.get(n) != a.get("modifiedTime")]
        for i, (nombre, archivo) in enumerate(otros, 1):
            avisar(f"Intercambiando votos: traigo los cambios guardados desde otros equipos "
                   f"o instalaciones ({i} de {len(otros)})...", None)
            try:
                lotes.append(json.loads(drive.leer(archivo).decode("utf-8")))
                vistos[nombre] = archivo.get("modifiedTime")
            except ValueError:
                continue
        # Lo que toca la base de datos, todo seguido y al final (sin esperar a la red)
        avisar("Intercambiando votos: los mezclo...", None)
        antes = bd.total_changes
        for entradas in lotes:
            bd.executemany("INSERT OR IGNORE INTO diario VALUES (?, ?, ?, ?, ?)",
                           [tuple(e) for e in entradas])
        nuevas = bd.total_changes - antes
        diario.reconstruir(bd)
        try:
            RUTA_VISTOS.write_text(json.dumps(vistos), encoding="utf-8")
        except OSError:
            pass
        registrar(f"  {nuevas} cambios nuevos ({len(otros)} archivos bajados)")
        return nuevas
    except BaseException:
        bd.rollback()
        raise
    finally:
        bd.close()


def foto_coherente(ruta, foto, avisar=_nada):
    """Copia la base de datos tal como está en este instante, aunque el gestor esté
    escribiendo. Con VACUUM INTO es una sola lectura (la copia por páginas se reiniciaba
    cada vez que el gestor guardaba algo y podía no acabar nunca)."""
    total = max(Path(ruta).stat().st_size, 1)
    hecho = threading.Event()

    def contar():
        while not hecho.wait(0.5):
            try:
                ya = foto.stat().st_size
            except OSError:
                ya = 0
            avisar(f"Preparando la copia... {min(ya * 100 // total, 99)} %",
                   min(ya / total, 0.99))
    threading.Thread(target=contar, daemon=True).start()
    try:
        for intento in range(4):
            origen = sqlite3.connect(ruta, timeout=30)
            try:
                origen.execute("VACUUM INTO ?", (str(foto),))
                return
            except sqlite3.OperationalError as error:
                foto.unlink(missing_ok=True)
                if "locked" not in str(error) and "busy" not in str(error):
                    raise ErrorNube(f"No he podido preparar la copia ({error}).")
                avisar("La base de datos está ocupada guardando; espero un momento...", None)
            finally:
                origen.close()
            time.sleep(5 * (intento + 1))
        raise ErrorNube("La base de datos está ocupada ahora mismo. Vuelve a intentarlo "
                        "en unos minutos.")
    finally:
        hecho.set()


def hacer_copia(ruta=RUTA_BD, avisar=_nada):
    """Sube una copia completa de la base de datos, comprimida."""
    with _Turno(avisar, "copia"):
        return _hacer_copia(ruta, avisar)


def _hacer_copia(ruta, avisar):
    drive = Drive()
    with tempfile.TemporaryDirectory() as carpeta:
        foto = Path(carpeta) / "cine.db"
        comprimida = Path(carpeta) / NOMBRE_COPIA
        foto_coherente(ruta, foto, avisar)
        tamano_foto = foto.stat().st_size
        hecho = 0
        with open(foto, "rb") as entrada, gzip.open(comprimida, "wb", compresslevel=6) as salida:
            while True:
                trozo = entrada.read(4 * 1024 * 1024)
                if not trozo:
                    break
                salida.write(trozo)
                hecho += len(trozo)
                avisar(f"Comprimiendo la copia... {hecho * 100 // max(tamano_foto, 1)} %",
                       hecho / max(tamano_foto, 1))
        propiedades = {"dispositivo": diario.dispositivo(),
                       "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "tamano_original": str(foto.stat().st_size)}
        existente = drive.archivos().get(NOMBRE_COPIA)
        drive.subir_grande(NOMBRE_COPIA, comprimida, propiedades, existente, avisar)
        return comprimida.stat().st_size


def info_copia():
    """Datos de la copia que hay en Drive, o None."""
    archivo = Drive().archivos().get(NOMBRE_COPIA)
    if not archivo:
        return None
    propiedades = archivo.get("appProperties") or {}
    return {"fecha": propiedades.get("fecha") or archivo.get("modifiedTime"),
            "dispositivo": propiedades.get("dispositivo"),
            "tamano": int(archivo.get("size") or 0)}


def restaurar_copia(ruta=RUTA_BD, avisar=_nada):
    """Baja la copia de Drive y sustituye la base de datos local.
    La anterior se guarda como cine.db.antes por si acaso.
    Antes de llamar a esto hay que cerrar cualquier conexión abierta con la base de datos."""
    drive = Drive()
    archivo = drive.archivos().get(NOMBRE_COPIA)
    if not archivo:
        raise ErrorNube("Todavía no hay ninguna copia en tu Google Drive.")
    ruta = Path(ruta)
    ruta.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ruta.parent) as carpeta:
        comprimida = Path(carpeta) / NOMBRE_COPIA
        nueva = Path(carpeta) / "cine.db"
        drive.bajar(archivo, comprimida, avisar)
        avisar("Descomprimiendo...", 1)
        with gzip.open(comprimida, "rb") as entrada, open(nueva, "wb") as salida:
            shutil.copyfileobj(entrada, salida, 1024 * 1024)
        prueba = sqlite3.connect(nueva)
        try:
            bien = prueba.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        except sqlite3.DatabaseError:
            bien = False
        finally:
            prueba.close()
        if not bien:
            raise ErrorNube("La copia de Drive está dañada; no se ha tocado nada.")
        if ruta.exists():
            # Modo WAL: lo último guardado puede estar aún en cine.db-wal. Se pasa al
            # archivo principal y se quitan los auxiliares: si quedaran, se mezclarían
            # con la copia nueva y la estropearían.
            vieja = sqlite3.connect(ruta, timeout=30)
            try:
                vieja.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            finally:
                vieja.close()
        for sufijo in ("-wal", "-shm"):
            try:
                ruta.with_name(ruta.name + sufijo).unlink(missing_ok=True)
            except OSError:
                raise ErrorNube("La base de datos sigue abierta en otro programa; no se ha "
                                "tocado nada. Vuelve a intentarlo en un momento.")
        if ruta.exists():
            os.replace(ruta, ruta.with_name(ruta.name + ".antes"))
        os.replace(nueva, ruta)
        RUTA_VISTOS.unlink(missing_ok=True)     # la copia no tiene lo ya mezclado: otra vez
    # La copia puede ser anterior a tus últimos votos: se vuelven a mezclar
    return intercambiar_cambios(ruta, avisar)


def sincronizar_todo(ruta=RUTA_BD, avisar=_nada, con_copia=True):
    """Lo que hace la ventana tras sincronizar con FilmAffinity."""
    nuevas = intercambiar_cambios(ruta, avisar)
    if con_copia:
        hacer_copia(ruta, avisar)
    return nuevas


def _fecha_local(texto):
    try:
        momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        return momento.astimezone().strftime("%d/%m/%Y %H:%M")
    except (ValueError, AttributeError):
        return texto or "?"


def _megas(n):
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")


def main():
    orden = sys.argv[1] if len(sys.argv) > 1 else "estado"
    imprimir = lambda texto, fraccion=None: print(texto)
    try:
        if orden == "conectar":
            print(f"Conectado como {conectar(imprimir) or 'tu cuenta'}.")
        elif orden == "desconectar":
            desconectar()
            print("Cuenta olvidada en este equipo. Lo que hay en Drive sigue allí.")
        elif not conectada():
            print("No hay cuenta conectada. Usa:  python nube.py conectar")
        elif orden == "estado":
            print(f"Cuenta: {cuenta() or '(sin correo)'}  ·  este equipo: {diario.dispositivo()}")
            copia = info_copia()
            if copia:
                print(f"Última copia: {_fecha_local(copia['fecha'])} desde {copia['dispositivo']}"
                      f" ({_megas(copia['tamano'])})")
            else:
                print("Todavía no hay ninguna copia en Drive.")
        elif orden == "cambios":
            print(f"Hecho: {intercambiar_cambios(avisar=imprimir)} cambios nuevos de otros equipos.")
        elif orden == "copia":
            print(f"Copia subida ({_megas(hacer_copia(avisar=imprimir))}).")
        elif orden == "restaurar":
            respuesta = input("Esto sustituye tu base de datos por la copia de Drive. ¿Seguro? (s/n) ")
            if respuesta.strip().lower().startswith("s"):
                nuevas = restaurar_copia(avisar=imprimir)
                print(f"Restaurada. La anterior queda en {RUTA_BD}.antes ({nuevas} cambios mezclados).")
        else:
            print(__doc__)
    except ErrorNube as error:
        print(error)
        sys.exit(1)


if __name__ == "__main__":
    main()
