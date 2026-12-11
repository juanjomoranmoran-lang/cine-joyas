"""
Descarga todas las votaciones de un usuario de FilmAffinity
y las guarda en una base de datos SQLite local.

Uso:  python descargar_votos.py [NÚMERO DE USUARIO]   (sin número: el tuyo)
"""
import random
import re
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = "https://www.filmaffinity.com/es/userratings.php"
CABECERAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
}
RUTA_BD = Path("datos") / "cine.db"

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
         "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10,
         "noviembre": 11, "diciembre": 12}

ESQUEMA = """
CREATE TABLE IF NOT EXISTS peliculas (
    id INTEGER PRIMARY KEY, titulo TEXT, anio INTEGER, pais TEXT, tipo TEXT,
    nota_media REAL, num_votos INTEGER, directores TEXT, reparto TEXT,
    poster TEXT, actualizada TEXT
);
CREATE TABLE IF NOT EXISTS votos (
    usuario_id INTEGER, pelicula_id INTEGER, nota INTEGER, fecha TEXT,
    PRIMARY KEY (usuario_id, pelicula_id)
);
CREATE TABLE IF NOT EXISTS historial_votos (
    usuario_id INTEGER, pelicula_id INTEGER,
    nota_anterior INTEGER, fecha_anterior TEXT,
    nota_nueva INTEGER, fecha_nueva TEXT
);
CREATE INDEX IF NOT EXISTS idx_votos_nota ON votos (usuario_id, nota);
CREATE INDEX IF NOT EXISTS idx_peliculas_anio ON peliculas (anio);
"""


def convertir_fecha(texto):
    """'votada 26 de octubre de 2026' -> '2026-10-26'"""
    m = re.search(r"(\d{1,2}) de (\w+) de (\d{4})", texto)
    if not m:
        return None
    dia, mes, anio = m.groups()
    return date(int(anio), MESES[mes.lower()], int(dia)).isoformat()


def a_numero(texto, decimal=False):
    """'7.629' -> 7629   |   '6,0' -> 6.0"""
    limpio = texto.strip().replace(".", "").replace(",", ".")
    try:
        return float(limpio) if decimal else int(limpio)
    except ValueError:
        return None


def poster_mediano(tarjeta):
    img = tarjeta.select_one(".mc-poster img")
    if not img or not img.get("data-srcset"):
        return None
    for parte in img["data-srcset"].split(","):
        url, _, ancho = parte.strip().partition(" ")
        if ancho == "300w":
            return url
    return None


def leer_pagina(html):
    """Devuelve la lista de votos de la página y el número total de páginas."""
    soup = BeautifulSoup(html, "html.parser")
    votos = []

    for fila in soup.select("div.row.mb-4"):
        tarjeta = fila.select_one(".movie-card[data-movie-id]")
        caja_nota = fila.select_one(".fa-user-rat-box")
        if not tarjeta or not caja_nota:
            continue

        # Ordenada por fecha, cada fila va dentro del bloque de su día;
        # ordenada por nota, no hay bloques ni fecha
        bloque = fila.find_parent("div", class_="fa-content-card")
        cabecera = bloque.select_one(".card-header") if bloque else None
        fecha = convertir_fecha(cabecera.get_text()) if cabecera else None

        tipo = tarjeta.select_one(".types-wrapper .type")
        pais = tarjeta.select_one("img.nflag")
        anio = tarjeta.select_one(".mc-year")
        media = tarjeta.select_one(".fa-avg-rat-box .avg")
        num = tarjeta.select_one(".fa-avg-rat-box .count")

        votos.append({
            "id": int(tarjeta["data-movie-id"]),
            "titulo": tarjeta.select_one(".mc-title a").get_text(strip=True),
            "anio": a_numero(anio.get_text()) if anio else None,
            "pais": pais["alt"] if pais else None,
            "tipo": tipo.get_text(strip=True) if tipo else "Película",
            "nota_media": a_numero(media.get_text(), decimal=True) if media else None,
            "num_votos": a_numero(num.get_text()) if num else None,
            "directores": ", ".join(a["title"] for a in tarjeta.select(".mc-director a")),
            "reparto": ", ".join(a["title"] for a in tarjeta.select(".mc-cast a")),
            "poster": poster_mediano(tarjeta),
            "nota": a_numero(caja_nota.get_text()),
            "fecha": fecha,
        })

    paginas = [int(a.get_text()) for a in soup.select(".pager-bs a.page-link")
               if a.get_text().strip().isdigit()]
    return votos, max(paginas, default=1)


