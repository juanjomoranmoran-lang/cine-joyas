"""
Cine Joyas: el gestor de descargas en segundo plano.

La ventana no descarga nada por sí misma: lanza gestor_descargas.py como proceso aparte
(que sigue aunque se cierre la ventana) y lee lo que va escribiendo en
datos/salida_gestor.txt. Para hablar con él usa el puerto del cerrojo del gestor:
«hola» (¿estás en marcha?), «ahora» (empieza ya la siguiente revisión) y «parar».

También crea o quita el acceso de la carpeta Inicio de Windows que arranca el gestor,
sin ventana, al encender el equipo.
"""
import os
import socket
import subprocess
from pathlib import Path

import config

PUERTO = 47231                       # el mismo que PUERTO_CERROJO del gestor
SALIDA = config.CARPETA_APP / "datos" / "salida_gestor.txt"
NOMBRE_INICIO = "Cine Joyas (actualizar).vbs"   # se mantiene el nombre de antes: es el que
                                                 # ya tienen en Inicio quienes lo activaron


def orden(texto, espera=2.0):
    """Manda una orden al gestor. Devuelve True si hay un gestor que la ha recibido."""
    try:
        with socket.create_connection(("127.0.0.1", PUERTO), timeout=espera) as s:
            s.settimeout(espera)
            s.sendall(texto.encode("ascii") + b"\n")
            return s.recv(8).startswith(b"si")
    except OSError:
        return False


def forzar_cierre():
    """Último recurso si el gestor no atiende a «parar»: lo cierra por su PID."""
    ruta = config.CARPETA_APP / "datos" / "gestor.pid"
    try:
        pid = int(ruta.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.kill(pid, 15)
    except OSError:
        return False
    return True


def en_marcha():
    return orden("hola")


def automatico():
    """¿Mantener los datos al día solo (gestor en modo continuo)? Sí, salvo que se quite."""
    return config.leer("actualizar_solo", "si") != "no"


def lanzar(continuo=True):
    """Arranca el gestor como proceso independiente de la ventana. Devuelve el Popen."""
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text("", encoding="utf-8")
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8", "CINE_JOYAS_SALIDA": str(SALIDA)}
    orden_ = config.comando("gestor_descargas",
                            *(["continuo", "con_ventana"] if continuo else []))
    comun = dict(cwd=config.CARPETA_APP, env=entorno, stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name != "nt":
        return subprocess.Popen(orden_, start_new_session=True, **comun)
    base = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        # Fuera del «trabajo» de la ventana, para que no se cierre con ella
        return subprocess.Popen(orden_, creationflags=base | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                                **comun)
    except OSError:
        return subprocess.Popen(orden_, creationflags=base, **comun)


# ---------- arrancar con Windows ----------

def carpeta_inicio():
    appdata = os.environ.get("APPDATA")
    if os.name != "nt" or not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def con_windows():
    carpeta = carpeta_inicio()
    return bool(carpeta and (carpeta / NOMBRE_INICIO).exists())


def poner_con_windows(activar):
    """Crea o borra el guion que arranca el gestor, oculto, al iniciar sesión en Windows."""
    carpeta = carpeta_inicio()
    if not carpeta:
        raise OSError("Solo disponible en Windows.")
    archivo = carpeta / NOMBRE_INICIO
    if not activar:
        archivo.unlink(missing_ok=True)
        return
    linea = " ".join(f'""{parte}""' if " " in parte or "\\" in parte else parte
                     for parte in config.comando("gestor_descargas", "continuo", "oculto"))
    texto = ("' Kinora: mantiene tus recomendaciones al día al encender el equipo.\r\n"
             "' Para quitarlo, desactívalo en Ajustes (o borra este archivo).\r\n"
             'Set sh = CreateObject("WScript.Shell")\r\n'
             f'sh.CurrentDirectory = "{config.CARPETA_APP}"\r\n'
             f'sh.Run "{linea}", 0, False\r\n')
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo.write_text(texto, encoding="utf-16")    # con BOM: admite tildes en la ruta
