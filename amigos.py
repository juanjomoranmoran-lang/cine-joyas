"""
Cine Joyas: tus amigos de FilmAffinity y lo que han visto.

  - La lista de amigos se lee una vez de «Mis amigos / usuarios favoritos» (myfriends.php),
    que solo se ve con tu sesión: la lee el ayudante (votar_fa.py, orden «amigos»).
  - Sus votos son públicos (userratings.php): los baja el gestor poco a poco, en la misma
    cola y con el mismo freno que las almas, y una vez por semana mira solo lo nuevo.
  - Se guardan aparte (votos_amigos), para que no cambien tus recomendaciones: sirven para
    la ficha («Tus amigos») y para «Lo que más gusta a tus amigos».
Todo va en cine.db: viaja en la copia de Drive.

Uso en la consola:
    python amigos.py                 -> tus amigos y cuántos votos suyos hay
    python amigos.py ver <fa_id>     -> qué amigos han visto una película
"""
import re
import sqlite3
import sys
from datetime import date, timedelta

from bs4 import BeautifulSoup

from descargar_votos import RUTA_BD, URL, leer_pagina

URL_AMIGOS = "https://www.filmaffinity.com/es/myfriends.php"
DIAS_REFRESCO = 7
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
    votos ya bajados; los que ya no están se quitan, con sus votos."""
    bd = conectar(ruta)
    try:
        hoy = date.today().isoformat()
        nuevos = {uid for uid, *_ in amigos}
        for (uid,) in bd.execute("SELECT usuario_id FROM amigos").fetchall():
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
    return bool(config.leer("amigos_leidos", ruta=ruta))


def nombre_visible(a):
    return a.get("nick") or a.get("nombre") or str(a.get("id"))


# ---------- sus votos (los baja el gestor) ----------

def pendientes(bd):
    """Amigos cuya lista hay que bajar entera o mirar si hay algo nuevo:
    [(usuario_id, nombre, completa, actualizada, pagina)]."""
    limite = (date.today() - timedelta(days=DIAS_REFRESCO)).isoformat()
    filas = bd.execute("SELECT usuario_id, nombre, completa, actualizada, pagina FROM amigos "
                       "ORDER BY completa, actualizada").fetchall()
    return [f for f in filas if not f[2] or not f[3] or f[3] <= limite]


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


def descargar_amigo(con, bd, uid, completa, actualizada, primera=1, ultima=None):
    """Baja los votos de un amigo, del más reciente al más antiguo. La primera vez, todos
    (si se corta, sigue por la misma página); después, solo los de la última semana.
    con: la conexión prudente del gestor (su ritmo y su freno)."""
    hoy = date.today().isoformat()
    desde = actualizada if completa else None
    pagina, total = (1 if completa else primera), None
    while total is None or pagina <= total:
        # Si mientras tanto lo has quitado de tus amigos (o se ha vuelto a leer la lista
        # sin él), no se sigue bajando
        if not bd.execute("SELECT 1 FROM amigos WHERE usuario_id = ?", (uid,)).fetchone():
            print("  Ya no está entre tus amigos: lo dejo.")
            return
        r = con.get(URL, params={"user_id": uid, "p": pagina, "orderby": "rating-date",
                                 "chv": "list"})
        if r.status_code != 200:
            print(f"  Página {pagina}: código {r.status_code}. Me detengo.")
            return
        votos, total_paginas = leer_pagina(r.text)
        total = max(total or 0, total_paginas)
        if not votos:
            break
        if desde:
            nuevos = [v for v in votos if v["fecha"] and v["fecha"] >= desde]
            _guardar_votos(bd, uid, nuevos)
            print(f"  Página {pagina}: {len(nuevos)} votos nuevos")
            if len(nuevos) < len(votos):
                break
        else:
            _guardar_votos(bd, uid, votos)
            bd.execute("UPDATE amigos SET pagina = ? WHERE usuario_id = ?", (pagina + 1, uid))
            bd.commit()
            print(f"  Página {pagina}/{total}: {len(votos)} votos")
        if ultima and pagina >= ultima:
            return                      # pruebas: no pasar de ahí (queda a medias)
        pagina += 1
    bd.execute("UPDATE amigos SET completa = 1, actualizada = ?, pagina = 1 "
               "WHERE usuario_id = ?", (hoy, uid))
    bd.commit()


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
