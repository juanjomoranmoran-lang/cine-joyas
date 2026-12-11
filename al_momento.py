"""
Datos de TMDb al momento, para la ficha que estás mirando y para la página de una persona.

El gestor completa con TMDb por tandas, así que puede que abras la ficha de una película que
aún no tiene reparto, equipo técnico ni palabras clave. Entonces la ventana los pide aquí,
en segundo plano, y vuelve a pintar la ficha. Solo usa TMDb (nunca FilmAffinity).
"""
import json
import sqlite3
import unicodedata
from datetime import date

import requests

import config
import completar_creditos
import completar_tmdb
from descargar_votos import RUTA_BD
from wikidata import ESQUEMA as ESQUEMA_WIKIDATA

API = completar_tmdb.API
ESQUEMA_FILMOGRAFIA = """
CREATE TABLE IF NOT EXISTS filmografias (persona_id INTEGER PRIMARY KEY, datos TEXT, fecha TEXT);
"""


def _sesion():
    token = config.token_tmdb()
    if not token:
        return None
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    return s


def _conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    bd.executescript(ESQUEMA_WIKIDATA)
    bd.executescript(completar_tmdb.ESQUEMA)
    bd.executescript(completar_creditos.ESQUEMA)
    bd.executescript(ESQUEMA_FILMOGRAFIA)
    return bd


def _plano(texto):
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return "".join(c for c in texto.lower() if c.isalnum())


def _buscar_en_tmdb(sesion, titulo, titulo_original, anio):
    """Si Wikidata aún no sabe cuál es en TMDb: búsqueda por título y año, y solo se acepta
    si el título coincide y el año es el mismo (o uno de diferencia)."""
    if not anio:
        return None
    for texto in [t for t in (titulo_original, titulo) if t]:
        r = completar_tmdb.pedir(sesion, "/search/movie", query=texto, language="es-ES",
                                 year=anio)
        if r.status_code != 200:
            continue
        for p in r.json().get("results", [])[:5]:
            fecha = p.get("release_date") or ""
            if not fecha or abs(int(fecha[:4]) - anio) > 1:
                continue
            if _plano(texto) in (_plano(p.get("title")), _plano(p.get("original_title"))):
                return p["id"]
    return None


def falta_ficha(fa_id):
    """¿Le faltan a esta película los datos de TMDb (reparto, equipo, palabras clave)?"""
    try:
        bd = _conectar()
    except sqlite3.Error:
        return False
    try:
        hecho = bd.execute("SELECT 1 FROM creditos_hechos WHERE fa_id = ?", (fa_id,)).fetchone()
        tiene = bd.execute("SELECT titulo_original FROM tmdb WHERE fa_id = ?",
                           (fa_id,)).fetchone()
        return not (hecho and tiene and tiene[0])
    finally:
        bd.close()


def completar_ficha(fa_id):
    """Pide a TMDb lo que falte de una película. Devuelve True si ha guardado algo."""
    sesion = _sesion()
    if not sesion:
        return False
    bd = _conectar()
    try:
        fila = bd.execute("SELECT tmdb_pelicula, tmdb_serie FROM correspondencias "
                          "WHERE fa_id = ?", (fa_id,)).fetchone()
        peli, serie = fila if fila else (None, None)
        if not peli and not serie:
            datos = bd.execute("SELECT p.titulo, f.titulo_original, p.anio FROM peliculas p "
                               "LEFT JOIN fichas f ON f.pelicula_id = p.id WHERE p.id = ?",
                               (fa_id,)).fetchone() if _hay_tabla(bd, "fichas") else \
                bd.execute("SELECT titulo, NULL, anio FROM peliculas WHERE id = ?",
                           (fa_id,)).fetchone()
            if not datos:
                return False
            peli = _buscar_en_tmdb(sesion, *datos)
            if not peli:
                return False
            bd.execute("INSERT OR IGNORE INTO correspondencias (fa_id, tmdb_pelicula) "
                       "VALUES (?, ?)", (fa_id, peli))
            bd.commit()       # nada a medias mientras se espera a TMDb
        tipo, tmdb_id = ("pelicula", peli) if peli else ("serie", serie)
        ruta = f"/movie/{tmdb_id}" if peli else f"/tv/{tmdb_id}"
        r = completar_tmdb.pedir(sesion, ruta, language="es-ES",
                                 append_to_response="keywords,recommendations,"
                                                    "watch/providers,credits")
        if r.status_code != 200:
            return False
        d = r.json()
        completar_tmdb.guardar(bd, fa_id, tipo, d)
        completar_creditos.guardar(bd, fa_id, d)
        bd.execute("INSERT OR REPLACE INTO creditos_hechos VALUES (?, ?)",
                   (fa_id, date.today().isoformat()))
        bd.commit()
        return True
    except requests.RequestException:
        return False
    finally:
        bd.close()


