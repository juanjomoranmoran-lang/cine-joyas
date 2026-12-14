"""
Gestor de descargas de FilmAffinity: una sola cola, con prioridades y a ritmo seguro.

Reglas (sacadas de las pruebas del 14/11/2026):
  - 86 peticiones en 9 minutos provocan un freno que dura MUCHAS horas
    y acaba en la verificación de Cloudflare.
  - Así que el objetivo es no provocar nunca un freno: peticiones repartidas a un
    ritmo constante, sin rachas.
  - Si aun así llega un freno, se para del todo, sin sondear, durante horas,
    y al volver va más despacio.
  - Si pasan días sin frenos, sube el ritmo poco a poco.

Uso:
    python gestor_descargas.py                  -> hace lo pendiente y termina
    python gestor_descargas.py continuo         -> no termina: cuando acaba, espera y repite
                                                   (cada 3 horas mira tus votos nuevos)
    python gestor_descargas.py continuo oculto  -> igual, escribiendo en datos/salida_gestor.txt
                                                   (así lo arranca Windows al encender)
    ... continuo con_ventana                    -> lo lanza la ventana: sin icono junto al reloj
                                                   hasta que se cierre la ventana
    python gestor_descargas.py freno-reciente   -> apunta que acaba de haber un freno
                                                   (espera las horas de seguridad antes de empezar)
    python gestor_descargas.py estado           -> muestra el ritmo y lo pendiente, sin descargar

Orden de prioridad:
  1. Tus votos nuevos (cada día).
  2. Novedades de tus almas gemelas (una página por cada una, cada semana).
  3. Almas gemelas nuevas, de la más afín a la menos, en dos vueltas: primero los 9 y 10
     de todas (en poco tiempo ya hay recomendaciones) y después hasta el 7.
  4. Corrientes sin descargar o con más de 30 días.
  5. Fichas de tus películas, de la mejor votada a la peor.
  Entre medias, los votos de tus amigos (amigos.Reparto): como mucho 20 páginas por pasada,
  de una en una entre las demás tareas, nunca seguidas.

Primera vez: hasta tener todos tus votos y las películas de 9 y 10 de tus almas gemelas
(fase inicial, con un tope de 150 peticiones) va en ráfagas suaves: una petición cada 10-14 s
y nunca más de 30 en 10 minutos (el 10/12 saltó un freno con ráfagas de 45).
Al acabar esa fase completa ya con TMDb y Wikidata, para que haya recomendaciones con
pósters y géneros cuanto antes, y avisa con la línea «Primeras recomendaciones listas». Después, el ritmo prudente de siempre.

Tras cada pasada completa con TMDb y Wikidata lo nuevo (eso no gasta peticiones de
FilmAffinity): correspondencias, datos de TMDb, créditos, sagas y relaciones.
"""
import faulthandler
import gzip
import hashlib
import json
import os
import random
import socket
import sqlite3
import subprocess
import sys
import traceback
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from descargar_votos import CABECERAS, RUTA_BD, ESQUEMA as ESQUEMA_VOTOS, descargar_lista
from descargar_corrientes import CORRIENTES, ESQUEMA as ESQUEMA_ETIQUETAS, descargar_corriente
from enriquecer_fichas import ESQUEMA as ESQUEMA_FICHAS, leer_ficha, guardar_ficha
from red import Frenado

import bandeja
import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
ESTADO = Path("estado_gestor.json")
REGISTRO = Path("registro_gestor.csv")
CACHE = Path("cache")

RITMO_INICIAL = 45          # peticiones por hora al empezar
RITMO_MINIMO = 20
RITMO_MAXIMO = 120
SUBIDA = 1.15               # +15 % ...
DIAS_PARA_SUBIR = 2         # ... tras dos días sin frenos
BAJADA = 0.7                # -30 % tras un freno
HORAS_TRAS_FRENO = 12       # descanso total tras un freno, sin ninguna petición
DIAS_ALMAS = 7
DIAS_CORRIENTES = 30
# Arranque de una instalación nueva (hasta tener tus votos y las películas de 9 y 10 de tus
# almas): ráfagas dentro de lo medido. El freno del 14/11 saltó con 86 peticiones en 9 min
# a una cada 6 s, y el 10/12 otro tras un día de pruebas con ráfagas de 45 cada 10 min;
# aquí van una cada 10-14 s y nunca más de 30 en 10 minutos.
ARRANQUE_PETICIONES = 150   # tope total de peticiones en modo arranque
ARRANQUE_INTERVALO = (10, 14)  # segundos entre peticiones
RAFAGA_MAXIMA = 30          # peticiones como mucho...
RAFAGA_VENTANA = 600        # ...en esta ventana de segundos
# Para recomendar pronto: primero tus votos más recientes (estas páginas), luego las
# películas favoritas de tus almas y después el resto de tus votos.
PAGINAS_ANTES_DE_ALMAS = 8
NOTA_PRIMERA_VUELTA = 9     # primera vuelta por las almas nuevas: solo sus 9 y 10
DIAS_WIKIDATA = 30          # cada cuánto se renueva la tabla de correspondencias
DIAS_RELACIONES = 7
DIAS_ESTRENOS = 7           # la lista de estrenos de TMDb se renueva cada semana
PUERTO_CERROJO = 47231      # sirve para saber si ya hay un gestor funcionando
HORAS_MIS_VOTOS = 3         # en modo continuo, cada cuánto se miran tus votos nuevos
MINUTOS_VOTOS_RECIENTES = 60  # entre pasada y pasada, un vistazo (1 página) a tus últimos votos
MINUTOS_TRAS_FALLO = 15     # si una pasada falla por un error inesperado, se reintenta luego
HORAS_ENTRE_PASADAS = 3
SALIDA = Path("datos") / "salida_gestor.txt"
# Órdenes que la ventana puede mandar al gestor por el puerto del cerrojo
PARAR = threading.Event()   # «parar»: guarda y termina
AHORA = threading.Event()   # «ahora»: si está esperando la siguiente pasada, empieza ya


