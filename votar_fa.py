"""
Cine Joyas: pasa a FilmAffinity los votos que pones en la aplicación.

Usa la misma ventanita de navegador que «Conectar con FilmAffinity» (motor Edge WebView2,
con tu sesión guardada en datos/navegador), sin mostrarla: abre la ficha de la película,
elige tu nota en el desplegable «Tu voto» igual que lo harías tú con el ratón y vuelve a
cargar la ficha para comprobar que FilmAffinity la ha guardado. Si la sesión ha caducado,
la ventanita aparece para que inicies sesión tú (el captcha lo pasas tú, como siempre).

Un voto cada vez, con una pausa entre uno y otro: es lo que haría una persona.

Uso (lo lanza la ventana):  python votar_fa.py VOTOS.json RESULTADO.json [PID_VENTANA]
VOTOS.json: {"turno": 1, "votos": [{"id": 808270, "nota": 8}, ...]}  (o solo la lista)
RESULTADO.json: {"turno": 1, "fin": true, "votos": {"808270": "ok" | "problema", ...}}

Con PID_VENTANA se queda abierto (oculto) mientras la ventana de Cine Joyas siga abierta y
atiende los votos nuevos que le lleguen en VOTOS.json. Así la sesión de FilmAffinity dura
lo que dura la aplicación y no hay que volver a entrar en cada voto.
"""
import json
import os
import sys
import threading
import time
from pathlib import Path

import config

CARPETA_NAVEGADOR = Path("datos") / "navegador"


class Colgada(Exception):
    """La página de FilmAffinity no contesta."""

PAUSA_ENTRE_VOTOS = 6         # segundos
ESPERA_LOGIN = 300            # tiempo para iniciar sesión si hace falta

# Abre el desplegable «Tu voto» (bootstrap-select) si las notas ya están cargadas
JS_ABRIR = """
(function(){
  var sel = document.querySelector('.rate-movie-box select.rating-select');
  if (!sel) return document.getElementById('login-form') ? 'login' : 'sin-voto';
  if (sel.options.length < 10) return 'cargando';
  var t = sel.closest('.rate-movie-box').querySelector('.dropdown-toggle');
  if (t) { t.click(); return 'abierto'; }
  return 'sin-desplegable';
})()
"""
# Para el registro: cómo es el desplegable (opciones y elementos de la lista)
JS_DIAG = """
(function(){
  var sel = document.querySelector('.rate-movie-box select.rating-select');
  if (!sel) return 'sin desplegable';
  var box = sel.closest('.rate-movie-box');
  var ops = Array.prototype.map.call(sel.options, function(o){ return o.value; }).join(',');
  var lis = box.querySelectorAll('.dropdown-menu li').length;
  return 'opciones [' + ops + '], elegida ' + sel.value + ', ' + lis + ' en la lista, ' +
         'data-user-rating ' + box.getAttribute('data-user-rating');
})()
"""
# Otra forma de elegir la nota (por si pulsar en la lista no ha bastado, p. ej. al cambiar
# un voto que ya existía): por la propia API del desplegable
JS_ELEGIR_OTRA = """
(function(n){
  var sel = document.querySelector('.rate-movie-box select.rating-select');
  if (!sel || !window.jQuery) return 'sin-jquery';
  var $s = jQuery(sel), antes = $s.val(), idx = -1;
  for (var i = 0; i < sel.options.length; i++) if (sel.options[i].value == String(n)) idx = i;
  if (idx < 0) return 'sin-nota';
  if ($s.selectpicker) { $s.selectpicker('val', String(n)); }
  else { $s.val(String(n)); }
  $s.trigger('changed.bs.select', [idx, true, antes]);
  $s.trigger('change');
  return 'api';
})(%d)
"""
# Pulsa la nota (la misma posición que la opción con ese valor)
JS_ELEGIR = """
(function(n){
  var sel = document.querySelector('.rate-movie-box select.rating-select');
  var idx = -1;
  for (var i = 0; i < sel.options.length; i++) if (sel.options[i].value == String(n)) idx = i;
  if (idx < 0) return 'sin-nota';
  var lis = sel.closest('.rate-movie-box').querySelectorAll('.dropdown-menu li');
  if (lis.length === sel.options.length) {
    var a = lis[idx].querySelector('a') || lis[idx];
    a.click();
    return 'pulsado';
  }
  if (window.jQuery) { jQuery(sel).val(String(n)).trigger('change'); return 'cambiado'; }
  sel.value = String(n);
  sel.dispatchEvent(new Event('change', {bubbles: true}));
  return 'cambiado';
})(%d)
"""
# ¿Hay sesión? Con sesión, FilmAffinity enseña el enlace de cerrar sesión
JS_SESION = "!!document.querySelector('a[href*=\"logout.php\"]')"
# Para el registro, si con sesión no aparece el desplegable
JS_CAJA = """
(function(){
  var b = document.querySelector('.rate-movie-box, .rate-movie, [class*="rating"]');
  return b ? b.outerHTML.slice(0, 400) : document.title;
})()
"""
# Página de entrar (antes era la de almas gemelas, que es muy pesada: calcula tus almas
# al abrirla y dejaba la ventanita «sin responder»)
URL_ENTRAR = "https://www.filmaffinity.com/es/login.php"
# Tras recargar: la nota que FilmAffinity tiene guardada. En el HTML viene siempre
# data-user-rating="-1"; la de verdad la pone su JavaScript al cargar el desplegable
JS_NOTA_GUARDADA = """
(function(){
  var b = document.querySelector('.rate-movie-box');
  if (!b) return null;
  var r = b.getAttribute('data-user-rating');
  if (r && r !== '-1') return r;
  var sel = b.querySelector('select.rating-select');
  if (!sel || sel.options.length < 10) return null;      // aún «Cargando...»
  return sel.value;
})()
"""
# La nota elegida ahora mismo en el desplegable («-1» = sin votar)
JS_VALOR = """
(function(){
  var sel = document.querySelector('.rate-movie-box select.rating-select');
  return sel ? sel.value : null;
})()
"""
# Si FilmAffinity pidiera confirmar al quitar la nota, en una ventanita oculta el aviso
# la dejaría parada: se contesta que sí (quitarla es justo lo que has pedido)
JS_SIN_AVISOS = "window.confirm = function(){ return true; }; window.alert = function(){}; 1"
JS_NOTA = """
(function(){
  var b = document.querySelector('.rate-movie-box');
  return b ? b.getAttribute('data-user-rating') : null;
})()
"""


