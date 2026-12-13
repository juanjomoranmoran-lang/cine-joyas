"""
Kinora en Android: abrir en VLC una película de Jellyfin (el tuyo o el de un amigo).

Kinora prepara la reproducción (jellyfin.Conexion.preparar: el archivo original si tu
conexión da, si no una calidad fija que quepa), y abre VLC con un «intent» de Android:
  - title: el título que VLC enseña;
  - position: por donde ibas (milisegundos);
  - subtitles_location: los subtítulos que están en un archivo aparte.

Al cerrar VLC, Android le devuelve a Kinora hasta dónde llegaste (extra_position) y Kinora
se lo cuenta a Jellyfin: así sigues por el mismo punto otro día, aquí, en el ordenador o en
la app de Jellyfin. Para recibir esa respuesta hace falta engancharse a la actividad de
Flutter (Flet no lo ofrece): se hace con Pyjnius y reflexión de Java, y si un día falla,
se cae a lo que VLC recuerda por su cuenta (VLC guarda el punto de lo que reproduce).

Mientras VLC está delante, Android no deja a Kinora ver qué pasa dentro: aquí no se puede
bajar la calidad a mitad de película como en el ordenador. Por eso la calidad se elige al
empezar con margen de sobra, y se pide a VLC más colchón de carga.
"""
import json
import os
import threading
import time
from pathlib import Path

import jellyfin

PAQUETE_VLC = "org.videolan.vlc"
CODIGO = 4721                       # el número con el que se reconoce la respuesta de VLC
RUTA_ULTIMO = Path("datos") / "jellyfin_ultimo.json"

_vivos = []                         # objetos de Java creados desde Python: que no se borren
_estado = {"oyente": None, "error": None, "pendiente": None, "al_volver": None}


def disponible():
    """¿Estamos en Android con Pyjnius?"""
    if not os.environ.get("MAIN_ACTIVITY_HOST_CLASS_NAME"):
        return False
    try:
        import jnius  # noqa: F401
        return True
    except Exception:
        return False


def _actividad():
    from jnius import autoclass
    return autoclass(os.environ["MAIN_ACTIVITY_HOST_CLASS_NAME"]).mActivity


# ---------- recibir la respuesta de VLC (hasta dónde llegaste) ----------

def preparar_oyente():
    """Se engancha a la actividad de Flutter para recibir el resultado de VLC. Se llama al
    arrancar la app; devuelve True si ha quedado listo (se apunta en el registro)."""
    if _estado["oyente"] is not None:
        return _estado["oyente"]
    try:
        from jnius import PythonJavaClass, autoclass, cast, java_method

        class Oyente(PythonJavaClass):
            __javainterfaces__ = ["io/flutter/plugin/common/PluginRegistry$ActivityResultListener"]
            __javacontext__ = "app"

            @java_method("(IILandroid/content/Intent;)Z")
            def onActivityResult(self, codigo, resultado, datos):
                if codigo != CODIGO:
                    return False
                posicion = duracion = -1
                try:
                    if datos is not None:
                        posicion = datos.getLongExtra("extra_position", -1)
                        duracion = datos.getLongExtra("extra_duration", -1)
                except Exception as error:
                    print("vlc resultado:", repr(error))
                threading.Thread(target=_al_volver_de_vlc, daemon=True,
                                 args=(resultado, posicion, duracion)).start()
                return True

        oyente = Oyente()

        class Enchufe(PythonJavaClass):
            __javainterfaces__ = [
                "io/flutter/embedding/engine/plugins/FlutterPlugin",
                "io/flutter/embedding/engine/plugins/activity/ActivityAware"]
            __javacontext__ = "app"

            @java_method("(Lio/flutter/embedding/engine/plugins/FlutterPlugin$FlutterPluginBinding;)V")
            def onAttachedToEngine(self, enlace):
                pass

            @java_method("(Lio/flutter/embedding/engine/plugins/FlutterPlugin$FlutterPluginBinding;)V")
            def onDetachedFromEngine(self, enlace):
                pass

            @java_method("(Lio/flutter/embedding/engine/plugins/activity/ActivityPluginBinding;)V")
            def onAttachedToActivity(self, enlace):
                enlace.addActivityResultListener(oyente)

            @java_method("(Lio/flutter/embedding/engine/plugins/activity/ActivityPluginBinding;)V")
            def onReattachedToActivityForConfigChanges(self, enlace):
                enlace.addActivityResultListener(oyente)

            @java_method("()V")
            def onDetachedFromActivity(self):
                pass

            @java_method("()V")
            def onDetachedFromActivityForConfigChanges(self):
                pass

        enchufe = Enchufe()
        _vivos.extend([oyente, enchufe])

        # getFlutterEngine() es «protected» en FlutterActivity: se abre con reflexión
        Clase = autoclass("java.lang.Class")
        clase_flutter = Clase.forName("io.flutter.embedding.android.FlutterActivity")
        metodo = clase_flutter.getDeclaredMethod("getFlutterEngine", [])
        metodo.setAccessible(True)
        motor = metodo.invoke(_actividad(), [])
        if motor is None:
            raise RuntimeError("sin motor de Flutter")
        motor = cast("io.flutter.embedding.engine.FlutterEngine", motor)
        motor.getPlugins().add(enchufe)
        _estado["oyente"] = True
        print("vlc_android: oyente de resultados listo", flush=True)
    except Exception as error:
        _estado["oyente"] = False
        _estado["error"] = repr(error)
        print("vlc_android: sin oyente de resultados:", repr(error), flush=True)
    return _estado["oyente"]


