"""
Completa tus películas con datos de TMDb (géneros, palabras clave,
recomendaciones y plataformas en España), usando las correspondencias de Wikidata.

Uso:
    python completar_tmdb.py          -> las películas que has votado
    python completar_tmdb.py todas    -> también las candidatas (corrientes, similares...)
"""
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import requests

from descargar_votos import RUTA_BD, ESQUEMA as ESQUEMA_VOTOS
from wikidata import ESQUEMA as ESQUEMA_WIKIDATA

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
API = "https://api.themoviedb.org/3"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tmdb (
    fa_id INTEGER PRIMARY KEY, tmdb_id INTEGER, tipo TEXT,
    titulo_original TEXT, idioma_original TEXT, fecha TEXT, duracion INTEGER,
    generos TEXT, sinopsis TEXT, nota_tmdb REAL, votos_tmdb INTEGER,
    popularidad REAL, poster TEXT, actualizado TEXT
);
CREATE TABLE IF NOT EXISTS tmdb_palabras (
    fa_id INTEGER, palabra_id INTEGER, palabra TEXT,
    PRIMARY KEY (fa_id, palabra_id)
);
CREATE TABLE IF NOT EXISTS tmdb_recomendadas (
    fa_id INTEGER, tmdb_id INTEGER, tipo TEXT, titulo TEXT, posicion INTEGER,
    PRIMARY KEY (fa_id, tmdb_id, tipo)
);
CREATE TABLE IF NOT EXISTS tmdb_plataformas (
    fa_id INTEGER, modalidad TEXT, plataforma TEXT,
    PRIMARY KEY (fa_id, modalidad, plataforma)
);
CREATE INDEX IF NOT EXISTS idx_palabras ON tmdb_palabras (palabra_id);
"""

MODALIDADES = {"flatrate": "Suscripción", "rent": "Alquiler", "buy": "Compra",
               "free": "Gratis", "ads": "Gratis con anuncios"}


def leer_token():
    """La clave de Ajustes (.env, que no se sube a GitHub) o la incluida en el ejecutable."""
    token = config.token_tmdb()
    if not token:
        raise SystemExit("No encuentro la clave de TMDb (TMDB_TOKEN en el archivo .env)")
    return token


def pedir(sesion, ruta, **parametros):
    """Pide un dato a TMDb, esperando lo que nos indique si vamos demasiado rápido."""
    for _ in range(5):
        r = sesion.get(f"{API}{ruta}", params=parametros, timeout=20)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", 2)))
            continue
        return r
    return r


def guardar(bd, fa_id, tipo, d):
    hoy = date.today().isoformat()
    es_peli = tipo == "pelicula"
    duracion = d.get("runtime") if es_peli else (d.get("episode_run_time") or [None])[0]

    bd.execute("INSERT OR REPLACE INTO tmdb VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        fa_id, d["id"], tipo,
        d.get("original_title") if es_peli else d.get("original_name"),
        d.get("original_language"),
        d.get("release_date") if es_peli else d.get("first_air_date"),
        duracion,
        ", ".join(g["name"] for g in d.get("genres", [])),
        d.get("overview"), d.get("vote_average"), d.get("vote_count"),
        d.get("popularity"), d.get("poster_path"), hoy,
    ))

    # Palabras clave (las películas y las series las devuelven con nombres distintos)
    palabras = d.get("keywords", {})
    palabras = palabras.get("keywords") or palabras.get("results") or []
    bd.execute("DELETE FROM tmdb_palabras WHERE fa_id = ?", (fa_id,))
    for p in palabras:
        bd.execute("INSERT OR IGNORE INTO tmdb_palabras VALUES (?, ?, ?)",
                   (fa_id, p["id"], p["name"]))

    # Lo que TMDb recomienda a quien vio esta película
    bd.execute("DELETE FROM tmdb_recomendadas WHERE fa_id = ?", (fa_id,))
    for i, rec in enumerate(d.get("recommendations", {}).get("results", []), 1):
        rec_tipo = "serie" if rec.get("media_type") == "tv" else "pelicula"
        bd.execute("INSERT OR IGNORE INTO tmdb_recomendadas VALUES (?, ?, ?, ?, ?)",
                   (fa_id, rec["id"], rec_tipo, rec.get("title") or rec.get("name"), i))

    # Dónde verla en España
    bd.execute("DELETE FROM tmdb_plataformas WHERE fa_id = ?", (fa_id,))
    espana = d.get("watch/providers", {}).get("results", {}).get("ES", {})
    for clave, modalidad in MODALIDADES.items():
        for prov in espana.get(clave, []):
            bd.execute("INSERT OR IGNORE INTO tmdb_plataformas VALUES (?, ?, ?)",
                       (fa_id, modalidad, prov["provider_name"]))


def main():
    todas = len(sys.argv) > 1 and sys.argv[1] == "todas"
    config.usuario_o_salir()
    token = leer_token()
    hoy = date.today().isoformat()

    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA_VOTOS)
    bd.executescript(ESQUEMA_WIKIDATA)
    bd.executescript(ESQUEMA)

    if todas:
        consulta = """
            SELECT c.fa_id, c.tmdb_pelicula, c.tmdb_serie
            FROM correspondencias c
            WHERE (c.fa_id IN (SELECT id FROM peliculas)
                   OR c.tmdb_pelicula IN (
                        SELECT r.tmdb_id FROM tmdb_recomendadas r
                        JOIN votos v ON v.pelicula_id = r.fa_id
                        WHERE v.usuario_id = ? AND v.nota >= 7 AND r.tipo = 'pelicula')
                   OR c.tmdb_serie IN (
                        SELECT r.tmdb_id FROM tmdb_recomendadas r
                        JOIN votos v ON v.pelicula_id = r.fa_id
                        WHERE v.usuario_id = ? AND v.nota >= 7 AND r.tipo = 'serie'))
              AND (c.tmdb_pelicula IS NOT NULL OR c.tmdb_serie IS NOT NULL)
              AND c.fa_id NOT IN (SELECT fa_id FROM tmdb)
        """
        pendientes = bd.execute(consulta, (MI_USUARIO, MI_USUARIO)).fetchall()
    else:
        consulta = """
            SELECT c.fa_id, c.tmdb_pelicula, c.tmdb_serie
            FROM votos v JOIN correspondencias c ON c.fa_id = v.pelicula_id
            WHERE v.usuario_id = ?
              AND (c.tmdb_pelicula IS NOT NULL OR c.tmdb_serie IS NOT NULL)
              AND c.fa_id NOT IN (SELECT fa_id FROM tmdb)
        """
        pendientes = bd.execute(consulta, (MI_USUARIO,)).fetchall()
    print(f"Películas por completar con TMDb: {len(pendientes)}")

    sesion = requests.Session()
    sesion.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    extras = "keywords,recommendations,watch/providers"
    no_encontradas = 0

    for i, (fa_id, peli, serie) in enumerate(pendientes, 1):
        tipo, tmdb_id = ("pelicula", peli) if peli else ("serie", serie)
        ruta = f"/movie/{tmdb_id}" if peli else f"/tv/{tmdb_id}"
        r = pedir(sesion, ruta, language="es-ES", append_to_response=extras)

        if r.status_code == 401:
            raise SystemExit("TMDb rechaza el token: revisa el archivo .env")
        if r.status_code == 404:
            # La apuntamos igualmente para no volver a pedirla cada vez
            bd.execute("INSERT OR REPLACE INTO tmdb (fa_id, tmdb_id, tipo, actualizado) "
                       "VALUES (?, ?, ?, ?)", (fa_id, tmdb_id, tipo, hoy))
            bd.commit()
            no_encontradas += 1
            continue
        if r.status_code != 200:
            print(f"  {fa_id}: código {r.status_code}, la salto")
            continue

        guardar(bd, fa_id, tipo, r.json())
        bd.commit()           # cada una por separado: nunca bloquear la base de datos
        if i % 100 == 0:
            print(f"  {i}/{len(pendientes)}")
        time.sleep(0.05)   # un respiro mínimo; TMDb admite mucho más

    bd.commit()
    print(f"\nListo. No encontradas en TMDb: {no_encontradas}")

    print("\nUn aperitivo: las palabras clave que más se repiten en tus películas de 8 o más")
    for palabra, veces in bd.execute("""
        SELECT p.palabra, COUNT(*) AS n
        FROM votos v JOIN tmdb_palabras p ON p.fa_id = v.pelicula_id
        WHERE v.usuario_id = ? AND v.nota >= 8
        GROUP BY p.palabra ORDER BY n DESC LIMIT 15
    """, (MI_USUARIO,)):
        print(f"  {veces:>3}  {palabra}")

    bd.close()


if __name__ == "__main__":
    main()