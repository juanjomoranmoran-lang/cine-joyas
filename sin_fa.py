"""
Cine Joyas sin FilmAffinity: para quien no tiene cuenta (o no la quiere usar).

Todo sale de TMDb y de lo que votes en la aplicación:
  - Para conocerte: eliges lo que te gusta (géneros, épocas, qué quieres ver) y votas
    películas conocidas de una cuadrícula. Con unas 20 ya se puede recomendar.
  - Para recomendar: por cada película que te gustó, sus «recomendadas» de TMDb, pesadas
    por tu nota; lo que no te gustó resta. Encima, tus géneros y palabras clave favoritos
    (según tus notas) y lo bien valorada que está. Nada de almas gemelas.
  - Tus votos van en cine.db (sf_votos), así que viajan en tu copia de Google Drive.

Las películas van por su número de TMDb. Se activa con config «modo» = «sin_fa».

Uso en la consola:
    python sin_fa.py                -> tus votos y tus 15 primeras recomendaciones
"""
import json
import math
import sqlite3
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import requests

import config
from completar_tmdb import API, pedir
from descargar_votos import RUTA_BD

CLAVE_MODO = "modo"
MINIMO_VOTOS = 20            # con cuántos votos se enseñan ya recomendaciones
VOTOS_TMDB_MINIMOS = 150     # para recomendar: películas con algo de público en TMDb
DIAS_CACHE = 30
POSTER = "https://image.tmdb.org/t/p/w342"

GENEROS = {28: "Acción", 12: "Aventura", 16: "Animación", 35: "Comedia", 80: "Crimen",
           99: "Documental", 18: "Drama", 10751: "Familia", 14: "Fantasía", 36: "Historia",
           27: "Terror", 10402: "Música", 9648: "Misterio", 10749: "Romance",
           878: "Ciencia ficción", 53: "Suspense", 10752: "Bélica", 37: "Western"}
