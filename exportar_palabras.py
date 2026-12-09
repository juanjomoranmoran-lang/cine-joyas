"""
Exporta las palabras clave de TMDb que pueden salir en tus explicaciones y aún no están traducidas.

Uso:  python exportar_palabras.py   -> crea palabras_pendientes.csv
"""
import csv
import sqlite3
from pathlib import Path

from descargar_votos import RUTA_BD

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
TRADUCCIONES = Path("traducciones.csv")


def main():
    hechas = set()
    if TRADUCCIONES.exists():
        with TRADUCCIONES.open(encoding="utf-8") as f:
            hechas = {fila[0] for fila in csv.reader(f, delimiter=";") if fila}

    bd = sqlite3.connect(RUTA_BD)
    filas = bd.execute("""
        SELECT p.palabra, COUNT(*) AS n
        FROM tmdb_palabras p JOIN votos v ON v.pelicula_id = p.fa_id
        WHERE v.usuario_id = ?
        GROUP BY p.palabra HAVING n >= 3
        ORDER BY n DESC
    """, (MI_USUARIO,)).fetchall()
    bd.close()

    pendientes = [palabra for palabra, _ in filas if palabra not in hechas]
    with open("palabras_pendientes.csv", "w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f, delimiter=";")
        for palabra in pendientes:
            escritor.writerow([palabra, ""])
    print(f"{len(pendientes)} palabras por traducir en palabras_pendientes.csv")


if __name__ == "__main__":
    main()