"""
Tu sesión de FilmAffinity dentro del móvil (Android), sin ordenador.

Lo que en el PC hace votar_fa.py con su ventanita de navegador lo hace aquí un WebView
(flet-webview): tú entras en FilmAffinity en su propia página (la contraseña y la
verificación de Cloudflare las pones tú; Kinora no las ve) y, con esa sesión, Kinora:
  - lee tus almas gemelas (soulmates.php), para encontrar las nuevas;
  - lee tus amigos (myfriends.php y sus grupos);
  - pasa a FilmAffinity los votos que pones en el móvil (y quita los que quitas),
    eligiendo la nota en el desplegable «Tu voto» como lo harías tú, de uno en uno.
Todo a ritmo de persona, con una pausa entre página y página.

El WebView no devuelve el resultado de un JavaScript: aquí el resultado viaja en el
título de la página (document.title), que sí se puede leer.

Uso (desde movil.py, siempre fuera del hilo de la interfaz):
    pagina = Pagina(page, webview)          # webview: flet_webview.WebView ya en pantalla
    pagina.cargar(url); pagina.js("1 + 1")
    hay_sesion(pagina), leer_almas(pagina), leer_amigos(pagina), votar(pagina, pid, nota)
"""
import json
import threading
import time

import config
from votar_fa import (JS_ABRIR, JS_ELEGIR, JS_ELEGIR_OTRA, JS_NOTA, JS_NOTA_GUARDADA,
                      JS_RECORDAR, JS_SESION, JS_SIN_AVISOS, JS_VALOR, PAUSA_ENTRE_VOTOS,
                      URL_ENTRAR)

URL_INICIO = "https://www.filmaffinity.com/es/main.html"
DIAS_ALMAS = 7               # las almas gemelas se vuelven a leer pasada una semana
CLAVE_ALMAS_LEIDAS = "almas_leidas_movil"


class SinRespuesta(Exception):
    """La página de FilmAffinity no contesta a tiempo."""


def disponible():
    """¿Hay WebView en este dispositivo? (Solo en el móvil; en el ordenador, votar_fa.)"""
    try:
        import flet_webview  # noqa: F401
    except Exception:
        return False
    import os
    return bool(os.environ.get("FLET_APP_STORAGE_DATA"))


def crear_webview(**opciones):
    import flet_webview as fwv
    return fwv.WebView(url="about:blank", **opciones)


class Pagina:
    """Un WebView manejado desde un hilo: cargar una dirección y ejecutar JavaScript."""

    def __init__(self, page, webview):
        self.page = page
        self.webview = webview
        self.cargada = threading.Event()
        self.url = None
        self._turno = 0
        self._cerrojo = threading.Lock()
        anterior = webview.on_page_ended

        def al_terminar(e):
            self.url = getattr(e, "data", None) or self.url
            self.cargada.set()
            if anterior:
                anterior(e)
        webview.on_page_ended = al_terminar

    def _llamar(self, metodo, *args, plazo=20):
        return self.page.run_task(metodo, *args).result(plazo)

    def cargar(self, url, plazo=40):
        """Abre la dirección y espera a que termine de cargar (True) o al plazo (False)."""
        self.cargada.clear()
        self._llamar(self.webview.load_request, url)
        return self.cargada.wait(plazo)

    def url_actual(self):
        try:
            return self._llamar(self.webview.get_current_url) or ""
        except Exception:
            return self.url or ""

    def js(self, codigo, plazo=20):
        """Ejecuta una expresión de JavaScript y devuelve su valor (lo que quepa en JSON)."""
        with self._cerrojo:
            self._turno += 1
            marca = f"KJS{self._turno}:"
            envoltorio = ("(function(){var r; try { r = (%s); } catch (e) { r = null; } "
                          "try { r = JSON.stringify(r === undefined ? null : r); } "
                          "catch (e) { r = 'null'; } document.title = %s + r; })()"
                          % (codigo, json.dumps(marca)))
            self._llamar(self.webview.run_javascript, envoltorio)
            fin = time.time() + plazo
            while time.time() < fin:
                titulo = self._llamar(self.webview.get_title) or ""
                if titulo.startswith(marca):
                    try:
                        return json.loads(titulo[len(marca):])
                    except ValueError:
                        return None
                time.sleep(0.3)
            raise SinRespuesta("la página de FilmAffinity no contesta")

    def esperar(self, codigo, valores, plazo):
        """Repite el JavaScript hasta que dé uno de esos valores; devuelve el último."""
        fin = time.time() + plazo
        valor = None
        while time.time() < fin:
            valor = self.js(codigo, 10)
            if str(valor) in valores:
                return valor
            time.sleep(0.8)
        return valor

    def html(self):
        return self.js("document.documentElement.outerHTML", 40) or ""