DECADAS = [1920, 1930, 1940, 1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS sf_votos (tmdb_id INTEGER PRIMARY KEY, nota INTEGER, fecha TEXT);
CREATE TABLE IF NOT EXISTS sf_no_vistas (tmdb_id INTEGER PRIMARY KEY, fecha TEXT);
CREATE TABLE IF NOT EXISTS sf_peliculas (
    tmdb_id INTEGER PRIMARY KEY, titulo TEXT, original TEXT, anio INTEGER, generos TEXT,
    poster TEXT, nota REAL, votos INTEGER, popularidad REAL, sinopsis TEXT, actualizada TEXT);
CREATE TABLE IF NOT EXISTS sf_recomendadas (
    origen INTEGER, tmdb_id INTEGER, puesto INTEGER, PRIMARY KEY (origen, tmdb_id));
CREATE TABLE IF NOT EXISTS sf_pedidas (origen INTEGER PRIMARY KEY, fecha TEXT);
CREATE TABLE IF NOT EXISTS sf_palabras (tmdb_id INTEGER, palabra TEXT,
    PRIMARY KEY (tmdb_id, palabra));
"""

_cerrojo = threading.Lock()


def activo():
    return config.leer(CLAVE_MODO) == "sin_fa"


def activar(si=True):
    config.guardar(CLAVE_MODO, "sin_fa" if si else None)


def conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=60, check_same_thread=False)
    bd.executescript(ESQUEMA)
    return bd


def _sesion():
    token = config.token_tmdb()
    if not token:
        return None
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    return s


def _guardar_pelis(bd, resultados):
    hoy = date.today().isoformat()
    for d in resultados:
        if not d.get("id") or d.get("adult"):
            continue
        anio = (d.get("release_date") or "")[:4]
        bd.execute("INSERT OR REPLACE INTO sf_peliculas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (d["id"], d.get("title"), d.get("original_title"),
                    int(anio) if anio.isdigit() else None,
                    json.dumps(d.get("genre_ids") or []), d.get("poster_path"),
                    d.get("vote_average"), d.get("vote_count"), d.get("popularity"),
                    d.get("overview"), hoy))


# ---------- conocerte: la cuadrícula para votar ----------

def para_votar(pagina=0, generos=(), cuantas=24):
    """Películas conocidas para que votes las que hayas visto: de todas las épocas, con más
    peso a los géneros que hayas elegido. Ya guardadas, sin las votadas ni las «no vista».
    [dict] con tmdb_id, titulo, anio, poster."""
    sesion = _sesion()
    bd = conectar()
    try:
        ya = {t for (t,) in bd.execute("SELECT tmdb_id FROM sf_votos UNION "
                                       "SELECT tmdb_id FROM sf_no_vistas")}
        if sesion:
            # Una página por década (las más votadas de cada época) y, si hay géneros
            # elegidos, otra de cada uno: así salen clásicos y no solo lo último
            peticiones = [{"primary_release_date.gte": f"{d}-01-01",
                           "primary_release_date.lte": f"{d + 9}-12-31"} for d in DECADAS]
            peticiones += [{"with_genres": g} for g in generos]

            def una(extra):
                r = pedir(sesion, "/discover/movie", language="es-ES",
                          sort_by="vote_count.desc", include_adult="false",
                          page=pagina + 1, **extra)
                return r.json().get("results", []) if r.status_code == 200 else []
            with ThreadPoolExecutor(6) as hilos:
                listas = list(hilos.map(una, peticiones))
            with _cerrojo:
                for lista in listas:
                    _guardar_pelis(bd, lista)
                bd.commit()
            # Intercaladas: una de cada lista por turno
            orden, vistas = [], set()
            for i in range(20):
                for lista in listas:
                    if i < len(lista) and lista[i]["id"] not in vistas:
                        vistas.add(lista[i]["id"])
                        orden.append(lista[i]["id"])
        else:
            orden = [t for (t,) in bd.execute(
                "SELECT tmdb_id FROM sf_peliculas ORDER BY votos DESC")]
        fichas = _fichas(bd, [t for t in orden if t not in ya][:cuantas])
        return fichas
    finally:
        bd.close()


def _fichas(bd, ids):
    datos = {}
    marca = ",".join("?" * len(ids)) or "NULL"
    for fila in bd.execute(f"SELECT tmdb_id, titulo, anio, poster, generos, nota, votos, "
                           f"sinopsis, original FROM sf_peliculas WHERE tmdb_id IN ({marca})",
                           ids):
        t, titulo, anio, poster, generos, nota, votos, sinopsis, original = fila
        datos[t] = {"tmdb_id": t, "titulo": titulo, "anio": anio,
                    "poster": f"{POSTER}{poster}" if poster else None,
                    "generos": [GENEROS.get(g, "") for g in json.loads(generos or "[]")],
                    "nota_tmdb": nota, "votos_tmdb": votos, "sinopsis": sinopsis,
                    "original": original}
    return [datos[t] for t in ids if t in datos]


def votar(tmdb_id, nota):
    with _cerrojo:
        bd = conectar()
        try:
            if nota is None:
                bd.execute("DELETE FROM sf_votos WHERE tmdb_id = ?", (tmdb_id,))
            else:
                bd.execute("INSERT OR REPLACE INTO sf_votos VALUES (?, ?, ?)",
                           (tmdb_id, int(nota), datetime.now().isoformat(timespec="seconds")))
                bd.execute("DELETE FROM sf_no_vistas WHERE tmdb_id = ?", (tmdb_id,))
            bd.commit()
        finally:
            bd.close()


def no_vista(tmdb_id):
    with _cerrojo:
        bd = conectar()
        try:
            bd.execute("INSERT OR REPLACE INTO sf_no_vistas VALUES (?, ?)",
                       (tmdb_id, date.today().isoformat()))
            bd.commit()
        finally:
            bd.close()


def mis_votos():
    """{tmdb_id: (nota, fecha)}."""
    bd = conectar()
    try:
        return {t: (n, f) for t, n, f in bd.execute("SELECT tmdb_id, nota, fecha FROM sf_votos")}
    finally:
        bd.close()


def nota_de(tmdb_id):
    v = mis_votos().get(tmdb_id)
    return v[0] if v else None


# ---------- recomendar ----------

def _completar(bd, sesion, origenes):
    """Pide a TMDb las recomendadas y palabras clave de las películas que te gustaron (o
    no) y aún no tenemos, en paralelo y con su caché de 30 días."""
    hechas = {o: f for o, f in bd.execute("SELECT origen, fecha FROM sf_pedidas")}
    limite = date.fromordinal(date.today().toordinal() - DIAS_CACHE).isoformat()
    faltan = [o for o in origenes if (hechas.get(o) or "") < limite]
    if not faltan or not sesion:
        return

    def una(origen):
        r = pedir(sesion, f"/movie/{origen}/recommendations", language="es-ES", page=1)
        r2 = pedir(sesion, f"/movie/{origen}/keywords")
        return (origen, r.json().get("results", []) if r.status_code == 200 else [],
                [k["name"] for k in r2.json().get("keywords", [])]
                if r2.status_code == 200 else [])
    with ThreadPoolExecutor(6) as hilos:
        respuestas = list(hilos.map(una, faltan))
    with _cerrojo:
        hoy = date.today().isoformat()
        for origen, lista, palabras in respuestas:
            _guardar_pelis(bd, lista)
            bd.execute("DELETE FROM sf_recomendadas WHERE origen = ?", (origen,))
            for i, d in enumerate(lista):
                bd.execute("INSERT OR REPLACE INTO sf_recomendadas VALUES (?, ?, ?)",
                           (origen, d["id"], i))
            for p in palabras:
                bd.execute("INSERT OR IGNORE INTO sf_palabras VALUES (?, ?)", (origen, p))
            bd.execute("INSERT OR REPLACE INTO sf_pedidas VALUES (?, ?)", (origen, hoy))
        bd.commit()


def recomendar(cuantas=200, generos_preferidos=(), pedir_faltan=True):
    """Tus recomendaciones: [dict] con tmdb_id, titulo, anio, poster, puntos y motivo."""
    votos = mis_votos()
    bd = conectar()
    try:
        if pedir_faltan:
            _completar(bd, _sesion(), [t for t, (n, _) in votos.items() if n >= 7 or n <= 4])
        media = sum(n for n, _ in votos.values()) / len(votos) if votos else 6.5
        # Tus géneros: cuánto por encima o por debajo de tu media los puntúas
        generos_de = {t: json.loads(g or "[]") for t, g in bd.execute(
            "SELECT tmdb_id, generos FROM sf_peliculas")}
        suma, cuenta = defaultdict(float), defaultdict(int)
        for t, (n, _) in votos.items():
            for g in generos_de.get(t, []):
                suma[g] += n - media
                cuenta[g] += 1
        gusto_genero = {g: suma[g] / (cuenta[g] + 3) for g in suma}
        for g in generos_preferidos:
            gusto_genero[g] = gusto_genero.get(g, 0) + 0.6
        puntos, motivos = defaultdict(float), defaultdict(list)
        titulos = {t: n for t, n in bd.execute("SELECT tmdb_id, titulo FROM sf_peliculas")}
        for origen, t, puesto in bd.execute("SELECT origen, tmdb_id, puesto FROM sf_recomendadas"):
            nota = votos.get(origen, (None,))[0]
            if nota is None:
                continue
            peso = (nota - 6.5) * (1 - puesto / 30)
            puntos[t] += peso
            if nota >= 8:
                motivos[t].append((nota, titulos.get(origen)))
        fuera = set(votos) | {t for (t,) in bd.execute("SELECT tmdb_id FROM sf_no_vistas")}
        try:
            fuera |= {-p for (p,) in bd.execute(
                "SELECT pelicula_id FROM marcas WHERE pelicula_id < 0 AND marca IN "
                "('descartar', 'vista')")}
        except sqlite3.Error:
            pass
        filas = []
        info = {t: (n, v, a) for t, n, v, a in bd.execute(
            "SELECT tmdb_id, nota, votos, anio FROM sf_peliculas")}
        for t, p in puntos.items():
            if t in fuera or p <= 0:
                continue
            nota_t, votos_t, anio = info.get(t, (None, None, None))
            if (votos_t or 0) < VOTOS_TMDB_MINIMOS:
                continue
            p += 0.35 * ((nota_t or 6.5) - 6.8)
            p += 0.8 * sum(gusto_genero.get(g, 0) for g in generos_de.get(t, []))
            p += 0.15 * math.log10(votos_t)
            filas.append((p, t))
        filas.sort(reverse=True)
        elegidas = [t for _, t in filas[:cuantas]]
        salida = _fichas(bd, elegidas)
        for f in salida:
            t = f["tmdb_id"]
            f["puntos"] = puntos[t]
            razones = sorted(motivos[t], reverse=True)
            f["motivo"] = (("Porque te gustó " + " y ".join(
                f"«{x}»" for _, x in razones[:2] if x)) if razones else
                "Encaja con lo que te gusta")
        return salida
    finally:
        bd.close()


def resumen():
    votos = mis_votos()
    return {"votos": len(votos), "listo": len(votos) >= MINIMO_VOTOS,
            "faltan": max(0, MINIMO_VOTOS - len(votos))}


if __name__ == "__main__":
    import time
    print(resumen())
    t = time.time()
    for f in recomendar(15):
        print(f"{f['titulo']} ({f['anio']}) {f['puntos']:.2f}  {f['motivo']}")
    print(f"{time.time() - t:.1f} s")
