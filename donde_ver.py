"""
Cine Joyas: dónde ver cada película o serie en España (datos de JustWatch, vía TMDb).

Guarda por separado suscripción, gratis, gratis con anuncios, alquiler y compra, con el
logo de cada plataforma y la fecha en que se miró. Caducan a los 7 días: el gestor los
refresca en segundo plano por tandas y la ficha los pide al momento si faltan o están
caducados. También actualiza la tabla tmdb_plataformas, la que usan las tarjetas
(«Ver en: ...») y el filtro «Lo puedo ver hoy».

«Mis plataformas» (Ajustes): las que tienes contratadas o usas, para el filtro y para
destacar «En Filmin» en las tarjetas.

Uso en la consola:
    python donde_ver.py            -> refresca una tanda (lo que lanza el gestor)
    python donde_ver.py 300        -> refresca como mucho 300
    python donde_ver.py ver 599984 -> dónde ver esa película (id de FilmAffinity)
"""
import json
import sqlite3
import sys
import time
import unicodedata
from datetime import date

import requests

import config
import completar_tmdb
from descargar_votos import RUTA_BD

LOGO = "https://image.tmdb.org/t/p/w92"
DIAS_CADUCIDAD = 7
TANDA = 2500               # como mucho, por pasada del gestor
PAUSA = 0.15               # entre peticiones a TMDb: unas 6 por segundo, muy por debajo del límite
CLAVE_MIS = "mis_plataformas"

# Modalidades de TMDb, en el orden en que se enseñan, con el nombre de tmdb_plataformas
GRUPOS = [("flatrate", "Suscripción"), ("free", "Gratis"), ("ads", "Gratis con anuncios"),
          ("rent", "Alquiler"), ("buy", "Compra")]
PARA_VER_HOY = ("Suscripción", "Gratis", "Gratis con anuncios")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS donde_ver (
    tipo TEXT, tmdb_id INTEGER, datos TEXT, fecha TEXT, PRIMARY KEY (tipo, tmdb_id));
CREATE TABLE IF NOT EXISTS llegadas (
    fa_id INTEGER, plataforma TEXT, modalidad TEXT, fecha TEXT,
    PRIMARY KEY (fa_id, plataforma));