def guardar(bd, usuario_id, votos):
    """Guarda los votos. Si una nota ha cambiado, apunta la anterior en el historial."""
    hoy = date.today().isoformat()
    cambios = 0
    for v in votos:
        bd.execute(
            """INSERT OR REPLACE INTO peliculas
               VALUES (:id, :titulo, :anio, :pais, :tipo, :nota_media,
                       :num_votos, :directores, :reparto, :poster, :hoy)""",
            {**v, "hoy": hoy},
        )
        anterior = bd.execute(
            "SELECT nota, fecha FROM votos WHERE usuario_id = ? AND pelicula_id = ?",
            (usuario_id, v["id"]),
        ).fetchone()
        if anterior and anterior[0] != v["nota"]:
            bd.execute(
                "INSERT INTO historial_votos VALUES (?, ?, ?, ?, ?, ?)",
                (usuario_id, v["id"], anterior[0], anterior[1], v["nota"], v["fecha"]),
            )
            cambios += 1
        bd.execute(
            """INSERT INTO votos VALUES (?, ?, ?, ?)
               ON CONFLICT(usuario_id, pelicula_id) DO UPDATE SET
                   nota = excluded.nota,
                   fecha = COALESCE(excluded.fecha, fecha)""",
            (usuario_id, v["id"], v["nota"], v["fecha"]),
        )
    bd.commit()
    return cambios


def ya_conocidos(bd, usuario_id, votos):
    """True si todos los votos de la página ya estaban guardados con la misma nota."""
    for v in votos:
        fila = bd.execute("SELECT nota FROM votos WHERE usuario_id = ? AND pelicula_id = ?",
                          (usuario_id, v["id"])).fetchone()
        if not fila or fila[0] != v["nota"]:
            return False
    return True


def total_votos(html):
    """Cuántos votos tiene la lista, según el contador de la propia página."""
    m = (re.search(r'class="count">\s*([\d.]+)\s*<', html)
         or re.search(r'text-primary">([\d.]+)</div>\s*Votos', html))
    return int(m.group(1).replace(".", "")) if m else None


