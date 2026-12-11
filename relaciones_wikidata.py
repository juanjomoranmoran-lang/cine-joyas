"""
Descarga de Wikidata las relaciones entre películas: precuelas y secuelas, en qué se basan
(remakes, versiones) y a qué serie de películas pertenecen.
Solo usa Wikidata, nunca FilmAffinity.

Uso:  python relaciones_wikidata.py
Se puede relanzar cuando quieras: rehace las tablas desde cero.
"""
import sqlite3
import time

import requests

import config  # noqa: F401  (para que su salida llegue a la ventana)

from descargar_votos import RUTA_BD

URL = "https://query.wikidata.org/sparql"
CABECERAS = {"User-Agent": "cine-joyas/0.1 (proyecto personal de recomendacion de cine)",
             "Accept": "application/sparql-results+json"}
TANDA = 150

# Cada propiedad de Wikidata y cómo la guardamos: (película, relación, otra película)
#   P155 "sigue a"        A sigue a B           -> (A, sigue_a, B)
#   P156 "seguida de"     A seguida de B        -> (B, sigue_a, A)
#   P144 "basada en"      A basada en B         -> (A, basada_en, B)
#   P4969 "obra derivada" A tiene derivada B    -> (B, basada_en, A)
PROPIEDADES = [("P155", "sigue_a", False), ("P156", "sigue_a", True),
               ("P144", "basada_en", False), ("P4969", "basada_en", True)]

CONSULTA_RELACION = """
SELECT ?fa ?fa2 WHERE {
  ?item wdt:%s ?otro ; wdt:P480 ?fa .
  ?otro wdt:P480 ?fa2 .
}
"""

CONSULTA_SERIES = """
SELECT ?fa ?serie WHERE {
  ?item wdt:P179 ?serie ; wdt:P480 ?fa .
}
"""

# Títulos de películas que no tenemos, buscadas por su número de FilmAffinity
CONSULTA_TITULOS = """
SELECT ?fa ?titulo WHERE {
  VALUES ?fa { %s }
  ?item wdt:P480 ?fa .
  SERVICE wikibase:label { bd:serviceParam wikibase:language "es,en".
                           ?item rdfs:label ?titulo . }
}
"""

# Nombres de las series de películas
CONSULTA_NOMBRES = """
SELECT ?serie ?nombre WHERE {
  VALUES ?serie { %s }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "es,en".
                           ?serie rdfs:label ?nombre . }
}
"""

ESQUEMA = """
DROP TABLE IF EXISTS relaciones;
CREATE TABLE relaciones (
    pelicula_id INTEGER, tipo TEXT, otra_id INTEGER, titulo TEXT, titulo_otra TEXT,
    PRIMARY KEY (pelicula_id, tipo, otra_id)
);
CREATE INDEX idx_relaciones_otra ON relaciones (otra_id);
DROP TABLE IF EXISTS series_wd;
CREATE TABLE series_wd (pelicula_id INTEGER, serie TEXT, nombre TEXT, titulo TEXT,
                        PRIMARY KEY (pelicula_id, serie));
CREATE INDEX idx_series_wd ON series_wd (serie);
"""


def consultar(sparql, intentos=4):
    """Hace la consulta; si Wikidata está saturado, espera y lo vuelve a intentar."""
    for intento in range(1, intentos + 1):
        try:
            r = requests.get(URL, params={"query": sparql, "format": "json"},
                             headers=CABECERAS, timeout=300)
            if r.status_code == 200:
                return r.json()["results"]["bindings"]
            motivo = f"código {r.status_code}"
        except requests.RequestException as e:
            motivo = e.__class__.__name__
        espera = 30 * intento
        print(f"  Wikidata no responde ({motivo}); espero {espera} s y lo reintento")
        time.sleep(espera)
    raise SystemExit("Wikidata no responde ahora mismo. Prueba más tarde.")