# ---------- entrar ----------

def entrando(pagina):
    """En la página de entrar: deja marcado «recordarme» si lo hay. Devuelve True si ya
    hay sesión."""
    url = pagina.url_actual()
    try:
        if pagina.js(JS_SESION, 10):
            return True
        if "login" in url:
            pagina.js(JS_RECORDAR, 10)
    except SinRespuesta:
        pass
    return False


def hay_sesion(pagina):
    try:
        pagina.cargar(URL_INICIO, 40)
        time.sleep(1)
        return bool(pagina.js(JS_SESION, 15))
    except Exception as error:
        print("fa_movil, sesión:", repr(error))
        return False


# ---------- almas gemelas ----------

def toca_leer_almas():
    from datetime import date, timedelta
    hecha = config.leer(CLAVE_ALMAS_LEIDAS)
    return not hecha or hecha <= (date.today() - timedelta(days=DIAS_ALMAS)).isoformat()


def leer_almas(pagina, plazo=90):
    """Lee tus almas gemelas con la sesión y las guarda. Devuelve cuántas son nuevas, o
    None si no se ha podido (sin sesión o sin respuesta)."""
    from datetime import date
    pagina.cargar(config.URL_ALMAS, 60)      # esta página tarda: calcula tus almas
    fin = time.time() + plazo
    while time.time() < fin:
        try:
            html = pagina.html()
        except SinRespuesta:
            continue
        leido = config.leer_pagina_almas(html)
        if leido:
            usuario, _, almas = leido
            if not config.mi_usuario():
                config.guardar("usuario_fa", usuario)
            nuevas = config.guardar_almas(almas)
            config.guardar(CLAVE_ALMAS_LEIDAS, date.today().isoformat())
            print(f"fa_movil: {len(almas)} almas gemelas ({nuevas} nuevas)")
            return nuevas
        if 'id="login-form"' in html:
            return None
        time.sleep(2)
    return None


# ---------- amigos ----------

JS_GRUPOS = ("Array.prototype.map.call(document.querySelectorAll('a[href*=\"myfriends2\"]'), "
             "function(a){ var i = a.querySelector('input[name=\"hd-group-id\"]'), "
             "n = a.querySelector('.g-name'), b = a.querySelector('.badge'); "
             "return [i ? i.value : '', n ? n.textContent.trim() : '', "
             "b ? b.textContent.trim() : '0']; })")


def leer_amigos(pagina):
    """Lee «Mis amigos» (y sus grupos) con la sesión y lo guarda (amigos.aplicar_lectura).
    Devuelve lo que devuelve aplicar_lectura."""
    import amigos
    yo = config.mi_usuario()

    def anadir(lista, html, grupo=None):
        ya = {a[0] for a in lista}
        lista += [(u, n, k, g or grupo) for u, n, k, g in amigos.leer_pagina_amigos(html, yo)
                  if u not in ya]

    try:
        pagina.cargar(amigos.URL_AMIGOS, 40)
        time.sleep(2)
        if not pagina.js(JS_SESION, 15):
            return amigos.aplicar_lectura({"sin_sesion": True})
        html = pagina.html()
        lista = []
        anadir(lista, html)
        grupos = pagina.js(JS_GRUPOS, 15) or []
        for i, (gid, gnombre, cuantos) in enumerate(grupos):
            if not gid or cuantos in ("", "0"):
                continue
            time.sleep(PAUSA_ENTRE_VOTOS)
            if i:
                pagina.cargar(amigos.URL_AMIGOS, 40)
                time.sleep(2)
            pagina.cargada.clear()
            pagina.js("document.querySelectorAll('a[href*=\"myfriends2\"]')[%d].click(), 1"
                      % i, 10)
            pagina.cargada.wait(40)
            time.sleep(2)
            otra = pagina.html()
            anadir(lista, otra, gnombre)
            for url in amigos.paginas_amigos(otra)[:10]:
                time.sleep(PAUSA_ENTRE_VOTOS)
                pagina.cargar(url, 40)
                anadir(lista, pagina.html(), gnombre)
        for url in amigos.paginas_amigos(html)[:10]:
            time.sleep(PAUSA_ENTRE_VOTOS)
            pagina.cargar(url, 40)
            anadir(lista, pagina.html())
        print(f"fa_movil: {len(lista)} amigos")
        return amigos.aplicar_lectura({"lista": lista})
    except SinRespuesta:
        return amigos.aplicar_lectura({"error": "la página de FilmAffinity no contesta"})
    except Exception as error:
        return amigos.aplicar_lectura({"error": str(error)})