# Lo que se ve en la ventanita mientras llega FilmAffinity: así aparece al momento, sin
# esperar a que cargue la página (que en un equipo modesto puede tardar varios segundos)
HTML_CARGANDO = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{height:100%;margin:0;background:#0B0B0C;font-family:'Outfit','Segoe UI',sans-serif}
.c{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center}
.t{color:#F4F1EA;font-size:20px;font-weight:600;margin-bottom:8px}
.s{color:#A29D94;font-size:14px;max-width:360px;text-align:center;line-height:1.4}
.r{width:28px;height:28px;border:3px solid #26262C;border-top-color:#FFAA1F;border-radius:50%;
   animation:g 1s linear infinite;margin-bottom:18px}
@keyframes g{to{transform:rotate(360deg)}}
</style></head><body><div class="c"><div class="r"></div>
<div class="t">Cargando FilmAffinity...</div>
<div class="s">{texto}</div></div></body></html>"""
TEXTO_ENTRAR = ("En un momento verás el inicio de sesión de FilmAffinity. "
                "Kinora no ve tu contraseña.")


def ventana_propia():
    """La ventanita de este proceso (Windows), buscada con la API de Windows y no con
    pywebview: tocar la ventana desde este hilo a través de pywebview la dejaba colgada."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    encontrada = []
    yo = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def mirar(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == yo and user32.IsWindowVisible(hwnd) and \
                user32.GetWindowTextLengthW(hwnd) > 0:
            encontrada.append(hwnd)
            return False
        return True
    user32.EnumWindows(mirar, 0)
    return encontrada[0] if encontrada else None


def al_frente():
    """Pone la ventanita delante de todo, una vez (no «siempre encima»). Windows no deja
    que un programa en segundo plano se ponga delante sin más: la ventana de Cine Joyas
    le da permiso (AllowSetForegroundWindow) justo antes de pedirlo y, si aun así no
    basta, se une un instante a la entrada de la ventana que está delante."""
    if os.name != "nt":
        return False
    import ctypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = None
    for _ in range(20):                     # show() tarda un poco en hacerla visible
        hwnd = ventana_propia()
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return False
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)      # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() != hwnd:
            delante = user32.GetForegroundWindow()
            hilo_delante = user32.GetWindowThreadProcessId(delante, None) if delante else 0
            mio = kernel32.GetCurrentThreadId()
            unido = bool(hilo_delante) and hilo_delante != mio and \
                user32.AttachThreadInput(mio, hilo_delante, True)
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                if unido:
                    user32.AttachThreadInput(mio, hilo_delante, False)
        if user32.GetForegroundWindow() == hwnd:
            return True
        # Último recurso: que parpadee en la barra de tareas para que se vea
        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p),
                        ("dwFlags", ctypes.c_uint), ("uCount", ctypes.c_uint),
                        ("dwTimeout", ctypes.c_uint)]
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 3 | 12, 5, 0)
        user32.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass
    return False


