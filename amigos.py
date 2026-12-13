"""
Cine Joyas: tus amigos de FilmAffinity y lo que han visto.

  - La lista de amigos sale de «Mis amigos / usuarios favoritos» (myfriends.php), que solo
    se ve con tu sesión: la lee el ayudante (votar_fa.py, orden «amigos»). Desde la 1.6.0 se
    lee sola en cuanto hay sesión (al conectar, al empezar o al abrir la ventana) si nunca
    se leyó o hace más de 7 días, y se apuntan las altas y las bajas. Sin sesión no se
    insiste hasta el día siguiente; si FilmAffinity ha frenado, se espera.
  - Sus votos son públicos (userratings.php): los baja el gestor con la misma conexión
    prudente que las almas, como mucho 20 páginas por pasada, salteadas entre lo demás
    (primero la página 1 de todos, luego la 2...). Ya completos, una vez al día solo la
    primera página, ordenada por fecha (desde la 1.6.1, para que el muro esté al día).
  - Se guardan aparte (votos_amigos), para que no cambien tus recomendaciones: sirven para
    la ficha («Tus amigos») y para «Lo que más gusta a tus amigos».
Todo va en cine.db: viaja en la copia de Drive.

Uso en la consola:
    python amigos.py                 -> tus amigos y cuántos votos suyos hay
    python amigos.py ver <fa_id>     -> qué amigos han visto una película
"""
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

from descargar_votos import RUTA_BD, URL, leer_pagina

URL_AMIGOS = "https://www.filmaffinity.com/es/myfriends.php"
DIAS_REFRESCO = 1       # votos: la primera página de cada amigo, una vez al día (el muro)
DIAS_LISTA = 7          # la lista de amigos se vuelve a leer sola pasada una semana
PAGINAS_POR_PASADA = 20  # páginas de votos de amigos, como mucho, en cada pasada del gestor
HORAS_TRAS_FRENO = 12   # como el gestor: tras un freno de FilmAffinity no se le pide nada
CLAVE_LEIDOS = "amigos_leidos"          # ajuste: fecha de la última lectura de la lista
CLAVE_NO_HOY = "amigos_no_hoy"          # ajuste: hoy no se pudo (sin sesión o sin respuesta)
CLAVE_CAMBIOS = "amigos_cambios"        # ajuste: altas y bajas de la última lectura
TIPOS_FUERA = ("Serie de TV", "Miniserie de TV", "Episodio", "Videojuego", "Videoclip")
NOTA_GUSTA = 8          # «Lo que más gusta a tus amigos»: su nota de 8 en adelante

ESQUEMA = """
CREATE TABLE IF NOT EXISTS amigos (
    usuario_id INTEGER PRIMARY KEY, nombre TEXT, nick TEXT, grupo TEXT,
    leida TEXT, actualizada TEXT, completa INTEGER DEFAULT 0, pagina INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS votos_amigos (
    usuario_id INTEGER, pelicula_id INTEGER, nota INTEGER, fecha TEXT,
    PRIMARY KEY (usuario_id, pelicula_id));
CREATE INDEX IF NOT EXISTS votos_amigos_peli ON votos_amigos (pelicula_id);
"""


def conectar(ruta=RUTA_BD):
    bd = sqlite3.connect(ruta, timeout=60)
    bd.executescript(ESQUEMA)
    return bd


# ---------- la lista de amigos ----------