# ---------- votar ----------

def votar(pagina, pid, nota):
    """Pone tu nota (1-10) en FilmAffinity, o la quita (nota -1). Devuelve "ok", "sin
    sesión" o un texto con el problema."""
    url = f"https://www.filmaffinity.com/es/film{pid}.html"
    if not pagina.cargar(url, 40):
        return "la ficha de FilmAffinity no ha cargado"
    estado = None
    fin = time.time() + 25
    while time.time() < fin:            # las notas del desplegable llegan después
        estado = pagina.js(JS_ABRIR, 10)
        if estado in ("abierto", "sin-desplegable", "login"):
            break
        time.sleep(1)
    if estado == "login":
        return "sin sesión"
    if estado not in ("abierto", "sin-desplegable"):
        return "no encuentro dónde votar en la ficha"
    time.sleep(0.8)
    if nota < 0:
        if str(pagina.js(JS_VALOR)) == "-1":
            return "ok"
        pagina.js(JS_SIN_AVISOS)
        if pagina.js(JS_ELEGIR % -1) == "sin-nota":
            return "FilmAffinity no ofrece quitar la nota"
        pagina.esperar(JS_VALOR, ("-1",), 6)
        time.sleep(1.5)
        pagina.cargar(url, 25)
        guardada = pagina.esperar(JS_NOTA_GUARDADA, ("-1",), 15)
        return "ok" if str(guardada) == "-1" else "FilmAffinity no ha quitado la nota"
    if pagina.js(JS_ELEGIR % nota) == "sin-nota":
        return "FilmAffinity no ofrece esa nota"
    if str(pagina.esperar(JS_NOTA, (str(nota),), 6)) == str(nota):
        return "ok"
    pagina.js(JS_ELEGIR_OTRA % nota)
    if str(pagina.esperar(JS_NOTA, (str(nota),), 6)) == str(nota):
        return "ok"
    pagina.cargar(url, 25)
    guardada = pagina.esperar(JS_NOTA_GUARDADA, (str(nota),), 15)
    if str(guardada) == str(nota):
        return "ok"
    return "FilmAffinity no ha guardado el voto"


def pasar_votos(pagina, rec, candado, avisar=print):
    """Pasa a FilmAffinity los votos pendientes del recomendador (rec.votos_pendientes_fa).
    Devuelve (hechos, fallos)."""
    with candado:
        pendientes = rec.votos_pendientes_fa()
    hechos, fallos = 0, []
    for i, p in enumerate(pendientes):
        if i:
            time.sleep(PAUSA_ENTRE_VOTOS)
        nota = -1 if p.get("quitar") else p["para_fa"]
        avisar(("Quitando tu nota en FilmAffinity: " if nota < 0 else
                "Votando en FilmAffinity: ") + p["titulo"])
        try:
            r = votar(pagina, p["id"], nota)
        except SinRespuesta as error:
            r = str(error)
        if r == "ok":
            with candado:
                (rec.quitado_en_fa(p["id"]) if nota < 0 else rec.voto_en_fa(p["id"], nota))
            hechos += 1
        else:
            fallos.append((p["titulo"], r))
            if r == "sin sesión":
                break
    return hechos, fallos
