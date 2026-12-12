"""
Cine Joyas: «Te recordará a…». Películas que se parecen en todo, no solo en el género:

  - Historia y temas: palabras clave de TMDb y temas y grupos de FilmAffinity en común,
    pesados por lo raros que son (compartir «insomnio» dice más que compartir «amistad»).
  - Forma de contar: narrador poco fiable, voz en off, giro final, estructura no lineal,
    flashbacks, cuarta pared, doble identidad, metraje encontrado, bucle temporal...
    (sale de las mismas palabras clave y temas).
  - Estética: la huella visual y de estilo de estilo.py (luz, color, rasgos de estilo).
  - Autoría: el mismo equipo (dirección, guion, fotografía, montaje, música...).

similitud = 0,35 historia + 0,25 forma de contar + 0,20 estética + 0,20 autoría, y cada
propuesta trae el porqué desglosado. Todo sale de la base de datos: no pide nada a
internet.

Uso en la consola:
    python recordar.py "El club de la lucha"
"""
import math
import sqlite3
import sys
from collections import defaultdict

import estilo
import recomendador as R

PESOS = {"historia": 0.35, "narrativa": 0.25, "estetica": 0.20, "autoria": 0.20}
MAX_FRECUENCIA = 400        # palabras o temas en más películas que esto no distinguen
TIPOS_FUERA = ("Serie de TV", "Miniserie de TV", "Episodio", "Videojuego", "Videoclip",
               "Interactivo")
POR_DIRECTOR = 2

# Forma de contar: palabra clave de TMDb (o nombre de tema de FA) -> cómo se dice
NARRATIVA = {
    "unreliable narrator": "narrador poco fiable",
    "narration": "voz en off", "voice-over": "voz en off", "voice over": "voz en off",
    "twist ending": "giro final", "plot twist": "giro final",
    "surprise ending": "giro final",
    "nonlinear timeline": "estructura no lineal", "non-linear narrative":
        "estructura no lineal", "reverse chronology": "contada al revés",
    "flashback": "en flashbacks", "flash forward": "en flashbacks",
    "breaking the fourth wall": "rompe la cuarta pared",
    "split personality": "doble identidad", "dual identity": "doble identidad",
    "dissociative identity disorder": "doble identidad", "alter ego": "doble identidad",
    "multiple storylines": "historias cruzadas", "multiple perspectives":
        "varios puntos de vista", "rashomon effect": "varios puntos de vista",
    "found footage": "metraje encontrado", "metraje encontrado": "metraje encontrado",
    "time loop": "bucle temporal", "bucles temporales": "bucle temporal",
    "anthology": "en episodios", "story within the story": "historia dentro de la historia",
    "metafiction": "metaficción", "meta": "metaficción",
    "amnesia": "memoria rota", "hallucination": "alucinaciones",
    "imaginary friend": "lo imaginado", "dream": "onírica", "surrealism": "onírica",
    "surrealismo": "onírica",
    "dark comedy": "humor negro", "comedia negra": "humor negro",
    "satire": "sátira", "sátira": "sátira",
    "nihilism": "nihilista", "existentialism": "existencialista",
    "psychological thriller": "thriller psicológico", "thriller psicológico":
        "thriller psicológico",
}


TONOS = {"humor negro", "sátira", "nihilista", "existencialista", "thriller psicológico"}


def _cargar(rec):
    if getattr(rec, "_recordar", None) is not None:
        return rec._recordar
    bd = sqlite3.connect(R.RUTA_BD)
    historia = defaultdict(set)        # pid -> {clave}
    narrativa = defaultdict(set)       # pid -> {etiqueta de forma de contar}
    nombres = {}
    for pid, palabra in bd.execute("SELECT fa_id, palabra FROM tmdb_palabras"):
        if palabra in NARRATIVA:
            narrativa[pid].add(NARRATIVA[palabra])
            continue                    # cuenta en la forma de contar, no en la historia
        clave = "p:" + palabra
        historia[pid].add(clave)
        nombres[clave] = R.TRADUCCIONES.get(palabra, palabra)
    for pid, eid, nombre, tipo in bd.execute(
            "SELECT p.pelicula_id, e.id, e.nombre, e.tipo FROM pelicula_etiqueta p "
            "JOIN etiquetas e ON e.id = p.etiqueta_id WHERE e.tipo IN ('tema', 'grupo')"):
        bajo = (nombre or "").lower()
        if bajo in NARRATIVA:
            narrativa[pid].add(NARRATIVA[bajo])
            continue
        if bajo.startswith(("cortometraje", "mediometraje", "película de culto")):
            continue
        historia[pid].add("e:" + eid)
        nombres["e:" + eid] = nombre
    bd.close()
    frec = defaultdict(int)
    for claves in historia.values():
        for c in claves:
            frec[c] += 1
    total = max(1, len(historia))
    idf = {c: math.log(total / n) for c, n in frec.items() if 2 <= n <= MAX_FRECUENCIA}
    for pid in list(historia):
        historia[pid] = {c for c in historia[pid] if c in idf}
    obras = defaultdict(set)
    for pid, claves in historia.items():
        for c in claves:
            obras[c].add(pid)
    nfrec = defaultdict(int)
    for etiquetas in narrativa.values():
        for e in etiquetas:
            nfrec[e] += 1
    nidf = {e: math.log(total / n) for e, n in nfrec.items()}
    norma = {pid: math.sqrt(sum(idf[c] ** 2 for c in claves)) or 1
             for pid, claves in historia.items()}
    rec._recordar = {"historia": historia, "narrativa": narrativa, "nombres": nombres,
                     "idf": idf, "obras": obras, "nidf": nidf, "norma": norma}
    return rec._recordar


