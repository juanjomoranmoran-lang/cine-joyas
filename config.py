"""
Cine Joyas: ajustes de quien usa la aplicación.

El usuario de FilmAffinity se guarda dentro de la base de datos (tabla «ajustes»), así viaja
con la copia de Google Drive: al restaurarla en otro equipo, la aplicación ya sabe quién eres.
Las claves (TMDb, Jellyfin, Google) van en el archivo .env, que nunca se sube a GitHub.

Uso en la consola:
    python config.py                  -> muestra los ajustes
    python config.py usuario 822686   -> fija tu usuario de FilmAffinity
"""
import os
import re
import sqlite3
import sys
from pathlib import Path

VERSION = "1.9.0"

# Carpeta de la aplicación: la del ejecutable si va empaquetada; si no, la de este archivo.
# Todas las rutas (datos/, .env, traducciones.csv...) son relativas a ella.
CONGELADA = getattr(sys, "frozen", False)
CARPETA_APP = (Path(sys.executable).parent if CONGELADA
               else Path(__file__).resolve().parent)

RUTA_BD = Path("datos") / "cine.db"
RUTA_ENV = Path(".env")

# Cuando la ventana lanza el gestor, le pide que escriba lo que hace en este archivo
# (así funciona igual con Python que con el ejecutable empaquetado, que no tiene consola).
SALIDA = os.environ.get("CINE_JOYAS_SALIDA")
if SALIDA and not getattr(sys, "_cine_joyas_salida", False):
    sys.stdout = sys.stderr = open(SALIDA, "a", encoding="utf-8", errors="replace",
                                   buffering=1)
    sys._cine_joyas_salida = True


# En Android no se pueden lanzar procesos aparte: el móvil (movil.py) pone esto a True y
# los scripts auxiliares (TMDb, Wikidata...) se ejecutan dentro de la propia app
EN_PROCESO = False
EN_PROCESO_MARCA = "@modulo"


def comando(script, *argumentos):
    """Orden para lanzar uno de los scripts (gestor_descargas, wikidata...) como proceso
    aparte: con Python, «python -u script.py»; empaquetada, el propio ejecutable.
    En el móvil, una marca que gestor_descargas.ejecutar corre dentro de la app."""
    if EN_PROCESO:
        return [EN_PROCESO_MARCA, script, *argumentos]
    if CONGELADA:
        # Kinora.exe si está (aunque se haya abierto la copia «Cine Joyas.exe» de antes del
        # cambio de nombre: son el mismo programa)
        exe = Path(sys.executable).with_name("Kinora.exe")
        return [str(exe if exe.exists() else sys.executable), "--script", script, *argumentos]
    return [sys.executable, "-u", str(CARPETA_APP / f"{script}.py"), *argumentos]

URL_ALMAS = "https://www.filmaffinity.com/es/soulmates.php"
URL_CLAVE_TMDB = "https://www.themoviedb.org/settings/api"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS almas (usuario_id INTEGER PRIMARY KEY, nombre TEXT, actualizada TEXT);
CREATE TABLE IF NOT EXISTS gestor (clave TEXT PRIMARY KEY, valor TEXT);
"""

# Las de relaciones_wikidata.py se rehacen desde cero al lanzarlo; aquí solo se crean vacías
ESQUEMA_RELACIONES = """
CREATE TABLE IF NOT EXISTS relaciones (
    pelicula_id INTEGER, tipo TEXT, otra_id INTEGER, titulo TEXT, titulo_otra TEXT,
    PRIMARY KEY (pelicula_id, tipo, otra_id));
CREATE TABLE IF NOT EXISTS series_wd (pelicula_id INTEGER, serie TEXT, nombre TEXT, titulo TEXT,
    PRIMARY KEY (pelicula_id, serie));
