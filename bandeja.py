"""
Cine Joyas: icono junto al reloj de Windows mientras se actualiza en segundo plano.

Lo pone el gestor (gestor_descargas.py en modo continuo) cuando no hay ninguna ventana de
Cine Joyas abierta: al cerrar la ventana eligiendo «Seguir en segundo plano» o al
arrancar con Windows. Desde su menú se puede volver a abrir la aplicación, pedir una
revisión o detenerlo del todo. Si pystray no está instalado, no hace nada.
"""
import subprocess
import sys
import threading

import config

try:
    import pystray
    from PIL import Image
except Exception:            # sin pystray o sin Pillow: el gestor funciona igual, sin icono
    pystray = None

_icono = None
_titulo = "Cine Joyas · actualizando en segundo plano"


def _imagen():
    for nombre in ("icono.ico", "icono.png"):
        ruta = config.CARPETA_APP / nombre
        if ruta.exists():
            try:
                return Image.open(ruta)
            except OSError:
                pass
    return Image.new("RGB", (64, 64), "#1f3a5f")


def abrir_aplicacion():
    """Abre la ventana de Cine Joyas (el propio ejecutable, o cine_joyas.py con Python)."""
    if config.CONGELADA:
        orden = [sys.executable]
    else:
        orden = [sys.executable, str(config.CARPETA_APP / "cine_joyas.py")]
    subprocess.Popen(orden, cwd=config.CARPETA_APP, close_fds=True)


def iniciar(al_revisar, al_detener, visible=True):
    """Crea el icono (en su propio hilo). al_revisar y al_detener son funciones del gestor."""
    global _icono
    if pystray is None or _icono is not None:
        return

    def detener(icono, _):
        icono.visible = False
        al_detener()

    menu = pystray.Menu(
        pystray.MenuItem("Abrir Cine Joyas", lambda i, _: abrir_aplicacion(), default=True),
        pystray.MenuItem("Revisar ahora", lambda i, _: al_revisar()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Detener y cerrar del todo", detener),
    )
    _icono = pystray.Icon("cine_joyas", _imagen(), _titulo, menu)

    def arrancar(icono):
        icono.visible = visible
    threading.Thread(target=_icono.run, kwargs={"setup": arrancar}, daemon=True).start()


def mostrar(si):
    """Con la ventana abierta el icono sobra: la propia ventana enseña el progreso."""
    if _icono is not None:
        try:
            _icono.visible = si
        except Exception:
            pass


def titulo(texto):
    """Lo que se lee al pasar el ratón por el icono (Windows lo corta a 127 caracteres)."""
    global _titulo
    _titulo = f"Cine Joyas · {texto}"[:120]
    if _icono is not None:
        try:
            _icono.title = _titulo
        except Exception:
            pass


def quitar():
    if _icono is not None:
        try:
            _icono.visible = False
            _icono.stop()
        except Exception:
            pass