def _hay_tabla(bd, nombre):
    return bd.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (nombre,)).fetchone()


def filmografia(persona_id, dias=30):
    """Las películas de una persona según TMDb (guardadas un mes). Lista de diccionarios
    con tmdb_id, titulo, anio, poster, rol y popularidad; None si no se puede pedir."""
    bd = _conectar()
    try:
        fila = bd.execute("SELECT datos, fecha FROM filmografias WHERE persona_id = ?",
                          (persona_id,)).fetchone()
        if fila and (date.today() - date.fromisoformat(fila[1])).days < dias:
            return json.loads(fila[0])
        sesion = _sesion()
        if not sesion:
            return None
        try:
            r = completar_tmdb.pedir(sesion, f"/person/{persona_id}/movie_credits",
                                     language="es-ES")
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        d = r.json()
        vistas = {}
        for c in d.get("cast", []):
            vistas.setdefault(c["id"], (c, "Reparto"))
        for c in d.get("crew", []):
            rol = completar_creditos.rol_de(c)
            if rol:
                vistas[c["id"]] = (c, rol)        # dirigir pesa más que salir en ella
        datos = [{"tmdb_id": c["id"], "titulo": c.get("title"),
                  "anio": int(c["release_date"][:4]) if c.get("release_date") else None,
                  "poster": c.get("poster_path"), "rol": rol,
                  "votos": c.get("vote_count") or 0, "nota": c.get("vote_average")}
                 for c, rol in vistas.values() if c.get("title")]
        bd.execute("INSERT OR REPLACE INTO filmografias VALUES (?, ?, ?)",
                   (persona_id, json.dumps(datos, ensure_ascii=False),
                    date.today().isoformat()))
        bd.commit()
        return datos
    finally:
        bd.close()


ESQUEMA_IMAGENES = """
CREATE TABLE IF NOT EXISTS imagenes (fa_id INTEGER PRIMARY KEY, datos TEXT, fecha TEXT);
"""
MAX_FOTOGRAMAS = 40
MAX_CARTELES = 12


