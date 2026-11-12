"""
Descarga las películas de las corrientes elegidas (temas y grupos de FilmAffinity)
y las etiqueta en la base de datos.

Uso:
    python descargar_corrientes.py           -> todas las corrientes
    python descargar_corrientes.py giallo    -> solo las que contengan "giallo"
"""
import random
import sqlite3
import sys
import time
import re
from datetime import date

import requests
from bs4 import BeautifulSoup

# Reutilizamos lo que ya funciona en el descargador de votos
from descargar_votos import CABECERAS, RUTA_BD, ESQUEMA as ESQUEMA_VOTOS, a_numero, poster_mediano

MI_USUARIO = 822686

# (tipo, número en FilmAffinity, nombre). Añade o quita las que quieras.
CORRIENTES = [
    ("tema", 150356, "Giallo"),
    ("tema", 436447, "Película de culto"),
    ("tema", 352315, "Serie B"),
    ("tema", 561438, "Folk Horror"),
    ("tema", 586849, "Body Horror"),
    ("tema", 878987, "J-Horror"),
    ("tema", 979358, "Lovecraftiano"),
    ("tema", 509680, "Expresionismo alemán"),
    ("tema", 529525, "Nouvelle vague"),
    ("tema", 951023, "Neorrealismo"),
    ("tema", 831520, "Nueva Ola Checoslovaca"),
    ("tema", 346262, "Free Cinema"),
    ("tema", 843254, "Realismo poético francés"),
    ("tema", 471512, "Polar francés"),
    ("tema", 574125, "Poliziesco"),
    ("tema", 250793, "Krimi"),
    ("tema", 862241, "Spaghetti Western"),
    ("tema", 849736, "Cine quinqui"),
    ("tema", 369866, "Blaxploitation"),
    ("tema", 588901, "Ozploitation"),
    ("tema", 250661, "Película Mondo"),
    ("tema", 318408, "Neo-noir"),
    ("tema", 846940, "Kafkiana"),
    ("tema", 255038, "Surrealismo"),
    ("grupo", 1338, "New French Extremity"),
    ("grupo", 933, "Grindhouse"),
    ("grupo", 199, "Maestros del horror"),
    ("grupo", 330, "Kaidan Horror Classics"),
    ("grupo", 355, "Las Tres Madres"),
    ("grupo", 87, "Saga de los muertos de Romero"),
    ("grupo", 3075, "Brivido giallo"),
    ("grupo", 2851, "Dr. Orloff"),
    ("grupo", 597, "Zé do Caixão"),
    ("grupo", 559, "Historias para no dormir"),
]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS etiquetas (
    id TEXT PRIMARY KEY, tipo TEXT, fa_id INTEGER, nombre TEXT, actualizada TEXT
);
CREATE TABLE IF NOT EXISTS pelicula_etiqueta (
    pelicula_id INTEGER, etiqueta_id TEXT, posicion INTEGER,
    PRIMARY KEY (pelicula_id, etiqueta_id)
);
CREATE INDEX IF NOT EXISTS idx_pe_etiqueta ON pelicula_etiqueta (etiqueta_id);
"""

# Si la película ya existe, solo rellenamos lo que tengamos nuevo, sin borrar nada
GUARDAR_PELICULA = """
INSERT INTO peliculas (id, titulo, anio, pais, tipo, nota_media, num_votos,
                       directores, reparto, poster, actualizada)
VALUES (:id, :titulo, :anio, :pais, :tipo, :nota_media, :num_votos,
        :directores, :reparto, :poster, :hoy)
ON CONFLICT(id) DO UPDATE SET
    titulo     = COALESCE(excluded.titulo, titulo),
    anio       = COALESCE(excluded.anio, anio),
    pais       = COALESCE(excluded.pais, pais),
    tipo       = COALESCE(excluded.tipo, tipo),
    nota_media = COALESCE(excluded.nota_media, nota_media),
    num_votos  = COALESCE(excluded.num_votos, num_votos),
    directores = COALESCE(NULLIF(excluded.directores, ''), directores),
    reparto    = COALESCE(NULLIF(excluded.reparto, ''), reparto),
    poster     = COALESCE(excluded.poster, poster),
    actualizada = excluded.actualizada
