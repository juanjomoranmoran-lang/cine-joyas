"""
Kinora: puente con Letterboxd (prototipo, aún sin conectar a la ventana).

Letterboxd no tiene API abierta, así que el puente usa solo lo que Letterboxd ofrece
oficialmente a cualquier usuario:

  Kinora/FA -> Letterboxd   CSV en el formato de su importador (letterboxd.com/import).
                            Se casa por tmdbID, que Kinora ya tiene de cada película.
                            Rating10 (1-10) lo convierte Letterboxd a estrellas sin perder nada.
  Letterboxd -> Kinora/FA   1) Feed RSS público del usuario (las ~50 últimas que ha visto,
                               con tmdb:movieId y nota): para el día a día.
                            2) El zip de «Export your data» (ratings.csv, watchlist.csv):
                               para la primera vez. No trae tmdbID: se casa por título y año.
                            Las notas que falten en FA se mandan con el ayudante de votar_fa,
                            una a una y a ritmo humano.

Uso en la consola:
    python letterboxd.py exportar [--todo]   -> CSV en datos/letterboxd/ (por defecto, solo cambios)
    python letterboxd.py rss USUARIO          -> qué hay en Letterboxd que falta o difiere en FA
    python letterboxd.py zip RUTA_ZIP         -> lo mismo con el zip de exportación de Letterboxd
"""
import csv
import io
import json
import re
import sqlite3
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

import config

CARPETA = Path("datos") / "letterboxd"
TOPE_BYTES = 900_000              # el importador admite 1 MB por archivo
AJUSTE_EXPORTADO = "letterboxd_exportado"   # huellas de lo ya enviado (fa_id -> nota)
NS = {"letterboxd": "https://letterboxd.com", "tmdb": "https://themoviedb.org"}


# ---------- notas ----------

def a_estrellas(nota10):
    """FA 1-10 -> Letterboxd 0,5-5 (exacto: 7 -> 3,5)."""
    return round(int(nota10) / 2, 1)


def a_nota10(estrellas):
    """Letterboxd 0,5-5 -> FA 1-10 (exacto: 3,5 -> 7)."""
    return max(1, min(10, round(float(estrellas) * 2)))


# ---------- Kinora/FA -> Letterboxd ----------

def _mis_votos(bd, usuario):
    return bd.execute(
        "SELECT v.pelicula_id, v.nota, v.fecha, p.titulo, p.anio, p.directores, "
        "       t.tmdb_id, t.tipo, t.titulo_original "
        "FROM votos v JOIN peliculas p ON p.id = v.pelicula_id "
        "LEFT JOIN tmdb t ON t.fa_id = v.pelicula_id "
        "WHERE v.usuario_id = ?", (usuario,)).fetchall()


def exportar(todo=False, con_fecha=False, ruta=config.RUTA_BD):
    """Escribe los CSV para el importador de Letterboxd. Devuelve (archivos, resumen).
    Por defecto solo lo nuevo o cambiado desde la última exportación.
    con_fecha=True crea entradas de diario con la fecha del voto en FA (no recomendado
    para la primera vez: llenaría el diario de miles de entradas en días falsos)."""
    usuario = config.mi_usuario(ruta)
    bd = sqlite3.connect(ruta)
    previas = {} if todo else json.loads(config.leer(AJUSTE_EXPORTADO, "{}", ruta) or "{}")
    filas, huellas, series, sin_tmdb = [], {}, 0, 0
    for fa_id, nota, fecha, titulo, anio, directores, tmdb_id, tipo, original in _mis_votos(bd, usuario):
        if tipo and tipo != "movie":
            series += 1              # Letterboxd solo registra películas
            continue
        huellas[str(fa_id)] = nota
        if previas.get(str(fa_id)) == nota:
            continue
        if not tmdb_id:
            sin_tmdb += 1            # se casará por título, año y director
        fila = {"tmdbID": tmdb_id or "", "Title": original or titulo, "Year": anio or "",
                "Directors": (directores or "").split(",")[0].strip(), "Rating10": nota}
        if con_fecha and fecha:
            fila["WatchedDate"] = fecha[:10]
        filas.append(fila)
    bd.close()

    CARPETA.mkdir(parents=True, exist_ok=True)
    columnas = ["tmdbID", "Title", "Year", "Directors", "Rating10"] + (["WatchedDate"] if con_fecha else [])
    archivos, trozo, n = [], None, 0
    for fila in filas:
        if trozo is None or trozo.tell() > TOPE_BYTES:
            if trozo is not None:
                archivos.append(_guardar(trozo, n))
            n += 1
            trozo = io.StringIO()
            # el importador pide «escapar comillas con barra invertida»
            escritor = csv.DictWriter(trozo, columnas, lineterminator="\n",
                                      escapechar="\\", doublequote=False)
            escritor.writeheader()
        escritor.writerow(fila)
    if trozo is not None:
        archivos.append(_guardar(trozo, n))
    config.guardar(AJUSTE_EXPORTADO, json.dumps(huellas), ruta)
    return archivos, {"exportadas": len(filas), "series_omitidas": series,
                      "sin_tmdb": sin_tmdb, "ya_enviadas": len(huellas) - len(filas)}


