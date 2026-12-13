"""
Cine Joyas: diario de cambios hechos en la aplicación (votos con decimales, marcas y listas).

Cada voto, borrado o marca se apunta con la hora y el dispositivo que lo hizo. Así,
el ordenador y el móvil pueden intercambiar sus diarios por Google Drive y quedarse
los dos con lo mismo: si dos dispositivos tocan la misma película, gana el cambio
más reciente.

Las tablas votos_locales, marcas y quitados se pueden reconstruir siempre desde el diario.

Las listas propias también pasan por el diario, pero NO se reconstruyen desde cero: las
que había antes del diario (o que nadie ha tocado desde entonces) se quedan como están, y
repasar el diario otra vez no cambia nada de lo que ya estaba hecho. Como el número de
cada lista es distinto en cada equipo, la lista va por su nombre:
    lista_crear      pelicula_id 0, valor {"nombre", "descripcion"} (JSON)
    lista_renombrar  pelicula_id 0, valor {"de", "a", "descripcion"} (JSON)
    lista_borrar     pelicula_id 0, valor = nombre
    lista+ / lista-  pelicula_id = la película, valor = nombre de la lista
"""

import bisect
import json
import os
import socket
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

RUTA_DISPOSITIVO = Path("datos") / "dispositivo.txt"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS diario (
    momento TEXT, dispositivo TEXT, tipo TEXT, pelicula_id INTEGER, valor TEXT,
    PRIMARY KEY (momento, dispositivo, tipo, pelicula_id));
CREATE TABLE IF NOT EXISTS votos_locales (pelicula_id INTEGER PRIMARY KEY, nota REAL, fecha TEXT);
CREATE TABLE IF NOT EXISTS marcas (pelicula_id INTEGER PRIMARY KEY, marca TEXT, fecha TEXT);
CREATE TABLE IF NOT EXISTS quitados (pelicula_id INTEGER PRIMARY KEY, momento TEXT, nota_fa REAL);
"""


# Se guarda también fuera de la carpeta de la aplicación: así el mismo ordenador es
# siempre el mismo «equipo», aunque se descomprima Cine Joyas en otra carpeta (antes cada
# carpeta nueva contaba como un equipo distinto en Google Drive)
# (en el móvil puede no haber carpeta personal donde escribir: entonces None y basta con
# datos/dispositivo.txt, que está en la carpeta de la aplicación)
def _ruta_equipo():
    try:
        base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
        return Path(base) / "CineJoyas" / "dispositivo.txt"
    except (KeyError, RuntimeError, OSError):
        return None


RUTA_EQUIPO = _ruta_equipo()


def dispositivo():
    """Identificador fijo de este equipo (se crea la primera vez)."""
    rutas = [r for r in (RUTA_EQUIPO, RUTA_DISPOSITIVO) if r]
    for ruta in rutas:
        try:
            ident = ruta.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if ident:
            break
    else:
        nombre = "".join(c for c in socket.gethostname() if c.isalnum())[:20] or "equipo"
        ident = f"{nombre}-{uuid.uuid4().hex[:8]}"
    for ruta in rutas:
        try:
            if not ruta.exists() or ruta.read_text(encoding="utf-8").strip() != ident:
                ruta.parent.mkdir(parents=True, exist_ok=True)
                ruta.write_text(ident, encoding="utf-8")
        except OSError:
            pass
    return ident


def ahora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")


def preparar(bd):
    """Crea el diario. La primera vez lo rellena con lo que ya había, para no perderlo."""
    bd.executescript(ESQUEMA)
    if bd.execute("SELECT 1 FROM diario LIMIT 1").fetchone():
        return
    yo = dispositivo()
    filas = [(f"{fecha or '2000-01-01'}T00:00:00.000000", yo, "voto", pid, str(nota))
             for pid, nota, fecha in bd.execute("SELECT * FROM votos_locales")]
    filas += [(f"{fecha or '2000-01-01'}T00:00:00.000000", yo, "marca", pid, marca)
              for pid, marca, fecha in bd.execute("SELECT * FROM marcas")]
    bd.executemany("INSERT OR IGNORE INTO diario VALUES (?, ?, ?, ?, ?)", filas)
    bd.commit()


def apuntar(bd, tipo, pid, valor):
    """tipo: 'voto' (valor = nota, o None para borrarlo), 'marca' ('vista', 'descartar' o
    None) o 'quitar' (quitar tu nota del todo, también la que venía de FilmAffinity)."""
    momento = ahora()
    bd.execute("INSERT OR IGNORE INTO diario VALUES (?, ?, ?, ?, ?)",
               (momento, dispositivo(), tipo, pid, None if valor is None else str(valor)))
    return momento


def aplicar(bd, tipo, pid, valor, momento, repaso=None):
    """Lleva un cambio a las tablas votos_locales y marcas (o a las listas)."""
    fecha = momento[:10]
    if tipo.startswith("lista"):
        aplicar_lista(bd, tipo, pid, valor, momento, repaso)
    elif tipo == "voto":
        if valor is None:
            bd.execute("DELETE FROM votos_locales WHERE pelicula_id = ?", (pid,))
        else:
            bd.execute("INSERT OR REPLACE INTO votos_locales VALUES (?, ?, ?)",
                       (pid, float(valor), fecha))
            bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (pid,))
            bd.execute("DELETE FROM quitados WHERE pelicula_id = ?", (pid,))
    elif tipo == "quitar":
        # Sin nota: ni la de la aplicación ni la de FilmAffinity cuentan desde este momento
        # (si en FilmAffinity vuelves a votarla otro día, esa nota nueva sí cuenta)
        bd.execute("DELETE FROM votos_locales WHERE pelicula_id = ?", (pid,))
        # valor: la nota que tenía en FilmAffinity al quitarla (para saber si allí la has
        # vuelto a votar después, y entonces esa manda)
        bd.execute("INSERT OR REPLACE INTO quitados VALUES (?, ?, ?)",
                   (pid, momento, None if valor in (None, "") else float(valor)))
    elif tipo == "marca":
        if valor is None:
            bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (pid,))
        else:
            bd.execute("INSERT OR REPLACE INTO marcas VALUES (?, ?, ?)", (pid, valor, fecha))


# ---------- listas ----------

ESQUEMA_LISTAS = """
CREATE TABLE IF NOT EXISTS listas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, descripcion TEXT, creada TEXT);
CREATE TABLE IF NOT EXISTS lista_peliculas (
    lista_id INTEGER, pelicula_id INTEGER, anadida TEXT, orden INTEGER,
    PRIMARY KEY (lista_id, pelicula_id));
