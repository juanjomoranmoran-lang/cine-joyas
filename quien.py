"""
Qué nota le han dado tus almas gemelas a una película.

Uso:
    python quien.py "El hombre de mimbre"
    python quien.py 942280
"""
import sqlite3
import sys

from descargar_votos import RUTA_BD
from marcar import buscar, sin_acentos, titulo_y_anio

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    bd = sqlite3.connect(RUTA_BD)
    bd.create_function("sin_acentos", 1, sin_acentos)
    bd.execute("CREATE TABLE IF NOT EXISTS almas "
               "(usuario_id INTEGER PRIMARY KEY, nombre TEXT, actualizada TEXT)")

    pid = buscar(bd, " ".join(sys.argv[1:]))
    if pid is None:
        return
    titulo, anio = titulo_y_anio(bd, pid)
    print(f"\n{titulo} ({anio})\n")

    mia = bd.execute("SELECT nota FROM votos WHERE usuario_id = ? AND pelicula_id = ?",
                     (MI_USUARIO, pid)).fetchone()
    print(f"  Tú: {mia[0]}" if mia else "  Tú: sin votar")

    filas = bd.execute("""
        SELECT COALESCE(a.nombre, 'usuario ' || v.usuario_id), v.nota
        FROM votos v LEFT JOIN almas a ON a.usuario_id = v.usuario_id
        WHERE v.pelicula_id = ? AND v.usuario_id <> ?
        ORDER BY v.nota DESC
    """, (pid, MI_USUARIO)).fetchall()
    for nombre, nota in filas:
        print(f"  {nota:>3}  {nombre}")
    if filas:
        media = sum(n for _, n in filas) / len(filas)
        print(f"\n  Media entre ellas: {media:.1f}".replace(".", ","))

    total = bd.execute("SELECT COUNT(*) FROM almas").fetchone()[0]
    print(f"\n  {len(filas)} de tus {total} almas gemelas la tienen entre sus favoritas.")
    bd.close()


if __name__ == "__main__":
    main()