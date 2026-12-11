"""
Cine Joyas: «Conectar con FilmAffinity».

Abre una ventanita de navegador (el motor Edge WebView2 que ya trae Windows) con la página
normal de FilmAffinity. Si no hay sesión, la persona inicia sesión ella misma, como en
cualquier navegador: el captcha lo pasa ella y la aplicación nunca ve la contraseña.
En cuanto se ve la página «Tus Almas Gemelas», se lee de ahí quién eres y tus almas
gemelas con su afinidad, se guarda el resultado y la ventanita se cierra sola.

La sesión queda guardada en datos/navegador (como en un navegador con «Recuérdame»), así
que la próxima vez no hace falta volver a iniciar sesión.

Uso (lo lanza la ventana):  python conectar_fa.py RESULTADO.json
El archivo de resultado contiene {"usuario", "nombre", "almas"} o {"error"}.
Si la persona cierra la ventanita sin terminar, no se escribe nada.
"""
import json
import sys
import threading
import time
from pathlib import Path

import config

CARPETA_NAVEGADOR = Path("datos") / "navegador"


def es_login(url):
    return "login.php" in (url or "")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    salida = Path(sys.argv[1])

    config.argumentos_navegador()
    import webview

    hecho = threading.Event()

    def terminar(datos):
        if hecho.is_set():
            return
        hecho.set()
        salida.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        ventana.destroy()

    def al_cargar():
        if hecho.is_set():
            return
        url = ventana.get_current_url() or ""
        if es_login(url) or "filmaffinity.com" not in url:
            return                              # está iniciando sesión: esperamos
        if "soulmates.php" not in url:
            ventana.load_url(config.URL_ALMAS)  # ya ha entrado: a sus almas gemelas
            return
        html = ventana.evaluate_js("document.documentElement.outerHTML") or ""
        leido = config.leer_pagina_almas(html)
        if leido:
            usuario, nombre, almas = leido
            terminar({"usuario": usuario, "nombre": nombre, "almas": almas})
        elif 'id="login-form"' in html:
            return                              # FilmAffinity le pide iniciar sesión
        else:
            terminar({"error": "He entrado en FilmAffinity, pero no reconozco la página de "
                               "almas gemelas. Prueba con «Otras formas de empezar»."})

    CARPETA_NAVEGADOR.mkdir(parents=True, exist_ok=True)
    # Empieza por las almas gemelas: si la sesión sigue abierta, va directo; si no,
    # FilmAffinity muestra su inicio de sesión y, al entrar, se vuelve a ellas.
    ventana = webview.create_window(
        "Conectar con FilmAffinity", config.URL_ALMAS,
        width=520, height=760, focus=True)
    # Sin «on_top»: cambiarlo luego desde otro hilo dejaba la ventanita «No responde»
    ventana.events.loaded += al_cargar
    webview.start(private_mode=False, storage_path=str(CARPETA_NAVEGADOR.resolve()))


if __name__ == "__main__":
    main()
