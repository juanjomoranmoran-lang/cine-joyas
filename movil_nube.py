"""
Kinora en el móvil: sincronización con el ordenador por Google Drive.

El ordenador es quien manda: descarga de FilmAffinity y sube la copia completa
(cine.db.gz). El móvil nunca sube la copia completa: la baja cuando hay una más nueva y,
entre copia y copia, intercambia sus cambios (votos, marcas y listas) con los demás
equipos, igual que hace el ordenador (ver nube.py y diario.py).

Sin Flet ni nada de FilmAffinity: solo lo que movil.py necesita, en funciones sencillas.
Todo lo que puede fallar por la red lanza ErrorNube con un texto para enseñar tal cual.

Uso desde movil.py (todo menos preparar_carpeta y cargar_claves en un hilo aparte, porque
esperan a la red):
    movil_nube.cargar_claves(Path(__file__).parent)     # el .env que va con la aplicación
    movil_nube.preparar_carpeta(os.environ["FLET_APP_STORAGE_DATA"])
    if not movil_nube.conectado():
        movil_nube.conectar(lambda url: page.run_task(lanzador.launch_url, url))   # lanzador = ft.UrlLauncher(), creado en main
    resumen = movil_nube.sincronizar(avisar)            # avisar(texto, fraccion=None)
    if resumen["copia"]: ... volver a abrir el recomendador (la base de datos es otra)
"""

import inspect
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

import diario
import nube
from nube import ErrorNube
from descargar_votos import RUTA_BD

RUTA_COPIA = Path("datos") / "copia_movil.json"   # qué copia de Drive se bajó la última vez
# Ajustes que se cambian en el móvil y no viajan en el diario (sus plataformas, las retiradas
# de «Volver a ver», los retos...): al bajar una copia nueva del ordenador se conservan los
# que el móvil ha tocado, para no perderlos. Los del ordenador siguen valiendo para el resto.
RUTA_AJUSTES_MOVIL = Path("datos") / "ajustes_movil.json"
# Modo autónomo (el móvil lee FilmAffinity por su cuenta, motor_movil.py): Drive es solo
# la copia de seguridad que sube el propio móvil, como mucho una vez al día
RUTA_SUBIDA = Path("datos") / "copia_subida.json"
HORAS_ENTRE_COPIAS = 24
SIEMPRE_DEL_MOVIL = ("tema_movil", "actualizacion_mirada_movil")
CLAVES = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "TMDB_TOKEN")

SIN_RED = ("No hay conexión con Google. Comprueba que tienes internet (wifi o datos) "
           "y vuelve a intentarlo.")


def _nada(texto, fraccion=None):
    pass


def _aviso(avisar):
    """Que un fallo al pintar el aviso (la pantalla ya cerrada...) no pare la sincronización."""
    def aviso(texto, fraccion=None):
        try:
            (avisar or _nada)(texto, fraccion)
        except Exception:
            pass
    return aviso


def _con_textos_claros(funcion, *args, **opciones):
    """Llama a funcion y convierte los fallos técnicos en ErrorNube con texto para el usuario."""
    try:
        return funcion(*args, **opciones)
    except ErrorNube as error:
        if str(error).startswith("Sin conexión"):       # el texto técnico de nube.Drive
            raise ErrorNube(SIN_RED) from error
        raise
    except requests.RequestException as error:
        nube.apuntar_fallo(error)
        raise ErrorNube(SIN_RED) from error
    except sqlite3.DatabaseError as error:
        nube.apuntar_fallo(error)
        raise ErrorNube("La base de datos del móvil da problemas. Prueba a bajar la copia "
                        "completa otra vez desde Ajustes.") from error
    except OSError as error:
        nube.apuntar_fallo(error)
        raise ErrorNube("No he podido guardar en el móvil (¿falta espacio libre?). "
                        f"Detalle: {error.strerror or error}") from error


# ---------- arranque ----------

def preparar_carpeta(carpeta_datos):
    """Trabaja dentro de la carpeta de la aplicación en el móvil (en Android,
    FLET_APP_STORAGE_DATA): datos/cine.db, el permiso de Google y el identificador de este
    equipo se guardan ahí. Devuelve el identificador del móvil en el diario."""
    carpeta = Path(carpeta_datos)
    carpeta.mkdir(parents=True, exist_ok=True)
    os.chdir(carpeta)
    Path("datos").mkdir(exist_ok=True)
    # En el móvil no hay una carpeta personal fija donde escribir: basta con
    # datos/dispositivo.txt, que sobrevive mientras no se desinstale la aplicación
    diario.RUTA_EQUIPO = None
    try:
        ident = diario.RUTA_DISPOSITIVO.read_text(encoding="utf-8").strip()
    except OSError:
        ident = ""
    if not ident:
        # (el nombre del aparato en Android suele ser «localhost»: mejor uno reconocible)
        diario.RUTA_DISPOSITIVO.write_text(f"movil-{uuid.uuid4().hex[:8]}", encoding="utf-8")
    return diario.dispositivo()