def imagenes(fa_id, dias=90, tmdb_id=None):
    """Galería de una película según TMDb: fotogramas (sin texto, los más valorados primero)
    y carteles (en español, sin idioma o en inglés). Diccionario con «fotogramas» y
    «carteles», listas de {ruta, ancho, alto}; None si no se puede pedir."""
    bd = _conectar()
    bd.executescript(ESQUEMA_IMAGENES)
    try:
        fila = bd.execute("SELECT datos, fecha FROM imagenes WHERE fa_id = ?",
                          (fa_id,)).fetchone()
        if fila and (date.today() - date.fromisoformat(fila[1])).days < dias:
            return json.loads(fila[0])
        # Las películas que solo conocemos por TMDb se guardan con el id en negativo
        corr = (tmdb_id, None) if tmdb_id else bd.execute(
            "SELECT tmdb_pelicula, tmdb_serie FROM correspondencias WHERE fa_id = ?",
            (fa_id,)).fetchone()
        if not corr or not (corr[0] or corr[1]):
            return None
        sesion = _sesion()
        if not sesion:
            return None
        ruta = f"/movie/{corr[0]}/images" if corr[0] else f"/tv/{corr[1]}/images"
        try:
            r = completar_tmdb.pedir(sesion, ruta, include_image_language="es,null,en")
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        d = r.json()

        def ordenar(lista, maximo, preferido=None):
            lista = sorted(lista, key=lambda i: (
                i.get("iso_639_1") != preferido if preferido else False,
                -(i.get("vote_average") or 0), -(i.get("vote_count") or 0)))
            return [{"ruta": i["file_path"], "ancho": i.get("width"), "alto": i.get("height")}
                    for i in lista[:maximo]]
        # Fotogramas: los que no llevan texto (sin idioma) son las escenas de la película
        fondos = d.get("backdrops", [])
        escenas = [i for i in fondos if not i.get("iso_639_1")] or fondos
        datos = {"fotogramas": ordenar(escenas, MAX_FOTOGRAMAS),
                 "carteles": ordenar(d.get("posters", []), MAX_CARTELES, "es")}
        bd.execute("INSERT OR REPLACE INTO imagenes VALUES (?, ?, ?)",
                   (fa_id, json.dumps(datos), date.today().isoformat()))
        bd.commit()
        return datos
    finally:
        bd.close()


# ---------- películas que no están en tu base de datos (solo TMDb) ----------

ESQUEMA_FICHAS_TMDB = """
CREATE TABLE IF NOT EXISTS fichas_tmdb (tmdb_id INTEGER PRIMARY KEY, datos TEXT, fecha TEXT);
"""
ROL_POR_DEPARTAMENTO = {"Directing": "Dirección", "Acting": "Reparto", "Writing": "Guion",
                        "Camera": "Fotografía", "Sound": "Música", "Editing": "Montaje",
                        "Production": "Producción"}


def fa_de_tmdb(tmdb_id):
    """El id de FilmAffinity de una película de TMDb, si ya la tenemos emparejada."""
    bd = _conectar()
    try:
        fila = bd.execute("SELECT fa_id FROM correspondencias WHERE tmdb_pelicula = ?",
                          (tmdb_id,)).fetchone()
        return fila[0] if fila else None
    finally:
        bd.close()


def _guardar_persona(bd, p):
    bd.execute("INSERT INTO personas VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
               "nombre = excluded.nombre, foto = COALESCE(excluded.foto, foto)",
               (p["id"], p.get("name"), p.get("profile_path")))


