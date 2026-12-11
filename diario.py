"""
Cine Joyas: diario de cambios hechos en la aplicación (votos con decimales y marcas).

Cada voto, borrado o marca se apunta con la hora y el dispositivo que lo hizo. Así,
el ordenador y el móvil pueden intercambiar sus diarios por Google Drive y quedarse
los dos con lo mismo: si dos dispositivos tocan la misma película, gana el cambio
más reciente.

Las tablas votos_locales, marcas y quitados se pueden reconstruir siempre desde el diario.
"""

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
RUTA_EQUIPO = (Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
               / "CineJoyas" / "dispositivo.txt")


def dispositivo():
    """Identificador fijo de este equipo (se crea la primera vez)."""
    for ruta in (RUTA_EQUIPO, RUTA_DISPOSITIVO):
        try:
            ident = ruta.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if ident:
            break
    else:
        nombre = "".join(c for c in socket.gethostname() if c.isalnum())[:20] or "equipo"
        ident = f"{nombre}-{uuid.uuid4().hex[:8]}"
    for ruta in (RUTA_EQUIPO, RUTA_DISPOSITIVO):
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


def aplicar(bd, tipo, pid, valor, momento):
    """Lleva un cambio a las tablas votos_locales y marcas."""
    fecha = momento[:10]
    if tipo == "voto":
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
    """Vuelve a calcular votos_locales y marcas repasando el diario en orden."""
    bd.execute("DELETE FROM votos_locales")
    bd.execute("DELETE FROM marcas")
    bd.execute("DELETE FROM quitados")
    for momento, _, tipo, pid, valor in bd.execute(
            "SELECT momento, dispositivo, tipo, pelicula_id, valor FROM diario "
            "ORDER BY momento, dispositivo").fetchall():
        aplicar(bd, tipo, pid, valor, momento)
    bd.commit()


if __name__ == "__main__":
    from descargar_votos import RUTA_BD
    con = sqlite3.connect(RUTA_BD, timeout=30)
    preparar(con)
    total, mias = (con.execute("SELECT COUNT(*), SUM(dispositivo = ?) FROM diario",
                               (dispositivo(),)).fetchone())
    print(f"Este equipo: {dispositivo()}. Diario: {total} cambios ({mias or 0} de este equipo).")
