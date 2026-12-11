"""
Descarga las favoritas (7 o más) de todas tus almas gemelas apuntadas en almas.txt.

almas.txt: una por línea, el número o el enlace de su perfil, y si quieres un nombre tras '#':
    219206   # La clásica
    https://www.filmaffinity.com/es/userratings.php?user_id=1460594   # La del Padrino

Uso:
    python descargar_almas.py          -> las que no se hayan actualizado en los últimos 7 días
    python descargar_almas.py todas    -> todas, aunque estén recientes
"""
import re
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from descargar_votos import RUTA_BD, ESQUEMA, descargar_lista
from red import Conexion, Frenado

ARCHIVO = Path("almas.txt")
DIAS_ENTRE_ACTUALIZACIONES = 7
LISTAS = [("type:movies", "Películas"), ("type:series", "Series"),
          ("type:documentary", "Documentales")]
ESQUEMA_ALMAS = """
CREATE TABLE IF NOT EXISTS almas (
    usuario_id INTEGER PRIMARY KEY, nombre TEXT, actualizada TEXT
);
"""


def leer_almas():
    if not ARCHIVO.exists():
        raise SystemExit("No encuentro almas.txt. Créalo con extraer_almas.py o a mano.")
    almas = []
    for linea in ARCHIVO.read_text(encoding="utf-8").splitlines():
        dato, _, nombre = linea.partition("#")
        m = re.search(r"user_id=(\d+)", dato) or re.match(r"\s*(\d+)", dato)
        if m:
            almas.append((int(m.group(1)), nombre.strip() or None))
    return almas


def main():
    todas = "todas" in [a.lower() for a in sys.argv[1:]]
    almas = leer_almas()
    limite = (date.today() - timedelta(days=DIAS_ENTRE_ACTUALIZACIONES)).isoformat()

    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)
    bd.executescript(ESQUEMA_ALMAS)
    con = Conexion()
    print(f"Almas gemelas en la lista: {len(almas)}")

    hechas = 0
    try:
        for i, (uid, nombre) in enumerate(almas, 1):
            bd.execute("""INSERT INTO almas (usuario_id, nombre) VALUES (?, ?)
                          ON CONFLICT(usuario_id) DO UPDATE SET
                              nombre = COALESCE(excluded.nombre, nombre)""", (uid, nombre))
            bd.commit()
            actualizada = bd.execute("SELECT actualizada FROM almas WHERE usuario_id = ?",
                                     (uid,)).fetchone()[0]
            etiqueta = nombre or f"usuario {uid}"
            if not todas and actualizada and actualizada > limite:
                print(f"\n[{i}/{len(almas)}] {etiqueta}: actualizada el {actualizada}, la salto")
                continue

            print(f"\n[{i}/{len(almas)}] {etiqueta}")
            if actualizada:
                # Ya la tenemos: solo sus votos desde la última vez
                print(" Votos nuevos")
                descargar_lista(con, bd, uid, False, desde=actualizada)
            else:
                # Primera vez: sus favoritas completas
                for filtro, tipo in LISTAS:
                    print(f" {tipo}")
                    descargar_lista(con, bd, uid, True, filtro)
            bd.execute("UPDATE almas SET actualizada = ? WHERE usuario_id = ?",
                       (date.today().isoformat(), uid))
            bd.commit()
            hechas += 1
    except Frenado as e:
        print(f"\n{e}. Me detengo: vuelve a lanzarlo más tarde y seguirá por donde iba.")

    print(f"\nAlmas gemelas descargadas en esta tanda: {hechas}")
    bd.close()


if __name__ == "__main__":
    main()