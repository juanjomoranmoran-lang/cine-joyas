"""
Descarga de TMDb los créditos (dirección, guion, música, fotografía, producción y reparto
principal) y las productoras de todas las películas y series de tu base de datos.
Solo usa TMDb, nunca FilmAffinity.

Uso:  python completar_creditos.py
Solo pide lo que falte, así que se puede relanzar cuando haya películas nuevas.
"""
import sqlite3
import time
from datetime import date

import requests

import config
from completar_tmdb import leer_token, pedir
from descargar_votos import RUTA_BD

MAX_REPARTO = 10        # actores principales que guardamos de cada película

ESQUEMA = """
CREATE TABLE IF NOT EXISTS personas (
    id INTEGER PRIMARY KEY, nombre TEXT, foto TEXT
);
CREATE TABLE IF NOT EXISTS creditos (
    fa_id INTEGER, persona_id INTEGER, rol TEXT, orden INTEGER, personaje TEXT,
    PRIMARY KEY (fa_id, persona_id, rol)
);
CREATE INDEX IF NOT EXISTS idx_creditos_persona ON creditos (persona_id);
CREATE TABLE IF NOT EXISTS productoras (
    id INTEGER PRIMARY KEY, nombre TEXT, logo TEXT, pais TEXT
);
CREATE TABLE IF NOT EXISTS pelicula_productora (
    fa_id INTEGER, productora_id INTEGER, PRIMARY KEY (fa_id, productora_id)
);
CREATE INDEX IF NOT EXISTS idx_pelicula_productora ON pelicula_productora (productora_id);
CREATE TABLE IF NOT EXISTS creditos_hechos (fa_id INTEGER PRIMARY KEY, fecha TEXT);
"""


def rol_de(miembro):
    """Traduce el puesto del equipo técnico de TMDb al rol que mostramos."""
    trabajo = miembro.get("job") or ""
    departamento = miembro.get("department") or ""
    if trabajo == "Director":
        return "Dirección"
    if departamento == "Writing":
        if trabajo in ("Screenplay", "Writer", "Screenstory", "Teleplay"):
            return "Guion"
        if trabajo in ("Novel", "Story", "Author", "Characters", "Book", "Original Story"):
            return "Obra original"
    if trabajo in ("Original Music Composer", "Music", "Composer"):
        return "Música"
    if trabajo in ("Director of Photography", "Cinematography"):
        return "Fotografía"
    if trabajo in ("Producer",):
        return "Producción"
    if trabajo in ("Editor",):
        return "Montaje"
    if trabajo == "Production Design":
        return "Diseño de producción"
    if trabajo == "Costume Design":
        return "Vestuario"
    return None


def guardar(bd, fa_id, datos):
    creditos = datos.get("credits") or {}
    bd.execute("DELETE FROM creditos WHERE fa_id = ?", (fa_id,))
    bd.execute("DELETE FROM pelicula_productora WHERE fa_id = ?", (fa_id,))

    def persona(p):
        bd.execute("INSERT INTO personas VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                   "nombre = excluded.nombre, foto = COALESCE(excluded.foto, foto)",
                   (p["id"], p.get("name"), p.get("profile_path")))

    for i, miembro in enumerate(creditos.get("cast", [])[:MAX_REPARTO]):
        persona(miembro)
        bd.execute("INSERT OR IGNORE INTO creditos VALUES (?, ?, 'Reparto', ?, ?)",
                   (fa_id, miembro["id"], i, miembro.get("character")))

    # En las series, los creadores cuentan como dirección
    for creador in datos.get("created_by", []):
        persona(creador)
        bd.execute("INSERT OR IGNORE INTO creditos VALUES (?, ?, 'Dirección', 0, NULL)",
                   (fa_id, creador["id"]))

    for miembro in creditos.get("crew", []):
        rol = rol_de(miembro)
        if rol:
            persona(miembro)
            bd.execute("INSERT OR IGNORE INTO creditos VALUES (?, ?, ?, 0, NULL)",
                       (fa_id, miembro["id"], rol))

    for productora in datos.get("production_companies", []):
        bd.execute("INSERT OR REPLACE INTO productoras VALUES (?, ?, ?, ?)",
                   (productora["id"], productora.get("name"), productora.get("logo_path"),
                    productora.get("origin_country")))
        bd.execute("INSERT OR IGNORE INTO pelicula_productora VALUES (?, ?)",
                   (fa_id, productora["id"]))


def main():
    token = leer_token()
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)
    sesion = requests.Session()
    sesion.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    hoy = date.today().isoformat()

    pendientes = bd.execute("""
        SELECT fa_id, tmdb_id, tipo FROM tmdb
        WHERE tmdb_id IS NOT NULL AND titulo_original IS NOT NULL
          AND fa_id NOT IN (SELECT fa_id FROM creditos_hechos)
    """).fetchall()
    print(f"Películas y series por completar: {len(pendientes)}")

    for i, (fa_id, tmdb_id, tipo) in enumerate(pendientes, 1):
        ruta = f"/tv/{tmdb_id}" if tipo == "serie" else f"/movie/{tmdb_id}"
        r = pedir(sesion, ruta, language="es-ES", append_to_response="credits")
        if r.status_code == 401:
            raise SystemExit("TMDb rechaza el token: revisa el archivo .env")
        if r.status_code == 200:
            guardar(bd, fa_id, r.json())
        bd.execute("INSERT OR REPLACE INTO creditos_hechos VALUES (?, ?)", (fa_id, hoy))
        bd.commit()           # cada una por separado: nunca bloquear la base de datos
        if i % 200 == 0:
            print(f"  {i}/{len(pendientes)}")
        time.sleep(0.03)
    bd.commit()

    personas = bd.execute("SELECT COUNT(*) FROM personas").fetchone()[0]
    productoras = bd.execute("SELECT COUNT(*) FROM productoras").fetchone()[0]
    print(f"\nPersonas: {personas}; productoras: {productoras}")

    print("\nTus directores más vistos:")
    for nombre, vistas, media in bd.execute("""
        SELECT p.nombre, COUNT(*), ROUND(AVG(v.nota), 1)
        FROM creditos c JOIN personas p ON p.id = c.persona_id
        JOIN votos v ON v.pelicula_id = c.fa_id AND v.usuario_id = ?
        WHERE c.rol = 'Dirección'
        GROUP BY p.id ORDER BY COUNT(*) DESC LIMIT 10
    """, (config.mi_usuario(),)):
        print(f"  {vistas:>3}  {nombre} (tu media: {media})")
    bd.close()


if __name__ == "__main__":
    main()
