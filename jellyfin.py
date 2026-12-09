"""
Cine Joyas: conexión con tu servidor Jellyfin.

Lee qué películas y series tienes en tu biblioteca (y cuáles has visto allí), las
empareja con FilmAffinity y deja que el recomendador te diga cuáles ver primero.
Solo lee: nunca cambia nada en tu Jellyfin.

Configuración en el archivo .env:
    JELLYFIN_URL=http://192.168.1.50:8096
    JELLYFIN_CLAVE=xxxxxxxxxxxxxxxx      (Panel de control > Claves de API > +)
    JELLYFIN_USUARIO=Juanjo              (opcional: de quién se miran las vistas)

Uso:  python jellyfin.py
Para emparejar usa, por orden: lo que ya sabemos de TMDb, la tabla de correspondencias
de Wikidata y, para lo que falte, una consulta a Wikidata. Lo que se empareja y no
tiene datos de TMDb se completa desde TMDb (nunca se pide nada a FilmAffinity).
"""

import os
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import requests

from descargar_votos import RUTA_BD

RUTA_ENV = Path(".env")
TAMANO_PAGINA = 500
WIKIDATA = "https://query.wikidata.org/sparql"
TMDB = "https://api.themoviedb.org/3"
CABECERA_WIKIDATA = {"User-Agent": "CineJoyas/1.0 (proyecto personal)",
                     "Accept": "application/sparql-results+json"}

ESQUEMA = """
CREATE TABLE IF NOT EXISTS jellyfin (
    jf_id TEXT PRIMARY KEY, fa_id INTEGER, tipo TEXT, nombre TEXT, anio INTEGER,
    tmdb_id INTEGER, imdb TEXT, vista INTEGER, ultima_vez TEXT, actualizada TEXT);
CREATE INDEX IF NOT EXISTS idx_jellyfin_fa ON jellyfin (fa_id);
"""


class ErrorJellyfin(Exception):
    pass


def _nada(texto):
    pass


def _leer_env():
    valores = {}
    try:
        for linea in RUTA_ENV.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                clave, valor = linea.split("=", 1)
                valores[clave.strip()] = valor.strip().strip('"').strip("'")
    except OSError:
        pass
    return valores


def configuracion():
    """(url, clave, usuario) o None si no está configurado."""
    env = _leer_env()
    url = os.environ.get("JELLYFIN_URL") or env.get("JELLYFIN_URL")
    clave = os.environ.get("JELLYFIN_CLAVE") or env.get("JELLYFIN_CLAVE")
    usuario = os.environ.get("JELLYFIN_USUARIO") or env.get("JELLYFIN_USUARIO")
    if not url or not clave:
        return None
    return url.rstrip("/"), clave, usuario


def configurado():
    return configuracion() is not None


def enlace(jf_id):
    """Dirección para abrir esa película en la web de tu Jellyfin."""
    conf = configuracion()
    if not conf or not jf_id:
        return None
    return f"{conf[0]}/web/#/details?id={jf_id}"


# ---------- leer Jellyfin ----------

class Servidor:
    def __init__(self):
        conf = configuracion()
        if not conf:
            raise ErrorJellyfin("Falta JELLYFIN_URL o JELLYFIN_CLAVE en el archivo .env.")
        self.url, clave, self.nombre_usuario = conf
        self.sesion = requests.Session()
        self.sesion.headers.update({
            "Authorization": f'MediaBrowser Client="Cine Joyas", Device="Cine Joyas", '
                             f'DeviceId="cine-joyas", Version="1.0", Token="{clave}"',
            "Accept": "application/json"})

    def pedir(self, ruta, **params):
        try:
            r = self.sesion.get(f"{self.url}{ruta}", params=params, timeout=60)
        except requests.RequestException as error:
            raise ErrorJellyfin(f"No se puede llegar a {self.url} "
                                f"({error.__class__.__name__}). ¿Está encendido el servidor?")
        if r.status_code == 401:
            raise ErrorJellyfin("Jellyfin no acepta la clave de API: revisa JELLYFIN_CLAVE.")
        if r.status_code != 200:
            raise ErrorJellyfin(f"Jellyfin respondió {r.status_code} a {ruta}.")
        return r.json()

    def usuario(self):
        usuarios = self.pedir("/Users")
        if not usuarios:
            raise ErrorJellyfin("Tu Jellyfin no tiene usuarios.")
        if self.nombre_usuario:
            for u in usuarios:
                if u["Name"].lower() == self.nombre_usuario.lower():
                    return u
            nombres = ", ".join(u["Name"] for u in usuarios)
            raise ErrorJellyfin(f"No hay ningún usuario «{self.nombre_usuario}» "
                                f"en Jellyfin (hay: {nombres}).")
        administradores = [u for u in usuarios if u.get("Policy", {}).get("IsAdministrator")]
        return (administradores or usuarios)[0]

    def biblioteca(self, avisar=_nada):
        """Todas las películas y series, con si las has visto en Jellyfin."""
        usuario = self.usuario()
        elementos, inicio = [], 0
        while True:
            datos = self.pedir(
                "/Items", userId=usuario["Id"], Recursive="true",
                IncludeItemTypes="Movie,Series", Fields="ProviderIds,OriginalTitle",
                EnableUserData="true", StartIndex=inicio, Limit=TAMANO_PAGINA)
            elementos += datos.get("Items", [])
            total = datos.get("TotalRecordCount", len(elementos))
            avisar(f"Leyendo tu biblioteca de Jellyfin: {len(elementos)} de {total}")
            inicio += TAMANO_PAGINA
            if inicio >= total or not datos.get("Items"):
                break
        return usuario["Name"], elementos


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


