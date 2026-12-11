"""
Marca películas como vistas (sin votarlas en FilmAffinity) o como 'no me interesa'.

Uso:
    python marcar.py vista "Fuerza bruta"
    python marcar.py descartar "El día más largo"
    python marcar.py quitar "Fuerza bruta"
    python marcar.py lista
También se puede usar el número que aparece entre corchetes en el recomendador:
    python marcar.py vista 942280
"""
import sqlite3
import sys
import unicodedata
from datetime import date

from descargar_votos import RUTA_BD

ESQUEMA = """
CREATE TABLE IF NOT EXISTS marcas (
    pelicula_id INTEGER PRIMARY KEY, marca TEXT, fecha TEXT
);
CREATE INDEX IF NOT EXISTS idx_corr_peli ON correspondencias (tmdb_pelicula);
CREATE INDEX IF NOT EXISTS idx_corr_serie ON correspondencias (tmdb_serie);
"""
NOMBRES = {"vista": "Ya la he visto", "descartar": "No me interesa"}


def sin_acentos(texto):
    """'Vértigo' -> 'vertigo', para buscar sin preocuparse de tildes ni mayúsculas."""
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn").lower()


def titulo_y_anio(bd, pid):
    fila = bd.execute("SELECT titulo, anio FROM peliculas WHERE id = ?", (pid,)).fetchone()
    titulo, anio = fila if fila else (None, None)
    if not titulo:
        fila = bd.execute("""
            SELECT r.titulo FROM tmdb_recomendadas r JOIN correspondencias c
              ON (r.tipo = 'pelicula' AND c.tmdb_pelicula = r.tmdb_id)
              OR (r.tipo = 'serie' AND c.tmdb_serie = r.tmdb_id)
            WHERE c.fa_id = ? LIMIT 1""", (pid,)).fetchone()
        titulo = fila[0] if fila else f"Película {pid}"
    if not anio:
        fila = bd.execute("SELECT substr(fecha, 1, 4) FROM tmdb WHERE fa_id = ?", (pid,)).fetchone()
        anio = fila[0] if fila and fila[0] else "?"
    return titulo, anio


def buscar(bd, texto):
    """Devuelve el número de la película elegida, buscando por número o por título."""
    if texto.isdigit():
        return int(texto)

    patron = f"%{sin_acentos(texto)}%"
    filas = bd.execute("""
        SELECT id FROM peliculas WHERE sin_acentos(titulo) LIKE ?
        UNION
        SELECT c.fa_id FROM tmdb_recomendadas r JOIN correspondencias c
          ON (r.tipo = 'pelicula' AND c.tmdb_pelicula = r.tmdb_id)
          OR (r.tipo = 'serie' AND c.tmdb_serie = r.tmdb_id)
        WHERE sin_acentos(r.titulo) LIKE ?
        LIMIT 15""", (patron, patron)).fetchall()
    encontradas = [pid for (pid,) in filas]

    if not encontradas:
        print("No encuentro ninguna película con ese título.")
        return None
    if len(encontradas) == 1:
        return encontradas[0]

    print("He encontrado varias:")
    for i, pid in enumerate(encontradas, 1):
        titulo, anio = titulo_y_anio(bd, pid)
        print(f"  {i}. {titulo} ({anio})")
    eleccion = input("¿Cuál? (número, o Intro para cancelar): ").strip()
    if eleccion.isdigit() and 1 <= int(eleccion) <= len(encontradas):
        return encontradas[int(eleccion) - 1]
    return None


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    accion = sys.argv[1].lower()

    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.create_function("sin_acentos", 1, sin_acentos)
    bd.executescript(ESQUEMA)

    if accion == "lista":
        filas = bd.execute("SELECT pelicula_id, marca, fecha FROM marcas ORDER BY fecha").fetchall()
        if not filas:
            print("No has marcado ninguna película todavía.")
        for pid, marca, fecha in filas:
            titulo, anio = titulo_y_anio(bd, pid)
            print(f"  {NOMBRES.get(marca, marca)}: {titulo} ({anio}) [{pid}]")
        return

    if accion not in ("vista", "descartar", "quitar") or len(sys.argv) < 3:
        print(__doc__)
        return

    pid = buscar(bd, " ".join(sys.argv[2:]))
    if pid is None:
        return
    titulo, anio = titulo_y_anio(bd, pid)

    if accion == "quitar":
        bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (pid,))
        print(f"Quitada la marca de {titulo} ({anio}).")
    else:
        bd.execute("INSERT OR REPLACE INTO marcas VALUES (?, ?, ?)",
                   (pid, accion, date.today().isoformat()))
        print(f"{titulo} ({anio}) -> {NOMBRES[accion]}")
    bd.commit()
    bd.close()


if __name__ == "__main__":
    main()