def descargar_lista(con, bd, usuario_id, favoritas, filtro=None, nota_corte=7, desde=None,
                    primera=1, progreso=None, completa=False, al_guardar=None, ultima=None):
    """Descarga una lista de votos. Devuelve cuántos ha leído.
    desde: fecha 'AAAA-MM-DD'; si se indica, solo trae los votos de esa fecha en adelante.
    primera: página por la que empezar (para continuar una descarga a medias).
    progreso: si se da un diccionario, al terminar queda en progreso["pagina"] la página por
    la que habría que seguir, o None si la lista se ha leído hasta el final.
    completa: no parar al encontrar una página ya conocida (primera descarga, o una que
    se cortó a medias).
    al_guardar: función a la que se avisa con el número de cada página guardada.
    ultima: si se indica, no pasa de esa página (para leer una lista en dos tandas)."""
    orden = "rating" if favoritas else "rating-date"
    pagina, total, leidos = primera, primera, 0
    if progreso is not None:
        progreso["pagina"] = None
    while pagina <= total:
        parametros = {"user_id": usuario_id, "p": pagina, "orderby": orden, "chv": "list"}
        if filtro:
            parametros["filterby"] = filtro
        r = con.get(URL, params=parametros)   # si FilmAffinity nos frena del todo, lanza Frenado
        if r.status_code != 200:
            print(f"  Página {pagina}: código {r.status_code}. Me detengo.")
            break

        votos, total_paginas = leer_pagina(r.text)
        if pagina == primera:
            total = max(total_paginas, primera)
            if not votos:
                print("  No veo ningún voto en esta lista.")
                break
            if not desde:
                print(f"  La lista tiene {total} páginas (hasta {total * 50} votos)")
                cuantos = total_votos(r.text)
                if cuantos:
                    print(f"  Total: {cuantos:,} votos".replace(",", "."))
        if not votos:
            break

        # Actualización por fecha: guardamos lo reciente y paramos al llegar a lo antiguo
        if desde:
            nuevos = [v for v in votos if v["fecha"] and v["fecha"] >= desde]
            if nuevos:
                guardar(bd, usuario_id, nuevos)
                leidos += len(nuevos)
                print(f"  Página {pagina}: {len(nuevos)} votos nuevos")
            if len(nuevos) < len(votos):
                print("  Al día.")
                break
            pagina += 1
            continue

        # Actualización incremental: si ya teníamos toda la página, estamos al día
        if not favoritas and not completa and ya_conocidos(bd, usuario_id, votos):
            print("  Al día: no hay votos nuevos a partir de aquí.")
            break

        cambios = guardar(bd, usuario_id, votos)
        leidos += len(votos)
        if al_guardar:
            al_guardar(pagina)
        aviso = f" ({cambios} notas cambiadas)" if cambios else ""
        print(f"  Página {pagina}/{total}: {len(votos)} votos{aviso}")

        if ultima and pagina >= ultima and pagina < total:
            if progreso is not None:
                progreso["pagina"] = pagina + 1
            break
        if favoritas and min(v["nota"] for v in votos) < nota_corte:
            print(f"  Ya hemos bajado del {nota_corte}: paro aquí.")
            if progreso is not None:
                # Esta página ya está guardada entera: se sigue por la siguiente
                progreso["pagina"] = pagina + 1 if pagina < total else None
            break
        pagina += 1
    return leidos


def main():
    # Se importa aquí dentro porque red.py a su vez usa este archivo
    from red import Conexion, Frenado

    argumentos = [a.lower() for a in sys.argv[1:]]
    import config
    usuario_id = (int(argumentos[0]) if argumentos and argumentos[0].isdigit()
                  else config.usuario_o_salir())
    favoritas = "favoritas" in argumentos

    RUTA_BD.parent.mkdir(exist_ok=True)
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)
    con = Conexion()

    if favoritas:
        listas = [("type:movies", "Películas"), ("type:series", "Series"),
                  ("type:documentary", "Documentales")]
    else:
        listas = [(None, "Todos los votos")]

    leidos = 0
    try:
        for filtro, nombre in listas:
            print(f"\n{nombre}")
            leidos += descargar_lista(con, bd, usuario_id, favoritas, filtro)
    except Frenado as e:
        print(f"\n{e}. Me detengo: vuelve a lanzarlo más tarde.")

    guardados = bd.execute(
        "SELECT COUNT(*) FROM votos WHERE usuario_id = ?", (usuario_id,)
    ).fetchone()[0]
    print(f"\nListo: {leidos} votos leídos; {guardados} guardados de este usuario")

    print("\nUna muestra: sus películas mejor votadas anteriores a 1990")
    consulta = """
        SELECT p.titulo, p.anio, v.nota
        FROM votos v JOIN peliculas p ON p.id = v.pelicula_id
        WHERE v.usuario_id = ? AND p.anio < 1990 AND p.tipo = 'Película'
        ORDER BY v.nota DESC, p.anio
        LIMIT 10
    """
    for titulo, anio, nota in bd.execute(consulta, (usuario_id,)):
        print(f"  {nota:>2}  {titulo} ({anio})")

    bd.close()

if __name__ == "__main__":
    main()