def cargar_claves(carpeta_app):
    """Lee el .env que va empaquetado con la aplicación (en la carpeta de movil.py) y pone
    sus claves de Google y TMDb en el entorno, que es donde las buscan nube.py y config.py.
    Lo que ya estuviera en el entorno no se toca. Devuelve las claves que ha encontrado."""
    puestas = []
    try:
        lineas = (Path(carpeta_app) / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return puestas
    for linea in lineas:
        if "=" not in linea or linea.lstrip().startswith("#"):
            continue
        clave, valor = linea.split("=", 1)
        clave, valor = clave.strip(), valor.strip().strip('"').strip("'")
        if clave in CLAVES and valor:
            if not os.environ.get(clave):
                os.environ[clave] = valor
            puestas.append(clave)
    return puestas


# ---------- cuenta de Google ----------

def configurado():
    """Si la aplicación trae su permiso de Google (GOOGLE_CLIENT_ID)."""
    return nube.configurada()


def conectado():
    return nube.conectada()


def cuenta():
    """El correo de la cuenta conectada, o None."""
    return nube.cuenta() if conectado() else None


def conectar(abrir_url, avisar=None):
    """Abre el navegador (abrir_url(url)) para elegir la cuenta de Google y dar permiso, y
    espera la respuesta aquí mismo (hasta 5 minutos): llamar desde un hilo aparte.
    abrir_url tiene que ser una función normal: en Flet, launch_url es asíncrona, así que
    hay que pasarla por page.run_task (ver arriba). Devuelve el correo de la cuenta."""
    def abrir(url):
        resultado = abrir_url(url)
        # page.run_task devuelve un TaskFuture, que también es «awaitable»: eso está bien.
        # Lo que no vale es una corrutina suelta (launch_url sin pasar por page.run_task)
        if inspect.iscoroutine(resultado):
            resultado.close()
            raise TypeError("abrir_url devuelve una corrutina: pásala por page.run_task")
        if hasattr(resultado, "result"):
            try:
                resultado.result(20)
            except Exception as error:
                raise ErrorNube("No se ha podido abrir el navegador. Inténtalo otra vez o "
                                "usa «Tengo un QR del ordenador».") from error
    try:
        # Al aceptar, la página de Google vuelve sola a Kinora (enlace kinora://)
        return _con_textos_claros(nube.conectar, _aviso(avisar), abrir=abrir,
                                  volver="kinora://enlazar?listo=1")
    except ErrorNube as error:
        if "a tiempo" in str(error):
            raise ErrorNube("No ha llegado la respuesta de Google. Al aceptar en el "
                            "navegador, vuelve a Kinora; si no, inténtalo otra vez.") from error
        raise


def enlazar(codigo):
    """Conecta el móvil con el permiso que muestra el ordenador en un QR («Enlazar
    móvil»), sin iniciar sesión en Google aquí. Devuelve el correo."""
    return _con_textos_claros(nube.enlazar, codigo)


def desconectar(revocar=True):
    """Olvida la cuenta en el móvil. Con revocar, además retira el permiso en Google
    (si el permiso se compartió con el ordenador, allí también dejaría de valer)."""
    if revocar:
        nube.desconectar()
    else:
        nube.RUTA_TOKEN.unlink(missing_ok=True)
    RUTA_COPIA.unlink(missing_ok=True)


# ---------- copia y cambios ----------

def _fecha(texto):
    try:
        return datetime.fromisoformat((texto or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _copia_bajada():
    """Datos de la copia que se bajó la última vez ({"fecha", "bajada"}), o {}."""
    try:
        datos = json.loads(RUTA_COPIA.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _hay_base():
    try:
        return RUTA_BD.stat().st_size > 0
    except OSError:
        return False


def _es_nueva(info):
    """Si la copia de Drive (info de nube.info_copia) es más nueva que la que hay aquí."""
    if not info:
        return False
    if not _hay_base():
        return True
    en_drive, aqui = _fecha(info.get("fecha")), _fecha(_copia_bajada().get("fecha"))
    if not aqui or not en_drive:
        return info.get("fecha") != _copia_bajada().get("fecha")
    return en_drive > aqui


def hay_copia_nueva():
    """True si en Drive hay una copia completa más nueva que la del móvil (o el móvil aún
    no tiene ninguna y en Drive sí la hay). Lanza ErrorNube si no se puede mirar."""
    if not conectado() or (_autonomo() and _hay_base()):
        return False
    return _es_nueva(_con_textos_claros(nube.info_copia))


def sincronizar(avisar=None, forzar_copia=False):
    """Pone el móvil al día con Google Drive:
      - si el móvil no tiene base de datos, en Drive hay una copia más nueva o
        forzar_copia: baja la copia completa (antes sube los cambios del móvil, y después
        se vuelven a mezclar: no se pierde nada de lo hecho aquí);
      - si no: solo intercambia los cambios (votos, marcas y listas) con los demás equipos.
    Nunca sube la copia completa (eso solo lo hace el ordenador).
    Devuelve {"copia": True si se ha cambiado la base de datos (hay que volver a abrirla),
              "fecha_copia": fecha de la copia de Drive (texto ISO) o None,
              "cambios": cuántos cambios nuevos han llegado de otros equipos,
              "texto": resumen para enseñar}.
    Lanza ErrorNube con un texto claro si algo falla (sin red, sin cuenta...)."""
    aviso = _aviso(avisar)
    if not conectado():
        raise ErrorNube("Primero conecta tu cuenta de Google.")
    return _con_textos_claros(_sincronizar, aviso, forzar_copia)


def apuntar_ajuste(clave):
    """El móvil ha cambiado este ajuste: que sobreviva a la próxima copia del ordenador."""
    try:
        claves = set(json.loads(RUTA_AJUSTES_MOVIL.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        claves = set()
    if clave not in claves:
        claves.add(clave)
        RUTA_AJUSTES_MOVIL.write_text(json.dumps(sorted(claves)), encoding="utf-8")


def _ajustes_propios():
    """{clave: valor} de los ajustes del móvil que hay que conservar."""
    try:
        claves = set(json.loads(RUTA_AJUSTES_MOVIL.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        claves = set()
    claves.update(SIEMPRE_DEL_MOVIL)
    if not RUTA_BD.exists():
        return {}
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    try:
        return {c: v for c, v in bd.execute(
            f"SELECT clave, valor FROM ajustes WHERE clave IN ({','.join('?' * len(claves))})",
            sorted(claves))}
    except sqlite3.Error:
        return {}
    finally:
        bd.close()


def _devolver_ajustes(valores):
    if not valores:
        return
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    try:
        bd.execute("CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT)")
        bd.executemany("INSERT OR REPLACE INTO ajustes VALUES (?, ?)", valores.items())
        bd.commit()
    finally:
        bd.close()


def _autonomo():
    try:
        import motor_movil
        return motor_movil.autonomo()
    except Exception:
        return False


def _toca_copia():
    try:
        hecha = json.loads(RUTA_SUBIDA.read_text(encoding="utf-8")).get("fecha")
        return (datetime.now(timezone.utc) - datetime.fromisoformat(
            hecha.replace("Z", "+00:00"))).total_seconds() > HORAS_ENTRE_COPIAS * 3600
    except (OSError, ValueError, AttributeError):
        return True


def copia_de_seguridad(avisar=None, forzar=False):
    """Modo autónomo: sube la copia completa del móvil a Drive (si toca o forzar).
    Devuelve True si la ha subido."""
    if not conectado() or not (forzar or _toca_copia()):
        return False
    _con_textos_claros(nube.hacer_copia, RUTA_BD, _aviso(avisar))
    RUTA_SUBIDA.write_text(json.dumps({
        "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")
    return True


def _sincronizar(aviso, forzar_copia):
    if _autonomo() and _hay_base():
        # El móvil va por su cuenta: nunca se sustituye su base de datos por la del
        # ordenador; solo se intercambian votos y marcas, y se sube la copia de seguridad
        cambios = nube.intercambiar_cambios(RUTA_BD, aviso)
        subida = copia_de_seguridad(aviso)
        texto = (f"{cambios} cambios nuevos de tus otros equipos." if cambios
                 else "Todo al día.")
        if subida:
            texto += " Copia de seguridad subida a tu Drive."
        return {"copia": False, "fecha_copia": None, "cambios": cambios, "texto": texto}
    aviso("Miro qué hay en tu Google Drive...", None)
    info = nube.info_copia()
    hay_base = _hay_base()
    if not info and not hay_base:
        raise ErrorNube("Todavía no hay ninguna copia en tu Google Drive. Abre Kinora en el "
                        "ordenador, conecta la misma cuenta de Google y sincroniza.")
    if info and (forzar_copia or _es_nueva(info)):
        if hay_base:
            # Lo hecho en el móvil sube antes de sustituir la base de datos
            nube.intercambiar_cambios(RUTA_BD, aviso)
        propios = _ajustes_propios()
        cambios = nube.restaurar_copia(RUTA_BD, aviso)
        _devolver_ajustes(propios)
        RUTA_COPIA.write_text(json.dumps({
            "fecha": info.get("fecha"),
            "bajada": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}),
            encoding="utf-8")
        # La anterior no hace falta en el móvil (la buena está en el ordenador) y ocupa mucho
        RUTA_BD.with_name(RUTA_BD.name + ".antes").unlink(missing_ok=True)
        texto = f"Copia del ordenador del {nube._fecha_local(info.get('fecha'))} bajada"
        texto += f" y {cambios} cambios mezclados." if cambios else "."
        return {"copia": True, "fecha_copia": info.get("fecha"), "cambios": cambios,
                "texto": texto}
    cambios = nube.intercambiar_cambios(RUTA_BD, aviso)
    texto = (f"{cambios} cambios nuevos de tus otros equipos." if cambios
             else "Todo al día.")
    return {"copia": False, "fecha_copia": (info or {}).get("fecha"), "cambios": cambios,
            "texto": texto}


def ultima_copia():
    """Fecha (texto para enseñar) de la copia que tiene el móvil, o None. Sin red."""
    fecha = _copia_bajada().get("fecha")
    return nube._fecha_local(fecha) if fecha else None
