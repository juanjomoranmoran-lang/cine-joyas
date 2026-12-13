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


# =====================================================================================
# Ver en VLC: el archivo original (o una calidad que quepa en tu conexión), con
# subtítulos, por donde ibas, y contándole a Jellyfin hasta dónde llegaste.
# =====================================================================================
#
# Por qué no se usa el enlace de «copiar URL» de la web de Jellyfin: suele ser una
# retransmisión recodificada (HLS) que caduca, adelanta a saltos y no lleva subtítulos.
# Aquí se pide el archivo tal cual (/Videos/{id}/stream?static=true): VLC lo descodifica
# él solo, salta al instante y ve todas las pistas de audio y subtítulos que lleva dentro.
# Solo si la conexión no da para el original se pide a Jellyfin una calidad fija menor.
#
# El móvil no tiene .env: allí se entra con la dirección, el usuario y la contraseña de
# Jellyfin (como cualquier app de Jellyfin), y se guarda el permiso en datos/jellyfin.json
# (fuera de cine.db, que se reemplaza al sincronizar con el ordenador).

import json
import secrets as _secretos
import threading

RUTA_CUENTA = Path("datos") / "jellyfin.json"
TICKS_POR_MS = 10_000
MARGEN_ORIGINAL = 1.4        # la conexión debe dar 1,4 veces lo que pide el archivo
MARGEN_RECODIFICADO = 0.6    # recodificado: el 60 % de lo medido, para ir sobrado
MINIMO_BPS = 1_200_000       # por debajo de esto no se ve bien nada
ESCALONES_BPS = (20_000_000, 12_000_000, 8_000_000, 5_000_000, 3_000_000, 2_000_000,
                 MINIMO_BPS)
CLIENTE = "Kinora"


def _id_dispositivo():
    """Un id fijo por equipo, para que Jellyfin no vea un dispositivo nuevo cada vez."""
    ruta = Path("datos") / "jellyfin_dispositivo.txt"
    try:
        return ruta.read_text(encoding="utf-8").strip()
    except OSError:
        valor = "kinora-" + _secretos.token_hex(8)
        try:
            ruta.parent.mkdir(exist_ok=True)
            ruta.write_text(valor, encoding="utf-8")
        except OSError:
            pass
        return valor


def _cabecera(token=None):
    texto = (f'MediaBrowser Client="{CLIENTE}", Device="{CLIENTE}", '
             f'DeviceId="{_id_dispositivo()}", Version="1.0"')
    if token:
        texto += f', Token="{token}"'
    return {"Authorization": texto, "Accept": "application/json"}


