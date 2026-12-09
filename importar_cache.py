"""
Mete en la base de datos las páginas de FilmAffinity guardadas en la carpeta cache/
(corrientes, fichas y listas de votos), sin pedir nada a FilmAffinity.

Uso:  python importar_cache.py
Cada página se importa una sola vez; se puede relanzar cuando haya páginas nuevas.
"""
import gzip
import re
import sqlite3
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from descargar_votos import RUTA_BD, ESQUEMA as ESQUEMA_VOTOS, leer_pagina, guardar
from descargar_corrientes import (CORRIENTES, ESQUEMA as ESQUEMA_ETIQUETAS,
                                  GUARDAR_PELICULA, leer_listado)
from enriquecer_fichas import ESQUEMA as ESQUEMA_FICHAS, leer_ficha, guardar_ficha

CACHE = Path("cache")
NOMBRES = {f"{tipo}:{fa_id}": nombre for tipo, fa_id, nombre in CORRIENTES}


def leer(archivo):
    with gzip.open(archivo, "rt", encoding="utf-8") as f:
        primera = f.readline()
        html = f.read()
    m = re.match(r"<!-- (.*) -->", primera.strip())
    return (m.group(1) if m else None), html


def importar_listado(bd, url, html, hoy):
    """Una página de un tema o grupo: etiqueta sus películas, sin borrar nada."""
    partes = urlparse(url)
    q = parse_qs(partes.query)
    if "movietopic" in partes.path:
        tipo, fa_id = "tema", int(q["topic"][0])
    else:
        tipo, fa_id = "grupo", int(q["group-id"][0])
    pagina = int(q.get("p", ["1"])[0])
    etiqueta = f"{tipo}:{fa_id}"
    nombre = NOMBRES.get(etiqueta, etiqueta)
    # Si la etiqueta es nueva, queda sin fecha: el gestor sabrá que falta descargarla entera
    bd.execute("INSERT OR IGNORE INTO etiquetas (id, tipo, fa_id, nombre, actualizada) "
               "VALUES (?, ?, ?, ?, NULL)", (etiqueta, tipo, fa_id, nombre))

    pelis, _ = leer_listado(html)
    for i, p in enumerate(pelis, 1):
        posicion = (pagina - 1) * 1000 + i     # respeta el orden entre páginas
        bd.execute(GUARDAR_PELICULA, {**p, "hoy": hoy})
        bd.execute("""INSERT INTO pelicula_etiqueta VALUES (?, ?, ?)
                      ON CONFLICT(pelicula_id, etiqueta_id)
                      DO UPDATE SET posicion = excluded.posicion""",
                   (p["id"], etiqueta, posicion))
        for tipo_e, fa_id_e, nombre_e in p.get("etiquetas", []):
            otra = f"{tipo_e}:{fa_id_e}"
            bd.execute("INSERT OR IGNORE INTO etiquetas (id, tipo, fa_id, nombre, actualizada) "
                       "VALUES (?, ?, ?, ?, ?)", (otra, tipo_e, fa_id_e, nombre_e, hoy))
            bd.execute("INSERT OR IGNORE INTO pelicula_etiqueta VALUES (?, ?, NULL)",
                       (p["id"], otra))
    return f"{nombre} p{pagina}: {len(pelis)} películas"


def main():
    if not CACHE.exists():
        print("No hay carpeta cache/.")
        return
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    for esquema in (ESQUEMA_VOTOS, ESQUEMA_ETIQUETAS, ESQUEMA_FICHAS):
        bd.executescript(esquema)
    bd.execute("CREATE TABLE IF NOT EXISTS cache_importada (archivo TEXT PRIMARY KEY, fecha TEXT)")
    hechos = {a for (a,) in bd.execute("SELECT archivo FROM cache_importada")}
    hoy = date.today().isoformat()

    archivos = sorted(a for a in CACHE.glob("*.html.gz") if a.name not in hechos)
    print(f"Páginas por importar: {len(archivos)}")
    cuenta = {"corrientes": 0, "fichas": 0, "votos": 0, "otras": 0}
    for archivo in archivos:
        url, html = leer(archivo)
        if not url:
            cuenta["otras"] += 1
            continue
        try:
            if "movietopic.php" in url or "movie-group.php" in url:
                print("  " + importar_listado(bd, url, html, hoy))
                cuenta["corrientes"] += 1
            elif re.search(r"/film(\d+)\.html", url):
                pid = int(re.search(r"/film(\d+)\.html", url).group(1))
                guardar_ficha(bd, pid, leer_ficha(html))
                cuenta["fichas"] += 1
            elif "userratings.php" in url:
                uid = int(parse_qs(urlparse(url).query)["user_id"][0])
                votos, _ = leer_pagina(html)
                guardar(bd, uid, votos)
                cuenta["votos"] += 1
            else:
                cuenta["otras"] += 1
        except Exception as e:      # una página rara no debe parar el resto
            print(f"  No he podido leer {archivo.name}: {e}")
            continue
        bd.execute("INSERT OR REPLACE INTO cache_importada VALUES (?, ?)", (archivo.name, hoy))
        bd.commit()

    print(f"\nImportadas: {cuenta['corrientes']} páginas de corrientes, "
          f"{cuenta['fichas']} fichas, {cuenta['votos']} páginas de votos.")
    print("Lanza ahora  python completar_tmdb.py todas  para completar con TMDb "
          "las películas nuevas.")
    bd.close()


if __name__ == "__main__":
    main()
