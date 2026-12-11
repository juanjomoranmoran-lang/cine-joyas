"""
Descarga la ficha de cada película que has votado y guarda géneros, temas,
grupos, películas similares, dónde verla y más detalles.

Uso:
    python enriquecer_fichas.py        -> todas las que falten
    python enriquecer_fichas.py 5      -> solo 5, para probar

Si se corta, al volver a lanzarlo sigue por donde se quedó.
"""
from red import Conexion, Frenado
import random
import re
import sqlite3
import sys
import time
from datetime import date

import requests
from bs4 import BeautifulSoup

from descargar_votos import CABECERAS, RUTA_BD, ESQUEMA as ESQUEMA_VOTOS, a_numero
from descargar_corrientes import ESQUEMA as ESQUEMA_ETIQUETAS

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS fichas (
    pelicula_id INTEGER PRIMARY KEY, titulo_original TEXT, duracion INTEGER,
    guion TEXT, musica TEXT, fotografia TEXT, sinopsis TEXT,
    distribucion_votos TEXT, descargada TEXT
);
CREATE TABLE IF NOT EXISTS similares (
    pelicula_id INTEGER, similar_id INTEGER, similitud INTEGER,
    PRIMARY KEY (pelicula_id, similar_id)
);
CREATE TABLE IF NOT EXISTS disponibilidad (
    pelicula_id INTEGER, tipo TEXT, plataforma TEXT, comprobada TEXT,
    PRIMARY KEY (pelicula_id, tipo, plataforma)
);
CREATE INDEX IF NOT EXISTS idx_similares ON similares (similar_id);
"""


def nombres(dd):
    return ", ".join(a["title"] for a in dd.select("a[title]")) if dd else ""


def leer_ficha(html):
    soup = BeautifulSoup(html, "html.parser")

    def dd_de(nombre):
        """Busca el dato que va tras un título como 'Duración' o 'Grupos'."""
        for dt in soup.select("dl.movie-info dt"):
            if dt.get_text(strip=True) == nombre:
                return dt.find_next_sibling("dd")
        return None

    # Géneros, temas y grupos, todos como etiquetas
    etiquetas = []
    for a in soup.select("dd.card-genres a[href*='moviegenre.php']"):
        m = re.search(r"genre=([\w-]+)", a["href"])
        if m:
            etiquetas.append(("genero", m.group(1), a.get_text(strip=True)))
    for a in soup.select("dd.card-genres a[href*='movietopic.php']"):
        m = re.search(r"topic=(\d+)", a["href"])
        if m:
            etiquetas.append(("tema", int(m.group(1)), a.get_text(strip=True)))
    grupos = dd_de("Grupos")
    if grupos:
        for a in grupos.select("a[href*='group-id=']"):
            m = re.search(r"group-id=(\d+)", a["href"])
            if m:
                etiquetas.append(("grupo", int(m.group(1)), a.get_text(strip=True)))

    # Películas similares con su porcentaje
    similares = []
    for card in soup.select(".jw-moviecard-poster[data-movie-id]"):
        enlace = card.select_one("a[title]")
        barra = card.select_one(".sim-chart-wrapper-line[title]")
        m = re.search(r"(\d+)% de similitud", barra["title"]) if barra else None
        similares.append((int(card["data-movie-id"]),
                          enlace["title"].strip() if enlace else None,
                          int(m.group(1)) if m else None))

    # Dónde verla
    plataformas = []
    for sub in soup.select("#stream-wrapper .sub-title"):
        caja = sub.find_next_sibling("div")
        if caja:
            for img in caja.select("img[alt]"):
                plataformas.append((sub.get_text(strip=True), img["alt"]))

    original = dd_de("Título original")
    duracion = dd_de("Duración")
    sinopsis = soup.select_one('dd[itemprop="description"]')
    media = soup.select_one("#movie-rat-avg")
    votos = soup.select_one('span[itemprop="ratingCount"]')
    reparto_notas = re.search(r"RatingBars\(\$\('#rat-disp'\),\s*\[([\d,\s]+)\]\)", html)
    minutos = re.search(r"\d+", duracion.get_text()) if duracion else None

    return {
        "titulo_original": next(original.stripped_strings, None) if original else None,
        "duracion": int(minutos.group()) if minutos else None,
        "guion": nombres(dd_de("Guion")),
        "musica": nombres(dd_de("Música")),
        "fotografia": nombres(dd_de("Fotografía")),
        "sinopsis": sinopsis.get_text(strip=True).replace("(FILMAFFINITY)", "").strip()
                    if sinopsis else None,
        "distribucion": reparto_notas.group(1).replace(" ", "") if reparto_notas else None,
        "nota_media": a_numero(media.get_text(), decimal=True) if media else None,
        "num_votos": a_numero(votos["content"]) if votos else None,
        "etiquetas": etiquetas,
        "similares": similares,
        "plataformas": plataformas,
    }


def guardar_ficha(bd, pid, d):
    hoy = date.today().isoformat()
    bd.execute("INSERT OR REPLACE INTO fichas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (pid, d["titulo_original"], d["duracion"], d["guion"], d["musica"],
                d["fotografia"], d["sinopsis"], d["distribucion"], hoy))

    if d["nota_media"] is not None:
        bd.execute("UPDATE peliculas SET nota_media = ?, num_votos = ? WHERE id = ?",
                   (d["nota_media"], d["num_votos"], pid))

    for tipo, fa_id, nombre in d["etiquetas"]:
        etiqueta = f"{tipo}:{fa_id}"
        bd.execute("""INSERT OR IGNORE INTO etiquetas (id, tipo, fa_id, nombre, actualizada)
                      VALUES (?, ?, ?, ?, ?)""", (etiqueta, tipo, fa_id, nombre, hoy))
        bd.execute("INSERT OR IGNORE INTO pelicula_etiqueta VALUES (?, ?, NULL)",
                   (pid, etiqueta))

    bd.execute("DELETE FROM similares WHERE pelicula_id = ?", (pid,))
    for sid, titulo, similitud in d["similares"]:
        bd.execute("INSERT OR IGNORE INTO peliculas (id, titulo) VALUES (?, ?)", (sid, titulo))
        bd.execute("INSERT OR REPLACE INTO similares VALUES (?, ?, ?)", (pid, sid, similitud))

    bd.execute("DELETE FROM disponibilidad WHERE pelicula_id = ?", (pid,))
    for tipo, plataforma in d["plataformas"]:
        bd.execute("INSERT OR IGNORE INTO disponibilidad VALUES (?, ?, ?, ?)",
                   (pid, tipo, plataforma, hoy))


def main():
    limite = int(sys.argv[1]) if len(sys.argv) > 1 else None
    config.usuario_o_salir()

    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA_VOTOS)
    bd.executescript(ESQUEMA_ETIQUETAS)
    bd.executescript(ESQUEMA)

    pendientes = bd.execute("""
        SELECT v.pelicula_id, p.titulo
        FROM votos v JOIN peliculas p ON p.id = v.pelicula_id
        WHERE v.usuario_id = ?
          AND v.pelicula_id NOT IN (SELECT pelicula_id FROM fichas)
        ORDER BY v.fecha DESC
    """, (MI_USUARIO,)).fetchall()
    if limite:
        pendientes = pendientes[:limite]
    print(f"Fichas por descargar: {len(pendientes)}")

    con = Conexion()
    for i, (pid, titulo) in enumerate(pendientes, 1):
        try:
            r = con.get(f"https://www.filmaffinity.com/es/film{pid}.html")
        except Frenado as e:
            print(f"{e}. Me detengo: vuelve a lanzarlo más tarde y seguirá donde lo dejó.")
            break
        if r.status_code != 200:
            print(f"[{i}/{len(pendientes)}] {titulo}: código {r.status_code}, la salto")
            continue

        datos = leer_ficha(r.text)
        guardar_ficha(bd, pid, datos)
        bd.commit()

        generos = [e[2] for e in datos["etiquetas"] if e[0] == "genero"]
        temas = sum(1 for e in datos["etiquetas"] if e[0] == "tema")
        print(f"[{i}/{len(pendientes)}] {titulo}: {', '.join(generos) or '-'} | "
              f"{temas} temas | {len(datos['similares'])} similares | "
              f"{len(datos['plataformas'])} plataformas")

    bd.close()


if __name__ == "__main__":
    main()