def leer_pagina_amigos(html, yo=None):
    """[(usuario_id, nombre, nick, grupo)] de la página «Mis amigos». Se buscan los enlaces
    a perfiles (…?user_id=N) dentro del contenido principal; el nombre es el texto más
    largo de esos enlaces y, si hay un nick aparte, el que se ve en la tarjeta."""
    soup = BeautifulSoup(html or "", "html.parser")
    zona = (soup.select_one("#main-content") or soup.select_one("main")
            or soup.select_one(".container") or soup)
    for quitar in zona.select("header, footer, nav, #header, #footer, .navbar"):
        quitar.decompose()
    vistos = {}
    for a in zona.find_all("a", href=True):
        m = re.search(r"user_id=(\d+)", a["href"])
        if not m:
            continue
        uid = int(m.group(1))
        if yo and uid == int(yo):
            continue
        texto = " ".join(a.get_text(" ", strip=True).split())
        if not texto and a.get("title"):
            texto = a["title"].strip()
        dato = vistos.setdefault(uid, {"nombres": [], "grupo": None})
        if texto and texto not in dato["nombres"]:
            dato["nombres"].append(texto)
        if dato["grupo"] is None:
            caja = a.find_parent(attrs={"data-group-name": True})
            if caja:
                dato["grupo"] = caja["data-group-name"]
    amigos = []
    for uid, dato in vistos.items():
        nombres = [n for n in dato["nombres"] if not re.fullmatch(r"[\d.,\s]+", n)]
        if not nombres:
            continue
        nombre = max(nombres, key=len)
        nick = next((n for n in nombres if n != nombre), None)
        amigos.append((uid, nombre, nick, dato["grupo"]))
    return amigos


def paginas_amigos(html):
    """Otras páginas de la lista de amigos, si la hay paginada (direcciones completas)."""
    soup = BeautifulSoup(html or "", "html.parser")
    urls = []
    for a in soup.select(".pager-bs a.page-link, .pagination a"):
        href = a.get("href") or ""
        if "myfriends.php" in href and href not in urls:
            urls.append(href if href.startswith("http") else
                        "https://www.filmaffinity.com" + href)
    return urls


def guardar_amigos(amigos, ruta=RUTA_BD):
    """Deja la lista tal como está ahora en FilmAffinity. Los que siguen conservan sus
    votos ya bajados; los que ya no están se quitan, con sus votos.
    Devuelve (altas, bajas): los nombres de quienes entran y de quienes salen."""
    bd = conectar(ruta)
    try:
        hoy = date.today().isoformat()
        nuevos = {uid for uid, *_ in amigos}
        antes = {u: k or n or str(u) for u, n, k in bd.execute(
            "SELECT usuario_id, nombre, nick FROM amigos")}
        bajas = [antes[u] for u in antes if u not in nuevos]
        altas = [k or n or str(u) for u, n, k, _ in amigos if u not in antes]
        for uid in antes:
            if uid not in nuevos:
                bd.execute("DELETE FROM amigos WHERE usuario_id = ?", (uid,))
                bd.execute("DELETE FROM votos_amigos WHERE usuario_id = ?", (uid,))
        for uid, nombre, nick, grupo in amigos:
            bd.execute("INSERT INTO amigos (usuario_id, nombre, nick, grupo, leida) "
                       "VALUES (?, ?, ?, ?, ?) ON CONFLICT(usuario_id) DO UPDATE SET "
                       "nombre = excluded.nombre, nick = excluded.nick, "
                       "grupo = excluded.grupo, leida = excluded.leida",
                       (uid, nombre, nick, grupo, hoy))
        bd.commit()
        return altas, bajas
    finally:
        bd.close()


def lista(ruta=RUTA_BD):
    """[{id, nombre, nick, votos, completa, actualizada}], por nombre."""
    bd = conectar(ruta)
    try:
        cuantos = dict(bd.execute(
            "SELECT usuario_id, COUNT(*) FROM votos_amigos GROUP BY usuario_id"))
        return sorted(({"id": u, "nombre": n, "nick": k, "grupo": g, "leida": l,
                        "actualizada": a, "completa": bool(c), "votos": cuantos.get(u, 0)}
                       for u, n, k, g, l, a, c in bd.execute(
                           "SELECT usuario_id, nombre, nick, grupo, leida, actualizada, "
                           "completa FROM amigos")),
                      key=lambda x: (x["nick"] or x["nombre"] or "").lower())
    finally:
        bd.close()


def leida_alguna_vez(ruta=RUTA_BD):
    import config
    return bool(config.leer(CLAVE_LEIDOS, ruta=ruta))


# ---------- leerla sola, en cuanto haya sesión ----------

