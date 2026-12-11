"""
Estrenos recientes en España (cines y plataformas), sacados de TMDb.

Guarda en la tabla «estrenos» las películas estrenadas en los últimos meses, con lo que
hace falta para valorarlas con tu perfil (géneros, palabras clave, dirección, reparto y
equipo) y dónde verlas. La sección Sugerencias de la ventana elige de aquí las que
probablemente te gusten. No usa FilmAffinity: solo TMDb.

Uso:
    python estrenos.py          -> renueva la lista (el gestor lo lanza una vez por semana)
"""
import json
import sqlite3
import time
from datetime import date, timedelta

import requests

import config
from completar_creditos import rol_de
from completar_tmdb import MODALIDADES, leer_token, pedir
from descargar_votos import RUTA_BD

DIAS = 150                  # estrenos de los últimos cinco meses
PAGINAS = 6                 # 20 películas por página, de la más a la menos popular
VOTOS_MINIMOS = 15          # en TMDb, para descartar lo que nadie ha visto
ROLES_RASGO = ("Guion", "Obra original", "Música", "Fotografía")   # los de recomendador.py

ESQUEMA = """
CREATE TABLE IF NOT EXISTS estrenos (
    tmdb_id INTEGER PRIMARY KEY, titulo TEXT, titulo_original TEXT, fecha TEXT,
    sinopsis TEXT, nota_tmdb REAL, votos_tmdb INTEGER, popularidad REAL, poster TEXT,
    generos TEXT, directores TEXT, rasgos TEXT, plataformas TEXT, en_cines INTEGER,
    actualizado TEXT
);
"""


def rasgos_de(d):
    """Los mismos rasgos que usa el recomendador para tus películas."""
    rasgos = {f"genero:{g['name']}" for g in d.get("genres", [])}
    rasgos |= {f"palabra:{p['name']}" for p in (d.get("keywords") or {}).get("keywords", [])}
    creditos = d.get("credits") or {}
    directores = []
    for miembro in creditos.get("crew", []):
        rol = rol_de(miembro)
        if rol == "Dirección":
            directores.append(miembro["name"])
            rasgos.add(f"director:{miembro['name']}")
        elif rol in ROLES_RASGO:
            rasgos.add(f"persona:{miembro['id']}")
    for actor in creditos.get("cast", [])[:3]:
        rasgos.add(f"persona:{actor['id']}")
    if d.get("release_date"):
        rasgos.add(f"decada:{int(d['release_date'][:4]) // 10 * 10}")
    return sorted(rasgos), directores


def main():
    token = leer_token()
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(ESQUEMA)
    sesion = requests.Session()
    sesion.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    hoy = date.today()
    desde = (hoy - timedelta(days=DIAS)).isoformat()

    # Estrenadas en España (en cines, digital o televisión) en los últimos meses
    vistas = {}
    for pagina in range(1, PAGINAS + 1):
        r = pedir(sesion, "/discover/movie", language="es-ES", region="ES",
                  sort_by="popularity.desc", page=pagina, with_release_type="2|3|4|6",
                  **{"release_date.gte": desde, "release_date.lte": hoy.isoformat(),
                     "vote_count.gte": VOTOS_MINIMOS})
        if r.status_code == 401:
            raise SystemExit("TMDb rechaza el token: revisa la clave en Ajustes")
        if r.status_code != 200:
            print(f"  TMDb responde {r.status_code}; me quedo con lo que tengo.")
            break
        datos = r.json()
        for p in datos.get("results", []):
            vistas.setdefault(p["id"], p)
        if pagina >= datos.get("total_pages", 1):
            break
    print(f"Estrenos de los últimos {DIAS // 30} meses: {len(vistas)}")

    extras = "keywords,credits,watch/providers,release_dates"
    guardadas = 0
    for i, tmdb_id in enumerate(vistas, 1):
        r = pedir(sesion, f"/movie/{tmdb_id}", language="es-ES", append_to_response=extras)
        if r.status_code != 200:
            continue
        d = r.json()
        rasgos, directores = rasgos_de(d)
        espana = (d.get("watch/providers") or {}).get("results", {}).get("ES", {})
        plataformas = [p["provider_name"] for p in espana.get("flatrate", [])]
        if not plataformas:
            plataformas = [f"{p['provider_name']} ({MODALIDADES['rent'].lower()})"
                           for p in espana.get("rent", [])[:2]]
        # ¿Sigue en cines? Estreno en cines en España hace menos de 7 semanas
        en_cines = 0
        for pais in (d.get("release_dates") or {}).get("results", []):
            if pais.get("iso_3166_1") != "ES":
                continue
            for fecha in pais.get("release_dates", []):
                if fecha.get("type") in (2, 3) and fecha.get("release_date"):
                    dia = date.fromisoformat(fecha["release_date"][:10])
                    if hoy - timedelta(days=49) <= dia <= hoy:
                        en_cines = 1
        bd.execute("INSERT OR REPLACE INTO estrenos VALUES "
                   "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                       tmdb_id, d.get("title"), d.get("original_title"),
                       vistas[tmdb_id].get("release_date") or d.get("release_date"),
                       d.get("overview"), d.get("vote_average"), d.get("vote_count"),
                       d.get("popularity"), d.get("poster_path"),
                       ", ".join(g["name"] for g in d.get("genres", [])),
                       ", ".join(directores), json.dumps(rasgos, ensure_ascii=False),
                       json.dumps(plataformas, ensure_ascii=False), en_cines,
                       hoy.isoformat()))
        guardadas += 1
        bd.commit()           # cada una por separado: nunca bloquear la base de datos
        if i % 20 == 0:
            print(f"  {i}/{len(vistas)}")
        time.sleep(0.05)
    # Fuera lo que ya no es reciente
    bd.execute("DELETE FROM estrenos WHERE fecha < ?", (desde,))
    bd.commit()
    bd.close()
    print(f"Estrenos guardados: {guardadas}")


if __name__ == "__main__":
    config.usuario_o_salir()
    main()