def _leer_cuentas():
    try:
        datos = json.loads(RUTA_CUENTA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(datos, dict) and "servidores" not in datos and datos.get("url"):
        datos = {"servidores": [datos]}             # formato antiguo: un solo servidor
    return [c for c in (datos or {}).get("servidores", [])
            if c.get("url") and c.get("token") and c.get("usuario_id")]


def _guardar_cuentas(cuentas):
    RUTA_CUENTA.parent.mkdir(exist_ok=True)
    RUTA_CUENTA.write_text(json.dumps({"servidores": cuentas}, ensure_ascii=False, indent=1),
                           encoding="utf-8")


def servidores():
    """Los Jellyfin en los que puedes ver películas: los que has conectado (el tuyo, el de
    un amigo...) y, en el ordenador, el del .env. Cada uno: {id, nombre, url, usuario...}."""
    lista = list(_leer_cuentas())
    conf = configuracion()
    if conf and not any(c["url"] == conf[0] for c in lista):
        lista.insert(0, {"id": "env", "nombre": "Tu Jellyfin", "url": conf[0], "env": True,
                         "usuario": conf[2]})
    return lista


def iniciar_sesion(url, usuario, contrasena):
    """Entra en un Jellyfin (el tuyo o el de un amigo) como lo hace su app y lo añade a la
    lista. Si ya estaba (misma dirección y usuario), se renueva el permiso."""
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    if not url or not usuario:
        raise ErrorJellyfin("Escribe la dirección del Jellyfin y tu usuario en él.")
    try:
        r = requests.post(f"{url}/Users/AuthenticateByName", headers=_cabecera(), timeout=20,
                          json={"Username": usuario, "Pw": contrasena or ""})
    except requests.RequestException as error:
        raise ErrorJellyfin(f"No se puede llegar a {url} ({error.__class__.__name__}). "
                            "¿Es buena la dirección? Si el servidor es de otra casa, "
                            "pide la dirección de fuera (la de internet), no la 192.168...")
    if r.status_code in (401, 403):
        raise ErrorJellyfin("Ese Jellyfin no acepta ese usuario y contraseña.")
    if r.status_code != 200:
        raise ErrorJellyfin(f"Jellyfin respondió {r.status_code} al entrar.")
    datos = r.json()
    nombre = None
    try:
        info = requests.get(f"{url}/System/Info/Public", timeout=10).json()
        nombre = info.get("ServerName") or info.get("serverName")
    except (requests.RequestException, ValueError):
        pass
    cuenta = {"id": datos.get("ServerId") or url, "nombre": nombre or url.split("://")[-1],
              "url": url, "token": datos["AccessToken"], "usuario_id": datos["User"]["Id"],
              "usuario": datos["User"].get("Name") or usuario}
    cuentas = [c for c in _leer_cuentas()
               if not (c["url"] == url and c.get("usuario") == cuenta["usuario"])]
    cuentas.append(cuenta)
    _guardar_cuentas(cuentas)
    _DONDE.clear()
    return cuenta


def quitar_servidor(servidor_id):
    _guardar_cuentas([c for c in _leer_cuentas() if c.get("id") != servidor_id])
    _DONDE.clear()


def renombrar_servidor(servidor_id, nombre):
    cuentas = _leer_cuentas()
    for c in cuentas:
        if c.get("id") == servidor_id and nombre.strip():
            c["nombre"] = nombre.strip()
    _guardar_cuentas(cuentas)


def puede_reproducir():
    return bool(servidores())


class Conexion:
    """Lo necesario para reproducir en un servidor: dirección, permiso (sesión de usuario
    o clave de API del .env) y el id del usuario cuyas vistas y progreso se apuntan."""

    def __init__(self, servidor=None):
        servidor = servidor or (servidores() or [None])[0]
        if not servidor:
            raise ErrorJellyfin("No hay ningún Jellyfin conectado.")
        self.servidor = servidor
        if servidor.get("env"):
            viejo = Servidor()                        # .env: JELLYFIN_URL y JELLYFIN_CLAVE
            self.url, self.token = viejo.url, configuracion()[1]
            self.usuario_id = viejo.usuario()["Id"]
        else:
            self.url, self.token = servidor["url"], servidor["token"]
            self.usuario_id = servidor["usuario_id"]
        self.sesion = requests.Session()
        self.sesion.headers.update(_cabecera(self.token))

    def _pedir(self, metodo, ruta, json_=None, plazo=30, **params):
        try:
            r = self.sesion.request(metodo, f"{self.url}{ruta}", params=params or None,
                                    json=json_, timeout=plazo)
        except requests.RequestException as error:
            raise ErrorJellyfin(f"No se puede llegar a tu Jellyfin ({error.__class__.__name__}).")
        if r.status_code == 401:
            raise ErrorJellyfin("Jellyfin no acepta el permiso guardado: vuelve a conectar.")
        return r

    def _clave_url(self):
        """El permiso en la dirección: «api_key» lo entienden los Jellyfin de siempre y
        «ApiKey» los nuevos (que ya rechazan api_key en la retransmisión recodificada)."""
        return f"api_key={self.token}&ApiKey={self.token}"

    def get(self, ruta, plazo=30, **params):
        r = self._pedir("GET", ruta, plazo=plazo, **params)
        if r.status_code != 200:
            raise ErrorJellyfin(f"Jellyfin respondió {r.status_code} a {ruta}.")
        return r.json()

    def post(self, ruta, datos=None, **params):
        return self._pedir("POST", ruta, json_=datos, **params).status_code < 300

    # ----- qué se va a ver -----

    def elemento(self, jf_id):
        return self.get(f"/Users/{self.usuario_id}/Items/{jf_id}")

    def capitulo_siguiente(self, serie_id):
        """De una serie, el capítulo por el que vas (o el primero si no has empezado)."""
        datos = self.get("/Shows/NextUp", SeriesId=serie_id, UserId=self.usuario_id, Limit=1,
                         EnableResumable="true")
        items = datos.get("Items") or []
        if not items:
            datos = self.get(f"/Shows/{serie_id}/Episodes", UserId=self.usuario_id,
                             IsMissing="false", Limit=1)
            items = datos.get("Items") or []
        if not items:
            raise ErrorJellyfin("Esa serie no tiene capítulos en tu Jellyfin.")
        return self.elemento(items[0]["Id"])

    # ----- buscar una película en este servidor -----

    def buscar(self, titulo, titulo_original=None, anio=None, tmdb_id=None, imdb=None,
               serie=False):
        """Id de la película (o serie) en este Jellyfin, o None. Se busca por título y se
        confirma por TMDb/IMDb (o, si el servidor no los tiene, por título y año)."""
        tipos = "Series" if serie else "Movie"
        vistos = set()
        for termino in [t for t in (titulo, titulo_original) if t]:
            if termino in vistos:
                continue
            vistos.add(termino)
            datos = self.get(f"/Users/{self.usuario_id}/Items", plazo=8, searchTerm=termino,
                             IncludeItemTypes=tipos, Recursive="true", Limit=25,
                             Fields="ProviderIds,ProductionYear,OriginalTitle")
            candidatos = datos.get("Items") or []
            for c in candidatos:
                ids = {k.lower(): str(v) for k, v in (c.get("ProviderIds") or {}).items()}
                if (tmdb_id and ids.get("tmdb") == str(tmdb_id)) or \
                        (imdb and ids.get("imdb") == imdb):
                    return c["Id"]
            objetivo = {_normal(titulo), _normal(titulo_original)} - {""}
            for c in candidatos:
                nombres = {_normal(c.get("Name")), _normal(c.get("OriginalTitle"))}
                anio_c = c.get("ProductionYear")
                if objetivo & nombres and (not anio or not anio_c or abs(anio_c - anio) <= 1):
                    return c["Id"]
        return None

    # ----- medir la conexión -----

    def medir_bps(self, url, segundos=2.5, tope=24 * 1024 * 1024):
        """Bits por segundo bajando un trozo del propio archivo (lo más parecido a ver
        la película). None si no se puede medir."""
        bajado = 0
        try:
            with requests.get(url, stream=True, timeout=10,
                              headers={"Range": "bytes=0-"}) as r:
                if r.status_code not in (200, 206):
                    return None
                primero = None
                for trozo in r.iter_content(64 * 1024):
                    if primero is None:          # no contar lo que tarda en arrancar
                        primero = time.monotonic()
                        continue
                    bajado += len(trozo)
                    if time.monotonic() - primero >= segundos or bajado >= tope:
                        break
                if not primero or bajado == 0:
                    return None
                return bajado * 8 / max(time.monotonic() - primero, 0.05)
        except requests.RequestException:
            return None

    # ----- preparar la reproducción -----

    def preparar(self, jf_id, bps_maximo=None, medir=True):
        """Todo lo que necesita VLC. bps_maximo fuerza una calidad recodificada (lo usa el
        PC al bajar de calidad tras un corte)."""
        item = self.elemento(jf_id)
        if item.get("Type") == "Series":
            item = self.capitulo_siguiente(item["Id"])
        fuentes = item.get("MediaSources") or []
        if not fuentes:
            info = self._pedir("POST", f"/Items/{item['Id']}/PlaybackInfo",
                               UserId=self.usuario_id).json()
            fuentes = info.get("MediaSources") or []
        if not fuentes:
            raise ErrorJellyfin("Jellyfin no encuentra el archivo de esa película.")
        fuente = fuentes[0]
        contenedor = (fuente.get("Container") or "mkv").split(",")[0]
        tasa = fuente.get("Bitrate") or 0
        directo = (f"{self.url}/Videos/{item['Id']}/stream.{contenedor}?static=true"
                   f"&MediaSourceId={fuente['Id']}&{self._clave_url()}")
        datos_usuario = item.get("UserData") or {}
        posicion_ms = int((datos_usuario.get("PlaybackPositionTicks") or 0) / TICKS_POR_MS)
        duracion_ms = int((item.get("RunTimeTicks") or 0) / TICKS_POR_MS)

        medido = None
        if bps_maximo is None and medir and tasa:
            medido = self.medir_bps(directo)
        if bps_maximo is None and (not tasa or medido is None
                                   or medido >= tasa * MARGEN_ORIGINAL):
            calidad, url, metodo = "original", directo, "DirectStream"
        else:
            objetivo = bps_maximo or max(MINIMO_BPS, int(medido * MARGEN_RECODIFICADO))
            if tasa:
                objetivo = min(objetivo, tasa)
            objetivo = next((e for e in ESCALONES_BPS if e <= objetivo), MINIMO_BPS)
            if tasa and objetivo >= tasa:     # recodificar no ahorraría nada: el original
                calidad, url, metodo = "original", directo, "DirectStream"
            else:
                calidad, metodo = objetivo, "Transcode"
                url = self.url_recodificada(item["Id"], fuente["Id"], objetivo)

        titulo = item.get("Name") or ""
        if item.get("Type") == "Episode":
            titulo = (f"{item.get('SeriesName', '')} · T{item.get('ParentIndexNumber', '?')}"
                      f"E{item.get('IndexNumber', '?')} · {titulo}")
        return {"item_id": item["Id"], "fuente_id": fuente["Id"], "url": url,
                "url_original": directo, "titulo": titulo, "posicion_ms": posicion_ms,
                "duracion_ms": duracion_ms, "calidad": calidad, "metodo": metodo,
                "bps_archivo": tasa, "bps_medido": medido,
                "subtitulos": self.subtitulos(item["Id"], fuente),
                "sesion": _secretos.token_hex(12)}

    def url_recodificada(self, item_id, fuente_id, bps):
        """Una sola calidad fija (HLS) que quepa en la conexión: VLC puede adelantar en
        ella porque la lista de trozos está completa desde el principio."""
        audio = 192_000
        return (f"{self.url}/Videos/{item_id}/master.m3u8?MediaSourceId={fuente_id}"
                f"&DeviceId={_id_dispositivo()}&VideoCodec=h264&AudioCodec=aac"
                f"&VideoBitrate={bps - audio}&AudioBitrate={audio}&MaxStreamingBitrate={bps}"
                f"&TranscodingMaxAudioChannels=2&SegmentContainer=ts&MinSegments=1"
                f"&BreakOnNonKeyFrames=True&SubtitleMethod=Hls&{self._clave_url()}")

    def subtitulos(self, item_id, fuente):
        """Subtítulos que están en archivos aparte (.srt junto a la película): los que van
        dentro del archivo VLC ya los ve solo. En español primero."""
        lista = []
        for s in fuente.get("MediaStreams") or []:
            if s.get("Type") != "Subtitle" or not s.get("IsExternal"):
                continue
            formato = (s.get("Codec") or "srt").lower()
            formato = {"subrip": "srt", "webvtt": "vtt", "ssa": "ass"}.get(formato, formato)
            if formato not in ("srt", "ass", "vtt", "sub"):
                formato = "srt"
            idioma = (s.get("Language") or "").lower()
            lista.append({
                "url": (f"{self.url}/Videos/{item_id}/{fuente['Id']}/Subtitles/{s['Index']}"
                        f"/0/Stream.{formato}?{self._clave_url()}"),
                "idioma": idioma, "formato": formato, "nombre": s.get("DisplayTitle") or idioma,
                "orden": (0 if idioma in ("spa", "es", "esp", "spanish") else 1,
                          0 if s.get("IsDefault") else 1)})
        lista.sort(key=lambda s: s["orden"])
        return lista

    # ----- contarle a Jellyfin por dónde vas -----

    def _cuerpo(self, rep, posicion_ms, pausado=False):
        return {"ItemId": rep["item_id"], "MediaSourceId": rep["fuente_id"],
                "PlaySessionId": rep["sesion"], "PlayMethod": rep["metodo"],
                "PositionTicks": int(posicion_ms * TICKS_POR_MS), "IsPaused": pausado,
                "CanSeek": True}

    def empezado(self, rep):
        try:
            self.post("/Sessions/Playing", self._cuerpo(rep, rep["posicion_ms"]))
        except ErrorJellyfin:
            pass

    def progreso(self, rep, posicion_ms, pausado=False):
        try:
            self.post("/Sessions/Playing/Progress", self._cuerpo(rep, posicion_ms, pausado))
        except ErrorJellyfin:
            pass

    def terminado(self, rep, posicion_ms, duracion_ms=None):
        """Al cerrar VLC: guarda el punto (para seguir otro día, aquí o en cualquier app
        de Jellyfin) o la marca como vista si has llegado al final. Devuelve True si la
        da por vista."""
        duracion = duracion_ms or rep.get("duracion_ms") or 0
        vista = bool(duracion) and posicion_ms >= duracion * 0.92
        try:
            self.post("/Sessions/Playing/Stopped", self._cuerpo(rep, posicion_ms))
        except ErrorJellyfin:
            pass
        if rep["metodo"] == "Transcode":
            try:
                self._pedir("DELETE", "/Videos/ActiveEncodings",
                            DeviceId=_id_dispositivo(), PlaySessionId=rep["sesion"])
            except ErrorJellyfin:
                pass
        # Por si la sesión de arriba no cuenta (clave de API sin sesión de usuario), se
        # escribe también directamente en los datos del usuario
        ticks = 0 if vista else int(posicion_ms * TICKS_POR_MS)
        try:
            ok = self.post(f"/UserItems/{rep['item_id']}/UserData",
                           {"PlaybackPositionTicks": ticks, "Played": vista} if vista else
                           {"PlaybackPositionTicks": ticks}, userId=self.usuario_id)
            if not ok:
                self.post(f"/Users/{self.usuario_id}/Items/{rep['item_id']}/UserData",
                          {"PlaybackPositionTicks": ticks, "Played": vista} if vista else
                          {"PlaybackPositionTicks": ticks})
            if vista and not self.post(f"/UserPlayedItems/{rep['item_id']}",
                                       userId=self.usuario_id):
                self.post(f"/Users/{self.usuario_id}/PlayedItems/{rep['item_id']}")
        except ErrorJellyfin:
            pass
        return vista


_DONDE = {}        # (servidor, fa_id) -> item id o None, mientras dura la app


def donde_esta(ficha, jf_propio=None):
    """En qué Jellyfin conectados está esta película: [{"servidor": {...}, "item": id}].
    ficha: lo de Recomendador.ficha (titulo, anio, tmdb_id, imdb, serie...). jf_propio es
    el id que ya conoce la biblioteca leída del .env (no hace falta buscarla)."""
    resultado, hilos = [], []
    cerrojo = threading.Lock()

    def mirar(servidor):
        clave = (servidor.get("id"), ficha.get("id") or ficha.get("titulo"))
        if clave in _DONDE:
            item = _DONDE[clave]
        else:
            try:
                item = Conexion(servidor).buscar(
                    ficha.get("titulo"), ficha.get("titulo_original"), ficha.get("anio"),
                    ficha.get("tmdb_id"), ficha.get("imdb"), bool(ficha.get("serie")))
            except Exception:
                return                                  # apagado o inalcanzable: no se apunta
            _DONDE[clave] = item
        if item:
            with cerrojo:
                resultado.append({"servidor": servidor, "item": item})

    for servidor in servidores():
        if servidor.get("env") and jf_propio:
            resultado.append({"servidor": servidor, "item": jf_propio})
            continue
        h = threading.Thread(target=mirar, args=(servidor,), daemon=True)
        h.start()
        hilos.append(h)
    for h in hilos:
        h.join(12)
    orden = {s.get("id"): i for i, s in enumerate(servidores())}
    resultado.sort(key=lambda r: orden.get(r["servidor"].get("id"), 99))
    return resultado


def hms(ms):
    s = int(ms // 1000)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else \
        f"{s // 60}:{s % 60:02d}"


def texto_calidad(rep):
    if rep["calidad"] == "original":
        return "calidad original"
    return f"calidad ajustada a tu conexión ({rep['calidad'] / 1e6:.0f} Mbps)"


# ---------- VLC en el ordenador (Windows; también Linux/Mac si está en el PATH) ----------

def buscar_vlc():
    import shutil
    candidatos = [shutil.which("vlc")]
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(variable)
            if base:
                candidatos.append(str(Path(base) / "VideoLAN" / "VLC" / "vlc.exe"))
        try:
            import winreg
            for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for vista in (0, getattr(winreg, "KEY_WOW64_32KEY", 0)):
                    try:
                        with winreg.OpenKey(raiz, r"SOFTWARE\VideoLAN\VLC", 0,
                                            winreg.KEY_READ | vista) as clave:
                            candidatos.append(winreg.QueryValueEx(clave, None)[0])
                    except OSError:
                        pass
        except ImportError:
            pass
    elif sys.platform == "darwin":
        candidatos.append("/Applications/VLC.app/Contents/MacOS/VLC")
    for c in candidatos:
        if c and Path(c).is_file():
            return c
    return None


class SesionVLC:
    """Abre VLC con la película y lo vigila: cuenta el progreso a Jellyfin cada 10 s, y si
    VLC se queda cargando a mitad (corte de la conexión), lo vuelve a abrir en el mismo
    punto con una calidad menor, sin que tengas que hacer nada.

    avisar(texto) va a la barra de la app; al_terminar(vista, posicion_ms, rep) al final."""

    PUERTO = 47290
    INTERVALO = 2.0
    CORTE_SEGUNDOS = 6          # parado «reproduciendo» tanto tiempo = se está cargando
    CORTES_PARA_BAJAR = 2       # tantos cortes en CORTES_VENTANA = bajar calidad
    CORTES_VENTANA = 120

    def __init__(self, jf_id, avisar=_nada, al_terminar=None, servidor=None):
        self.jf_id, self.avisar, self.al_terminar = jf_id, avisar, al_terminar
        self.servidor = servidor
        self.vlc = buscar_vlc()
        self.parar = threading.Event()

    def empezar(self):
        if not self.vlc:
            raise ErrorJellyfin("No encuentro VLC en este ordenador. Instálalo desde "
                                "videolan.org y vuelve a pulsar «Ver en VLC».")
        threading.Thread(target=self._vigilar, daemon=True).start()

    def _abrir(self, rep, desde_ms):
        import subprocess
        import tempfile
        self.clave = _secretos.token_hex(8)
        orden = [self.vlc, rep["url"], f"--start-time={desde_ms / 1000:.1f}",
                 f"--meta-title={rep['titulo']}", "--network-caching=3000",
                 "--play-and-exit",
                 "--extraintf=http", "--http-host=127.0.0.1", f"--http-port={self.PUERTO}",
                 f"--http-password={self.clave}", "--no-one-instance"]
        if rep["subtitulos"]:
            try:                 # VLC de escritorio solo acepta subtítulos de un archivo local
                s = rep["subtitulos"][0]
                r = requests.get(s["url"], timeout=20)
                if r.status_code == 200:
                    ruta = Path(tempfile.gettempdir()) / f"kinora_subs.{s['formato']}"
                    ruta.write_bytes(r.content)
                    orden.append(f"--sub-file={ruta}")
            except (requests.RequestException, OSError):
                pass
        opciones = {}
        if os.name == "nt":
            opciones["creationflags"] = 0x08000000      # sin ventana de consola
        return subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **opciones)

    @staticmethod
    def _menor(rep):
        """El escalón de calidad siguiente hacia abajo, o None si ya no hay más bajo."""
        actual = rep["calidad"] if rep["calidad"] != "original" else \
            (rep["bps_archivo"] or ESCALONES_BPS[0])
        return next((e for e in ESCALONES_BPS if e < actual), None)

    def _estado(self):
        try:
            r = requests.get(f"http://127.0.0.1:{self.PUERTO}/requests/status.json",
                             auth=("", self.clave), timeout=2)
            if r.status_code == 200:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        return None

    def _vigilar(self):
        try:
            conexion = Conexion(self.servidor)
            self.avisar("Preparando la película en tu Jellyfin...")
            rep = conexion.preparar(self.jf_id)
        except ErrorJellyfin as error:
            self.avisar(str(error))
            return
        except Exception as error:
            self.avisar(f"No se ha podido preparar la película ({error.__class__.__name__}).")
            return
        posicion = rep["posicion_ms"]
        if posicion and rep["duracion_ms"] and posicion >= rep["duracion_ms"] * 0.95:
            posicion = 0
        self.avisar(f"Abriendo VLC: {rep['titulo']}, {texto_calidad(rep)}"
                    + (f", sigues en {hms(posicion)}" if posicion else "") + ".")
        conexion.empezado(rep)
        duracion = rep["duracion_ms"]
        while True:
            proceso = self._abrir(rep, posicion)
            ultimo_tiempo, parado_desde, cortes = None, None, []
            ultimo_informe, bajar = 0, False
            lanzado = time.monotonic()
            avisado_minimo = False
            while proceso.poll() is None:
                time.sleep(self.INTERVALO)
                e = self._estado()
                if not e:
                    continue
                if e.get("length"):
                    duracion = int(e["length"] * 1000)
                t = e.get("time")
                if t is not None and t > 0 or e.get("state") == "playing":
                    if t:
                        posicion = int(t * 1000)
                ahora = time.monotonic()
                if ahora - ultimo_informe >= 10:
                    conexion.progreso(rep, posicion, e.get("state") == "paused")
                    ultimo_informe = ahora
                # ¿Cargando a mitad? Estado «playing» pero el tiempo no avanza
                # (los primeros segundos no cuentan: VLC y Jellyfin aún están arrancando)
                if (e.get("state") == "playing" and t is not None and t == ultimo_tiempo
                        and ahora - lanzado > 15):
                    parado_desde = parado_desde or ahora
                    if ahora - parado_desde >= self.CORTE_SEGUNDOS:
                        cortes = [c for c in cortes if ahora - c < self.CORTES_VENTANA]
                        cortes.append(ahora)
                        parado_desde = None
                        if len(cortes) >= self.CORTES_PARA_BAJAR:
                            if self._menor(rep):
                                bajar = True
                                break
                            cortes = []
                            if not avisado_minimo:
                                self.avisar("Tu conexión va muy justa y ya está en la calidad "
                                            "más baja posible: VLC seguirá cargando a ratos.")
                                avisado_minimo = True
                else:
                    parado_desde = None
                ultimo_tiempo = t
            if not bajar:
                break
            # Bajar un escalón y volver al mismo punto
            menor = self._menor(rep)
            try:
                proceso.terminate()
                proceso.wait(5)
            except Exception:
                pass
            conexion.progreso(rep, posicion)
            nuevo = conexion.preparar(self.jf_id, bps_maximo=menor, medir=False)
            nuevo["sesion"] = rep["sesion"]
            rep = nuevo
            posicion = max(0, posicion - 3000)
            self.avisar(f"La conexión iba justa: sigo en {hms(posicion)} con "
                        f"{texto_calidad(rep)}.")
        vista = conexion.terminado(rep, posicion, duracion)
        if not vista and posicion > 60_000:
            self.avisar(f"Guardado en tu Jellyfin: seguirás en {hms(posicion)}.")
        if self.al_terminar:
            self.al_terminar(vista, posicion, rep)