def frenado_reciente(ahora=None):
    """True si FilmAffinity ha frenado hace menos de HORAS_TRAS_FRENO (lo apunta el gestor
    en estado_gestor.json y, para todo el equipo, en %LOCALAPPDATA%/CineJoyas/equipo.json)."""
    ahora = ahora or datetime.now()
    equipo = (Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
              / "CineJoyas" / "equipo.json")
    ultimo = ""
    for archivo in (Path("estado_gestor.json"), equipo):
        try:
            ultimo = max(ultimo, json.loads(archivo.read_text(encoding="utf-8"))
                         .get("ultimo_freno") or "")
        except (OSError, ValueError, AttributeError):
            pass
    if not ultimo:
        return False
    try:
        return ahora - datetime.fromisoformat(ultimo) < timedelta(hours=HORAS_TRAS_FRENO)
    except ValueError:
        return False


def toca_leer_lista(hay_sesion=False, ruta=RUTA_BD):
    """¿Hay que leer ya la lista de amigos? Si nunca se leyó o hace más de DIAS_LISTA días.
    No, si hoy ya se intentó sin sesión (salvo que se acabe de iniciar: hay_sesion) o si
    FilmAffinity ha frenado hace poco."""
    import config
    hoy = date.today()
    if not hay_sesion and config.leer(CLAVE_NO_HOY, ruta=ruta) == hoy.isoformat():
        return False
    if frenado_reciente():
        return False
    leida = config.leer(CLAVE_LEIDOS, ruta=ruta)
    try:
        return (hoy - date.fromisoformat(leida)).days >= DIAS_LISTA
    except (TypeError, ValueError):
        return True


def aplicar_lectura(datos, automatica=True, ruta=RUTA_BD):
    """Guarda lo que ha leído el ayudante. Devuelve {"altas", "bajas", "total"} o, si no se
    pudo, {"sin_sesion": True} o {"error": texto} (y hoy no se vuelve a intentar sola).
    Si la lectura automática no trae a nadie y antes había amigos, no se borran: puede ser
    que FilmAffinity enseñara otra cosa (un aviso, la verificación...)."""
    import config
    datos = datos or {}
    hoy = date.today().isoformat()
    if "lista" not in datos:
        config.guardar(CLAVE_NO_HOY, hoy, ruta=ruta)
        if datos.get("sin_sesion"):
            return {"sin_sesion": True}
        return {"error": datos.get("error") or "sin respuesta"}
    nuevos = [tuple(a) for a in datos["lista"]]
    if not nuevos and automatica and lista(ruta):
        config.guardar(CLAVE_NO_HOY, hoy, ruta=ruta)
        return {"error": "la lista ha llegado vacía"}
    altas, bajas = guardar_amigos(nuevos, ruta)
    primera = not config.leer(CLAVE_LEIDOS, ruta=ruta)
    config.guardar(CLAVE_LEIDOS, hoy, ruta=ruta)
    config.guardar(CLAVE_NO_HOY, None, ruta=ruta)
    if primera:
        altas = []                      # la primera vez no son «altas»: son todos
    if altas or bajas:
        config.guardar(CLAVE_CAMBIOS, json.dumps({"fecha": hoy, "altas": altas,
                                                  "bajas": bajas}, ensure_ascii=False),
                       ruta=ruta)
    return {"altas": altas, "bajas": bajas, "total": len(nuevos), "primera": primera}


def _nombres(lista_):
    return (", ".join(lista_[:-1]) + " y " + lista_[-1]) if len(lista_) > 1 else lista_[0]


def texto_cambios(r):
    """Frase corta para la barra de avisos tras leer la lista (o "" si no hay nada que decir)."""
    if not r or "total" not in r:
        return ""
    if r.get("primera"):
        n = r["total"]
        return (f"He leído tus {n} amigos de FilmAffinity: sus votos irán llegando poco a poco."
                if n > 1 else "He leído tu amigo de FilmAffinity." if n else "")
    partes = []
    if r["altas"]:
        partes.append(("Nuevo amigo: " if len(r["altas"]) == 1 else "Nuevos amigos: ")
                      + _nombres(r["altas"]))
    if r["bajas"]:
        partes.append(("Ya no está entre tus amigos: " if len(r["bajas"]) == 1 else
                       "Ya no están entre tus amigos: ") + _nombres(r["bajas"]))
    return ". ".join(partes) + ("." if partes else "")