# ---------- emparejar con FilmAffinity ----------

def _mapas(bd):
    """De TMDb e IMDb a FilmAffinity, con lo que ya hay en la base de datos."""
    pelis, series, imdb = {}, {}, {}
    try:
        for fa_id, tmdb_p, tmdb_s, im in bd.execute(
                "SELECT fa_id, tmdb_pelicula, tmdb_serie, imdb FROM correspondencias"):
            if tmdb_p:
                pelis.setdefault(tmdb_p, fa_id)
            if tmdb_s:
                series.setdefault(tmdb_s, fa_id)
            if im:
                imdb.setdefault(im, fa_id)
    except sqlite3.OperationalError:
        pass
    for fa_id, tmdb_id, tipo in bd.execute("SELECT fa_id, tmdb_id, tipo FROM tmdb "
                                            "WHERE tmdb_id IS NOT NULL"):
        (series if tipo == "serie" else pelis)[tmdb_id] = fa_id
    return pelis, series, imdb


def _wikidata(ids_externos, propiedad):
    """Pregunta a Wikidata la ficha de FilmAffinity (P480) a partir de otro identificador:
    TMDb (P4947 películas, P4983 series), IMDb (P345) o TheTVDB (P4835).
    Devuelve {identificador en texto: fa_id}."""
    encontrados = {}
    ids = [str(i).replace('"', '') for i in ids_externos]
    for i in range(0, len(ids), 150):
        valores = " ".join(f'"{t}"' for t in ids[i:i + 150])
        consulta = (f"SELECT ?t ?fa WHERE {{ VALUES ?t {{ {valores} }} "
                    f"?item wdt:{propiedad} ?t ; wdt:P480 ?fa . }}")
        for intento in range(3):
            try:
                r = requests.get(WIKIDATA, params={"query": consulta},
                                 headers=CABECERA_WIKIDATA, timeout=60)
                if r.status_code == 200:
                    for fila in r.json()["results"]["bindings"]:
                        fa = _entero(fila["fa"]["value"])
                        if fa:
                            encontrados[fila["t"]["value"]] = fa
                    break
            except (requests.RequestException, ValueError, KeyError):
                pass
            time.sleep(3 * (intento + 1))
        time.sleep(1)
    return encontrados


def _normal(texto):
    """Título simplificado para comparar: sin acentos, signos ni artículos."""
    import unicodedata
    texto = "".join(c for c in unicodedata.normalize("NFD", (texto or "").lower())
                    if unicodedata.category(c) != "Mn")
    texto = "".join(c if c.isalnum() else " " for c in texto)
    palabras = [p for p in texto.split() if p not in ("el", "la", "los", "las", "the", "a", "an")]
    return " ".join(palabras)


def _por_titulo(bd):
    """{(título simplificado, año): fa_id} con los títulos en español y originales."""
    indice = {}
    for fa_id, titulo, anio in bd.execute("SELECT id, titulo, anio FROM peliculas"):
        if titulo and anio:
            indice.setdefault((_normal(titulo), anio), fa_id)
    for fa_id, original, fecha in bd.execute(
            "SELECT fa_id, titulo_original, fecha FROM tmdb WHERE titulo_original IS NOT NULL"):
        if fecha:
            indice.setdefault((_normal(original), int(fecha[:4])), fa_id)
    return indice


def _apuntar_correspondencia(bd, fa_id, columna, tmdb_id):
    bd.execute("INSERT OR IGNORE INTO correspondencias (fa_id) VALUES (?)", (fa_id,))
    bd.execute(f"UPDATE correspondencias SET {columna} = ? "
               f"WHERE fa_id = ? AND {columna} IS NULL", (tmdb_id, fa_id))