def _al_volver_de_vlc(resultado, posicion, duracion):
    pendiente, _estado["pendiente"] = _estado["pendiente"], None
    if not pendiente:
        return
    rep, conexion, al_terminar = pendiente["rep"], pendiente["conexion"], pendiente["al_terminar"]
    vista = False
    if posicion is not None and posicion >= 0:
        try:
            vista = conexion.terminado(rep, posicion, duracion if duracion > 0 else None)
        except Exception as error:
            print("vlc terminado:", repr(error))
        _apuntar_ultimo(rep["item_id"], 0 if vista else posicion)
    if al_terminar:
        al_terminar(vista, posicion, rep, resultado)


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


def ver(sitio, avisar, al_terminar=None):
    """Prepara y abre VLC. sitio: {"servidor": ..., "item": id} (jellyfin.donde_esta).
    al_terminar(vista, posicion_ms, rep, resultado) al volver de VLC, si llega respuesta.
    Lanza SinVLC si VLC no está instalado."""
    from jnius import autoclass

    conexion = jellyfin.Conexion(sitio["servidor"])
    avisar("Midiendo tu conexión y preparando la película...")
    rep = conexion.preparar(sitio["item"])
    posicion = rep["posicion_ms"]
    if posicion and rep["duracion_ms"] and posicion >= rep["duracion_ms"] * 0.95:
        posicion = 0
    if not _estado["oyente"]:
        # Sin respuesta de VLC, Jellyfin no se entera de dónde lo dejaste aquí: si su punto
        # es el mismo que se mandó la última vez, el bueno es el que recuerda VLC (no se le
        # pasa ninguno y VLC sigue por el suyo)
        if _leer_ultimo().get(rep["item_id"]) == posicion:
            posicion = None
    rep["posicion_lanzada"] = posicion

    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    Bundle = autoclass("android.os.Bundle")
    intent = Intent(Intent.ACTION_VIEW)
    intent.setPackage(PAQUETE_VLC)
    intent.setDataAndType(Uri.parse(rep["url"]), "video/*")
    extras = Bundle()
    extras.putString("title", rep["titulo"])
    if posicion:
        extras.putLong("position", int(posicion))
    if rep.get("duracion_ms"):
        extras.putLong("extra_duration", int(rep["duracion_ms"]))
    if rep["subtitulos"]:
        extras.putString("subtitles_location", rep["subtitulos"][0]["url"])
    intent.putExtras(extras)

    _estado["pendiente"] = {"rep": rep, "conexion": conexion, "al_terminar": al_terminar,
                            "hora": time.time()}
    try:
        actividad = _actividad()
        if _estado["oyente"]:
            actividad.startActivityForResult(intent, CODIGO)
        else:
            actividad.startActivity(intent)
    except Exception as error:
        _estado["pendiente"] = None
        if "ActivityNotFound" in repr(error):
            raise SinVLC()
        raise
    conexion.empezado(rep)
    if posicion is not None:
        _apuntar_ultimo(rep["item_id"], posicion)
    return rep


def abrir_tienda_vlc(abrir_url):
    abrir_url(f"market://details?id={PAQUETE_VLC}")
