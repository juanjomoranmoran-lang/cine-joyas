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

Primera vez: las 30 primeras peticiones van algo más rápidas (una cada 30 s de media,
lejos del freno medido de 86 en 9 minutos), para que una instalación nueva tenga tus
votos recientes en un cuarto de hora. Después, el ritmo prudente de siempre.

Tras cada pasada completa con TMDb y Wikidata lo nuevo (eso no gasta peticiones de
FilmAffinity): correspondencias, datos de TMDb, créditos, sagas y relaciones.
"""
import gzip
import hashlib
import json
import random
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from descargar_votos import CABECERAS, RUTA_BD, ESQUEMA as ESQUEMA_VOTOS, descargar_lista
from descargar_corrientes import CORRIENTES, ESQUEMA as ESQUEMA_ETIQUETAS, descargar_corriente
from enriquecer_fichas import ESQUEMA as ESQUEMA_FICHAS, leer_ficha, guardar_ficha
from red import Frenado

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
ARRANQUE_PETICIONES = 30    # en una instalación nueva, las primeras peticiones...
ARRANQUE_RITMO = 120        # ...van a este ritmo (una cada 30 s de media)
NOTA_PRIMERA_VUELTA = 9     # primera vuelta por las almas nuevas: solo sus 9 y 10
DIAS_WIKIDATA = 30          # cada cuánto se renueva la tabla de correspondencias
DIAS_RELACIONES = 7
PUERTO_CERROJO = 47231      # sirve para saber si ya hay un gestor funcionando
LISTAS_ALMA = [("type:movies", "Películas"), ("type:series", "Series"),
               ("type:documentary", "Documentales")]


# ---------------------------------------------------------------------------
# Estado persistente: ritmo actual y frenos
# ---------------------------------------------------------------------------

def leer_estado():
    if ESTADO.exists():
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    return {"ritmo": RITMO_INICIAL, "ultimo_freno": None,
            "desde": datetime.now().isoformat(timespec="seconds"), "peticiones": 0}


def guardar_estado(estado):
    ESTADO.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")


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
        while datetime.now() < libre:
            time.sleep(60)


# ---------------------------------------------------------------------------
# Conexión prudente: ritmo constante, sin reintentos ante un freno
# ---------------------------------------------------------------------------

class ConexionPrudente:
    def __init__(self, estado):
        self.estado = estado
        self.sesion = requests.Session()
        self.sesion.headers.update(CABECERAS)
        self.ultima = 0.0

    def get(self, url, **kwargs):
        # Ritmo constante: intervalo medio = 3600 / ritmo, con un poco de variación
        ritmo = self.estado["ritmo"]
        if (self.estado.get("peticiones", 0) < ARRANQUE_PETICIONES
                and not self.estado.get("ultimo_freno")):
            ritmo = max(ritmo, ARRANQUE_RITMO)     # instalación nueva: arranque algo más ágil
        intervalo = 3600 / ritmo * random.uniform(0.8, 1.2)
        espera = self.ultima + intervalo - time.time()
        if espera > 0:
            time.sleep(espera)

        for intento in range(3):              # solo se reintentan los fallos de red
            try:
                r = self.sesion.get(url, timeout=30, **kwargs)
                break
            except requests.RequestException as e:
                anotar(url, "error", type(e).__name__)
                time.sleep(120)
        else:
            raise Frenado("la red falla repetidamente")
        self.ultima = time.time()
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
        if self.estado["peticiones"] % 20 == 0:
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
    return valor(bd, "mis_votos") != date.today().isoformat()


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
    for tipo, fa_id, nombre in CORRIENTES:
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


def una_pasada(bd, con):
    """Recorre las tareas por orden de prioridad. Devuelve True si hizo algo."""
    hizo_algo = False
    hoy = date.today().isoformat()

    if pendiente_mis_votos(bd):
        if valor(bd, "mis_votos") and not valor(bd, "mis_votos_completos"):
            apuntar(bd, "mis_votos_completos", "si")   # instalaciones anteriores a esta versión
        if valor(bd, "mis_votos_completos"):
            print("\n1. Tus votos nuevos")
            descargar_lista(con, bd, MI_USUARIO, False)
        else:
            # Primera descarga de todos tus votos; si se corta, sigue por la misma página
            primera = int(valor(bd, "mis_votos_pagina") or 1)
            print("\n1. Todos tus votos" + (f" (sigo por la página {primera})" if primera > 1
                                            else ""))
            descargar_lista(con, bd, MI_USUARIO, False, primera=primera, completa=True,
                            al_guardar=lambda p: apuntar(bd, "mis_votos_pagina", p + 1))
            apuntar(bd, "mis_votos_completos", "si")
        apuntar(bd, "mis_votos", hoy)
        hizo_algo = True

    novedades, nuevas = almas_pendientes(bd)
    for uid, nombre, actualizada in novedades:
        print(f"\n2. Novedades de {nombre or uid}")
        descargar_lista(con, bd, uid, False, desde=actualizada)
        bd.execute("UPDATE almas SET actualizada = ? WHERE usuario_id = ?", (hoy, uid))
        bd.commit()
        hizo_algo = True
    # Primera vuelta: los 9 y 10 de todas las almas nuevas; segunda: hasta el 7
    for uid, nombre, _ in nuevas:
        if valor(bd, f"alma_vuelta1:{uid}"):
            continue
        print(f"\n3. Lo que más adora {nombre or uid} (9 y 10)")
        seguir = {}
        for filtro, tipo in LISTAS_ALMA:
            print(f" {tipo}")
            progreso = {}
            descargar_lista(con, bd, uid, True, filtro, nota_corte=NOTA_PRIMERA_VUELTA,
                            progreso=progreso)
            seguir[filtro] = progreso.get("pagina")
        apuntar(bd, f"alma_vuelta1:{uid}", json.dumps(seguir))
        hizo_algo = True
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

    for tipo, fa_id, nombre in corrientes_pendientes(bd):
        print("\n4. Corriente:", end="")
        descargar_corriente(con, bd, tipo, fa_id, nombre)
        apuntar(bd, f"corriente:{tipo}:{fa_id}", hoy)
        hizo_algo = True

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
    return hizo_algo


def completar_con_tmdb(bd):
    """Completa lo nuevo con Wikidata y TMDb. No gasta peticiones de FilmAffinity."""
    hoy = date.today()

    def toca(clave, dias):
        hecha = valor(bd, clave)
        return not hecha or date.fromisoformat(hecha) <= hoy - timedelta(days=dias)

    def lanzar(texto, *orden):
        print(f"\n{texto}")
        return subprocess.run([sys.executable, "-u", *orden]).returncode == 0

    if toca("wikidata", DIAS_WIKIDATA):
        if lanzar("Correspondencias FilmAffinity-TMDb de Wikidata...", "wikidata.py"):
            apuntar(bd, "wikidata", hoy.isoformat())
    if not config.leer_env().get("TMDB_TOKEN"):
        print("\nFalta la clave de TMDb (Ajustes en la ventana): sin ella no completo "
              "géneros, palabras clave ni recomendaciones de TMDb.")
        return
    lanzar("Completando con TMDb las películas nuevas...", "completar_tmdb.py", "todas")
    lanzar("Créditos y productoras...", "completar_creditos.py")
    lanzar("Sagas...", "completar_colecciones.py")
    if toca("relaciones", DIAS_RELACIONES):
        if lanzar("Secuelas, precuelas y remakes de Wikidata...", "relaciones_wikidata.py"):
            apuntar(bd, "relaciones", hoy.isoformat())


def cerrojo():
    """Ocupa un puerto local mientras el gestor funciona: si ya está ocupado,
    es que hay otro gestor en marcha (en otra ventana o desde la aplicación)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PUERTO_CERROJO))
    except OSError:
        return None
    return s


