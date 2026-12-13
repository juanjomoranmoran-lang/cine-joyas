"""
Cine Joyas: tus listas propias («Para ver en Navidad», «Ciclo Kurosawa»...).

Cada lista guarda sus películas en orden. Una película que solo conocemos por TMDb va con
el id en negativo (-tmdb_id), igual que en las marcas. Todo está en cine.db, así que
viaja en la copia completa de Google Drive.

Cada cambio (crear, renombrar, borrar, añadir o quitar una película) se apunta además en el
diario (diario.py), para que lo que hagas en el móvil llegue al ordenador y al revés. Como
el número de cada lista cambia de un equipo a otro, en el diario la lista va por su nombre:
por eso no puede haber dos listas que se llamen igual (a la segunda se le añade « (2)»).
(El orden a mano, «mover», no viaja: en cada equipo se añaden al final.)

Uso en la consola:
    python listas.py             -> tus listas con su progreso
"""
import json
import sqlite3
from datetime import datetime

import diario
from descargar_votos import RUTA_BD

ESQUEMA = diario.ESQUEMA_LISTAS


def _conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=30)
    bd.executescript(ESQUEMA)
    diario.preparar(bd)
    return bd


def _nombre_libre(bd, nombre, menos=None):
    """El nombre pedido o, si ya lo tiene otra lista, «nombre (2)», «nombre (3)»..."""
    nombre = (nombre or "").strip() or "Lista sin nombre"
    usados = {n for (n,) in bd.execute("SELECT nombre FROM listas WHERE id IS NOT ?", (menos,))}
    libre, n = nombre, 2
    while libre in usados:
        libre, n = f"{nombre} ({n})", n + 1
    return libre


def _nombre(bd, lista_id):
    fila = bd.execute("SELECT nombre FROM listas WHERE id = ?", (lista_id,)).fetchone()
    return fila[0] if fila else None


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
    bd = _conectar()
    try:
        nombre = _nombre_libre(bd, nombre)
        descripcion = (descripcion or "").strip()
        cur = bd.execute("INSERT INTO listas (nombre, descripcion, creada) VALUES (?, ?, ?)",
                         (nombre, descripcion, _ahora()))
        diario.apuntar(bd, "lista_crear", 0, json.dumps(
            {"nombre": nombre, "descripcion": descripcion}, ensure_ascii=False))
        bd.commit()
        return cur.lastrowid
    finally:
        bd.close()


def renombrar(lista_id, nombre, descripcion=None):
    bd = _conectar()
    try:
        antes = _nombre(bd, lista_id)
        if antes is None:
            return
        nombre = _nombre_libre(bd, nombre, menos=lista_id)
        if descripcion is None:
            bd.execute("UPDATE listas SET nombre = ? WHERE id = ?", (nombre, lista_id))
        else:
            descripcion = descripcion.strip()
            bd.execute("UPDATE listas SET nombre = ?, descripcion = ? WHERE id = ?",
                       (nombre, descripcion, lista_id))
        diario.apuntar(bd, "lista_renombrar", 0, json.dumps(
            {"de": antes, "a": nombre, "descripcion": descripcion}, ensure_ascii=False))
        bd.commit()
    finally:
        bd.close()


def borrar(lista_id):
    bd = _conectar()
    try:
        nombre = _nombre(bd, lista_id)
        if nombre is not None:
            diario.apuntar(bd, "lista_borrar", 0, nombre)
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
        nombre = _nombre(bd, lista_id)
        if nombre is not None:
            diario.apuntar(bd, "lista+", pid, nombre)
        bd.commit()
        return True
    finally:
        bd.close()


def quitar(lista_id, pid):
    bd = _conectar()
    try:
        cur = bd.execute("DELETE FROM lista_peliculas WHERE lista_id = ? AND pelicula_id = ?",
                         (lista_id, pid))
        nombre = _nombre(bd, lista_id)
        if cur.rowcount and nombre is not None:
            diario.apuntar(bd, "lista-", pid, nombre)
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