"""
DIAS_LLEGADAS = 60         # las llegadas se guardan dos meses (las usa «Hoy en Kinora»)

# Plataformas habituales en España: nombre que se enseña y cómo las llama TMDb. Los
# canales dentro de otra plataforma («... Amazon Channel») no cuentan: se pagan aparte.
PLATAFORMAS = [
    ("Netflix", ("netflix",)),
    ("Prime Video", ("amazon prime video", "prime video")),
    ("Disney+", ("disney plus", "disney+")),
    ("Max", ("hbo max", "max")),
    ("Movistar Plus+", ("movistar",)),
    ("Filmin", ("filmin",)),
    ("Apple TV+", ("apple tv plus", "apple tv+", "apple tv")),
    ("SkyShowtime", ("skyshowtime",)),
    ("RTVE Play", ("rtve",)),
    ("Atresplayer", ("atres player", "atresplayer")),
    ("Tivify", ("tivify",)),
    ("FlixOlé", ("flixole",)),
    ("MUBI", ("mubi",)),
    ("Rakuten TV", ("rakuten tv",)),
    ("Pluto TV", ("pluto tv",)),
    ("Plex", ("plex",)),
    ("3Cat", ("3cat",)),
]
_EXACTAS = {"max", "apple tv", "plex", "mubi"}       # solo si se llama exactamente así

# Gratis de verdad en España (televisiones públicas y servicios con anuncios): aunque TMDb
# las ponga como «suscripción», se ven sin pagar
GRATUITAS = ("rtve", "3cat", "pluto tv", "plex", "runtime", "filmzie", "justwatch tv free",
             "canalsurmas", "canal sur", "tlmad", "telemadrid", "tot ib3", "a punt", "eitb",
             "caixaforum", "arte", "found tv", "filmtap", "artiflix")
# Con una parte gratis y otra de pago: no se puede saber si esa película en concreto es gratis
MIXTAS = ("tivify", "atres player", "atresplayer", "mitele", "rakuten tv")
# De pago aunque TMDb a veces las marque como gratis (alguna película suelta o una prueba)
DE_PAGO = ("amazon prime video", "acontra plus", "cultpix", "netflix", "disney", "hbo max",
           "movistar", "filmin", "skyshowtime", "apple tv", "mubi", "flixole")


def gratuidad(nombre, modalidad):
    """'gratis' si se puede ver sin pagar, 'quizas' si la plataforma tiene parte gratis y
    parte de pago, o None."""
    plano = _plano(nombre)
    if "channel" in plano:
        return None
    if modalidad in ("Gratis", "Gratis con anuncios"):
        return "quizas" if plano.startswith(DE_PAGO) else "gratis"
    if modalidad == "Suscripción":
        if plano.startswith(GRATUITAS):
            return "gratis"
        if plano.startswith(MIXTAS):
            return "quizas"
    return None


_OTROS_NOMBRES = {"tlmad": "Telemadrid", "canalsurmas": "Canal Sur Más",
                  "justwatch tv free": "JustWatch TV", "tot ib3": "IB3"}
# Las más conocidas primero cuando hay varias
ORDEN_GRATIS = ("RTVE Play", "3Cat", "Pluto TV", "Plex", "Rakuten TV", "Tivify", "Atresplayer",
                "Telemadrid", "Canal Sur Más", "Runtime", "Filmzie")


def nombre_visible(nombre):
    """El nombre corto de una plataforma ('rtve' -> 'RTVE Play')."""
    return canonica(nombre) or _OTROS_NOMBRES.get(_plano(nombre)) or (nombre or "").strip()


def orden_gratis(nombre):
    return (ORDEN_GRATIS.index(nombre) if nombre in ORDEN_GRATIS else len(ORDEN_GRATIS), nombre)


def _plano(texto):
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


def canonica(nombre):
    """'Netflix Standard with Ads' -> 'Netflix'; 'FlixOlé Amazon Channel' -> None."""
    plano = _plano(nombre)
    if "channel" in plano:
        return None
    for visible, formas in PLATAFORMAS:
        for forma in formas:
            if forma in _EXACTAS:
                if plano == forma:
                    return visible
            elif plano.startswith(forma):
                return visible
    return None


def mis_plataformas():
    try:
        return set(json.loads(config.leer(CLAVE_MIS) or "[]"))
    except ValueError:
        return set()


def configuradas():
    return config.leer(CLAVE_MIS) is not None


def guardar_mis_plataformas(nombres):
    config.guardar(CLAVE_MIS, json.dumps(sorted(nombres), ensure_ascii=False))


# ---------- datos ----------

def _conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    bd.executescript(completar_tmdb.ESQUEMA)
    bd.executescript(ESQUEMA)
    return bd


def _sesion():
    token = config.token_tmdb()
    if not token:
        return None
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    return s


def clave_de(bd, fa_id):
    """(tipo, tmdb_id) de una película de FilmAffinity, si la conocemos en TMDb."""
    fila = bd.execute("SELECT tipo, tmdb_id FROM tmdb WHERE fa_id = ? AND tmdb_id IS NOT NULL",
                      (fa_id,)).fetchone()
    if fila:
        return fila[0] or "pelicula", fila[1]
    try:
        fila = bd.execute("SELECT tmdb_pelicula, tmdb_serie FROM correspondencias "
                          "WHERE fa_id = ?", (fa_id,)).fetchone()
    except sqlite3.OperationalError:
        fila = None
    if fila and (fila[0] or fila[1]):
        return ("pelicula", fila[0]) if fila[0] else ("serie", fila[1])
    return None


def caducada(fecha):
    try:
        return (date.today() - date.fromisoformat(fecha)).days >= DIAS_CADUCIDAD
    except (TypeError, ValueError):
        return True


def leer(bd, tipo, tmdb_id):
    fila = bd.execute("SELECT datos, fecha FROM donde_ver WHERE tipo = ? AND tmdb_id = ?",
                      (tipo, tmdb_id)).fetchone()
    return (json.loads(fila[0]), fila[1]) if fila else (None, None)


def pedir(sesion, bd, tipo, tmdb_id, fa_id=None):
    """Pregunta a TMDb y lo guarda. Devuelve {modalidad: [{nombre, logo, id}]} o None."""
    ruta = f"/{'tv' if tipo == 'serie' else 'movie'}/{tmdb_id}/watch/providers"
    try:
        r = completar_tmdb.pedir(sesion, ruta)
    except requests.RequestException:
        return None
    if r.status_code == 404:
        espana = {}
    elif r.status_code != 200:
        return None
    else:
        espana = (r.json().get("results") or {}).get("ES") or {}
    datos = {}
    for clave, modalidad in GRUPOS:
        provs = sorted(espana.get(clave) or [], key=lambda p: p.get("display_priority", 99))
        if provs:
            datos[modalidad] = [{"id": p.get("provider_id"), "nombre": p.get("provider_name"),
                                 "logo": f"{LOGO}{p['logo_path']}" if p.get("logo_path")
                                 else None} for p in provs]
    hoy = date.today().isoformat()
    if fa_id:
        apuntar_llegadas(bd, fa_id, leer(bd, tipo, tmdb_id)[0], datos, hoy)
    bd.execute("INSERT OR REPLACE INTO donde_ver VALUES (?, ?, ?, ?)",
               (tipo, tmdb_id, json.dumps(datos, ensure_ascii=False), hoy))
    if fa_id:
        bd.execute("DELETE FROM tmdb_plataformas WHERE fa_id = ?", (fa_id,))
        for modalidad, provs in datos.items():
            for p in provs:
                bd.execute("INSERT OR IGNORE INTO tmdb_plataformas VALUES (?, ?, ?)",
                           (fa_id, modalidad, p["nombre"]))
    bd.commit()
    return datos


def apuntar_llegadas(bd, fa_id, antes, ahora, hoy):
    """Lo que acaba de llegar a una plataforma para verlo sin pagar aparte (suscripción o
    gratis) y antes no estaba. La primera vez que se mira una película no cuenta: no se
    sabe si acaba de llegar o llevaba años."""
    if antes is None:
        return
    tenia = {p["nombre"] for m in PARA_VER_HOY for p in antes.get(m) or []}
    for modalidad in PARA_VER_HOY:
        for p in ahora.get(modalidad) or []:
            if p["nombre"] and p["nombre"] not in tenia:
                bd.execute("INSERT OR REPLACE INTO llegadas VALUES (?, ?, ?, ?)",
                           (fa_id, p["nombre"], modalidad, hoy))
    limite = date.fromordinal(date.today().toordinal() - DIAS_LLEGADAS).isoformat()
    bd.execute("DELETE FROM llegadas WHERE fecha < ?", (limite,))


def llegadas_recientes(dias=10):
    """[(fa_id, plataforma, modalidad, fecha)] de los últimos días, lo más nuevo primero."""
    bd = _conectar()
    try:
        limite = date.fromordinal(date.today().toordinal() - dias).isoformat()
        return bd.execute("SELECT fa_id, plataforma, modalidad, fecha FROM llegadas "
                          "WHERE fecha >= ? ORDER BY fecha DESC", (limite,)).fetchall()
    finally:
        bd.close()


def para_ficha(fa_id=None, tmdb_id=None, tipo="pelicula"):
    """Lo que hay guardado, sin preguntar a nadie: (datos, hay_que_pedirlos)."""
    bd = _conectar()
    try:
        if fa_id and fa_id > 0:
            clave = clave_de(bd, fa_id)
            if clave:
                tipo, tmdb_id = clave
        if tmdb_id:
            datos, fecha = leer(bd, tipo, tmdb_id)
            if datos is not None:
                return datos, caducada(fecha)
        if fa_id and fa_id > 0:
            # De antes de esta versión: solo los nombres (sin logos)
            datos = {}
            for modalidad, nombre in bd.execute(
                    "SELECT modalidad, plataforma FROM tmdb_plataformas WHERE fa_id = ?",
                    (fa_id,)):
                datos.setdefault(modalidad, []).append({"nombre": nombre, "logo": None})
            orden = [m for _, m in GRUPOS]
            datos = {m: datos[m] for m in sorted(datos, key=lambda m: orden.index(m)
                                                 if m in orden else 99)}
            return datos, bool(tmdb_id)
        return {}, bool(tmdb_id)
    finally:
        bd.close()


def al_momento(fa_id=None, tmdb_id=None, tipo="pelicula"):
    """Para la ficha: pide a TMDb los datos que faltan o están caducados. None si no se puede."""
    bd = _conectar()
    try:
        if fa_id and fa_id > 0:
            clave = clave_de(bd, fa_id)
            if not clave:
                return None
            tipo, tmdb_id = clave
        if not tmdb_id:
            return None
        datos, fecha = leer(bd, tipo, tmdb_id)
        if datos is not None and not caducada(fecha):
            return datos
        sesion = _sesion()
        if not sesion:
            return datos
        return pedir(sesion, bd, tipo, tmdb_id, fa_id if fa_id and fa_id > 0 else None)
    finally:
        bd.close()


def refrescar(tope=TANDA, avisar=print):
    """Refresca una tanda: primero las que nunca se han mirado (antes las que no has visto,
    que son las candidatas a recomendarte), luego las más antiguas."""
    sesion = _sesion()
    if not sesion:
        avisar("Falta la clave de TMDb: no puedo mirar dónde ver.")
        return 0
    bd = _conectar()
    try:
        usuario = config.mi_usuario()
        filas = bd.execute("""
            SELECT t.fa_id, COALESCE(t.tipo, 'pelicula'), t.tmdb_id, d.fecha,
                   EXISTS (SELECT 1 FROM votos v WHERE v.pelicula_id = t.fa_id
                           AND v.usuario_id = ?) AS vista
            FROM tmdb t LEFT JOIN donde_ver d
                 ON d.tipo = COALESCE(t.tipo, 'pelicula') AND d.tmdb_id = t.tmdb_id
            WHERE t.tmdb_id IS NOT NULL
            ORDER BY d.fecha IS NOT NULL, d.fecha, vista""", (usuario,)).fetchall()
        pendientes = [f for f in filas if caducada(f[3])][:tope]
        avisar(f"Dónde ver: {len(pendientes)} por mirar")
        hechas = 0
        for i, (fa_id, tipo, tmdb_id, _, _) in enumerate(pendientes, 1):
            if pedir(sesion, bd, tipo, tmdb_id, fa_id) is not None:
                hechas += 1
            if i % 250 == 0:
                avisar(f"  {i}/{len(pendientes)}")
            time.sleep(PAUSA)
        return hechas
    finally:
        bd.close()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "ver":
        datos = al_momento(int(sys.argv[2]))
        for modalidad, provs in (datos or {}).items():
            print(f"{modalidad}: " + ", ".join(p["nombre"] for p in provs))
        if not datos:
            print("No está en ninguna plataforma en España (o no la encuentro en TMDb).")
    else:
        n = refrescar(int(sys.argv[1]) if len(sys.argv) > 1 else TANDA)
        print(f"Listo: {n} actualizadas.")