def main():
    argumentos = [a.lower() for a in sys.argv[1:]]
    estado = leer_estado()
    bd = preparar_bd()

    if "estado" in argumentos:
        mostrar_estado(bd, estado)
        return

    config.usuario_o_salir()
    candado = cerrojo()
    if candado is None:
        print("El gestor ya está en marcha en otra ventana. No lanzo otro para no "
              "duplicar las peticiones a FilmAffinity.")
        sys.exit(2)
    if "freno-reciente" in argumentos:
        estado["ultimo_freno"] = datetime.now().isoformat(timespec="seconds")
        estado["ritmo"] = min(estado["ritmo"], RITMO_INICIAL)
        estado["desde"] = estado["ultimo_freno"]
        guardar_estado(estado)
        print(f"Apuntado. No pediré nada en las próximas {HORAS_TRAS_FRENO} horas.")

    continuo = "continuo" in argumentos
    while True:
        esperar_tras_freno(estado)
        ajustar_ritmo(estado)
        print(f"\nEmpiezo a {estado['ritmo']} peticiones por hora "
              f"(una cada {3600 / estado['ritmo']:.0f} s de media).")
        con = ConexionPrudente(estado)
        try:
            hizo_algo = una_pasada(bd, con)
            guardar_estado(estado)
            if hizo_algo:
                completar_con_tmdb(bd)
            else:
                print("\nTodo al día.")
        except Frenado as e:
            print(f"\n{e}.")
            guardar_estado(estado)
            if not continuo:
                return
            continue
        except KeyboardInterrupt:
            guardar_estado(estado)
            print("\nParado. Al relanzarlo seguirá por donde iba.")
            return
        if not continuo:
            return
        print("\nEspero 6 horas antes de la siguiente pasada...")
        time.sleep(6 * 3600)


if __name__ == "__main__":
    main()