def nombre_visible(a):
    return a.get("nick") or a.get("nombre") or str(a.get("id"))


# ---------- sus votos (los baja el gestor) ----------

def pendientes(bd):
    """Amigos con algo por bajar, en el orden en que toca: primero la página más baja (así
    se tiene pronto lo reciente de todos) y, a igualdad, el que lleva más sin mirarse.
    [(usuario_id, nombre, completa, actualizada, pagina)]. Los completos solo vuelven
    cuando hace DIAS_REFRESCO días que se miraron (y entonces solo su primera página)."""
    limite = (date.today() - timedelta(days=DIAS_REFRESCO)).isoformat()
    filas = bd.execute("SELECT usuario_id, COALESCE(nick, nombre), completa, actualizada, "
                       "pagina FROM amigos").fetchall()
    filas = [f for f in filas if not f[2] or not f[3] or f[3] <= limite]
    return sorted(filas, key=lambda f: ((f[4] or 1) if not f[2] else 1, f[3] or "", f[0]))


def _guardar_votos(bd, uid, votos):
    hoy = date.today().isoformat()
    for v in votos:
        # La película, si no la teníamos (sin pisar lo que ya hay)
        bd.execute("INSERT OR IGNORE INTO peliculas VALUES (:id, :titulo, :anio, :pais, "
                   ":tipo, :nota_media, :num_votos, :directores, :reparto, :poster, :hoy)",
                   {**v, "hoy": hoy})
        bd.execute("INSERT INTO votos_amigos VALUES (?, ?, ?, ?) ON CONFLICT(usuario_id, "
                   "pelicula_id) DO UPDATE SET nota = excluded.nota, "
                   "fecha = COALESCE(excluded.fecha, fecha)", (uid, v["id"], v["nota"], v["fecha"]))
    bd.commit()


def pagina_amigo(con, bd, uid, completa, pagina):
    """Baja UNA página de votos de un amigo (del más reciente al más antiguo):
      - mientras no está completo, la siguiente que le toca (si se corta, sigue por ahí);
      - ya completo, su primera página por fecha (lo de los últimos días).
    Devuelve False si FilmAffinity no ha contestado bien (para no seguir pidiendo).
    con: la conexión prudente del gestor (su ritmo y su freno)."""
    # Si mientras tanto lo has quitado de tus amigos, no se pide nada
    if not bd.execute("SELECT 1 FROM amigos WHERE usuario_id = ?", (uid,)).fetchone():
        return True
    hoy = date.today().isoformat()
    pagina = 1 if completa else max(pagina or 1, 1)
    r = con.get(URL, params={"user_id": uid, "p": pagina, "orderby": "rating-date",
                             "chv": "list"})
    if r.status_code != 200:
        print(f"  Página {pagina}: código {r.status_code}. Lo dejo para otra pasada.")
        return False
    votos, total = leer_pagina(r.text)
    if not bd.execute("SELECT 1 FROM amigos WHERE usuario_id = ?", (uid,)).fetchone():
        return True                     # lo has quitado mientras llegaba la página
    _guardar_votos(bd, uid, votos)
    if completa or not votos or pagina >= (total or 1):
        bd.execute("UPDATE amigos SET completa = 1, actualizada = ?, pagina = 1 "
                   "WHERE usuario_id = ?", (hoy, uid))
        print(f"  Página {pagina}: {len(votos)} votos" + ("" if completa else " (completo)"))
    else:
        bd.execute("UPDATE amigos SET pagina = ? WHERE usuario_id = ?", (pagina + 1, uid))
        print(f"  Página {pagina}/{total}: {len(votos)} votos")
    bd.commit()
    return True