class Parado(Exception):
    """La ventana ha pedido parar."""


def dormir(segundos):
    """Como time.sleep, pero se corta si la ventana pide parar."""
    if PARAR.wait(max(segundos, 0)):
        raise Parado()
LISTAS_ALMA = [("type:movies", "Películas"), ("type:series", "Series"),
               ("type:documentary", "Documentales")]


# ---------------------------------------------------------------------------
# Estado persistente: ritmo actual y frenos
# ---------------------------------------------------------------------------

# Lo que FilmAffinity «ve» es el equipo, no la carpeta: el último freno, la última
# petición y la ráfaga en curso se guardan también aquí, fuera de la carpeta de la
# aplicación, para que cualquier copia de Cine Joyas en este equipo los respete
# (aunque se borre la carpeta o se pruebe otra recién descomprimida).
EQUIPO = (Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
          / "CineJoyas" / "equipo.json")
DEL_EQUIPO = ("ultimo_freno", "ultima_peticion", "rafaga")


def leer_equipo():
    try:
        return json.loads(EQUIPO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def leer_estado():
    if ESTADO.exists():
        estado = json.loads(ESTADO.read_text(encoding="utf-8"))
    else:
        estado = {"ritmo": RITMO_INICIAL, "ultimo_freno": None,
                  "desde": datetime.now().isoformat(timespec="seconds"), "peticiones": 0}
    equipo = leer_equipo()
    if (equipo.get("ultimo_freno") or "") > (estado.get("ultimo_freno") or ""):
        estado["ultimo_freno"] = equipo["ultimo_freno"]
        estado["ritmo"] = min(estado["ritmo"], RITMO_INICIAL)
    estado["ultima_peticion"] = max(estado.get("ultima_peticion", 0),
                                    equipo.get("ultima_peticion", 0))
    estado["rafaga"] = sorted(set(estado.get("rafaga", [])) | set(equipo.get("rafaga", [])))
    return estado


def guardar_estado(estado):
    ESTADO.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        EQUIPO.parent.mkdir(parents=True, exist_ok=True)
        EQUIPO.write_text(json.dumps({k: estado.get(k) for k in DEL_EQUIPO}),
                          encoding="utf-8")
    except OSError:
        pass


def ajustar_ritmo(estado):
    """Si llevamos días sin frenos, sube el ritmo un poco."""
    desde = datetime.fromisoformat(estado["desde"])
    if datetime.now() - desde >= timedelta(days=DIAS_PARA_SUBIR) and \
            estado["ritmo"] < RITMO_MAXIMO:
        anterior = estado["ritmo"]
        estado["ritmo"] = min(RITMO_MAXIMO, round(anterior * SUBIDA))
        estado["desde"] = datetime.now().isoformat(timespec="seconds")
        print(f"{DIAS_PARA_SUBIR} días sin frenos: subo el ritmo de {anterior} "
              f"a {estado['ritmo']} peticiones por hora.")
        guardar_estado(estado)


def esperar_tras_freno(estado):
    if not estado.get("ultimo_freno"):
        return
    libre = datetime.fromisoformat(estado["ultimo_freno"]) + timedelta(hours=HORAS_TRAS_FRENO)
    if datetime.now() < libre:
        print(f"Hubo un freno el {estado['ultimo_freno'][:16].replace('T', ' a las ')}. "
              f"Por seguridad no pido nada hasta las {libre:%H:%M} del {libre:%d/%m}.")
        sys.stdout.flush()
        while datetime.now() < libre:
            dormir(60)


# ---------------------------------------------------------------------------
# Conexión prudente: ritmo constante, sin reintentos ante un freno
# ---------------------------------------------------------------------------

class ConexionPrudente:
    def __init__(self, estado):
        self.estado = estado
        self.sesion = requests.Session()
        self.sesion.headers.update(CABECERAS)
        # La última petición se recuerda entre ejecuciones: si se relanza el gestor,
        # la primera petición también respeta el ritmo.
        self.ultima = float(estado.get("ultima_peticion", 0.0))
        self.arranque = False                  # fase inicial de una instalación nueva
        self.pidiendo_desde = None             # para detectar una petición atascada
        threading.Thread(target=self._vigilar, daemon=True).start()

    def _vigilar(self):
        """Si una petición lleva más de 2 minutos sin responder, deja en la salida dónde
        está atascado el gestor (para poder diagnosticarlo)."""
        avisado = None
        while True:
            time.sleep(15)
            desde = self.pidiendo_desde
            if desde and time.time() - desde > 120 and avisado != desde:
                avisado = desde
                print(f"  Aviso: FilmAffinity lleva {time.time() - desde:.0f} s sin "
                      "responder. Dónde estoy:")
                faulthandler.dump_traceback(file=sys.stdout, all_threads=False)
                sys.stdout.flush()

    def get(self, url, **kwargs):
        # Ritmo constante: intervalo medio = 3600 / ritmo, con un poco de variación
        ritmo = self.estado["ritmo"]
        intervalo = 3600 / ritmo * random.uniform(0.8, 1.2)
        espera = self.ultima + intervalo - time.time()
        if (self.arranque and not self.estado.get("ultimo_freno")
                and self.estado.get("peticiones_arranque", 0) < ARRANQUE_PETICIONES):
            # Instalación nueva: ráfagas cortas, sin pasar de RAFAGA_MAXIMA por ventana
            ahora = time.time()
            recientes = [t for t in self.estado.get("rafaga", []) if t > ahora - RAFAGA_VENTANA]
            espera = self.ultima + random.uniform(*ARRANQUE_INTERVALO) - ahora
            if len(recientes) >= RAFAGA_MAXIMA:
                espera = max(espera, recientes[-RAFAGA_MAXIMA] + RAFAGA_VENTANA - ahora + 1)
            self.estado["rafaga"] = recientes + [ahora + max(espera, 0)]
            self.estado["peticiones_arranque"] = self.estado.get("peticiones_arranque", 0) + 1
        if espera > 0:
            print(f"  (espero {espera:.0f} s)")
            sys.stdout.flush()
            dormir(espera)

        for intento in range(3):              # solo se reintentan los fallos de red
            self.pidiendo_desde = time.time()
            try:
                r = self.sesion.get(url, timeout=(15, 45), **kwargs)
                break
            except requests.RequestException as e:
                anotar(url, "error", type(e).__name__)
                print(f"  Fallo de red ({type(e).__name__}); reintento en 2 min.")
                sys.stdout.flush()
                dormir(120)
            finally:
                self.pidiendo_desde = None
        else:
            raise Frenado("la red falla repetidamente")
        self.ultima = time.time()
        self.estado["ultima_peticion"] = self.ultima
        self.estado["peticiones"] = self.estado.get("peticiones", 0) + 1
        anotar(r.url, r.status_code)

        if r.status_code in (403, 429, 503):
            ahora = datetime.now()
            self.estado["ultimo_freno"] = ahora.isoformat(timespec="seconds")
            self.estado["ritmo"] = max(RITMO_MINIMO, round(self.estado["ritmo"] * BAJADA))
            self.estado["desde"] = ahora.isoformat(timespec="seconds")
            guardar_estado(self.estado)
            raise Frenado(f"FilmAffinity ha frenado (código {r.status_code}). Paro "
                          f"{HORAS_TRAS_FRENO} horas y bajo el ritmo a "
                          f"{self.estado['ritmo']} por hora")
        if r.status_code == 200:
            guardar_cache(r.url, r.text)
        guardar_estado(self.estado)
        return r


def anotar(url, codigo, nota=""):
    nuevo = not REGISTRO.exists()
    with REGISTRO.open("a", encoding="utf-8") as f:
        if nuevo:
            f.write("hora;codigo;url;nota\n")
        f.write(f"{datetime.now().isoformat(timespec='seconds')};{codigo};{url};{nota}\n")


def guardar_cache(url, html):
    CACHE.mkdir(exist_ok=True)
    nombre = hashlib.sha1(url.encode()).hexdigest()[:16] + ".html.gz"
    with gzip.open(CACHE / nombre, "wt", encoding="utf-8") as f:
        f.write(f"<!-- {url} -->\n{html}")


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------

def preparar_bd():
    config.preparar_tablas()
    bd = config.conectar(RUTA_BD)
    for esquema in (ESQUEMA_VOTOS, ESQUEMA_ETIQUETAS, ESQUEMA_FICHAS):
        bd.executescript(esquema)
    bd.execute("CREATE TABLE IF NOT EXISTS almas "
               "(usuario_id INTEGER PRIMARY KEY, nombre TEXT, actualizada TEXT)")
    bd.execute("CREATE TABLE IF NOT EXISTS gestor (clave TEXT PRIMARY KEY, valor TEXT)")
    return bd


def valor(bd, clave):
    fila = bd.execute("SELECT valor FROM gestor WHERE clave = ?", (clave,)).fetchone()
    return fila[0] if fila else None


def apuntar(bd, clave, dato):
    bd.execute("INSERT OR REPLACE INTO gestor VALUES (?, ?)", (clave, dato))
    bd.commit()


def pendiente_mis_votos(bd):
    if not valor(bd, "mis_votos_completos"):
        return True
    hecho = valor(bd, "mis_votos_hora")
    if hecho:
        return datetime.fromisoformat(hecho) <= datetime.now() - timedelta(hours=HORAS_MIS_VOTOS)
    return valor(bd, "mis_votos") != date.today().isoformat()


def votos_al_dia(bd):
    apuntar(bd, "mis_votos", date.today().isoformat())
    apuntar(bd, "mis_votos_hora", datetime.now().isoformat(timespec="seconds"))


def almas_pendientes(bd):
    limite = (date.today() - timedelta(days=DIAS_ALMAS)).isoformat()
    filas = bd.execute("SELECT usuario_id, nombre, actualizada FROM almas "
                       "ORDER BY afinidad IS NULL, afinidad DESC").fetchall()
    novedades = [f for f in filas if f[2] and f[2] <= limite]
    nuevas = [f for f in filas if not f[2]]
    return novedades, nuevas


def corrientes_pendientes(bd):
    """Las corrientes que el gestor no ha descargado completas en los últimos 30 días."""
    limite = (date.today() - timedelta(days=DIAS_CORRIENTES)).isoformat()
    pendientes = []
    import universos           # las de serie y las que has añadido tú
    for tipo, fa_id, nombre in universos.todas_las_corrientes():
        hecha = valor(bd, f"corriente:{tipo}:{fa_id}")
        if not hecha or hecha <= limite:
            pendientes.append((tipo, fa_id, nombre))
    return pendientes


def fichas_pendientes(bd):
    return [p for (p,) in bd.execute("""
        SELECT v.pelicula_id FROM votos v
        WHERE v.usuario_id = ? AND v.pelicula_id NOT IN (SELECT pelicula_id FROM fichas)
        ORDER BY v.nota DESC, v.fecha DESC
    """, (MI_USUARIO,))]


def mostrar_estado(bd, estado):
    novedades, nuevas = almas_pendientes(bd)
    print(f"Ritmo actual: {estado['ritmo']} peticiones por hora "
          f"(una cada {3600 / estado['ritmo']:.0f} s de media)")
    print(f"Último freno: {estado.get('ultimo_freno') or 'ninguno'}")
    print(f"Peticiones hechas por el gestor: {estado.get('peticiones', 0)}")
    print("\nPendiente:")
    print(f"  1. Tus votos nuevos: {'sí' if pendiente_mis_votos(bd) else 'al día'}")
    print(f"  2. Novedades de almas gemelas: {len(novedades)}")
    print(f"  3. Almas gemelas por descargar: {len(nuevas)}")
    print(f"  4. Corrientes por descargar o actualizar: {len(corrientes_pendientes(bd))}")
    print(f"  5. Fichas por descargar: {len(fichas_pendientes(bd))}")
    import amigos
    amigos.conectar().close()
    print(f"  Amigos con votos por bajar o mirar: {len(amigos.pendientes(bd))} "
          f"(como mucho {amigos.PAGINAS_POR_PASADA} páginas por pasada)")


def fase_inicial(bd):
    """Instalación nueva: faltan tus votos o los 9 y 10 de alguna alma sin descargar."""
    if not valor(bd, "mis_votos_completos"):
        return True
    _, nuevas = almas_pendientes(bd)
    return any(not valor(bd, f"alma_vuelta1:{uid}") for uid, _, _ in nuevas)


def almas_vuelta1_hechas(bd):
    _, nuevas = almas_pendientes(bd)
    return all(valor(bd, f"alma_vuelta1:{uid}") for uid, _, _ in nuevas)


def mis_votos_tanda(con, bd, primera, ultima=None):
    """Baja tus votos desde la página «primera» (hasta «ultima», si se indica)."""
    print("\n1. Todos tus votos" + (f" (sigo por la página {primera})" if primera > 1
                                    else ""))
    progreso = {}
    descargar_lista(con, bd, MI_USUARIO, False, primera=primera, completa=True,
                    al_guardar=lambda p: apuntar(bd, "mis_votos_pagina", p + 1),
                    ultima=ultima, progreso=progreso)
    if not progreso.get("pagina"):
        apuntar(bd, "mis_votos_completos", "si")     # ha llegado al final de la lista


def vistazo_mis_votos(bd, estado):
    """Entre pasada y pasada: la primera página de tus votos (una sola petición si no hay
    nada nuevo), para que lo que votes en FilmAffinity llegue en menos de una hora.
    Respeta la pausa tras un freno y el ritmo de siempre."""
    if not valor(bd, "mis_votos_completos"):
        return
    if estado.get("ultimo_freno") and datetime.now() < (
            datetime.fromisoformat(estado["ultimo_freno"]) + timedelta(hours=HORAS_TRAS_FRENO)):
        return
    try:
        print(f"\n[{datetime.now():%H:%M}] Vistazo a tus votos más recientes")
        antes = bd.total_changes
        descargar_lista(ConexionPrudente(estado), bd, MI_USUARIO, False)
        votos_al_dia(bd)
        if bd.total_changes - antes > 2:     # algo más que apuntar la hora del vistazo
            # La ventana, al leer esta línea, recarga y sube la copia a Google Drive
            # (así el móvil también se entera)
            print(f"Pasada terminada a las {datetime.now():%H:%M} (tus votos nuevos).")
    except Frenado as e:
        print(f"{e}.")
    except (KeyboardInterrupt, Parado):
        raise
    except Exception as error:
        print("No he podido mirar tus votos:", repr(error))
    guardar_estado(estado)
    sys.stdout.flush()


def una_pasada(bd, con):
    """Recorre las tareas por orden de prioridad. Devuelve True si hizo algo."""
    hizo_algo = False
    hoy = date.today().isoformat()
    con.arranque = inicial = fase_inicial(bd)
    if inicial and not con.estado.get("ultimo_freno"):
        print(f"Arranque rápido: hasta {RAFAGA_MAXIMA} peticiones cada "
              f"{RAFAGA_VENTANA // 60} min")
    # Los votos de tus amigos van salteados entre lo demás (ver amigos.Reparto)
    import amigos
    reparto = amigos.Reparto(con, bd)

    if pendiente_mis_votos(bd):
        if valor(bd, "mis_votos") and not valor(bd, "mis_votos_completos"):
            apuntar(bd, "mis_votos_completos", "si")   # instalaciones anteriores a esta versión
        if valor(bd, "mis_votos_completos"):
            print("\n1. Tus votos nuevos")
            descargar_lista(con, bd, MI_USUARIO, False)
        else:
            # Primera descarga de todos tus votos; si se corta, sigue por la misma página.
            # Antes iba en dos tandas; ahora todos de una vez, antes que las almas.
            primera = int(valor(bd, "mis_votos_pagina") or 1)
            tanda = None   # todos tus votos primero: así nunca se recomienda lo ya visto
            if not tanda or primera <= tanda:
                mis_votos_tanda(con, bd, primera, tanda)
        if valor(bd, "mis_votos_completos"):
            votos_al_dia(bd)
        hizo_algo = True
    reparto.sorbo(2)

    novedades, nuevas = almas_pendientes(bd)
    for uid, nombre, actualizada in novedades:
        print(f"\n2. Novedades de {nombre or uid}")
        descargar_lista(con, bd, uid, False, desde=actualizada)
        bd.execute("UPDATE almas SET actualizada = ? WHERE usuario_id = ?", (hoy, uid))
        bd.commit()
        hizo_algo = True
        reparto.sorbo()
    # Primera vuelta: los 9 y 10 de todas las almas nuevas; segunda: hasta el 7
    for uid, nombre, _ in nuevas:
        if valor(bd, f"alma_vuelta1:{uid}"):
            continue
        print(f"\n3. Lo que más adora {nombre or uid} (9 y 10)")
        seguir = {}
        # Primera vuelta: sus 9 y 10 de películas, series y documentales (así las pestañas
        # Series y Documentales tienen qué enseñar desde el principio); la segunda sigue
        # cada lista por donde se quedó
        for filtro, tipo in LISTAS_ALMA:
            print(f" {tipo}")
            progreso = {}
            descargar_lista(con, bd, uid, True, filtro, nota_corte=NOTA_PRIMERA_VUELTA,
                            progreso=progreso)
            seguir[filtro] = progreso.get("pagina")
        apuntar(bd, f"alma_vuelta1:{uid}", json.dumps(seguir))
        hizo_algo = True
    if not valor(bd, "mis_votos_completos") and almas_vuelta1_hechas(bd):
        # Ya hay con qué recomendar (tus votos recientes y lo que adoran tus almas):
        # la ventana lo enseña mientras TMDb completa en segundo plano y sigo con tus votos
        print("\nPrimeras recomendaciones posibles.")
        sys.stdout.flush()
        tmdb_en_segundo_plano(bd)
        mis_votos_tanda(con, bd, int(valor(bd, "mis_votos_pagina") or 1))
        if valor(bd, "mis_votos_completos"):
            votos_al_dia(bd)
    if inicial:
        # Fin de la fase inicial: ritmo normal y, antes de seguir con FilmAffinity,
        # TMDb y Wikidata para que las primeras recomendaciones salgan completas.
        con.arranque = False
        for hilo in EN_SEGUNDO_PLANO:      # que no haya dos TMDb a la vez
            hilo.join()
        completar_con_tmdb(bd)
        print("\nPrimeras recomendaciones listas.")
        sys.stdout.flush()
    for uid, nombre, _ in nuevas:
        print(f"\n3. Resto de favoritas de {nombre or uid} (hasta el 7)")
        seguir = json.loads(valor(bd, f"alma_vuelta1:{uid}") or "{}")
        for filtro, tipo in LISTAS_ALMA:
            if filtro in seguir and not seguir[filtro]:
                continue            # esa lista ya se leyó entera en la primera vuelta
            print(f" {tipo}")
            descargar_lista(con, bd, uid, True, filtro, primera=seguir.get(filtro) or 1)
        bd.execute("UPDATE almas SET actualizada = ? WHERE usuario_id = ?", (hoy, uid))
        bd.commit()
        hizo_algo = True
        reparto.sorbo()

    for tipo, fa_id, nombre in corrientes_pendientes(bd):
        print("\n4. Corriente:", end="")
        descargar_corriente(con, bd, tipo, fa_id, nombre)
        apuntar(bd, f"corriente:{tipo}:{fa_id}", hoy)
        hizo_algo = True
        reparto.sorbo()

    pendientes = fichas_pendientes(bd)
    if pendientes:
        print(f"\n5. Fichas de tus películas ({len(pendientes)} pendientes)")
    for i, pid in enumerate(pendientes, 1):
        r = con.get(f"https://www.filmaffinity.com/es/film{pid}.html")
        if r.status_code == 200:
            guardar_ficha(bd, pid, leer_ficha(r.text))
            bd.commit()
            if i % 10 == 0:
                print(f"  {i}/{len(pendientes)} fichas")
        hizo_algo = True
        if i % 5 == 0:
            reparto.sorbo()
    # Lo que quede del cupo de amigos (tus amigos van aparte y no cambian tus
    # recomendaciones; lo que no quepa, en la pasada siguiente, dentro de 3 horas)
    reparto.resto()
    if reparto.hechas:
        print(f"\nVotos de amigos: {reparto.hechas} páginas en esta pasada.")
        hizo_algo = True
    return hizo_algo


def completar_con_tmdb(bd):
    """Completa lo nuevo con Wikidata y TMDb. No gasta peticiones de FilmAffinity."""
    hoy = date.today()

    def toca(clave, dias):
        hecha = valor(bd, clave)
        return not hecha or date.fromisoformat(hecha) <= hoy - timedelta(days=dias)

    def lanzar(texto, script, *argumentos):
        print(f"\n{texto}")
        sys.stdout.flush()
        codigo = ejecutar(config.comando(script, *argumentos))
        if PARAR.is_set():
            raise Parado()
        return codigo == 0

    # Letterboxd: su RSS público (otro servidor, no gasta FilmAffinity); se limita solo
    # a una lectura cada 3 horas y deja propuestas en Ajustes y en «Hoy en Kinora»
    try:
        import letterboxd
        nuevas = letterboxd.actualizar_desde_rss()
        if nuevas:
            print(f"\nLetterboxd: {nuevas} notas nuevas para poner en FilmAffinity.")
    except Exception as error:
        print(f"\nNo he podido mirar Letterboxd ({error}).")
    if toca("wikidata", DIAS_WIKIDATA):
        if lanzar("Correspondencias FilmAffinity-TMDb de Wikidata...", "wikidata"):
            apuntar(bd, "wikidata", hoy.isoformat())
    if not config.token_tmdb():
        print("\nFalta la clave de TMDb (Ajustes en la ventana): sin ella no completo "
              "géneros, palabras clave ni recomendaciones de TMDb.")
        return
    lanzar("Completando con TMDb las películas nuevas...", "completar_tmdb", "todas")
    lanzar("Créditos y productoras...", "completar_creditos")
    lanzar("Sagas...", "completar_colecciones")
    if toca("estrenos", DIAS_ESTRENOS):
        if lanzar("Estrenos recientes para la sección Sugerencias...", "estrenos"):
            apuntar(bd, "estrenos", hoy.isoformat())
    # Dónde ver en España (JustWatch vía TMDb): una tanda, lo que falta o tiene más de 7 días
    lanzar("Dónde ver cada película en España...", "donde_ver")
    if toca("relaciones", DIAS_RELACIONES):
        if lanzar("Secuelas, precuelas y remakes de Wikidata...", "relaciones_wikidata"):
            apuntar(bd, "relaciones", hoy.isoformat())


EN_SEGUNDO_PLANO = []      # hilos de TMDb lanzados durante la pasada


def tmdb_en_segundo_plano(bd):
    """Lanza Wikidata y TMDb mientras sigo con FilmAffinity (son servidores distintos,
    así que no suma peticiones a FilmAffinity). Avisa con «[TMDb] ...» al terminar."""
    entorno = {k: v for k, v in os.environ.items() if k != "CINE_JOYAS_SALIDA"}

    def tarea():
        # Conexión propia: sqlite no comparte conexiones entre hilos
        bd_hilo = config.conectar(RUTA_BD)
        try:
            for script, argumentos in (("wikidata", ()), ("completar_tmdb", ("todas",))):
                if script != "wikidata" and not config.token_tmdb():
                    break
                if PARAR.is_set():
                    return
                ejecutar(config.comando(script, *argumentos),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=entorno,
                               **({"creationflags": subprocess.CREATE_NO_WINDOW}
                                  if os.name == "nt" else {}))
                if script == "wikidata":
                    apuntar(bd_hilo, "wikidata", date.today().isoformat())
            print("[TMDb] Pósters y géneros listos.")
            sys.stdout.flush()
        finally:
            bd_hilo.close()
    hilo = threading.Thread(target=tarea, daemon=True, name="motor-tmdb")
    hilo.start()
    EN_SEGUNDO_PLANO.append(hilo)


ESTILO = []                # el hilo que mide la huella de estilo (solo uno a la vez)
MINUTOS_ESTILO = 40         # cada tanda de huellas, como mucho; luego, en la siguiente pasada


def estilo_en_segundo_plano():
    """Mide en segundo plano la huella de estilo de las películas que aún no la tienen
    (luz y color de sus fotogramas, diseño de producción y vestuario): solo TMDb, a la
    vez que FilmAffinity y sin sumarle peticiones. Una tanda por pasada, si no hay otra."""
    if not config.token_tmdb() or any(h.is_alive() for h in ESTILO):
        return
    entorno = {k: v for k, v in os.environ.items() if k != "CINE_JOYAS_SALIDA"}

    def tarea():
        ejecutar(config.comando("completar_estilo", str(MINUTOS_ESTILO)),
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=entorno,
                 **({"creationflags": subprocess.CREATE_NO_WINDOW}
                    if os.name == "nt" else {}))
    ESTILO.clear()
    hilo = threading.Thread(target=tarea, daemon=True, name="motor-estilo")
    hilo.start()
    ESTILO.append(hilo)


def cerrojo():
    """Ocupa un puerto local mientras el gestor funciona: si ya está ocupado,
    es que hay otro gestor en marcha (en otra ventana o desde la aplicación).
    Por ese puerto escucha también las órdenes de la ventana: «hola» (¿estás?),
    «ahora» (empieza ya la siguiente pasada) y «parar»."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != "nt":
        # En Linux/macOS, sin esto el puerto queda ocupado un minuto tras cerrar (TIME_WAIT).
        # En Windows no hace falta, y allí permitiría que otro proceso lo compartiera.
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", PUERTO_CERROJO))
        s.listen(4)
    except OSError:
        return None
    threading.Thread(target=escuchar, args=(s,), daemon=True).start()
    return s


def escuchar(s):
    while True:
        try:
            cliente, _ = s.accept()
        except OSError:
            return
        with cliente:
            try:
                cliente.settimeout(5)
                orden = cliente.recv(64).decode("ascii", "ignore").strip().lower()
                cliente.sendall(b"si\n")
            except OSError:
                continue
        if orden == "ahora":
            AHORA.set()
        elif orden == "parar":
            parar()
        elif orden == "con_ventana":        # la ventana está abierta: sobra el icono
            bandeja.mostrar(False)
        elif orden == "sin_ventana":        # se ha cerrado la ventana: el icono junto al reloj
            bandeja.mostrar(True)


def parar():
    # Primero el plazo: si en 20 s no ha terminado por las buenas, termina igual (lo
    # descargado ya está guardado). Va antes que nada para que ningún paso lo impida.
    plazo = threading.Timer(20, lambda: os._exit(0))
    plazo.daemon = True
    plazo.start()
    PARAR.set()
    AHORA.set()
    for hijo in list(HIJOS):           # TMDb, Wikidata...: también se paran
        try:
            hijo.terminate()
        except OSError:
            pass
    # El icono se quita aparte: en Windows, quitarlo desde otro hilo puede tardar
    threading.Thread(target=bandeja.quitar, daemon=True).start()


HIJOS = set()     # procesos auxiliares en marcha (TMDb, Wikidata...)


EN_PROCESO = threading.Lock()   # en el móvil, los scripts auxiliares de uno en uno


def ejecutar_en_proceso(script, argumentos):
    """En Android (sin procesos aparte): el script corre aquí mismo, como si lo hubieran
    lanzado con «python script.py argumentos». Devuelve su código de salida."""
    import runpy
    with EN_PROCESO:
        guardado = sys.argv
        sys.argv = [f"{script}.py", *argumentos]
        try:
            runpy.run_module(script, run_name="__main__")
            return 0
        except SystemExit as salida:
            if salida.code not in (None, 0):
                print(salida.code if isinstance(salida.code, str) else
                      f"{script} ha terminado con el código {salida.code}")
                return salida.code if isinstance(salida.code, int) else 1
            return 0
        except Exception:
            traceback.print_exc()
            return 1
        finally:
            sys.argv = guardado
            sys.stdout.flush()


def ejecutar(orden, **opciones):
    """Como subprocess.run, pero si piden parar, cierra el proceso auxiliar al momento.
    Devuelve el código de salida (o None si se ha parado)."""
    if orden and orden[0] == config.EN_PROCESO_MARCA:
        return ejecutar_en_proceso(orden[1], orden[2:])
    hijo = subprocess.Popen(orden, **opciones)
    HIJOS.add(hijo)
    try:
        while True:
            try:
                return hijo.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                if PARAR.is_set():
                    hijo.terminate()
                    try:
                        hijo.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        hijo.kill()
                    return None
    finally:
        HIJOS.discard(hijo)


def apuntar_pid():
    """La ventana lo usa si alguna vez el gestor no atiende a «parar»."""
    try:
        RUTA_PID.parent.mkdir(exist_ok=True)
        RUTA_PID.write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        pass


RUTA_PID = Path("datos") / "gestor.pid"


def redirigir_salida():
    """Arrancado por Windows, sin ventana: escribe en datos/salida_gestor.txt, que la
    ventana lee al abrirse (y lo heredan TMDb y Wikidata)."""
    SALIDA.parent.mkdir(exist_ok=True)
    os.environ["CINE_JOYAS_SALIDA"] = str(SALIDA.resolve())
    sys.stdout = sys.stderr = open(SALIDA, "w", encoding="utf-8", errors="replace",
                                   buffering=1)
    sys._cine_joyas_salida = True


def empezar_salida():
    """Cada pasada empieza con la salida en blanco, para que no crezca sin fin."""
    if os.environ.get("CINE_JOYAS_SALIDA"):
        try:
            sys.stdout.flush()
            sys.stdout.seek(0)
            sys.stdout.truncate(0)
        except (OSError, ValueError):
            pass


def main():
    argumentos = [a.lower() for a in sys.argv[1:]]
    estado = leer_estado()
    bd = preparar_bd()

    if "estado" in argumentos:
        mostrar_estado(bd, estado)
        return

    if "oculto" in argumentos and not os.environ.get("CINE_JOYAS_SALIDA"):
        redirigir_salida()
    config.usuario_o_salir()
    candado = cerrojo()
    if candado is None:
        print("El gestor ya está en marcha en otra ventana. No lanzo otro para no "
              "duplicar las peticiones a FilmAffinity.")
        sys.exit(2)
    apuntar_pid()
    if "freno-reciente" in argumentos:
        estado["ultimo_freno"] = datetime.now().isoformat(timespec="seconds")
        estado["ritmo"] = min(estado["ritmo"], RITMO_INICIAL)
        estado["desde"] = estado["ultimo_freno"]
        guardar_estado(estado)
        print(f"Apuntado. No pediré nada en las próximas {HORAS_TRAS_FRENO} horas.")

    continuo = "continuo" in argumentos
    if continuo:
        # Icono junto al reloj, solo cuando no hay ventana abierta
        bandeja.iniciar(al_revisar=AHORA.set, al_detener=parar,
                        visible="con_ventana" not in argumentos)
    primera_pasada = True
    while True:
        if not primera_pasada:
            empezar_salida()
        primera_pasada = False
        AHORA.clear()
        estilo_en_segundo_plano()
        if continuo:
            print("Modo continuo: sigo actualizando aunque se cierre la ventana.")
            bandeja.titulo("recopilando información en segundo plano")
        try:
            esperar_tras_freno(estado)
            ajustar_ritmo(estado)
            print(f"\nEmpiezo a {estado['ritmo']} peticiones por hora "
                  f"(una cada {3600 / estado['ritmo']:.0f} s de media).")
            con = ConexionPrudente(estado)
            hizo_algo = una_pasada(bd, con)
            guardar_estado(estado)
            if hizo_algo:
                completar_con_tmdb(bd)
            else:
                print("\nTodo al día.")
        except Frenado as e:
            print(f"\n{e}.")
            bandeja.titulo("FilmAffinity pide una pausa; seguiré después")
            guardar_estado(estado)
            if not continuo:
                return
            continue
        except (KeyboardInterrupt, Parado):
            bandeja.quitar()
            guardar_estado(estado)
            print("\nParado. Al relanzarlo seguirá por donde iba.")
            sys.stdout.flush()
            return
        except Exception:
            # Un fallo inesperado no debe dejar de actualizar tus votos para siempre
            # (el 13/12 una pasada se cayó y no volvió a mirar nada en todo el día).
            if not continuo:
                raise
            traceback.print_exc()
            guardar_estado(estado)
            print(f"\nLa pasada ha fallado; lo reintento en {MINUTOS_TRAS_FALLO} min.")
            bandeja.titulo("un fallo en la pasada; lo reintento en un rato")
            sys.stdout.flush()
            AHORA.wait(MINUTOS_TRAS_FALLO * 60)
            if PARAR.is_set():
                bandeja.quitar()
                return
            continue
        if not continuo:
            print(f"\nPasada terminada a las {datetime.now():%H:%M}.")
            return
        siguiente = datetime.now() + timedelta(hours=HORAS_ENTRE_PASADAS)
        print(f"\nPasada terminada a las {datetime.now():%H:%M}. "
              f"Siguiente revisión a las {siguiente:%H:%M}.")
        bandeja.titulo(f"todo al día · próxima revisión a las {siguiente:%H:%M}")
        sys.stdout.flush()
        while not AHORA.is_set() and not PARAR.is_set():
            queda = (siguiente - datetime.now()).total_seconds()
            if queda <= 0:
                break
            if AHORA.wait(min(queda, MINUTOS_VOTOS_RECIENTES * 60)) or PARAR.is_set():
                break
            if (siguiente - datetime.now()).total_seconds() > 60:
                vistazo_mis_votos(bd, estado)
        if PARAR.is_set():
            bandeja.quitar()
            print("\nParado. Al relanzarlo seguirá por donde iba.")
            sys.stdout.flush()
            return


if __name__ == "__main__":
    main()