"""


def leer_tarjeta(t):
    """Lee una tarjeta completa de película (la misma que en tus votaciones)."""
    tipo = t.select_one(".types-wrapper .type")
    pais = t.select_one("img.nflag")
    anio = t.select_one(".mc-year")
    media = t.select_one(".fa-avg-rat-box .avg")
    num = t.select_one(".fa-avg-rat-box .count")
    return {
        "id": int(t["data-movie-id"]),
        "titulo": t.select_one(".mc-title a").get_text(strip=True),
        "anio": a_numero(anio.get_text()) if anio else None,
        "pais": pais["alt"] if pais else None,
        "tipo": tipo.get_text(strip=True) if tipo else "Película",
        "nota_media": a_numero(media.get_text(), decimal=True) if media else None,
        "num_votos": a_numero(num.get_text()) if num else None,
        "directores": ", ".join(a["title"] for a in t.select(".mc-director a")),
        "reparto": ", ".join(a["title"] for a in t.select(".mc-cast a")),
        "poster": poster_mediano(t),
    }


def etiquetas_de(fila):
    """Géneros y temas que FilmAffinity muestra junto a cada película en los temas."""
    etiquetas = []
    for a in fila.select(".related-topics a[href]"):
        m = re.search(r"genre=([\w-]+)", a["href"])
        if m:
            etiquetas.append(("genero", m.group(1), a.get_text(strip=True)))
            continue
        m = re.search(r"topic=(\d+)", a["href"])
        if m:
            etiquetas.append(("tema", int(m.group(1)), a.get_text(strip=True)))
    return etiquetas


def leer_listado(html):
    """Devuelve las películas de una página de tema o grupo, y el total de páginas."""
    soup = BeautifulSoup(html, "html.parser")
    pelis = []
    for t in soup.select(".movie-card[data-movie-id]"):
        p = leer_tarjeta(t)
        p["etiquetas"] = []
        fila = t.find_parent("li")
        if fila:
            # En los temas, la nota va fuera de la tarjeta y con dos decimales
            if p["nota_media"] is None:
                media = fila.select_one(".rating .avg")
                num = fila.select_one(".rating .count")
                p["nota_media"] = a_numero(media.get_text(), decimal=True) if media else None
                p["num_votos"] = a_numero(num.get_text()) if num else None
            p["etiquetas"] = etiquetas_de(fila)
        pelis.append(p)

    # Por si la web nos devuelve la vista de pósters, que trae menos datos
    if not pelis:
        for card in soup.select(".card[data-movie-id]"):
            enlace = card.select_one("a[title]")
            media = card.select_one(".avg")
            pelis.append({
                "id": int(card["data-movie-id"]),
                "titulo": enlace["title"].strip() if enlace else None,
                "anio": None, "pais": None, "tipo": None,
                "nota_media": a_numero(media.get_text(), decimal=True) if media else None,
                "num_votos": None, "directores": "", "reparto": "", "poster": None,
                "etiquetas": [],
            })

    paginas = [int(a.get_text()) for a in soup.select(".pager-bs a.page-link")
               if a.get_text().strip().isdigit()]
    return pelis, max(paginas, default=1)

def direccion(tipo, fa_id, pagina):
    if tipo == "tema":
        return ("https://www.filmaffinity.com/es/movietopic.php",
                {"topic": fa_id, "orderby": "avg-desc", "chv": "list",
                 "nodoc": "", "p": pagina})
    return ("https://www.filmaffinity.com/es/movie-group.php",
            {"group-id": fa_id, "orderby": "pos", "chv": "list", "p": pagina})


def descargar_corriente(sesion, bd, tipo, fa_id, nombre):
    hoy = date.today().isoformat()
    etiqueta = f"{tipo}:{fa_id}"
    bd.execute("INSERT OR REPLACE INTO etiquetas VALUES (?, ?, ?, ?, ?)",
               (etiqueta, tipo, fa_id, nombre, hoy))
    bd.execute("DELETE FROM pelicula_etiqueta WHERE etiqueta_id = ?", (etiqueta,))

    print(f"\n{nombre}")
    pagina, total, posicion = 1, 1, 0
    while pagina <= total:
        url, parametros = direccion(tipo, fa_id, pagina)
        r = sesion.get(url, params=parametros, timeout=20)
        if r.status_code != 200:
            print(f"  página {pagina}: código {r.status_code}. Paso a la siguiente corriente.")
            break

        pelis, total_paginas = leer_listado(r.text)
        if pagina == 1:
            total = total_paginas
        if not pelis:
            break

        for p in pelis:
            posicion += 1
            bd.execute(GUARDAR_PELICULA, {**p, "hoy": hoy})
            bd.execute("INSERT OR IGNORE INTO pelicula_etiqueta VALUES (?, ?, ?)",
                       (p["id"], etiqueta, posicion))
        bd.commit()
        print(f"  página {pagina}/{total}: {len(pelis)} películas")

        pagina += 1
        time.sleep(random.uniform(2, 4))  # despacio, sin saturar la web

    resumen(bd, etiqueta)


def resumen(bd, etiqueta):
    total, vistas, media = bd.execute("""
        SELECT COUNT(*), COUNT(v.nota), ROUND(AVG(v.nota), 1)
        FROM pelicula_etiqueta pe
        LEFT JOIN votos v ON v.pelicula_id = pe.pelicula_id AND v.usuario_id = ?
        WHERE pe.etiqueta_id = ?
    """, (MI_USUARIO, etiqueta)).fetchone()
    nota = f", tu nota media {media}" if media else ""
    print(f"  -> Has visto {vistas} de {total}{nota}")

    pendientes = bd.execute("""
        SELECT p.titulo, p.anio, p.nota_media
        FROM pelicula_etiqueta pe JOIN peliculas p ON p.id = pe.pelicula_id
        WHERE pe.etiqueta_id = ?
          AND p.id NOT IN (SELECT pelicula_id FROM votos WHERE usuario_id = ?)
        ORDER BY p.nota_media DESC
        LIMIT 3
    """, (etiqueta, MI_USUARIO)).fetchall()
    for titulo, anio, nota_media in pendientes:
        print(f"     pendiente: {titulo} ({anio}) - {nota_media}")


def main():
    filtro = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    elegidas = [c for c in CORRIENTES if filtro in c[2].lower()]
    if not elegidas:
        print("Ninguna corriente coincide con ese nombre.")
        return

    bd = sqlite3.connect(RUTA_BD)
    bd.executescript(ESQUEMA_VOTOS)
    bd.executescript(ESQUEMA)

    sesion = requests.Session()
    sesion.headers.update(CABECERAS)

    for tipo, fa_id, nombre in elegidas:
        descargar_corriente(sesion, bd, tipo, fa_id, nombre)

    bd.close()


if __name__ == "__main__":
    main()