def _guardar(trozo, n):
    archivo = CARPETA / f"kinora-a-letterboxd-{date.today():%Y%m%d}-{n}.csv"
    archivo.write_text(trozo.getvalue(), encoding="utf-8")
    return archivo


# ---------- Letterboxd -> Kinora/FA ----------

def leer_rss(usuario, xml_texto=None):
    """Entradas del feed RSS público: [{tmdb_id, nota10, visto, revisionado, titulo, anio}]."""
    if xml_texto is None:
        url = f"https://letterboxd.com/{urllib.request.quote(usuario)}/rss/"
        pedido = urllib.request.Request(url, headers={"User-Agent": "Kinora"})
        with urllib.request.urlopen(pedido, timeout=20) as r:
            xml_texto = r.read().decode("utf-8")
    entradas = []
    for item in ET.fromstring(xml_texto).iter("item"):
        tmdb = item.findtext("tmdb:movieId", namespaces=NS)
        if not tmdb:
            continue                 # las listas también salen en el feed
        nota = item.findtext("letterboxd:memberRating", namespaces=NS)
        entradas.append({
            "tmdb_id": int(tmdb),
            "nota10": a_nota10(nota) if nota else None,
            "visto": item.findtext("letterboxd:watchedDate", namespaces=NS),
            "revisionado": item.findtext("letterboxd:rewatch", namespaces=NS) == "Yes",
            "titulo": item.findtext("letterboxd:filmTitle", namespaces=NS),
            "anio": item.findtext("letterboxd:filmYear", namespaces=NS),
        })
    return entradas


def _normal(texto):
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def leer_zip(ruta_zip):
    """ratings.csv y watchlist.csv del zip de «Export your data» de Letterboxd."""
    salida = {"notas": [], "pendientes": []}
    with zipfile.ZipFile(ruta_zip) as z:
        nombres = {Path(n).name: n for n in z.namelist()}
        for archivo, clave in (("ratings.csv", "notas"), ("watchlist.csv", "pendientes")):
            if archivo not in nombres:
                continue
            for f in csv.DictReader(io.TextIOWrapper(z.open(nombres[archivo]), "utf-8")):
                salida[clave].append({
                    "titulo": f.get("Name"), "anio": f.get("Year"),
                    "uri": f.get("Letterboxd URI"),
                    "nota10": a_nota10(f["Rating"]) if f.get("Rating") else None,
                    "fecha": f.get("Date")})
    return salida


def casar(entradas, ruta=config.RUTA_BD):
    """Busca el fa_id de cada entrada: por tmdb_id si lo trae; si no, por título y año
    (título de FA o título original de TMDb). Devuelve (casadas, sin_casar)."""
    bd = sqlite3.connect(ruta)
    por_tmdb = dict(bd.execute("SELECT tmdb_id, fa_id FROM tmdb WHERE tipo = 'movie' OR tipo IS NULL"))
    por_titulo = {}
    for fa_id, titulo, anio, original in bd.execute(
            "SELECT p.id, p.titulo, p.anio, t.titulo_original FROM peliculas p "
            "LEFT JOIN tmdb t ON t.fa_id = p.id"):
        for t in (titulo, original):
            if t:
                por_titulo.setdefault((_normal(t), str(anio)), fa_id)
    bd.close()
    casadas, sin_casar = [], []
    for e in entradas:
        fa_id = por_tmdb.get(e.get("tmdb_id")) if e.get("tmdb_id") else None
        if fa_id is None:
            anio = str(e.get("anio") or "")
            fa_id = por_titulo.get((_normal(e.get("titulo")), anio))
            if fa_id is None and anio.isdigit():   # FA y Letterboxd a veces difieren un año
                for a in (int(anio) - 1, int(anio) + 1):
                    fa_id = fa_id or por_titulo.get((_normal(e.get("titulo")), str(a)))
        (casadas if fa_id else sin_casar).append({**e, "fa_id": fa_id})
    return casadas, sin_casar


def diferencias(entradas, ruta=config.RUTA_BD):
    """Qué notas de Letterboxd faltan o difieren en FA. Nunca decide sola cuál gana."""
    casadas, sin_casar = casar(entradas, ruta)
    bd = sqlite3.connect(ruta)
    mias = dict(bd.execute("SELECT pelicula_id, nota FROM votos WHERE usuario_id = ?",
                           (config.mi_usuario(ruta),)))
    bd.close()
    faltan = [e for e in casadas if e.get("nota10") and e["fa_id"] not in mias]
    distintas = [{**e, "nota_fa": mias[e["fa_id"]]} for e in casadas
                 if e.get("nota10") and e["fa_id"] in mias and mias[e["fa_id"]] != e["nota10"]]
    return {"faltan_en_fa": faltan, "notas_distintas": distintas, "sin_casar": sin_casar}


