"""
Kinora en Android: abrir en VLC una película de Jellyfin (el tuyo o el de un amigo).

Kinora prepara la reproducción (jellyfin.Conexion.preparar: el archivo original si tu
conexión da, si no una calidad fija que quepa), y abre VLC con un «intent» de Android:
  - title: el título que VLC enseña;
  - position: por donde ibas (milisegundos);
  - subtitles_location: los subtítulos que están en un archivo aparte.

Si lo dejas a medias, VLC recuerda el punto por su cuenta y la próxima vez sigue por ahí.
Si lo has visto en otro sitio (el ordenador o la app de Jellyfin), Kinora le pasa el punto
que tiene Jellyfin. Al volver a Kinora tras casi toda la película, pregunta si la terminaste
para marcarla como vista en Jellyfin y ponerle nota.

Mientras VLC está delante, Android no deja a Kinora ver qué pasa dentro: aquí no se puede
bajar la calidad a mitad de película como en el ordenador. Por eso la calidad se elige al
empezar con margen de sobra, y se pide a VLC más colchón de carga.
"""
import json
import os
from pathlib import Path

import jellyfin

PAQUETE_VLC = "org.videolan.vlc"
RUTA_ULTIMO = Path("datos") / "jellyfin_ultimo.json"



def disponible():
    """¿Estamos en Android con Pyjnius?"""
    if not os.environ.get("MAIN_ACTIVITY_HOST_CLASS_NAME"):
        return False
    try:
        import jnius  # noqa: F401
        return True
    except Exception:
        return False


# ---------- clases de Java (se buscan una vez, en el hilo principal) ----------
#
# Buscar una clase de la app (FindClass) desde un hilo creado por Python no funciona en
# Android: el hilo no tiene el cargador de clases de la app y la app se cierra de golpe.
# Por eso las clases se buscan al arrancar, en el hilo de main(), y luego se usan desde
# cualquier hilo (llamar a métodos sí se puede).
#
# Recibir la respuesta de VLC (hasta dónde llegaste) exigiría engancharse a la actividad
# de Flutter: se probó con reflexión y cerraba la app, así que no se hace. A cambio, VLC
# recuerda él solo por dónde ibas, y Kinora pregunta al volver si la terminaste.

_java = {}


def inicializar():
    """Llamar una vez desde el hilo principal de la app (main). True si está listo."""
    if _java:
        return True
    if not disponible():
        return False
    try:
        from jnius import autoclass
        _java["actividad"] = autoclass(os.environ["MAIN_ACTIVITY_HOST_CLASS_NAME"]).mActivity
        _java["Intent"] = autoclass("android.content.Intent")
        _java["Uri"] = autoclass("android.net.Uri")
        _java["Bundle"] = autoclass("android.os.Bundle")
        print("vlc_android: listo", flush=True)
        return True
    except Exception as error:
        _java.clear()
        print("vlc_android: no disponible:", repr(error), flush=True)
        return False


def listo():
    return bool(_java)


# ---------- lo último que se lanzó desde este móvil ----------

def _leer_ultimo():
    try:
        return json.loads(RUTA_ULTIMO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _apuntar_ultimo(item_id, posicion):
    datos = _leer_ultimo()
    datos[item_id] = posicion
    try:
        RUTA_ULTIMO.write_text(json.dumps(datos), encoding="utf-8")
    except OSError:
        pass


# ---------- abrir VLC ----------

class SinVLC(Exception):
    pass


def ver(sitio, avisar):
    """Prepara y abre VLC. sitio: {"servidor": ..., "item": id} (jellyfin.donde_esta).
    Devuelve lo preparado (rep). Lanza SinVLC si VLC no está instalado."""
    if not _java:
        raise RuntimeError("vlc_android sin inicializar")
    conexion = jellyfin.Conexion(sitio["servidor"])
    avisar("Midiendo tu conexión y preparando la película...")
    rep = conexion.preparar(sitio["item"])
    posicion = rep["posicion_ms"]
    if posicion and rep["duracion_ms"] and posicion >= rep["duracion_ms"] * 0.95:
        posicion = 0
    # Lo que se ve en el móvil no vuelve a Jellyfin (VLC no se lo cuenta a Kinora): si el
    # punto de Jellyfin es el mismo que se mandó la última vez desde aquí, el bueno es el
    # que recuerda VLC, y no se le pasa ninguno para que siga por el suyo. Si es otro (lo
    # has visto en el ordenador o en la app de Jellyfin), se le pasa ese.
    if posicion and _leer_ultimo().get(rep["item_id"]) == posicion:
        posicion = None
    rep["posicion_lanzada"] = posicion or 0

    Intent, Uri, Bundle = _java["Intent"], _java["Uri"], _java["Bundle"]
    intent = Intent(Intent.ACTION_VIEW)
    intent.setPackage(PAQUETE_VLC)
    intent.setDataAndType(Uri.parse(rep["url"]), "video/*")
    extras = Bundle()
    extras.putString("title", rep["titulo"])
    if posicion:
        extras.putLong("position", int(posicion))
    if rep["subtitulos"]:
        extras.putString("subtitles_location", rep["subtitulos"][0]["url"])
    intent.putExtras(extras)
    try:
        _java["actividad"].startActivity(intent)
    except Exception as error:
        if "ActivityNotFound" in repr(error):
            raise SinVLC()
        raise
    conexion.empezado(rep)
    if posicion:
        _apuntar_ultimo(rep["item_id"], posicion)
    return rep


def abrir_tienda_vlc(abrir_url):
    abrir_url(f"market://details?id={PAQUETE_VLC}")