def valor(fila, clave):
    return fila.get(clave, {}).get("value")


def numero(texto):
    return int(texto) if texto and texto.isdigit() else None


def tandas(lista):
    for i in range(0, len(lista), TANDA):
        yield lista[i:i + TANDA]


def main():
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)

    # 1. Relaciones entre películas (solo números, que es rápido)
    for propiedad, tipo, invertir in PROPIEDADES:
        print(f"Consultando {propiedad}...")
        for f in consultar(CONSULTA_RELACION % propiedad):
            a, b = numero(valor(f, "fa")), numero(valor(f, "fa2"))
            if not a or not b or a == b:
                continue
            if invertir:
                a, b = b, a
            bd.execute("INSERT OR IGNORE INTO relaciones (pelicula_id, tipo, otra_id) "
                       "VALUES (?, ?, ?)", (a, tipo, b))
        bd.commit()           # nada a medias mientras se espera a Wikidata

    # 2. Series de películas
    print("Consultando series de películas (P179)...")
    for f in consultar(CONSULTA_SERIES):
        fa = numero(valor(f, "fa"))
        serie = (valor(f, "serie") or "").rsplit("/", 1)[-1]
        if fa and serie:
            bd.execute("INSERT OR IGNORE INTO series_wd (pelicula_id, serie) VALUES (?, ?)",
                       (fa, serie))
    bd.commit()

    # 3. Títulos, solo de las películas que no tenemos en nuestra base de datos
    conocidas = {p for (p,) in bd.execute("SELECT id FROM peliculas WHERE titulo IS NOT NULL")}
    implicadas = {p for (p,) in bd.execute(
        "SELECT pelicula_id FROM relaciones UNION SELECT otra_id FROM relaciones "
        "UNION SELECT pelicula_id FROM series_wd")}
    desconocidas = sorted(implicadas - conocidas)
    print(f"Títulos por consultar: {len(desconocidas)}")
    titulos = {}
    for tanda in tandas(desconocidas):
        valores = " ".join(f'"{p}"' for p in tanda)
        for f in consultar(CONSULTA_TITULOS % valores):
            fa, titulo = numero(valor(f, "fa")), valor(f, "titulo")
            if fa and titulo and not titulo.startswith("Q"):
                titulos[fa] = titulo
        time.sleep(1)
    for fa, titulo in titulos.items():
        bd.execute("UPDATE relaciones SET titulo = ? WHERE pelicula_id = ?", (titulo, fa))
        bd.execute("UPDATE relaciones SET titulo_otra = ? WHERE otra_id = ?", (titulo, fa))
        bd.execute("UPDATE series_wd SET titulo = ? WHERE pelicula_id = ?", (titulo, fa))
    bd.commit()

    # 4. Nombres de las series que tienen al menos una película que conocemos
    series = [s for (s,) in bd.execute(
        "SELECT DISTINCT serie FROM series_wd WHERE pelicula_id IN (SELECT id FROM peliculas)")]
    print(f"Nombres de series por consultar: {len(series)}")
    for tanda in tandas(series):
        valores = " ".join(f"wd:{s}" for s in tanda)
        for f in consultar(CONSULTA_NOMBRES % valores):
            serie = (valor(f, "serie") or "").rsplit("/", 1)[-1]
            nombre = valor(f, "nombre")
            if serie and nombre and nombre != serie:
                bd.execute("UPDATE series_wd SET nombre = ? WHERE serie = ?", (nombre, serie))
        bd.commit()
        time.sleep(1)
    bd.commit()

    n_rel = bd.execute("SELECT COUNT(*) FROM relaciones").fetchone()[0]
    n_ser = bd.execute("SELECT COUNT(DISTINCT serie) FROM series_wd").fetchone()[0]
    print(f"\nRelaciones guardadas: {n_rel}; series de películas: {n_ser}")
    bd.close()


if __name__ == "__main__":
    main()