"""


def preparar_listas(bd):
    """Crea las tablas de listas sin cerrar la transacción que haya abierta."""
    for orden in ESQUEMA_LISTAS.split(";"):
        if orden.strip():
            bd.execute(orden)


def _hora_local(momento):
    """Del momento del diario (UTC) a la hora de aquí, como guarda listas.py."""
    try:
        return (datetime.fromisoformat(momento[:26]).replace(tzinfo=timezone.utc)
                .astimezone().replace(tzinfo=None).isoformat(timespec="seconds"))
    except ValueError:
        return momento[:19]


def _json(valor):
    try:
        datos = json.loads(valor or "")
    except ValueError:
        datos = None
    return datos if isinstance(datos, dict) else {}


def _id_lista(bd, nombre):
    fila = bd.execute("SELECT MIN(id) FROM listas WHERE nombre = ?", (nombre,)).fetchone()
    return fila[0] if fila else None


def _eventos(filas):
    """De las filas del diario (en orden), los cambios que dan o quitan nombre a una lista:
    [(posición, tipo, nombre de antes, nombre de después)]."""
    eventos = []
    for i, (_, _, tipo, _, valor) in enumerate(filas):
        if tipo == "lista_crear":
            eventos.append((i, "crear", None, (_json(valor).get("nombre") or "").strip()))
        elif tipo == "lista_renombrar":
            datos = _json(valor)
            eventos.append((i, "renombrar", (datos.get("de") or "").strip(),
                            (datos.get("a") or "").strip()))
        elif tipo == "lista_borrar":
            eventos.append((i, "borrar", valor, None))
    return eventos


def _despues(repaso):
    """Los cambios de nombre posteriores al que se está repasando."""
    if not repaso.get("eventos"):
        return []
    eventos = repaso["eventos"]
    return eventos[bisect.bisect_right(repaso["posiciones"], repaso["i"]):]


def _destino(repaso, nombre):
    """El nombre que acaba teniendo la lista que ahora se llama así, siguiendo los
    renombrados posteriores (de cualquier equipo). None si después se borra."""
    for _, tipo, de, a in _despues(repaso):
        if tipo == "renombrar" and de == nombre and a:
            nombre = a
        elif tipo == "borrar" and de == nombre:
            return None
    return nombre


def _vuelve_a_usarse(repaso, nombre):
    """Si más adelante otra lista recibe este nombre (se crea o se renombra así): entonces
    la lista que hoy se llama así es esa otra, no la de este cambio."""
    return any(tipo in ("crear", "renombrar") and a == nombre and de != nombre
               for _, tipo, de, a in _despues(repaso))


def aplicar_lista(bd, tipo, pid, valor, momento, repaso=None):
    """Lleva un cambio de listas a las tablas listas y lista_peliculas.

    reconstruir repasa el diario entero encima de las listas tal como están (no las vacía),
    así que cada cambio mira lo que pasa después para no deshacer nada ya hecho: si la
    lista se renombra más tarde, se busca por su nombre final; si se borra más tarde, el
    cambio ya no importa; si su nombre lo recibe luego otra lista, la de hoy es esa otra.
    repaso (lo da reconstruir): {"eventos", "posiciones", "i": posición de este cambio,
    "nombres": {nombre antiguo: nuevo} de los renombrados ya repasados}. Esto último es
    para una película añadida en el móvil a una lista que entretanto se renombró en el
    ordenador: va a parar a la lista renombrada."""
    if repaso is None:
        repaso = {}
    nombres = repaso.setdefault("nombres", {})
    if tipo == "lista_crear":
        datos = _json(valor)
        nombre = (datos.get("nombre") or "").strip()
        nombres.pop(nombre, None)
        final = _destino(repaso, nombre)
        if (nombre and final is not None and _id_lista(bd, final) is None
                and _id_lista(bd, nombre) is None):
            bd.execute("INSERT INTO listas (nombre, descripcion, creada) VALUES (?, ?, ?)",
                       (nombre, datos.get("descripcion") or "", _hora_local(momento)))
    elif tipo == "lista_renombrar":
        datos = _json(valor)
        de, a = (datos.get("de") or "").strip(), (datos.get("a") or "").strip()
        if de and a and de != a:
            nombres[de] = a
            nombres.pop(a, None)
            lid = _id_lista(bd, de)
            if (lid is not None and _id_lista(bd, a) is None
                    and not _vuelve_a_usarse(repaso, de)):
                bd.execute("UPDATE listas SET nombre = ? WHERE id = ?", (a, lid))
        final = _destino(repaso, a)
        destino = _id_lista(bd, final) if final else None
        if destino is not None and datos.get("descripcion") is not None:
            bd.execute("UPDATE listas SET descripcion = ? WHERE id = ?",
                       (datos["descripcion"], destino))
    elif tipo == "lista_borrar":
        lid = _id_lista(bd, valor)
        if lid is not None and not _vuelve_a_usarse(repaso, valor):
            bd.execute("DELETE FROM lista_peliculas WHERE lista_id = ?", (lid,))
            bd.execute("DELETE FROM listas WHERE id = ?", (lid,))
    elif tipo in ("lista+", "lista-"):
        nombre = _destino(repaso, valor)
        if nombre is None:
            return                  # la lista se borra después: da igual
        lid, vueltas = _id_lista(bd, nombre), 0
        while lid is None and nombre in nombres and vueltas < 20:
            nombre, vueltas = nombres[nombre], vueltas + 1
            lid = _id_lista(bd, nombre)
        # Si la lista no existe aquí (la borraron en otro equipo), no se crea
        if lid is None:
            return
        if tipo == "lista-":
            bd.execute("DELETE FROM lista_peliculas WHERE lista_id = ? AND pelicula_id = ?",
                       (lid, pid))
        elif not bd.execute("SELECT 1 FROM lista_peliculas WHERE lista_id = ? AND "
                            "pelicula_id = ?", (lid, pid)).fetchone():
            orden = bd.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM lista_peliculas "
                               "WHERE lista_id = ?", (lid,)).fetchone()[0]
            bd.execute("INSERT INTO lista_peliculas VALUES (?, ?, ?, ?)",
                       (lid, pid, _hora_local(momento), orden))


def mis_entradas(bd):
    yo = dispositivo()
    return [list(f) for f in bd.execute(
        "SELECT momento, dispositivo, tipo, pelicula_id, valor FROM diario "
        "WHERE dispositivo = ? ORDER BY momento", (yo,))]


def incorporar(bd, entradas):
    """Añade entradas de otros dispositivos y reconstruye votos y marcas.
    Devuelve cuántas entradas eran nuevas."""
    antes = bd.total_changes
    bd.executemany("INSERT OR IGNORE INTO diario VALUES (?, ?, ?, ?, ?)",
                   [tuple(e) for e in entradas])
    nuevas = bd.total_changes - antes
    reconstruir(bd)
    return nuevas


def reconstruir(bd):
    """Vuelve a calcular votos_locales y marcas repasando el diario en orden.
    Las listas no se vacían: se repasan sus cambios encima de lo que hay (ver arriba)."""
    preparar_listas(bd)
    bd.execute("DELETE FROM votos_locales")
    bd.execute("DELETE FROM marcas")
    bd.execute("DELETE FROM quitados")
    filas = bd.execute("SELECT momento, dispositivo, tipo, pelicula_id, valor FROM diario "
                       "ORDER BY momento, dispositivo").fetchall()
    eventos = _eventos(filas)
    repaso = {"eventos": eventos, "posiciones": [e[0] for e in eventos]}
    for i, (momento, _, tipo, pid, valor) in enumerate(filas):
        repaso["i"] = i
        aplicar(bd, tipo, pid, valor, momento, repaso)
    bd.commit()


if __name__ == "__main__":
    from descargar_votos import RUTA_BD
    con = sqlite3.connect(RUTA_BD, timeout=30)
    preparar(con)
    total, mias = (con.execute("SELECT COUNT(*), SUM(dispositivo = ?) FROM diario",
                               (dispositivo(),)).fetchone())
    print(f"Este equipo: {dispositivo()}. Diario: {total} cambios ({mias or 0} de este equipo).")
