"""
Recomendador, versión 0.2 (en la consola).

Uso:
    python recomendador.py          -> tus 20 mejores recomendaciones
    python recomendador.py 1990     -> solo películas anteriores a 1990
"""
import math
import sqlite3
import sys
from collections import defaultdict
from datetime import date

from descargar_votos import RUTA_BD

MI_USUARIO = 822686
CUANTAS = 20

# --- Ajustes a tu gusto ---
ANEJO_HASTA = 1990            # extra para el cine anterior a este año...
BONUS_ANEJO = 0.3
RECIENTE_DESDE = 2010         # ...y una pequeña penalización para lo posterior a este
PENALIZACION_RECIENTE = 0.2
NOTA_MINIMA = 5.8             # en escala FilmAffinity
AJUSTE_TMDB = 0.7             # TMDb suele puntuar algo más alto que FilmAffinity
PESO_APOYOS = 0.6             # peso de "te gustó X y se parece"
TIPOS_EXCLUIDOS = {"Interactivo", "Videoclip", "Cortometraje", "Corto"}

# --- Cómo aprende tu perfil ---
MINIMO_PELICULAS = 3          # un rasgo necesita al menos 3 películas tuyas
SUAVIZADO = 2.5               # prudencia antes de fiarse de un rasgo
VIDA_MEDIA = 10               # años: un voto de hace 10 años pesa la mitad


def cargar_rasgos(bd):
    """Para cada película, el conjunto de sus rasgos: 'palabra:neo-noir', 'tema:150356'..."""
    rasgos = defaultdict(set)
    for pid, palabra in bd.execute("SELECT fa_id, palabra FROM tmdb_palabras"):
        rasgos[pid].add(f"palabra:{palabra}")
    for pid, generos in bd.execute("SELECT fa_id, generos FROM tmdb WHERE generos <> ''"):
        for g in generos.split(", "):
            rasgos[pid].add(f"genero:{g}")
    for pid, etiqueta in bd.execute(
            "SELECT pelicula_id, etiqueta_id FROM pelicula_etiqueta "
            "WHERE etiqueta_id NOT LIKE 'genero:%'"):
        rasgos[pid].add(etiqueta)
    for pid, directores, pais, anio in bd.execute(
            "SELECT id, directores, pais, anio FROM peliculas"):
        for d in (directores or "").split(", "):
            if d:
                rasgos[pid].add(f"director:{d}")
        if pais:
            rasgos[pid].add(f"pais:{pais}")
        if anio:
            rasgos[pid].add(f"decada:{anio // 10 * 10}")
    # Década también para las que solo conocemos por TMDb
    for pid, fecha in bd.execute(
            "SELECT fa_id, fecha FROM tmdb WHERE fecha IS NOT NULL AND fecha <> ''"):
        rasgos[pid].add(f"decada:{int(fecha[:4]) // 10 * 10}")
    return rasgos


def nombre_rasgo(rasgo, nombres_etiquetas):
    tipo, valor = rasgo.split(":", 1)
    if tipo in ("tema", "grupo"):
        return nombres_etiquetas.get(rasgo, rasgo)
    if tipo == "decada":
        return f"los años {valor[-2:]}" if int(valor) < 2000 else f"los {valor}"
    if tipo == "pais":
        return f"cine de {valor}"
    return valor


def calcular_perfil(votos, rasgos):
    hoy = date.today()
    media = sum(n for n, _ in votos.values()) / len(votos)
    suma, pesos, cuenta = defaultdict(float), defaultdict(float), defaultdict(int)

    for pid, (nota, fecha) in votos.items():
        anos = (hoy - date.fromisoformat(fecha)).days / 365.25 if fecha else VIDA_MEDIA
        peso = 0.5 ** (anos / VIDA_MEDIA)
        for r in rasgos.get(pid, ()):
            suma[r] += peso * (nota - media)
            pesos[r] += peso
            cuenta[r] += 1

    afinidad = {r: suma[r] / (pesos[r] + SUAVIZADO)
                for r in suma if cuenta[r] >= MINIMO_PELICULAS}
    return media, afinidad


def calcular_apoyos(bd, votos, media):
    """Cuánto 'recomiendan' tus favoritas cada candidata (TMDb y similares de FilmAffinity)."""
    a_fa_peli = dict(bd.execute(
        "SELECT tmdb_pelicula, fa_id FROM correspondencias WHERE tmdb_pelicula IS NOT NULL"))
    a_fa_serie = dict(bd.execute(
        "SELECT tmdb_serie, fa_id FROM correspondencias WHERE tmdb_serie IS NOT NULL"))
    apoyos, mejor_motivo, titulos = defaultdict(float), {}, {}

    def apuntar(candidata, valor, origen):
        apoyos[candidata] += valor
        if valor > mejor_motivo.get(candidata, (0, None))[0]:
            mejor_motivo[candidata] = (valor, origen)

    for pid, tmdb_id, tipo, titulo, posicion in bd.execute(
            "SELECT fa_id, tmdb_id, tipo, titulo, posicion FROM tmdb_recomendadas"):
        if pid in votos and votos[pid][0] > media:
            destino = (a_fa_peli if tipo == "pelicula" else a_fa_serie).get(tmdb_id)
            if destino:
                apuntar(destino, (votos[pid][0] - media) / math.sqrt(posicion), pid)
                titulos.setdefault(destino, titulo)

    for pid, similar, similitud in bd.execute(
            "SELECT pelicula_id, similar_id, similitud FROM similares"):
        if pid in votos and votos[pid][0] > media:
            apuntar(similar, (votos[pid][0] - media) * (similitud or 50) / 100, pid)

    return apoyos, mejor_motivo, titulos