# ---------- completar desde TMDb lo que no conocíamos ----------

def _token_tmdb():
    try:
        from completar_tmdb import leer_token
        return leer_token()
    except Exception:
        return None


def _completar_tmdb(bd, pendientes, avisar=_nada):
    """Datos de TMDb (géneros, palabras clave, recomendaciones y créditos) de las
    películas de tu biblioteca que aún no estaban en la base de datos."""
    token = _token_tmdb()
    if not token or not pendientes:
        return 0
    try:
        import completar_creditos
        bd.executescript(completar_creditos.ESQUEMA)
    except Exception:
        completar_creditos = None
    sesion = requests.Session()
    sesion.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    hoy = date.today().isoformat()
    hechas = 0
    for i, (fa_id, tmdb_id, tipo) in enumerate(pendientes, 1):
        ruta = f"/tv/{tmdb_id}" if tipo == "serie" else f"/movie/{tmdb_id}"
        try:
            r = sesion.get(TMDB + ruta, timeout=30, params={
                "language": "es-ES", "append_to_response": "keywords,recommendations,credits"})
        except requests.RequestException:
            continue
        if r.status_code == 401:
            break
        if r.status_code != 200:
            continue
        d = r.json()
        serie = tipo == "serie"
        fecha = d.get("first_air_date" if serie else "release_date") or None
        duracion = (d.get("episode_run_time") or [None])[0] if serie else d.get("runtime")
        bd.execute("INSERT OR REPLACE INTO tmdb VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            fa_id, tmdb_id, tipo, d.get("original_name" if serie else "original_title"),
            d.get("original_language"), fecha, duracion,
            ", ".join(g["name"] for g in d.get("genres", [])), d.get("overview") or None,
            d.get("vote_average"), d.get("vote_count"), d.get("popularity"),
            d.get("poster_path"), hoy))
        palabras = d.get("keywords", {})
        palabras = palabras.get("results" if serie else "keywords", [])
        bd.execute("DELETE FROM tmdb_palabras WHERE fa_id = ?", (fa_id,))
        bd.executemany("INSERT INTO tmdb_palabras VALUES (?, ?, ?)",
                       [(fa_id, p["id"], p["name"]) for p in palabras])
        bd.execute("DELETE FROM tmdb_recomendadas WHERE fa_id = ?", (fa_id,))
        bd.executemany("INSERT INTO tmdb_recomendadas VALUES (?, ?, ?, ?, ?)", [
            (fa_id, x["id"], "serie" if serie else "pelicula", x.get("name") or x.get("title"), n)
            for n, x in enumerate(d.get("recommendations", {}).get("results", [])[:20], 1)])
        if completar_creditos:
            try:
                completar_creditos.guardar(bd, fa_id, d)
                bd.execute("INSERT OR REPLACE INTO creditos_hechos VALUES (?, ?)", (fa_id, hoy))
            except Exception:
                pass
        hechas += 1
        if i % 25 == 0:
            bd.commit()
            avisar(f"Completando datos de TMDb: {i} de {len(pendientes)}")
        time.sleep(0.03)
    bd.commit()
    return hechas


# ---------- todo junto ----------

def firma(ruta=RUTA_BD):
    """Lo guardado de la biblioteca, para saber si ha cambiado algo."""
    bd = sqlite3.connect(ruta, timeout=30)
    try:
        return {(p, bool(v)) for p, v in bd.execute(
            "SELECT fa_id, vista FROM jellyfin WHERE fa_id IS NOT NULL")}
    except sqlite3.OperationalError:
        return set()
    finally:
        bd.close()