# ---------- propuestas para FA (la ventana las enseña; el usuario decide) ----------

ESQUEMA = """
CREATE TABLE IF NOT EXISTS letterboxd_propuestas (
    fa_id INTEGER PRIMARY KEY, nota_lb INTEGER, nota_fa INTEGER, visto TEXT,
    titulo TEXT, estado TEXT DEFAULT 'nueva', fecha TEXT);
"""
AJUSTE_USUARIO = "letterboxd_usuario"
AJUSTE_RSS = "letterboxd_rss_leido"      # fecha de la última lectura del RSS
CADA_HORAS = 3


def guardar_propuestas(dif, ruta=config.RUTA_BD):
    """Guarda lo que falta o difiere en FA. No repite lo que el usuario ya aceptó o
    descartó con la misma nota."""
    bd = config.conectar(ruta)
    try:
        bd.executescript(ESQUEMA)
        nuevas = 0
        for e in dif["faltan_en_fa"] + dif["notas_distintas"]:
            previa = bd.execute("SELECT nota_lb, estado FROM letterboxd_propuestas WHERE fa_id = ?",
                                (e["fa_id"],)).fetchone()
            if previa and previa[0] == e["nota10"]:
                continue
            bd.execute("INSERT OR REPLACE INTO letterboxd_propuestas VALUES (?,?,?,?,?,'nueva',?)",
                       (e["fa_id"], e["nota10"], e.get("nota_fa"), e.get("visto") or e.get("fecha"),
                        e.get("titulo"), date.today().isoformat()))
            nuevas += 1
        bd.commit()
        return nuevas
    finally:
        bd.close()


def propuestas(ruta=config.RUTA_BD):
    bd = config.conectar(ruta)
    try:
        bd.executescript(ESQUEMA)
        return bd.execute("SELECT fa_id, titulo, nota_lb, nota_fa, visto FROM letterboxd_propuestas "
                          "WHERE estado = 'nueva' ORDER BY visto DESC").fetchall()
    finally:
        bd.close()


def resolver(fa_ids, aceptar, ruta=config.RUTA_BD):
    """Marca propuestas como aceptadas o descartadas. Las aceptadas devuelven
    {fa_id: nota} para pasárselo tal cual a pedir_votos_fa (ayudante votar_fa)."""
    bd = config.conectar(ruta)
    try:
        marcas = ",".join("?" * len(fa_ids))
        votos = dict(bd.execute(f"SELECT fa_id, nota_lb FROM letterboxd_propuestas "
                                f"WHERE fa_id IN ({marcas})", list(fa_ids))) if fa_ids else {}
        bd.executemany("UPDATE letterboxd_propuestas SET estado = ? WHERE fa_id = ?",
                       [("aceptada" if aceptar else "descartada", f) for f in fa_ids])
        bd.commit()
        return votos if aceptar else {}
    finally:
        bd.close()


def actualizar_desde_rss(ruta=config.RUTA_BD, forzar=False):
    """Para el gestor en segundo plano: lee el RSS cada CADA_HORAS como mucho.
    Devuelve cuántas propuestas nuevas hay, o None si no tocaba o no hay usuario."""
    from datetime import datetime, timedelta
    usuario = config.leer(AJUSTE_USUARIO, ruta=ruta)
    if not usuario:
        return None
    ultima = config.leer(AJUSTE_RSS, ruta=ruta)
    if not forzar and ultima and datetime.now() - datetime.fromisoformat(ultima) < timedelta(hours=CADA_HORAS):
        return None
    nuevas = guardar_propuestas(diferencias(leer_rss(usuario), ruta), ruta)
    config.guardar(AJUSTE_RSS, datetime.now().isoformat(timespec="seconds"), ruta)
    return nuevas


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    orden = sys.argv[1]
    if orden == "exportar":
        archivos, resumen = exportar(todo="--todo" in sys.argv, con_fecha="--fechas" in sys.argv)
        print(json.dumps(resumen, ensure_ascii=False))
        for a in archivos:
            print("  ", a)
        print("Súbelos en https://letterboxd.com/import/")
    elif orden in ("rss", "zip"):
        entradas = leer_rss(sys.argv[2]) if orden == "rss" else leer_zip(sys.argv[2])["notas"]
        d = diferencias(entradas)
        print(f"Faltan en FA: {len(d['faltan_en_fa'])} · notas distintas: "
              f"{len(d['notas_distintas'])} · sin casar: {len(d['sin_casar'])}")
        for e in d["faltan_en_fa"][:20]:
            print(f"  + {e['titulo']} ({e['anio']}): {e['nota10']}")
        for e in d["notas_distintas"][:20]:
            print(f"  ≠ {e['titulo']} ({e['anio']}): FA {e['nota_fa']} / Letterboxd {e['nota10']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