class Reparto:
    """Los votos de tus amigos en una pasada del gestor: como mucho «tope» páginas, de una
    en una o de dos en dos entre las demás tareas (sorbo), para que no vayan seguidas."""

    def __init__(self, con, bd, tope=PAGINAS_POR_PASADA):
        self.con, self.bd, self.quedan, self.hechas = con, bd, tope, 0
        self.parado = False
        conectar().close()              # que existan las tablas

    def sorbo(self, paginas=1):
        """Baja hasta «paginas» páginas de amigos. Devuelve cuántas ha bajado."""
        hechas = 0
        if getattr(self.con, "arranque", False):
            return 0                    # instalación nueva: primero lo tuyo y tus almas
        while hechas < paginas and self.quedan > 0 and not self.parado:
            cola = pendientes(self.bd)
            if not cola:
                break
            uid, nombre, completa, _, pagina = cola[0]
            print(f"\n3b. Votos de tu amigo {nombre or uid}" + (
                " (lo nuevo)" if completa else f" (página {pagina or 1})"))
            if not pagina_amigo(self.con, self.bd, uid, completa, pagina):
                self.parado = True      # otra cosa que un 200 (y no un freno): otra pasada
            self.quedan -= 1
            self.hechas += 1
            hechas += 1
        return hechas

    def resto(self):
        return self.sorbo(self.quedan)


# ---------- para la ventana ----------

def votos_de(pid, ruta=RUTA_BD):
    """Qué amigos han visto una película: [{nombre, nota, fecha}], de mayor a menor nota."""
    bd = conectar(ruta)
    try:
        filas = bd.execute(
            "SELECT a.usuario_id, a.nombre, a.nick, v.nota, v.fecha FROM votos_amigos v "
            "JOIN amigos a ON a.usuario_id = v.usuario_id WHERE v.pelicula_id = ? "
            "ORDER BY v.nota DESC, a.nombre", (pid,)).fetchall()
        return [{"id": u, "nombre": k or n, "nota": nota, "fecha": f}
                for u, n, k, nota, f in filas]
    finally:
        bd.close()


def les_gusta(rec, cuantas=20):
    """Lo que más gusta a tus amigos y no has visto (ni marcado): [(pid, media, quiénes)],
    primero lo que gusta a más amigos y con mejor nota."""
    bd = conectar()
    try:
        nombres = {u: k or n for u, n, k in bd.execute(
            "SELECT usuario_id, nombre, nick FROM amigos")}
        por_peli = {}
        for uid, pid, nota in bd.execute(
                "SELECT usuario_id, pelicula_id, nota FROM votos_amigos WHERE nota >= ?",
                (NOTA_GUSTA,)):
            if uid in nombres:
                por_peli.setdefault(pid, []).append((nota, nombres[uid]))
    finally:
        bd.close()
    fuera = set(rec.votos) | rec.marcadas()
    filas = []
    for pid, notas in por_peli.items():
        if pid in fuera:
            continue
        ficha = rec.fichas.get(pid)
        if not ficha or ficha[3] in TIPOS_FUERA or "episodio" in (ficha[0] or "").lower():
            continue
        media = sum(n for n, _ in notas) / len(notas)
        propios = rec.rasgos.get(pid, set())
        afinidad = (sum(rec.afinidad.get(r, 0) for r in propios) / len(propios) ** 0.5
                    if propios else 0)
        filas.append((pid, media, [q for _, q in sorted(notas, reverse=True)],
                      len(notas) * 2 + media + afinidad * 3))
    filas.sort(key=lambda f: -f[3])
    return [(p, m, q) for p, m, q, _ in filas[:cuantas]]


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "ver":
        for v in votos_de(int(sys.argv[2])):
            print(f"{v['nombre']}: {v['nota']} ({v['fecha']})")
    else:
        for a in lista():
            estado = "completa" if a["completa"] else "bajando"
            print(f"{nombre_visible(a)} ({a['id']}): {a['votos']} votos, {estado}")