ESPERA_SIN_TRABAJO = 4 * 3600  # en modo servicio, se cierra tras 4 horas sin votos
# Si la página de inicio de sesión tiene «recordarme», se deja marcado
JS_RECORDAR = """
(function(){
  // Solo una vez por página y solo en el formulario que pide la contraseña: antes miraba
  // todas las casillas (también las de cookies) y podía dejar la página colgada
  if (window.__cjRecordar) return 0;
  var clave = document.querySelector('input[type=password]');
  var form = clave && clave.form;
  if (!form) return 0;
  window.__cjRecordar = true;
  var n = 0;
  form.querySelectorAll('input[type=checkbox]').forEach(function(c){
    var lab = (c.id && document.querySelector('label[for="' + c.id + '"]')) || c.closest('label');
    var t = ((c.name || '') + ' ' + (c.id || '') + ' ' + (lab ? lab.textContent : '')).toLowerCase();
    if (/remember|recorda|mantener|keep/.test(t) && !c.checked) { c.click(); n++; }
  });
  return n;
})()
"""


def proceso_vivo(pid):
    """¿Sigue abierta la ventana de Cine Joyas? (En Windows, os.kill(pid, 0) no sirve.)"""
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        manejador = kernel32.OpenProcess(0x1000, False, pid)   # QUERY_LIMITED_INFORMATION
        if not manejador:
            return False
        codigo = ctypes.c_ulong()
        try:
            kernel32.GetExitCodeProcess(manejador, ctypes.byref(codigo))
            return codigo.value == 259                          # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(manejador)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


RUTA_PID = Path("datos") / "votar_fa.pid"


