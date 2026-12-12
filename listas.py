"""
Cine Joyas: tus listas propias («Para ver en Navidad», «Ciclo Kurosawa»...).

Cada lista guarda sus películas en orden. Una película que solo conocemos por TMDb va con
el id en negativo (-tmdb_id), igual que en las marcas. Todo está en cine.db, así que
viaja en la copia completa de Google Drive.

Uso en la consola:
    python listas.py             -> tus listas con su progreso
"""
import sqlite3
from datetime import datetime

from descargar_votos import RUTA_BD

ESQUEMA = """
CREATE TABLE IF NOT EXISTS listas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, descripcion TEXT, creada TEXT);
CREATE TABLE IF NOT EXISTS lista_peliculas (
    lista_id INTEGER, pelicula_id INTEGER, anadida TEXT, orden INTEGER,
    PRIMARY KEY (lista_id, pelicula_id));
"""


def _conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    bd.executescript(ESQUEMA)
    return bd


def _ahora():
    return datetime.now().isoformat(timespec="seconds")


def todas():
    """[{id, nombre, descripcion, creada, ids: [películas en orden]}], la más nueva primero."""
    bd = _conectar()
    try:
        listas = [{"id": i, "nombre": n, "descripcion": d, "creada": c, "ids": []}
                  for i, n, d, c in bd.execute(
                      "SELECT id, nombre, descripcion, creada FROM listas ORDER BY id DESC")]
        por_id = {l["id"]: l for l in listas}
        for lid, pid in bd.execute("SELECT lista_id, pelicula_id FROM lista_peliculas "
                                   "ORDER BY lista_id, orden, anadida"):
            if lid in por_id:
                por_id[lid]["ids"].append(pid)
        return listas
    finally:
        bd.close()


def una(lista_id):
    return next((l for l in todas() if l["id"] == lista_id), None)


def crear(nombre, descripcion=""):
    nombre = (nombre or "").strip() or "Lista sin nombre"
    bd = _conectar()
    try:
        cur = bd.execute("INSERT INTO listas (nombre, descripcion, creada) VALUES (?, ?, ?)",
                         (nombre, (descripcion or "").strip(), _ahora()))
        bd.commit()
        return cur.lastrowid
    finally:
        bd.close()


def renombrar(lista_id, nombre, descripcion=None):
    bd = _conectar()
    try:
        if descripcion is None:
            bd.execute("UPDATE listas SET nombre = ? WHERE id = ?",
                       ((nombre or "").strip() or "Lista sin nombre", lista_id))
        else:
            bd.execute("UPDATE listas SET nombre = ?, descripcion = ? WHERE id = ?",
                       ((nombre or "").strip() or "Lista sin nombre", descripcion.strip(),
                        lista_id))
        bd.commit()
    finally:
        bd.close()


def borrar(lista_id):
    bd = _conectar()
    try:
        bd.execute("DELETE FROM lista_peliculas WHERE lista_id = ?", (lista_id,))
        bd.execute("DELETE FROM listas WHERE id = ?", (lista_id,))
        bd.commit()
    finally:
        bd.close()


def anadir(lista_id, pid):
    """Al final de la lista. Si ya estaba, no hace nada. Devuelve True si la añadió."""
    bd = _conectar()
    try:
        if bd.execute("SELECT 1 FROM lista_peliculas WHERE lista_id = ? AND pelicula_id = ?",
                      (lista_id, pid)).fetchone():
            return False
        orden = bd.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM lista_peliculas "
                           "WHERE lista_id = ?", (lista_id,)).fetchone()[0]
        bd.execute("INSERT INTO lista_peliculas VALUES (?, ?, ?, ?)",
                   (lista_id, pid, _ahora(), orden))
        bd.commit()
        return True
    finally:
        bd.close()


def quitar(lista_id, pid):
    bd = _conectar()
    try:
        bd.execute("DELETE FROM lista_peliculas WHERE lista_id = ? AND pelicula_id = ?",
                   (lista_id, pid))
        bd.commit()
    finally:
        bd.close()


def mover(lista_id, pid, paso):
    """Sube (paso -1) o baja (+1) una película un puesto."""
    l = una(lista_id)
    if not l or pid not in l["ids"]:
        return
    ids = l["ids"]
    i = ids.index(pid)
    j = max(0, min(len(ids) - 1, i + paso))
    ids[i], ids[j] = ids[j], ids[i]
    bd = _conectar()
    try:
        for n, p in enumerate(ids, 1):
            bd.execute("UPDATE lista_peliculas SET orden = ? WHERE lista_id = ? AND "
                       "pelicula_id = ?", (n, lista_id, p))
        bd.commit()
    finally:
        bd.close()


def listas_de(pid):
    """Los ids de las listas en las que está una película."""
    bd = _conectar()
    try:
        return {lid for (lid,) in bd.execute(
            "SELECT lista_id FROM lista_peliculas WHERE pelicula_id = ?", (pid,))}
    finally:
        bd.close()


def progreso(lista, votos):
    """(vistas, total, media de tus notas o None)."""
    notas = [votos[p][0] for p in lista["ids"] if p in votos]
    return len(notas), len(lista["ids"]), (sum(notas) / len(notas) if notas else None)


if __name__ == "__main__":
    import recomendador as R
    rec = R.Recomendador()
    for l in todas():
        vistas, total, media = progreso(l, rec.votos)
        extra = f", media {R.nota_es(media)}" if media else ""
        print(f"{l['nombre']}: vistas {vistas} de {total}{extra}")
