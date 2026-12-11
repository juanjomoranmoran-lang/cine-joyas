"""
Descarga de Wikidata la correspondencia entre fichas de FilmAffinity, TMDb e IMDb.
Wikidata es una base de datos abierta, así que no gastamos peticiones de FilmAffinity.
"""
import sqlite3

import requests

from descargar_votos import RUTA_BD, ESQUEMA as ESQUEMA_VOTOS

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)

# P480 = número de FilmAffinity, P4947 = TMDb (película),
# P4983 = TMDb (serie), P345 = IMDb
CONSULTA = """
SELECT ?fa ?tmdb ?tmdbtv ?imdb WHERE {
  ?item wdt:P480 ?fa .
  OPTIONAL { ?item wdt:P4947 ?tmdb . }
  OPTIONAL { ?item wdt:P4983 ?tmdbtv . }
  OPTIONAL { ?item wdt:P345 ?imdb . }
}
"""

ESQUEMA = """
CREATE TABLE IF NOT EXISTS correspondencias (
    fa_id INTEGER PRIMARY KEY, tmdb_pelicula INTEGER, tmdb_serie INTEGER, imdb TEXT
);
"""


def numero(texto):
    return int(texto) if texto and texto.isdigit() else None


def main():
    print("Consultando Wikidata (puede tardar uno o dos minutos)...")
    r = requests.get(
        "https://query.wikidata.org/sparql",
        params={"query": CONSULTA, "format": "json"},
        headers={"User-Agent": "cine-joyas/0.1 (proyecto personal de recomendacion de cine)",
                 "Accept": "application/sparql-results+json"},
        timeout=300,
    )
    r.raise_for_status()
    filas = r.json()["results"]["bindings"]

    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA_VOTOS)
    bd.executescript(ESQUEMA)

    guardadas = 0
    for f in filas:
        fa = numero(f.get("fa", {}).get("value"))
        if not fa:
            continue
        bd.execute("INSERT OR REPLACE INTO correspondencias VALUES (?, ?, ?, ?)",
                   (fa,
                    numero(f.get("tmdb", {}).get("value")),
                    numero(f.get("tmdbtv", {}).get("value")),
                    f.get("imdb", {}).get("value")))
        guardadas += 1
    bd.commit()

    total, en_wikidata, con_tmdb = bd.execute("""
        SELECT COUNT(*),
               COUNT(c.fa_id),
               SUM(CASE WHEN c.tmdb_pelicula IS NOT NULL OR c.tmdb_serie IS NOT NULL
                        THEN 1 ELSE 0 END)
        FROM votos v LEFT JOIN correspondencias c ON c.fa_id = v.pelicula_id
        WHERE v.usuario_id = ?
    """, (MI_USUARIO,)).fetchone()

    print(f"Correspondencias descargadas: {guardadas}")
    print(f"De tus {total} votos: {en_wikidata} están en Wikidata "
          f"y {con_tmdb} tienen su ficha de TMDb identificada")
    bd.close()


if __name__ == "__main__":
    main()