def _es_pelicula(rec, pid):
    f = rec.fichas.get(pid)
    return bool(f) and bool(f[1]) and f[3] not in TIPOS_FUERA and "episodio" not in (f[0] or "").lower()


def similitud(rec, a, b, detalle=False):
    c = _cargar(rec)
    d = estilo._datos(rec)
    ha, hb = c["historia"].get(a, set()), c["historia"].get(b, set())
    comunes_h = ha & hb
    s_hist = (min(1.0, 2.2 * sum(c["idf"][x] ** 2 for x in comunes_h)
                  / (c["norma"][a] * c["norma"][b])) if comunes_h else 0.0)
    na, nb = c["narrativa"].get(a, set()), c["narrativa"].get(b, set())
    comunes_n = na & nb
    s_narr = (sum(c["nidf"][x] for x in comunes_n) /
              math.sqrt(sum(c["nidf"][x] for x in na) * sum(c["nidf"][x] for x in nb))
              if comunes_n else 0.0)
    s_aut, gente = (estilo._sim_autoria(d, a, b) if a in d["pelis"] and b in d["pelis"]
                    else (0.0, []))
    s_est = estilo.similitud(d, a, b) if a in d["pelis"] and b in d["pelis"] else 0.0
    # Un poco de peso a lo buena que es (nota de FilmAffinity): ante dos igual de
    # parecidas, mejor la que merece la pena
    nota = rec.fichas.get(b, (None,) * 7)[4] or 6
    calidad = max(0.8, min(1.15, 0.8 + 0.07 * (nota - 5)))
    sim = calidad * (PESOS["historia"] * s_hist + PESOS["narrativa"] * s_narr
           + PESOS["estetica"] * min(1.0, s_est * 1.6) + PESOS["autoria"] * s_aut)
    if not detalle:
        return sim
    return sim, {"historia": (s_hist, sorted(comunes_h, key=lambda x: -c["idf"][x])),
                 "narrativa": (s_narr, sorted(comunes_n, key=lambda x: -c["nidf"][x])),
                 "estetica": s_est, "autoria": (s_aut, gente)}


def _porque(rec, partes):
    c = _cargar(rec)
    d = estilo._datos(rec)
    trozos = []
    s_n, narr = partes["narrativa"]
    forma = [x for x in narr if x not in TONOS]
    tono = [x for x in narr if x in TONOS]
    if forma:
        trozos.append("misma forma de contar: " + ", ".join(forma[:3]))
    if tono:
        trozos.append("mismo tono: " + ", ".join(tono[:2]))
    s_h, hist = partes["historia"]
    if hist:
        trozos.append("historia: " + ", ".join(c["nombres"][x] for x in hist[:3]))
    s_a, gente = partes["autoria"]
    if gente:
        papel, persona = gente[0]
        trozos.append(f"{estilo.NOMBRE_PAPEL[papel]}: {d['nombres'].get(persona, persona)}")
    if partes["estetica"] >= 0.35:
        trozos.append("estética parecida")
    return " · ".join(trozos)


def te_recordara(rec, pid, cuantas=10, sin_vistas=False):
    """[(sim, otra, porqué, partes)] de más a menos parecida."""
    c = _cargar(rec)
    d = estilo._datos(rec)
    cand = set()
    for x in c["historia"].get(pid, ()):
        cand |= c["obras"][x]
    if pid in d["pelis"]:
        cand |= estilo._candidatas(d, pid)
    cand.discard(pid)
    puntuadas = []
    for otra in cand:
        if not _es_pelicula(rec, otra) or (sin_vistas and otra in rec.votos):
            continue
        puntuadas.append((similitud(rec, pid, otra), otra))
    puntuadas.sort(reverse=True)
    mis_dir = set((rec.fichas.get(pid, (None,) * 7)[6] or "").split(", "))
    salida, por_director = [], defaultdict(int)
    for s, otra in puntuadas:
        dirs = [x for x in (rec.fichas[otra][6] or "").split(", ") if x]
        if any(por_director[x] >= POR_DIRECTOR for x in dirs):
            continue
        for x in dirs:
            por_director[x] += 1
        _, partes = similitud(rec, pid, otra, detalle=True)
        salida.append((s, otra, _porque(rec, partes), partes))
        if len(salida) == cuantas:
            break
    return salida


if __name__ == "__main__":
    import time
    rec = R.Recomendador()
    titulo = " ".join(sys.argv[1:]) or "El club de la lucha"
    pid = next(p for p, f in rec.fichas.items() if f[0] == titulo)
    t = time.time()
    resultado = te_recordara(rec, pid, 10)
    print(f"Te recordará a… ({time.time() - t:.1f} s)")
    for i, (s, otra, porque, _) in enumerate(resultado, 1):
        f = rec.fichas[otra]
        print(f"{i}. {f[0]} ({f[1]}, {f[6]}) {s:.2f}  {porque}")