def ficha_tmdb(tmdb_id, dias=30):
    """Ficha de una película que no está en tu base de datos, con lo que sabe TMDb
    (guardada un mes). Diccionario listo para pintar; None si no se puede pedir."""
    bd = _conectar()
    bd.executescript(ESQUEMA_FICHAS_TMDB)
    try:
        fila = bd.execute("SELECT datos, fecha FROM fichas_tmdb WHERE tmdb_id = ?",
                          (tmdb_id,)).fetchone()
        if fila and (date.today() - date.fromisoformat(fila[1])).days < dias:
            return json.loads(fila[0])
        sesion = _sesion()
        if not sesion:
            return None
        try:
            r = completar_tmdb.pedir(sesion, f"/movie/{tmdb_id}", language="es-ES",
                                     append_to_response="credits,watch/providers,recommendations")
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        d = r.json()
        creditos = d.get("credits") or {}
        equipo = {}
        for m in creditos.get("crew", []):
            rol = completar_creditos.rol_de(m)
            if rol and rol not in ("Producción", "Montaje"):
                _guardar_persona(bd, m)
                lista = equipo.setdefault(rol, [])
                if all(x["id"] != m["id"] for x in lista):
                    lista.append({"id": m["id"], "nombre": m.get("name")})
        reparto = []
        for m in creditos.get("cast", [])[:completar_creditos.MAX_REPARTO]:
            _guardar_persona(bd, m)
            reparto.append({"id": m["id"], "nombre": m.get("name"),
                            "personaje": m.get("character")})
        proveedores = ((d.get("watch/providers") or {}).get("results") or {}).get("ES") or {}
        plataformas = [p["provider_name"] for p in proveedores.get("flatrate", [])]
        fecha = d.get("release_date") or ""
        datos = {
            "tmdb_id": tmdb_id, "titulo": d.get("title"),
            "original": d.get("original_title"),
            "anio": int(fecha[:4]) if fecha else None,
            "duracion": d.get("runtime"),
            "paises": [p.get("name") for p in d.get("production_countries", [])],
            "generos": [g.get("name") for g in d.get("genres", [])],
            "sinopsis": d.get("overview"), "poster": d.get("poster_path"),
            "nota": d.get("vote_average"), "votos": d.get("vote_count") or 0,
            "equipo": equipo, "reparto": reparto, "plataformas": plataformas,
            "recomendadas": [
                {"tmdb_id": p["id"], "titulo": p.get("title"),
                 "anio": int(p["release_date"][:4]) if p.get("release_date") else None,
                 "poster": p.get("poster_path")}
                for p in (d.get("recommendations") or {}).get("results", [])[:12]
                if p.get("title")],
        }
        bd.execute("INSERT OR REPLACE INTO fichas_tmdb VALUES (?, ?, ?)",
                   (tmdb_id, json.dumps(datos, ensure_ascii=False), date.today().isoformat()))
        bd.commit()
        return datos
    finally:
        bd.close()


def buscar_tmdb(texto):
    """Busca en TMDb personas y películas por nombre. Guarda las personas encontradas para
    poder abrir su página. Devuelve {"personas": [...], "peliculas": [...]}, o None."""
    sesion = _sesion()
    if not sesion:
        return None
    resultado = {"personas": [], "peliculas": []}
    bd = _conectar()
    try:
        try:
            r = completar_tmdb.pedir(sesion, "/search/person", query=texto, language="es-ES",
                                     include_adult="false")
            if r.status_code == 200:
                for p in r.json().get("results", [])[:20]:
                    if not p.get("name"):
                        continue
                    _guardar_persona(bd, p)
                    resultado["personas"].append({
                        "id": p["id"], "nombre": p["name"], "foto": p.get("profile_path"),
                        "rol": ROL_POR_DEPARTAMENTO.get(p.get("known_for_department")),
                        "popularidad": p.get("popularity") or 0,
                        "conocida_por": [k.get("title") or k.get("name")
                                         for k in p.get("known_for", [])[:3]
                                         if k.get("title") or k.get("name")]})
            bd.commit()       # nada a medias mientras se espera a TMDb
            r = completar_tmdb.pedir(sesion, "/search/movie", query=texto, language="es-ES",
                                     include_adult="false")
            if r.status_code == 200:
                for p in r.json().get("results", [])[:20]:
                    if not p.get("title") or (p.get("vote_count") or 0) < 5:
                        continue
                    resultado["peliculas"].append({
                        "tmdb_id": p["id"], "titulo": p["title"],
                        "anio": int(p["release_date"][:4]) if p.get("release_date") else None,
                        "poster": p.get("poster_path"), "votos": p.get("vote_count") or 0})
        except requests.RequestException:
            return None
        bd.commit()
        # Quien ya está emparejado con FilmAffinity se abre con su ficha de siempre
        if resultado["peliculas"]:
            a_fa = dict(bd.execute(
                "SELECT tmdb_pelicula, fa_id FROM correspondencias WHERE tmdb_pelicula IN (%s)"
                % ",".join("?" * len(resultado["peliculas"])),
                [p["tmdb_id"] for p in resultado["peliculas"]]))
            for p in resultado["peliculas"]:
                p["id"] = a_fa.get(p["tmdb_id"])
        return resultado
    finally:
        bd.close()