def creado(pid):
    """Momento en que arrancó el proceso (Windows, en unidades de 100 ns), o None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        manejador = kernel32.OpenProcess(0x1000, False, pid)
        if not manejador:
            return None
        try:
            t = [ctypes.c_ulonglong() for _ in range(4)]
            if not kernel32.GetProcessTimes(manejador, *[ctypes.byref(x) for x in t]):
                return None
            return t[0].value
        finally:
            kernel32.CloseHandle(manejador)
    except Exception:
        return None


def mismo_programa(pid, marca):
    """¿Ese proceso es aquel ayudante? Un PID viejo puede ser ya de otro programa (o de la
    propia ventana de Cine Joyas): se comprueba que arrancó en el mismo momento."""
    if os.name == "nt":
        return marca is not None and creado(pid) == marca
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return b"votar_fa" in f.read()
    except OSError:
        return False


def cerrar_navegadores_sueltos():
    """Si un ayudante anterior se cerró de golpe, sus procesos de Edge WebView2 se quedan
    vivos con datos/navegador abierto y el nuevo no puede arrancar el navegador («ya se
    está usando el recurso»): la ventanita no llegaba a salir. Se cierran esos huérfanos."""
    if os.name != "nt":
        return
    import subprocess
    carpeta = str(CARPETA_NAVEGADOR.resolve()).replace("'", "''")
    orden = ("Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | "
             f"Where-Object {{ $_.CommandLine -like '*{carpeta}*' }} | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force "
             "-ErrorAction SilentlyContinue; $_.ProcessId }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", orden],
                           capture_output=True, text=True, timeout=30,
                           creationflags=0x08000000)
        cerrados = r.stdout.split()
        if cerrados:
            print(f"Cierro {len(cerrados)} procesos del navegador que quedaron sueltos",
                  flush=True)
            time.sleep(1)
    except (OSError, subprocess.SubprocessError):
        pass


def cerrar_anterior():
    """Si quedó otro ayudante abierto (colgado), lo cierra: dos a la vez no pueden usar
    la misma carpeta del navegador y el nuevo se quedaba en blanco, «sin responder»."""
    try:
        partes = RUTA_PID.read_text(encoding="ascii").split()
        anterior = int(partes[0])
        marca = int(partes[1]) if len(partes) > 1 and partes[1] != "None" else None
    except (OSError, ValueError, IndexError):
        anterior = marca = None
    if (anterior and anterior != os.getpid() and proceso_vivo(anterior)
            and mismo_programa(anterior, marca)):
        print(f"Cierro un ayudante anterior que seguía abierto ({anterior})", flush=True)
        try:
            if os.name == "nt":
                import subprocess
                subprocess.run(["taskkill", "/PID", str(anterior), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=0x08000000)       # sin ventana
            else:
                os.kill(anterior, 9)
        except OSError:
            pass
        time.sleep(2)
    cerrar_navegadores_sueltos()
    try:
        RUTA_PID.parent.mkdir(exist_ok=True)
        RUTA_PID.write_text(f"{os.getpid()} {creado(os.getpid())}", encoding="ascii")
    except OSError:
        pass


def leer_pedido(ruta):
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    if isinstance(datos, list):
        return 0, datos
    if datos.get("orden") == "conectar":        # «Conectar con FilmAffinity»
        return datos.get("turno", 0), "conectar"
    if datos.get("orden") == "amigos":          # leer «Mis amigos»
        return datos.get("turno", 0), "amigos"
    return datos.get("turno", 0), datos.get("votos", [])


def main():
    for flujo in (sys.stdout, sys.stderr):      # el log, siempre en UTF-8
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) < 3:
        print(__doc__)
        return
    entrada = Path(sys.argv[1])
    turno, votos = leer_pedido(entrada)
    salida = Path(sys.argv[2])
    pid_ventana = int(sys.argv[3]) if len(sys.argv) > 3 else None
    cerrar_anterior()
    if pid_ventana:
        # Vigilante aparte: si la ventana de Cine Joyas se cierra, este proceso se cierra
        # sí o sí, aunque FilmAffinity lo tenga colgado (antes podía quedarse vivo y
        # bloquear a los siguientes, que comparten la carpeta del navegador)
        def vigilar():
            while True:
                time.sleep(2)
                if not proceso_vivo(pid_ventana):
                    cerrar_navegadores_sueltos()     # que no dejen datos/navegador ocupado
                    os._exit(0)
        threading.Thread(target=vigilar, daemon=True).start()

    config.argumentos_navegador()
    import webview

    cargada = threading.Event()

    def al_cargar():
        cargada.set()

    abierta = {}

    def cargar(url, espera=40):
        """Abre la dirección y espera a que la página nueva esté lista. No se fía solo del
        aviso de «cargada»: al volver a abrir la misma ficha a veces no llegaba y el
        segundo voto se quedaba esperando para nada. Se marca la página vieja y se espera
        a que haya una sin la marca y ya montada."""
        # Volver a abrir la dirección que ya está abierta no hace nada en WebView2 (no
        # navega ni avisa de «cargada») y pywebview deja esperando cualquier JavaScript
        # hasta ese aviso: el segundo voto a la misma película, o cambiar la nota, se
        # quedaba colgado. Se pasa antes por una página en blanco.
        # (Lo abierto se apunta aquí: get_current_url también espera a ese aviso.)
        if abierta.get("url") == url:
            cargada.clear()
            ventana.load_url("about:blank")
            cargada.wait(10)
        abierta["url"] = url
        cargada.clear()
        try:
            js("window.__cjVieja = 1", 5)
        except Exception:
            pass
        ventana.load_url(url)
        fin = time.time() + espera
        while time.time() < fin:
            if cargada.wait(1):
                return True
            try:
                if js("typeof window.__cjVieja === 'undefined' && "
                      "document.readyState !== 'loading'", 5):
                    return True
            except Exception:
                pass
        print(f"No ha terminado de cargar en {espera} s: {url}", flush=True)
        return False

    def js(codigo, plazo=20):
        """evaluate_js con plazo: si la página se queda colgada, evaluate_js no vuelve
        nunca y el voto se quedaba «enviando» para siempre."""
        caja = {}

        def correr():
            try:
                caja["valor"] = ventana.evaluate_js(codigo)
            except Exception as error:
                caja["error"] = error
        hilo = threading.Thread(target=correr, daemon=True)
        hilo.start()
        hilo.join(plazo)
        if hilo.is_alive():
            raise Colgada()
        if "error" in caja:
            raise caja["error"]
        return caja.get("valor")

    def esperar(js_, buenos, segundos=15):
        """Repite un trozo de JavaScript hasta que devuelva uno de «buenos»."""
        fin = time.time() + segundos
        valor = None
        while time.time() < fin:
            valor = js(js_)
            if valor in buenos:
                return valor
            time.sleep(0.5)
        return valor

    def mirar_ficha(segundos=25):
        """Espera a que la ficha muestre el desplegable de voto. La parte de tu usuario
        llega un poco después que la página: antes se daba por «sin sesión» demasiado
        pronto y se pedía entrar sin hacer falta. Devuelve (estado, con_sesion)."""
        fin = time.time() + segundos
        estado, con_sesion = None, False
        while time.time() < fin:
            estado = js(JS_ABRIR)
            if estado in ("abierto", "sin-desplegable"):
                return estado, True
            con_sesion = bool(js(JS_SESION))
            # Sin sesión y con el formulario de entrar a la vista: no hace falta esperar más
            if estado == "login" and not con_sesion and time.time() > fin - segundos + 6:
                break
            time.sleep(1)
        return estado, con_sesion

    def votar(pid, nota):
        url = f"https://www.filmaffinity.com/es/film{pid}.html"
        if not cargar(url):
            return "FilmAffinity no ha respondido"
        estado, con_sesion = mirar_ficha()
        print(f"{pid}: ficha cargada ({ventana.get_current_url()}), desplegable: {estado}",
              flush=True)
        print(f"{pid}: sesión en FilmAffinity: {'sí' if con_sesion else 'no'}", flush=True)
        if estado in ("login", "sin-voto") and con_sesion:
            print(f"{pid}: con sesión pero sin desplegable: {js(JS_CAJA)}",
                  flush=True)
            return "no encuentro dónde votar en la ficha"
        if estado in ("login", "sin-voto"):
            # Sin sesión (caducó o no se marcó «recordar»): la ventanita se pone delante con
            # el inicio de sesión de FilmAffinity; al entrar, seguimos solos
            print(f"{pid}: pido iniciar sesión", flush=True)
            mostrar("Inicia sesión en FilmAffinity")
            print(f"{pid}: ventanita de inicio de sesión a la vista", flush=True)
            cargar(URL_ENTRAR)
            fin = time.time() + ESPERA_LOGIN
            vueltas = 0
            cerrando["a_mano"] = False
            while time.time() < fin and not cerrando["a_mano"]:
                time.sleep(2)
                vueltas += 1
                try:
                    actual = ventana.get_current_url() or ""
                    if js(JS_SESION, 10) or (vueltas > 2 and "login" not in actual):
                        break
                    marcadas = js(JS_RECORDAR, 10)
                    if marcadas:
                        print(f"{pid}: marcada la casilla de recordarme", flush=True)
                except Exception as error:
                    print(f"{pid}: esperando el inicio de sesión ({error.__class__.__name__})",
                          flush=True)
                if vueltas % 15 == 0:
                    print(f"{pid}: sigo esperando el inicio de sesión "
                          f"({int(fin - time.time())} s más)", flush=True)
            ventana.hide()
            if not js(JS_SESION) and "login" in (ventana.get_current_url() or ""):
                return "no has iniciado sesión en FilmAffinity"
            print(f"{pid}: sesión iniciada", flush=True)
            cargar(url)
            estado, _ = mirar_ficha()
        if estado not in ("abierto", "sin-desplegable"):
            return "no encuentro dónde votar en la ficha"
        time.sleep(0.8)
        if nota < 0:
            return quitar(pid, url)
        try:
            print(f"{pid}: desplegable: {js(JS_DIAG)}", flush=True)
        except Exception:
            pass
        elegido = js(JS_ELEGIR % nota)
        print(f"{pid}: nota {nota} -> {elegido}", flush=True)
        if elegido == "sin-nota":
            return "FilmAffinity no ofrece esa nota"
        # La propia ficha suele reflejar ya el voto: si es así, no hace falta recargar
        try:
            en_pagina = esperar(JS_NOTA, (str(nota),), 6)
        except Exception:
            en_pagina = None
        print(f"{pid}: sin recargar, la ficha marca un {en_pagina}", flush=True)
        if str(en_pagina) == str(nota):
            return "ok"
        # No ha cambiado: se prueba la otra forma de elegir la nota
        try:
            otra = js(JS_ELEGIR_OTRA % nota)
            print(f"{pid}: segundo intento -> {otra}", flush=True)
            en_pagina = esperar(JS_NOTA, (str(nota),), 6)
            print(f"{pid}: tras el segundo intento, la ficha marca un {en_pagina}; "
                  f"{js(JS_DIAG)}", flush=True)
        except Colgada:
            raise
        except Exception:
            en_pagina = None
        if str(en_pagina) == str(nota):
            return "ok"
        # Si no, se recarga y se mira de nuevo. Aunque la recarga tarde en avisar
        # (pasa con la misma dirección), se lee la nota igualmente antes de rendirse
        recargada = cargar(url, 25)
        if not recargada:
            print(f"{pid}: la recarga no ha avisado; miro la nota igualmente", flush=True)
        guardada = None
        for _ in range(2):
            try:
                guardada = esperar(JS_NOTA_GUARDADA, (str(nota),), 15)
            except Colgada:
                raise
            except Exception:
                guardada = None
            if str(guardada) == str(nota):
                break
            try:
                cargar(url, 25)
            except Colgada:
                raise
            except Exception:
                pass
        print(f"{pid}: al recargar, FilmAffinity tiene un {guardada}", flush=True)
        if str(guardada) == str(nota):
            return "ok"
        if guardada in (None, "", "null") and not recargada:
            return "no he podido comprobarlo"
        return "FilmAffinity no ha guardado el voto"

    def quitar(pid, url):
        """Deja la película sin tu nota en FilmAffinity: en el desplegable «Tu voto», la
        opción -1 («No vista»). Se comprueba recargando la ficha."""
        try:
            print(f"{pid}: desplegable: {js(JS_DIAG)}", flush=True)
        except Exception:
            pass
        actual = js(JS_VALOR)
        if str(actual) == "-1":
            print(f"{pid}: ya estaba sin nota en FilmAffinity", flush=True)
            return "ok"
        js(JS_SIN_AVISOS)
        elegido = js(JS_ELEGIR % -1)
        print(f"{pid}: quitar nota ({actual}) -> {elegido}", flush=True)
        if elegido == "sin-nota":
            return "FilmAffinity no ofrece quitar la nota"
        try:
            en_pagina = esperar(JS_VALOR, ("-1",), 6)
            print(f"{pid}: sin recargar, el desplegable marca {en_pagina}; {js(JS_DIAG)}",
                  flush=True)
        except Colgada:
            raise
        except Exception:
            pass
        time.sleep(1.5)                       # que le dé tiempo a guardarlo
        guardada = None
        for _ in range(2):
            cargar(url, 25)
            estado, _ = mirar_ficha()
            try:
                guardada = esperar(JS_NOTA_GUARDADA, ("-1",), 15)
            except Colgada:
                raise
            except Exception:
                guardada = None
            if str(guardada) == "-1":
                break
        print(f"{pid}: al recargar, FilmAffinity tiene {guardada}; {js(JS_DIAG)}", flush=True)
        if str(guardada) == "-1":
            return "ok"
        if guardada in (None, "", "null"):
            return "no he podido comprobarlo"
        return "FilmAffinity no ha quitado la nota"

    def mostrar(titulo, texto=TEXTO_ENTRAR):
        """Enseña la ventanita YA, con «Cargando FilmAffinity...», y la trae delante; la
        página de FilmAffinity llega después, con la ventana ya a la vista."""
        t0 = time.time()
        abierta["url"] = None
        try:
            ventana.set_title(titulo)
        except Exception:
            pass
        try:
            ventana.load_html(HTML_CARGANDO.replace("{texto}", texto))
        except Exception:
            pass
        ventana.show()
        delante = al_frente()
        print(f"Ventanita a la vista en {time.time() - t0:.1f} s"
              f"{'' if delante else ' (Windows no la ha dejado ponerse delante)'}",
              flush=True)

    cerrando = {"a_mano": False}

    def al_cerrar():
        """La X de la ventanita no cierra el ayudante (perdería la sesión): la esconde."""
        cerrando["a_mano"] = True
        try:
            ventana.hide()
        except Exception:
            pass
        return False

    def conectar(turno):
        """«Conectar con FilmAffinity» en esta misma ventanita: así la sesión que inicies
        aquí es la que luego se usa para votar (antes eran dos y pedía entrar dos veces)."""
        def escribir(datos):
            salida.write_text(json.dumps({"turno": turno, "fin": True, "conexion": datos},
                                         ensure_ascii=False), encoding="utf-8")
        cerrando["a_mano"] = False
        # Primero se enseña la ventanita (al momento, delante) y luego se abre la página
        # de entrar, que es ligera. Sin «on_top»: cambiarlo desde este hilo dejaba la
        # ventana «No responde»; para ponerla delante se usa la API de Windows (al_frente)
        mostrar("Conectar con FilmAffinity")
        print("Conectar: ventanita a la vista", flush=True)
        cargar(URL_ENTRAR, 40)
        fin = time.time() + ESPERA_LOGIN * 2
        visible = True
        try:
            while time.time() < fin and not cerrando["a_mano"]:
                time.sleep(1)
                try:
                    url = ventana.get_current_url() or ""
                    entrando = "login" in url or "filmaffinity.com" not in url
                    if entrando and not js(JS_SESION, 10):
                        js(JS_RECORDAR, 10)
                        continue                          # está entrando: esperamos
                    if visible:
                        # Ya ha entrado: sus almas gemelas se leen con la ventanita
                        # escondida (esa página es pesada y no hace falta verla)
                        print("Conectar: sesión iniciada", flush=True)
                        ventana.hide()
                        visible = False
                    if "soulmates.php" not in url:
                        cargar(config.URL_ALMAS, 60)
                        continue
                    html = js("document.documentElement.outerHTML", 30) or ""
                except Colgada:
                    continue
                leido = config.leer_pagina_almas(html)
                if leido:
                    usuario, nombre, almas = leido
                    print(f"Conectar: hecho ({len(almas)} almas)", flush=True)
                    escribir({"usuario": usuario, "nombre": nombre, "almas": almas})
                    return
                if 'id="login-form"' in html:
                    continue
            print("Conectar: " + ("cerrada sin terminar" if cerrando["a_mano"]
                                  else "sin respuesta a tiempo"), flush=True)
            escribir(None)
        finally:
            ventana.hide()

    def leer_amigos(turno):
        """Lee «Mis amigos / usuarios favoritos» con la sesión, sin enseñar la ventanita.
        Si no hay sesión, lo dice (la ventana propondrá «Conectar con FilmAffinity")."""
        import amigos
        def escribir(datos):
            salida.write_text(json.dumps({"turno": turno, "fin": True, "amigos": datos},
                                         ensure_ascii=False), encoding="utf-8")
        try:
            cargar(amigos.URL_AMIGOS, 40)
            time.sleep(2)
            if not js(JS_SESION, 15):
                print("Amigos: sin sesión", flush=True)
                return escribir({"sin_sesion": True})
            html = js("document.documentElement.outerHTML", 30) or ""
            paginas, lista = [html], amigos.leer_pagina_amigos(html, config.mi_usuario())
            # Los amigos están dentro de cada grupo (myfriends2.php, que se abre pulsando
            # el grupo): se abre cada uno, como lo haría una persona, con una pausa
            grupos = js("Array.prototype.map.call(document.querySelectorAll("
                        "'a[href*=\"myfriends2\"]'), function(a){ var i = a.querySelector("
                        "'input[name=\"hd-group-id\"]'), n = a.querySelector('.g-name'), "
                        "b = a.querySelector('.badge'); return [i ? i.value : '', "
                        "n ? n.textContent.trim() : '', b ? b.textContent.trim() : '0']; })",
                        15) or []
            print(f"Amigos: grupos {grupos}", flush=True)
            for i, (gid, gnombre, cuantos) in enumerate(grupos):
                if not gid or cuantos in ("", "0"):
                    continue
                time.sleep(PAUSA_ENTRE_VOTOS)
                if i and "myfriends.php" not in (abierta.get("url") or ""):
                    cargar(amigos.URL_AMIGOS, 40)
                    time.sleep(2)
                abierta["url"] = None
                cargada.clear()
                js("window.__cjVieja = 1; document.querySelectorAll("
                   "'a[href*=\"myfriends2\"]')[%d].click(); 1" % i, 10)
                fin = time.time() + 40
                while time.time() < fin:
                    time.sleep(1)
                    try:
                        if js("typeof window.__cjVieja === 'undefined' && "
                              "document.readyState === 'complete'", 5):
                            break
                    except Colgada:
                        pass
                time.sleep(2)
                otra = js("document.documentElement.outerHTML", 30) or ""
                paginas.append(otra)
                ya = {a[0] for a in lista}
                nuevos = [(u, n, k, g or gnombre) for u, n, k, g in
                          amigos.leer_pagina_amigos(otra, config.mi_usuario())
                          if u not in ya]
                print(f"Amigos: grupo «{gnombre}»: {len(nuevos)}", flush=True)
                lista += nuevos
                for url in amigos.paginas_amigos(otra)[:10]:
                    time.sleep(PAUSA_ENTRE_VOTOS)
                    cargar(url, 40)
                    mas = js("document.documentElement.outerHTML", 30) or ""
                    paginas.append(mas)
                    ya = {a[0] for a in lista}
                    lista += [(u, n, k, g or gnombre) for u, n, k, g in
                              amigos.leer_pagina_amigos(mas, config.mi_usuario())
                              if u not in ya]
            for url in amigos.paginas_amigos(html)[:10]:
                time.sleep(PAUSA_ENTRE_VOTOS)
                cargar(url, 40)
                otra = js("document.documentElement.outerHTML", 30) or ""
                paginas.append(otra)
                ya = {a[0] for a in lista}
                lista += [a for a in amigos.leer_pagina_amigos(otra, config.mi_usuario())
                          if a[0] not in ya]
            # La página tal cual, por si hay que mirar cómo la enseña FilmAffinity
            (CARPETA_NAVEGADOR.parent / "amigos_fa.html").write_text(
                "\n<!-- página -->\n".join(paginas), encoding="utf-8")
            print(f"Amigos: {len(lista)}", flush=True)
            escribir({"lista": lista})
        except Colgada:
            escribir({"error": "la página de FilmAffinity no contesta"})
        except Exception as error:
            print(f"Amigos: {error!r}", flush=True)
            escribir({"error": str(error)})
        finally:
            try:
                ventana.load_url("about:blank")
            except Exception:
                pass

    def atender(turno, votos):
        if votos == "conectar":
            return conectar(turno)
        if votos == "amigos":
            return leer_amigos(turno)
        resultado = {}

        def escribir(fin):
            salida.write_text(json.dumps({"turno": turno, "fin": fin, "votos": resultado},
                                         ensure_ascii=False), encoding="utf-8")
        for i, v in enumerate(votos):
            if i:
                time.sleep(PAUSA_ENTRE_VOTOS)
            try:
                resultado[str(v["id"])] = votar(int(v["id"]), int(v["nota"]))
                print(f"{v['id']}: resultado -> {resultado[str(v['id'])]}", flush=True)
            except Colgada:
                print(f"{v['id']}: la página de FilmAffinity no contesta", flush=True)
                resultado[str(v["id"])] = "la página de FilmAffinity se ha quedado colgada"
                try:
                    ventana.hide()
                    ventana.load_url("about:blank")
                except Exception:
                    pass
            except Exception as error:          # que un fallo no pare los demás
                print(f"{v['id']}: {error!r}", flush=True)
                resultado[str(v["id"])] = f"error ({error.__class__.__name__}: {error})"
            escribir(False)
        escribir(True)

    def trabajo():
        try:
            atender(turno, votos)
            if not pid_ventana:
                return
            # Modo servicio: espera más votos mientras la ventana siga abierta
            ultimo, desde = turno, time.time()
            while proceso_vivo(pid_ventana) and time.time() - desde < ESPERA_SIN_TRABAJO:
                time.sleep(0.25)        # leer un archivo pequeño: no cuesta nada
                nuevo, mas = leer_pedido(entrada)
                if nuevo is not None and nuevo != ultimo and mas:
                    print(f"Turno {nuevo}: " + (mas if isinstance(mas, str)
                                                else f"{len(mas)} votos"), flush=True)
                    ultimo, desde = nuevo, time.time()
                    atender(nuevo, mas)
        finally:
            try:
                ventana.events.closing -= al_cerrar     # ahora sí, que se cierre
            except Exception:
                pass
            ventana.destroy()

    CARPETA_NAVEGADOR.mkdir(parents=True, exist_ok=True)
    conectar_ya = votos == "conectar"
    ventana = webview.create_window(
        "Conectar con FilmAffinity" if conectar_ya else "Votar en FilmAffinity",
        html=HTML_CARGANDO.replace("{texto}", TEXTO_ENTRAR) if conectar_ya else None,
        url=None if conectar_ya else "about:blank",
        width=520, height=760, hidden=not conectar_ya)
    ventana.events.loaded += al_cargar
    if pid_ventana:
        ventana.events.closing += al_cerrar
    webview.start(trabajo, private_mode=False,
                  storage_path=str(CARPETA_NAVEGADOR.resolve()))


if __name__ == "__main__":
    main()
