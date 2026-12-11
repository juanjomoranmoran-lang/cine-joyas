"""
Descarga de TMDb a qué saga (colección) pertenece cada película y qué otras películas la forman.

Uso:  python completar_colecciones.py
Solo pide lo que falte, así que se puede relanzar cuando haya películas nuevas.
"""
import sqlite3
import time

import requests

from completar_tmdb import leer_token, pedir
from descargar_votos import RUTA_BD

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tmdb_coleccion (fa_id INTEGER PRIMARY KEY, coleccion_id INTEGER);
CREATE TABLE IF NOT EXISTS colecciones (id INTEGER PRIMARY KEY, nombre TEXT, poster TEXT);
CREATE TABLE IF NOT EXISTS coleccion_partes (
    coleccion_id INTEGER, tmdb_id INTEGER, titulo TEXT, fecha TEXT, poster TEXT,
    PRIMARY KEY (coleccion_id, tmdb_id)
);
CREATE INDEX IF NOT EXISTS idx_tmdb_coleccion ON tmdb_coleccion (coleccion_id);
CREATE INDEX IF NOT EXISTS idx_corr_peli ON correspondencias (tmdb_pelicula);
"""


def main():
    token = leer_token()
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)
    sesion = requests.Session()
    sesion.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})

    # 1. A qué colección pertenece cada película
    pendientes = bd.execute("""
        SELECT fa_id, tmdb_id FROM tmdb
        WHERE tipo = 'pelicula' AND tmdb_id IS NOT NULL
          AND fa_id NOT IN (SELECT fa_id FROM tmdb_coleccion)
    """).fetchall()
    print(f"Películas por revisar: {len(pendientes)}")
    for i, (fa_id, tmdb_id) in enumerate(pendientes, 1):
        r = pedir(sesion, f"/movie/{tmdb_id}", language="es-ES")
        if r.status_code == 401:
            raise SystemExit("TMDb rechaza el token: revisa el archivo .env")
        coleccion = None
        if r.status_code == 200:
            datos = r.json().get("belongs_to_collection")
            coleccion = datos["id"] if datos else None
        bd.execute("INSERT OR REPLACE INTO tmdb_coleccion VALUES (?, ?)", (fa_id, coleccion))
        bd.commit()           # cada una por separado: nunca bloquear la base de datos
        if i % 200 == 0:
            print(f"  {i}/{len(pendientes)}")
        time.sleep(0.03)
    bd.commit()

    # 2. Las películas de cada colección nueva
    nuevas = [c for (c,) in bd.execute("""
        SELECT DISTINCT coleccion_id FROM tmdb_coleccion
        WHERE coleccion_id IS NOT NULL AND coleccion_id NOT IN (SELECT id FROM colecciones)
    """)]
    print(f"Sagas por descargar: {len(nuevas)}")
    for coleccion in nuevas:
        r = pedir(sesion, f"/collection/{coleccion}", language="es-ES")
        if r.status_code != 200:
            continue
        datos = r.json()
        bd.execute("INSERT OR REPLACE INTO colecciones VALUES (?, ?, ?)",
                   (coleccion, datos.get("name"), datos.get("poster_path")))
        bd.execute("DELETE FROM coleccion_partes WHERE coleccion_id = ?", (coleccion,))
        for parte in datos.get("parts", []):
            bd.execute("INSERT OR REPLACE INTO coleccion_partes VALUES (?, ?, ?, ?, ?)",
                       (coleccion, parte["id"], parte.get("title"),
                        parte.get("release_date"), parte.get("poster_path")))
        bd.commit()
        time.sleep(0.03)
    bd.commit()

    print("\nTus sagas más votadas:")
    for nombre, vistas, total in bd.execute("""
        SELECT c.nombre, COUNT(v.pelicula_id),
               (SELECT COUNT(*) FROM coleccion_partes p WHERE p.coleccion_id = c.id)
        FROM colecciones c
        JOIN tmdb_coleccion tc ON tc.coleccion_id = c.id
        JOIN votos v ON v.pelicula_id = tc.fa_id AND v.usuario_id = ?
        GROUP BY c.id ORDER BY COUNT(v.pelicula_id) DESC LIMIT 10
    """, (MI_USUARIO,)):
        print(f"  {nombre}: has visto {vistas} de {total}")
    bd.close()


if __name__ == "__main__":
    main()