"""


# ---------- base de datos ----------

def activar_wal(bd, espera=60):
    """Modo WAL: quien lee no bloquea a quien escribe ni al revés. Así la ventana y
    los procesos de fondo pueden usar la base de datos a la vez sin «database is
    locked». Se queda guardado en el archivo: basta con hacerlo una vez (si otro
    programa la tiene ocupada, no se espera: se hará la próxima vez)."""
    try:
        if bd.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
            bd.execute("PRAGMA busy_timeout = 2000")
            try:
                bd.execute("PRAGMA journal_mode=WAL")
            finally:
                bd.execute(f"PRAGMA busy_timeout = {int(espera * 1000)}")
    except sqlite3.OperationalError:
        pass


def conectar(ruta=RUTA_BD):
    Path(ruta).parent.mkdir(exist_ok=True)
    bd = sqlite3.connect(ruta, timeout=60)
    activar_wal(bd)
    bd.executescript(ESQUEMA)
    columnas = {c[1] for c in bd.execute("PRAGMA table_info(almas)")}
    if "afinidad" not in columnas:
        bd.execute("ALTER TABLE almas ADD COLUMN afinidad REAL")
    return bd


def preparar_tablas(ruta=RUTA_BD):
    """Crea todas las tablas que usa la aplicación, para que una instalación nueva,
    con la base de datos vacía, funcione desde el primer momento."""
    import completar_colecciones
    import completar_creditos
    import completar_tmdb
    import descargar_corrientes
    import descargar_votos
    import diario
    import enriquecer_fichas
    import jellyfin
    import wikidata

    bd = conectar(ruta)
    try:
        for esquema in (descargar_votos.ESQUEMA, descargar_corrientes.ESQUEMA,
                        enriquecer_fichas.ESQUEMA, wikidata.ESQUEMA, completar_tmdb.ESQUEMA,
                        completar_colecciones.ESQUEMA, completar_creditos.ESQUEMA,
                        ESQUEMA_RELACIONES, diario.ESQUEMA, jellyfin.ESQUEMA):
            bd.executescript(esquema)
        bd.commit()
    finally:
        bd.close()


def leer(clave, por_defecto=None, ruta=RUTA_BD):
    if not Path(ruta).exists():
        return por_defecto
    bd = sqlite3.connect(ruta, timeout=60)
    try:
        fila = bd.execute("SELECT valor FROM ajustes WHERE clave = ?", (clave,)).fetchone()
        return fila[0] if fila else por_defecto
    except sqlite3.OperationalError:
        return por_defecto
    finally:
        bd.close()


def guardar(clave, valor, ruta=RUTA_BD):
    bd = conectar(ruta)
    try:
        if valor is None:
            bd.execute("DELETE FROM ajustes WHERE clave = ?", (clave,))
        else:
            bd.execute("INSERT OR REPLACE INTO ajustes VALUES (?, ?)", (clave, str(valor)))
        bd.commit()
    finally:
        bd.close()


# ---------- tu usuario de FilmAffinity ----------

def detectar_en_bd(ruta=RUTA_BD):
    """En una base de datos anterior a esta versión: el único usuario con votos
    que no es un alma gemela es el dueño."""
    if not Path(ruta).exists():
        return None
    bd = sqlite3.connect(ruta, timeout=60)
    try:
        filas = bd.execute("""
            SELECT usuario_id, COUNT(*) FROM votos
            WHERE usuario_id NOT IN (SELECT usuario_id FROM almas)
            GROUP BY usuario_id ORDER BY COUNT(*) DESC""").fetchall()
    except sqlite3.OperationalError:
        return None
    finally:
        bd.close()
    return filas[0][0] if len(filas) == 1 else None


def mi_usuario(ruta=RUTA_BD):
    """Tu número de usuario de FilmAffinity, o None si aún no se ha configurado."""
    valor = leer("usuario_fa", ruta=ruta)
    if valor:
        return int(valor)
    entorno = os.environ.get("FA_USUARIO") or leer_env().get("FA_USUARIO")
    if entorno and entorno.isdigit():
        return int(entorno)
    detectado = detectar_en_bd(ruta)
    if detectado:
        guardar("usuario_fa", detectado, ruta)
    return detectado


def mi_nombre(ruta=RUTA_BD):
    return leer("nombre_fa", ruta=ruta)


def usuario_o_salir():
    """Para los scripts de consola: sin usuario no tiene sentido seguir."""
    usuario = mi_usuario()
    if not usuario:
        raise SystemExit("Aún no sé cuál es tu usuario de FilmAffinity. Abre la ventana "
                         "(python ventana.py) o usa:  python config.py usuario TU_NUMERO")
    return usuario


def usuario_de_texto(texto):
    """Saca el número de usuario de un enlace de FilmAffinity o de un número suelto."""
    texto = (texto or "").strip()
    m = re.search(r"user_id=(\d+)", texto) or re.fullmatch(r"(\d{2,10})", texto)
    return int(m.group(1)) if m else None


# ---------- página de almas gemelas guardada desde el navegador ----------

def leer_pagina_almas(html):
    """De la página «Tus Almas Gemelas» guardada con Ctrl+S saca quién eres y tus almas.
    Devuelve (usuario, nombre, almas) o None si no es esa página."""
    from extraer_almas import leer_almas
    m = re.search(r'class="resume-wrapper"\s+data-uid="(\d+)"', html)
    if not m:
        return None
    usuario = int(m.group(1))
    nick = re.search(r'class="user-nick"[^>]*>([^<]+)<', html)
    almas = [a for a in leer_almas(html) if a["id"] != usuario]
    return usuario, (nick.group(1).strip() if nick else None), almas


def guardar_almas(almas, ruta=RUTA_BD):
    """Añade las almas gemelas; las nuevas quedan pendientes para el gestor."""
    bd = conectar(ruta)
    try:
        antes = {u for (u,) in bd.execute("SELECT usuario_id FROM almas")}
        for a in almas:
            bd.execute("""INSERT INTO almas (usuario_id, nombre, afinidad) VALUES (?, ?, ?)
                          ON CONFLICT(usuario_id) DO UPDATE SET
                              nombre = COALESCE(excluded.nombre, nombre),
                              afinidad = COALESCE(excluded.afinidad, afinidad)""",
                       (a["id"], a.get("nick") or None, a.get("afinidad")))
        bd.commit()
        return len({a["id"] for a in almas} - antes)
    finally:
        bd.close()


# ---------- clave de TMDb ----------

def clave_tmdb_incluida():
    """La clave que construir.ps1 mete dentro del ejecutable (clave_incluida.py, que nunca
    se sube a GitHub). Con Python normal no existe y cada cual usa la suya."""
    try:
        import clave_incluida
        return (clave_incluida.TMDB_TOKEN or "").strip() or None
    except ImportError:
        return None


def google_incluida():
    """La app de Google para la copia en Drive que construir.ps1 mete en el ejecutable."""
    try:
        import clave_incluida
        ident = (getattr(clave_incluida, "GOOGLE_CLIENT_ID", "") or "").strip()
        return (ident, (getattr(clave_incluida, "GOOGLE_CLIENT_SECRET", "") or "").strip()) \
            if ident else None
    except ImportError:
        return None


def token_tmdb():
    """La clave de TMDb: la de Ajustes (.env) si se ha puesto una; si no, la del entorno
    (el móvil la pone ahí al arrancar, desde el .env que va con la aplicación, ver
    movil_nube.cargar_claves); si no, la incluida."""
    return ((leer_env().get("TMDB_TOKEN") or "").strip()
            or (os.environ.get("TMDB_TOKEN") or "").strip() or clave_tmdb_incluida())


# ---------- archivo .env (claves) ----------

def leer_env():
    valores = {}
    try:
        for linea in RUTA_ENV.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                clave, valor = linea.split("=", 1)
                valores[clave.strip()] = valor.strip().strip('"').strip("'")
    except OSError:
        pass
    return valores


def guardar_env(**claves):
    """Escribe o cambia claves en .env sin tocar el resto. Un valor vacío la borra."""
    try:
        lineas = RUTA_ENV.read_text(encoding="utf-8").splitlines()
    except OSError:
        lineas = []
    pendientes = dict(claves)
    nuevas = []
    for linea in lineas:
        clave = linea.split("=", 1)[0].strip() if "=" in linea else None
        if clave in pendientes:
            valor = (pendientes.pop(clave) or "").strip()
            if valor:
                nuevas.append(f"{clave}={valor}")
        else:
            nuevas.append(linea)
    for clave, valor in pendientes.items():
        if (valor or "").strip():
            nuevas.append(f"{clave}={valor.strip()}")
    RUTA_ENV.write_text("\n".join(nuevas) + "\n", encoding="utf-8")


def main():
    argumentos = sys.argv[1:]
    if len(argumentos) == 2 and argumentos[0] == "usuario":
        usuario = usuario_de_texto(argumentos[1])
        if not usuario:
            raise SystemExit("No reconozco ese número o enlace de usuario.")
        guardar("usuario_fa", usuario)
        print(f"Usuario de FilmAffinity: {usuario}")
        return
    print(f"Usuario de FilmAffinity: {mi_usuario() or '(sin configurar)'}"
          f"{' (' + mi_nombre() + ')' if mi_nombre() else ''}")
    env = leer_env()
    for clave in ("TMDB_TOKEN", "JELLYFIN_URL", "JELLYFIN_CLAVE", "GOOGLE_CLIENT_ID"):
        print(f"{clave}: {'configurado' if env.get(clave) else '-'}")


if __name__ == "__main__":
    main()


def argumentos_navegador():
    """Los mismos ajustes para todas las ventanitas de FilmAffinity (votar y conectar):
    si dos usan la misma carpeta del navegador con ajustes distintos, la segunda se
    queda «sin responder». Además, sin esto una ventana oculta va a cámara lenta."""
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        "--disable-background-timer-throttling --disable-renderer-backgrounding "
        "--disable-backgrounding-occluded-windows")