def sincronizar(ruta=RUTA_BD, avisar=_nada):
    """Lee la biblioteca, la empareja y la guarda. Devuelve un resumen."""
    servidor = Servidor()
    usuario, elementos = servidor.biblioteca(avisar)
    bd = sqlite3.connect(ruta, timeout=60)
    try:
        bd.executescript(ESQUEMA)
        pelis, series, por_imdb = _mapas(bd)
        filas, extra = [], {}
        for e in elementos:
            tipo = "serie" if e.get("Type") == "Series" else "pelicula"
            ids = e.get("ProviderIds") or {}
            ids = {k.lower(): v for k, v in ids.items()}
            tmdb_id = _entero(ids.get("tmdb"))
            imdb = ids.get("imdb")
            fa_id = (series if tipo == "serie" else pelis).get(tmdb_id) or por_imdb.get(imdb)
            datos = e.get("UserData") or {}
            vista = 1 if datos.get("Played") or datos.get("PlayCount") else 0
            fila = [e["Id"], fa_id, tipo, e.get("Name"), e.get("ProductionYear"), tmdb_id,
                    imdb, vista, datos.get("LastPlayedDate")]
            filas.append(fila)
            extra[e["Id"]] = (ids.get("tvdb"), e.get("OriginalTitle"))

        # Lo que no sabíamos emparejar: se pregunta a Wikidata por TMDb, IMDb y TheTVDB
        def faltan():
            return [f for f in filas if not f[1]]

        if faltan():
            avisar("Buscando en Wikidata las fichas de FilmAffinity que faltan...")
            for tipo, propiedad, columna in (("pelicula", "P4947", "tmdb_pelicula"),
                                             ("serie", "P4983", "tmdb_serie")):
                pendientes = {str(f[5]): f for f in faltan() if f[2] == tipo and f[5]}
                for tmdb_id, fa_id in _wikidata(pendientes, propiedad).items():
                    pendientes[tmdb_id][1] = fa_id
                    _apuntar_correspondencia(bd, fa_id, columna, int(tmdb_id))
            pendientes = {f[6]: f for f in faltan() if f[6]}
            for imdb, fa_id in _wikidata(pendientes, "P345").items():
                pendientes[imdb][1] = fa_id
            pendientes = {extra[f[0]][0]: f for f in faltan() if extra[f[0]][0]}
            for tvdb, fa_id in _wikidata(pendientes, "P4835").items():
                pendientes[tvdb][1] = fa_id

        # Último intento: mismo título (en español u original) y mismo año, con lo que ya conocemos
        if faltan():
            indice = _por_titulo(bd)
            for f in faltan():
                if not f[4]:
                    continue
                for titulo in (f[3], extra[f[0]][1]):
                    for anio in (f[4], f[4] - 1, f[4] + 1):
                        fa_id = indice.get((_normal(titulo), anio))
                        if fa_id:
                            f[1] = fa_id
                            break
                    if f[1]:
                        break

        hoy = date.today().isoformat()
        bd.execute("DELETE FROM jellyfin")
        bd.executemany("INSERT OR REPLACE INTO jellyfin VALUES (?,?,?,?,?,?,?,?,?,?)",
                       [tuple(f) + (hoy,) for f in filas])
        bd.commit()

        # Las emparejadas de las que no tenemos datos de TMDb se completan ahora
        conocidas = {p for (p,) in bd.execute("SELECT fa_id FROM tmdb")}
        pendientes = sorted({(f[1], f[5], f[2]) for f in filas
                             if f[1] and f[5] and f[1] not in conocidas})
        completadas = _completar_tmdb(bd, pendientes, avisar)

        emparejadas = sum(1 for f in filas if f[1])
        return {"usuario": usuario, "total": len(filas), "emparejadas": emparejadas,
                "vistas": sum(f[7] for f in filas), "completadas": completadas,
                "sin_emparejar": [(f[3], f[4], f[2], bool(f[5] or f[6] or extra[f[0]][0]))
                                  for f in filas if not f[1]]}
    finally:
        bd.close()


def main():
    try:
        resumen = sincronizar(avisar=print)
    except ErrorJellyfin as error:
        print(error)
        sys.exit(1)
    print(f"\nBiblioteca de {resumen['usuario']}: {resumen['total']} títulos, "
          f"{resumen['emparejadas']} emparejados con FilmAffinity, "
          f"{resumen['vistas']} vistos en Jellyfin.")
    if resumen["completadas"]:
        print(f"Datos de TMDb nuevos para {resumen['completadas']} títulos.")
    if resumen["sin_emparejar"]:
        print(f"\nSin ficha de FilmAffinity ({len(resumen['sin_emparejar'])}):")
        for nombre, anio, tipo, con_ids in sorted(resumen["sin_emparejar"],
                                                  key=lambda x: (x[3], x[0] or "")):
            motivo = ("Wikidata no la enlaza con FilmAffinity" if con_ids else
                      "Jellyfin no la ha identificado (sin TMDb ni IMDb)")
            print(f"  - {nombre} ({anio or '?'}, {tipo}): {motivo}")

    from recomendador import Recomendador
    rec = Recomendador()
    pagina = rec.pagina_jellyfin()
    for titulo, clave, cuantas in (("Películas para ver esta noche", "recomendadas", 15),
                                   ("Series para empezar", "recomendadas_series", 5)):
        print(f"\n{titulo}:")
        for i, r in enumerate(pagina[clave][:cuantas], 1):
            print(f"{i:>3}. {r['titulo']} ({r['anio'] or '?'})  ·  {' · '.join(r['razones'][:3])}")


if __name__ == "__main__":
    main()