def main():
    antes_de = int(sys.argv[1]) if len(sys.argv) > 1 else None
    bd = sqlite3.connect(RUTA_BD)

    votos = {pid: (nota, fecha) for pid, nota, fecha in bd.execute(
        "SELECT pelicula_id, nota, fecha FROM votos WHERE usuario_id = ?", (MI_USUARIO,))}
    rasgos = cargar_rasgos(bd)
    nombres_etiquetas = dict(bd.execute("SELECT id, nombre FROM etiquetas"))
    media, afinidad = calcular_perfil(votos, rasgos)
    apoyos, mejor_motivo, titulos_tmdb = calcular_apoyos(bd, votos, media)

    fichas = {fila[0]: fila[1:] for fila in bd.execute(
        "SELECT id, titulo, anio, pais, tipo, nota_media, num_votos FROM peliculas")}
    datos_tmdb = {fila[0]: fila[1:] for fila in bd.execute(
        "SELECT fa_id, fecha, nota_tmdb, votos_tmdb FROM tmdb")}

    candidatas = (set(fichas) | set(apoyos)) - set(votos)
    resultados = []
    for c in candidatas:
        titulo, anio, pais, tipo, nota_fa, votos_fa = fichas.get(c, (None,) * 6)
        titulo = titulo or titulos_tmdb.get(c)
        fecha_t, nota_t, votos_t = datos_tmdb.get(c, (None, None, None))
        if not anio and fecha_t:
            anio = int(fecha_t[:4])
        if tipo in TIPOS_EXCLUIDOS or not titulo:
            continue
        if antes_de and (not anio or anio >= antes_de):
            continue

        # Nota de referencia: la de FilmAffinity si la hay; si no, la de TMDb rebajada
        if nota_fa:
            nota_ref, fuente = nota_fa, "FA"
        elif nota_t and votos_t and votos_t >= 50:
            nota_ref, fuente = nota_t - AJUSTE_TMDB, "TMDb"
        else:
            continue
        if nota_ref < NOTA_MINIMA:
            continue

        propios = rasgos.get(c, set())
        aportes = sorted(((afinidad[r], r) for r in propios if r in afinidad), reverse=True)
        apoyo = apoyos.get(c, 0)
        if not aportes and not apoyo:
            continue

        contenido = sum(a for a, _ in aportes) / math.sqrt(len(propios)) if propios else 0
        calidad = 0.4 * (nota_ref - 6.0)
        joya = nota_ref >= 6.5 and (
            (fuente == "FA" and votos_fa and votos_fa < 2000) or
            (fuente == "TMDb" and votos_t < 300))
        if anio and anio < ANEJO_HASTA:
            epoca = BONUS_ANEJO
        elif anio and anio >= RECIENTE_DESDE:
            epoca = -PENALIZACION_RECIENTE
        else:
            epoca = 0
        puntos = (contenido + PESO_APOYOS * math.log1p(apoyo) + calidad
                  + (0.3 if joya else 0) + epoca)

        razones = [nombre_rasgo(r, nombres_etiquetas) for a, r in aportes[:3] if a > 0]
        if c in mejor_motivo:
            origen = mejor_motivo[c][1]
            razones.append(f"porque te gustó {fichas.get(origen, ('?',))[0]}")
        if joya:
            razones.append("joya poco conocida")

        if fuente == "FA":
            nota_txt = f"FA {nota_fa:.1f}".replace(".", ",")
            nota_txt += f" ({votos_fa:,} votos)".replace(",", ".") if votos_fa else ""
        else:
            nota_txt = f"TMDb {nota_t:.1f}".replace(".", ",") + f" ({votos_t} votos)"
        resultados.append((puntos, c, titulo, anio, pais, nota_txt, razones))

    resultados.sort(reverse=True)
    filtro = f" anteriores a {antes_de}" if antes_de else ""
    print(f"Tus {CUANTAS} recomendaciones{filtro} (tu nota media: {media:.1f})\n")

    for i, (puntos, c, titulo, anio, pais, nota_txt, razones) in enumerate(
            resultados[:CUANTAS], 1):
        datos = ", ".join(str(x) for x in (anio, pais) if x)
        print(f"{i:>2}. {titulo} ({datos}) - {nota_txt}")
        if razones:
            print(f"    Por: {'; '.join(razones)}")
        plataformas = [p for (p,) in bd.execute(
            "SELECT plataforma FROM tmdb_plataformas "
            "WHERE fa_id = ? AND modalidad = 'Suscripción'", (c,))]
        if plataformas:
            print(f"    Ver en: {', '.join(plataformas[:3])}")
        print()

    bd.close()


if __name__ == "__main__":
    main()