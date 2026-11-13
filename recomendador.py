"""
Recomendador, versión 0.7.

Ahora separa el cálculo de la presentación: la función recomendar() devuelve los datos
y la consola (o la ventana) decide cómo mostrarlos.

Uso en la consola:
    python recomendador.py                   -> tus 20 mejores películas
    python recomendador.py 1990              -> solo anteriores a 1990
    python recomendador.py joyas             -> solo películas poco conocidas
    python recomendador.py series            -> series (incluidas las documentales)
    python recomendador.py documentales      -> documentales
    python recomendador.py volver            -> solo propuestas para volver a ver
    python recomendador.py almas             -> cuánto coincide contigo cada alma gemela
Se pueden combinar:  python recomendador.py documentales joyas 1990
"""
import csv
import math
import random
import sqlite3
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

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
PESO_ALMAS = 0.8              # peso de lo que adoran tus almas gemelas afines
MOTIVO_MINIMO = 1.2           # solo se menciona "porque te gustó X" si el vínculo es fuerte
JOYA_MAX_VOTOS_FA = 5000      # en modo joyas, máximo de votos en FilmAffinity...
JOYA_MAX_VOTOS_TMDB = 500     # ...o en TMDb, si no tenemos la de FilmAffinity
TIPOS_EXCLUIDOS = {"Interactivo", "Videoclip", "Cortometraje", "Corto", "Episodio"}
MAX_POR_ALMA = 4              # recomendaciones como mucho por alma gemela cuando es la única que la avala
REENCUENTRO_ANOS = 10         # años desde que votaste con 8 o más
SEGUNDA_OPORTUNIDAD_ANOS = 8  # años desde que votaste con 6 o menos

# --- Cómo aprende tu perfil ---
MINIMO_PELICULAS = 3          # un rasgo necesita al menos 3 películas tuyas
SUAVIZADO = 2.5               # prudencia antes de fiarse de un rasgo
VIDA_MEDIA = 10               # años: un voto de hace 10 años pesa la mitad

# --- Almas gemelas ---
ALMAS_NOTA_FAN = 8            # a partir de qué nota consideramos que una película le encanta
ALMAS_MINIMO_COMUNES = 5      # películas en común necesarias para fiarse de su afinidad

POSTER_TMDB = "https://image.tmdb.org/t/p/w342"
MODOS = ("joyas", "volver", "almas", "series", "documentales")


def opciones_vacias():
    opciones = {modo: False for modo in MODOS}
    opciones["antes_de"] = None
    return opciones


def leer_argumentos():
    opciones = opciones_vacias()
    for a in sys.argv[1:]:
        a = a.lower()
        if a.isdigit():
            opciones["antes_de"] = int(a)
        elif a in MODOS:
            opciones[a] = True
    return opciones


def cargar_traducciones():
    """Traducciones al castellano de las palabras clave de TMDb (traducciones.csv)."""
    ruta = Path("traducciones.csv")
    if not ruta.exists():
        return {}
    with ruta.open(encoding="utf-8") as f:
        return {fila[0]: fila[1] for fila in csv.reader(f, delimiter=";")
                if len(fila) >= 2 and fila[1].strip()}


TRADUCCIONES = cargar_traducciones()


def nota_es(valor):
    return f"{valor:.1f}".replace(".", ",")


# ---------------------------------------------------------------------------
# Cálculos
# ---------------------------------------------------------------------------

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
    for pid, fecha in bd.execute(
            "SELECT fa_id, fecha FROM tmdb WHERE fecha IS NOT NULL AND fecha <> ''"):
        rasgos[pid].add(f"decada:{int(fecha[:4]) // 10 * 10}")
    return rasgos


def nombre_rasgo(rasgo, nombres_etiquetas):
    tipo, valor = rasgo.split(":", 1)
    if tipo == "palabra":
        return TRADUCCIONES.get(valor, valor)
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


def calcular_almas(bd, votos, media):
    """Cuánto coincide contigo cada alma gemela y qué películas que no has visto adoran."""
    bd.execute("CREATE TABLE IF NOT EXISTS almas "
               "(usuario_id INTEGER PRIMARY KEY, nombre TEXT, actualizada TEXT)")
    nombres = dict(bd.execute("SELECT usuario_id, nombre FROM almas"))

    sus_votos = defaultdict(dict)
    for uid, pid, nota in bd.execute(
            "SELECT usuario_id, pelicula_id, nota FROM votos WHERE usuario_id <> ?",
            (MI_USUARIO,)):
        sus_votos[uid][pid] = nota

    afinidad, comunes, tu_media_en_sus_favoritas = {}, {}, {}
    for uid, sus in sus_votos.items():
        tus_notas = [votos[p][0] for p, n in sus.items() if n >= ALMAS_NOTA_FAN and p in votos]
        comunes[uid] = len(tus_notas)
        if tus_notas:
            tu_media_en_sus_favoritas[uid] = sum(tus_notas) / len(tus_notas)
        if len(tus_notas) >= ALMAS_MINIMO_COMUNES:
            afinidad[uid] = sum(n - media for n in tus_notas) / (len(tus_notas) + 5)

    apoyo, fans = defaultdict(float), defaultdict(list)
    for uid, sus in sus_votos.items():
        peso = afinidad.get(uid, 0)
        if peso <= 0:
            continue
        for pid, nota in sus.items():
            if nota >= ALMAS_NOTA_FAN and pid not in votos:
                apoyo[pid] += peso * (nota - 7)
                fans[pid].append((nota, peso, uid))

    return {"afinidad": afinidad, "comunes": comunes, "nombres": nombres,
            "tu_media": tu_media_en_sus_favoritas, "apoyo": apoyo, "fans": fans}


def nombre_alma(almas, uid):
    return almas["nombres"].get(uid) or f"tu alma gemela {uid}"


class Recomendador:
    """Carga los datos una vez y responde rápido a distintas peticiones (útil para la ventana)."""

    def __init__(self, ruta=RUTA_BD):
        self.bd = sqlite3.connect(ruta, check_same_thread=False)
        bd = self.bd
        bd.execute("CREATE TABLE IF NOT EXISTS marcas "
                   "(pelicula_id INTEGER PRIMARY KEY, marca TEXT, fecha TEXT)")
        self.votos = {pid: (nota, fecha) for pid, nota, fecha in bd.execute(
            "SELECT pelicula_id, nota, fecha FROM votos WHERE usuario_id = ?", (MI_USUARIO,))}
        self.rasgos = cargar_rasgos(bd)
        self.nombres_etiquetas = dict(bd.execute("SELECT id, nombre FROM etiquetas"))
        self.media, self.afinidad = calcular_perfil(self.votos, self.rasgos)
        self.almas = calcular_almas(bd, self.votos, self.media)
        self.apoyos, self.mejor_motivo, self.titulos_tmdb = calcular_apoyos(
            bd, self.votos, self.media)
        self.fichas = {fila[0]: fila[1:] for fila in bd.execute(
            "SELECT id, titulo, anio, pais, tipo, nota_media, num_votos, directores "
            "FROM peliculas")}
        self.datos_tmdb = {fila[0]: fila[1:] for fila in bd.execute(
            "SELECT fa_id, fecha, nota_tmdb, votos_tmdb, tipo, generos, poster, sinopsis "
            "FROM tmdb")}

    def marcadas(self):
        return {pid for (pid,) in self.bd.execute("SELECT pelicula_id FROM marcas")}

    def marcar(self, pid, marca):
        """marca: 'vista' o 'descartar'."""
        self.bd.execute("INSERT OR REPLACE INTO marcas VALUES (?, ?, ?)",
                        (pid, marca, date.today().isoformat()))
        self.bd.commit()

    def plataformas(self, pid):
        return [p for (p,) in self.bd.execute(
            "SELECT plataforma FROM tmdb_plataformas "
            "WHERE fa_id = ? AND modalidad = 'Suscripción'", (pid,))]

    def poster(self, pid):
        datos = self.datos_tmdb.get(pid)
        return f"{POSTER_TMDB}{datos[5]}" if datos and datos[5] else None

    def recomendar(self, op, cuantas=CUANTAS):
        """Devuelve una lista de diccionarios con las recomendaciones."""
        almas = self.almas
        candidatas = ((set(self.fichas) | set(self.apoyos) | set(almas["apoyo"]))
                      - set(self.votos) - self.marcadas())
        resultados = []
        for c in candidatas:
            titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
                self.fichas.get(c, (None,) * 7)
            titulo = titulo or self.titulos_tmdb.get(c)
            fecha_t, nota_t, votos_t, tipo_t, generos_t, _, sinopsis = \
                self.datos_tmdb.get(c, (None,) * 7)
            if not anio and fecha_t:
                anio = int(fecha_t[:4])
            if tipo in TIPOS_EXCLUIDOS or not titulo:
                continue

            # Películas, series y documentales, cada uno en su lista
            es_serie = tipo_t == "serie" or "serie" in (tipo or "").lower()
            if es_serie != op["series"]:
                continue
            es_documental = tipo == "Documental" or "Documental" in (generos_t or "")
            if not es_serie and es_documental != op["documentales"]:
                continue
            if op["antes_de"] and (not anio or anio >= op["antes_de"]):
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

            muy_conocida = ((fuente == "FA" and votos_fa and votos_fa >= JOYA_MAX_VOTOS_FA) or
                            (fuente == "TMDb" and votos_t >= JOYA_MAX_VOTOS_TMDB))
            if op["joyas"] and muy_conocida:
                continue

            propios = self.rasgos.get(c, set())
            aportes = sorted(((self.afinidad[r], r) for r in propios if r in self.afinidad),
                             reverse=True)
            apoyo = self.apoyos.get(c, 0)
            apoyo_almas = almas["apoyo"].get(c, 0)
            if not aportes and not apoyo and not apoyo_almas:
                continue
            # Lo que solo conocemos por TMDb necesita un aval: un alma gemela o una favorita muy parecida
            if (fuente == "TMDb" and not apoyo_almas
                    and self.mejor_motivo.get(c, (0,))[0] < 2 * MOTIVO_MINIMO):
                continue

            contenido = sum(a for a, _ in aportes) / math.sqrt(len(propios)) if propios else 0
            calidad = 0.4 * (nota_ref - 6.0)
            joya = nota_ref >= 6.5 and not muy_conocida
            if anio and anio < ANEJO_HASTA:
                epoca = BONUS_ANEJO
            elif anio and anio >= RECIENTE_DESDE:
                epoca = -PENALIZACION_RECIENTE
            else:
                epoca = 0
            puntos = (contenido + PESO_APOYOS * math.log1p(apoyo)
                      + PESO_ALMAS * math.log1p(apoyo_almas)
                      + calidad + (0.3 if joya else 0) + epoca)

            # Explicación: almas gemelas primero, luego los rasgos, y el "porque te gustó" si es fuerte
            razones = []
            fans = sorted(almas["fans"].get(c, []), reverse=True)
            if len(fans) == 1:
                razones.append(f"{nombre_alma(almas, fans[0][2])} le da un {fans[0][0]}")
            elif fans:
                razones.append(f"{len(fans)} almas gemelas le dan {fans[-1][0]} o más")
            razones += [nombre_rasgo(r, self.nombres_etiquetas) for a, r in aportes[:3] if a > 0]
            if joya:
                razones.append("joya poco conocida")
            if c in self.mejor_motivo and self.mejor_motivo[c][0] >= MOTIVO_MINIMO:
                origen = self.mejor_motivo[c][1]
                razones.append(f"porque te gustó {self.fichas.get(origen, ('?',))[0]}")

            if fuente == "FA":
                nota_txt = f"FA {nota_es(nota_fa)}"
                nota_txt += f" ({votos_fa:,} votos)".replace(",", ".") if votos_fa else ""
            else:
                nota_txt = f"TMDb {nota_es(nota_t)} ({votos_t} votos)"

            resultados.append({
                "puntos": puntos, "id": c, "titulo": titulo, "anio": anio, "pais": pais,
                "nota_txt": nota_txt, "razones": razones, "sinopsis": sinopsis,
                "directores": [d for d in (directores or "").split(", ") if d],
                "solo_alma": fans[0][2] if len(fans) == 1 else None,
            })

        # Variedad: como mucho una por director, y un máximo por alma gemela cuando avala sola
        resultados.sort(key=lambda r: r["puntos"], reverse=True)
        elegidas, usados, por_alma = [], set(), defaultdict(int)
        for r in resultados:
            if set(r["directores"]) & usados:
                continue
            if r["solo_alma"] and por_alma[r["solo_alma"]] >= MAX_POR_ALMA:
                continue
            r["plataformas"] = self.plataformas(r["id"])
            r["poster"] = self.poster(r["id"])
            elegidas.append(r)
            usados |= set(r["directores"])
            if r["solo_alma"]:
                por_alma[r["solo_alma"]] += 1
            if len(elegidas) == cuantas:
                break
        return elegidas

    def volver_a_ver(self, cuantas=10):
        """Reencuentros con tus favoritas de hace años y segundas oportunidades."""
        hoy = date.today()
        reencuentros, segundas = [], []
        for pid, (nota, fecha) in self.votos.items():
            titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
                self.fichas.get(pid, (None,) * 7)
            propios = self.rasgos.get(pid, set())
            if not fecha or not titulo or tipo in TIPOS_EXCLUIDOS or not propios:
                continue
            anos = (hoy - date.fromisoformat(fecha)).days / 365.25
            encaje = sum(self.afinidad.get(r, 0) for r in propios) / math.sqrt(len(propios))

            if nota >= 8 and anos >= REENCUENTRO_ANOS:
                puntos = encaje + 0.3 * (nota - 8) + 0.05 * anos
                reencuentros.append((puntos, pid, titulo, anio, nota, fecha, nota_fa))
            elif (nota <= 6 and anos >= SEGUNDA_OPORTUNIDAD_ANOS
                  and nota_fa and nota_fa >= 7.0 and encaje > 0):
                puntos = encaje + 0.5 * (nota_fa - nota)
                segundas.append((puntos, pid, titulo, anio, nota, fecha, nota_fa))

        azar = random.Random(hoy.toordinal())   # cambia cada día, no cada vez que lo lanzas

        def elegir(lista, n):
            lista.sort(key=lambda x: x[0], reverse=True)
            mejores = lista[:max(n * 4, 8)]
            return azar.sample(mejores, min(n, len(mejores)))

        n_segundas = max(1, cuantas // 3)
        elegidas = [("reencuentro", x) for x in elegir(reencuentros, cuantas - n_segundas)]
        elegidas += [("segunda", x) for x in elegir(segundas, n_segundas)]

        lista = []
        for clase, (_, pid, titulo, anio, nota, fecha, nota_fa) in elegidas:
            cuando = int(fecha[:4])
            if clase == "reencuentro":
                motivo = (f"Le diste un {nota} en {cuando}, hace {hoy.year - cuando} años. "
                          f"¿Qué tal un reencuentro?")
            else:
                motivo = (f"Le diste un {nota} en {cuando}, pero FilmAffinity le da un "
                          f"{nota_es(nota_fa)} y encaja con tu gusto actual. "
                          f"¿Una segunda oportunidad?")
            lista.append({"id": pid, "titulo": titulo, "anio": anio, "clase": clase,
                          "motivo": motivo, "poster": self.poster(pid),
                          "plataformas": self.plataformas(pid)})
        return lista

    def ficha(self, pid):
        """Todo lo que sabemos de una película, para mostrar su ficha."""
        bd = self.bd
        titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
            self.fichas.get(pid, (None,) * 7)
        fecha_t, nota_t, votos_t, tipo_t, generos_t, _, sinopsis = \
            self.datos_tmdb.get(pid, (None,) * 7)
        fila = bd.execute("SELECT reparto FROM peliculas WHERE id = ?", (pid,)).fetchone()
        reparto = fila[0] if fila else None
        fila = bd.execute("SELECT titulo_original, duracion FROM tmdb WHERE fa_id = ?",
                          (pid,)).fetchone()
        titulo_original, duracion = fila if fila else (None, None)

        # Datos de la ficha de FilmAffinity, si la hemos descargado
        guion = musica = fotografia = None
        try:
            fila = bd.execute("SELECT titulo_original, duracion, guion, musica, fotografia, "
                              "sinopsis FROM fichas WHERE pelicula_id = ?", (pid,)).fetchone()
        except sqlite3.OperationalError:
            fila = None
        if fila:
            titulo_original = fila[0] or titulo_original
            duracion = fila[1] or duracion
            guion, musica, fotografia = fila[2], fila[3], fila[4]
            sinopsis = fila[5] or sinopsis

        # Géneros, temas y grupos de FilmAffinity; si no hay géneros, los de TMDb
        generos, temas, grupos = [], [], []
        for tipo_e, nombre in bd.execute(
                "SELECT e.tipo, e.nombre FROM pelicula_etiqueta pe "
                "JOIN etiquetas e ON e.id = pe.etiqueta_id WHERE pe.pelicula_id = ?", (pid,)):
            {"genero": generos, "tema": temas, "grupo": grupos}.get(tipo_e, temas).append(nombre)
        if not generos and generos_t:
            generos = generos_t.split(", ")
        palabras = [TRADUCCIONES.get(p, p) for (p,) in bd.execute(
            "SELECT palabra FROM tmdb_palabras WHERE fa_id = ?", (pid,))]

        # Tu relación con la película
        tu_nota, tu_fecha = self.votos.get(pid, (None, None))
        try:
            historial = bd.execute(
                "SELECT nota_anterior, fecha_anterior, nota_nueva, fecha_nueva "
                "FROM historial_votos WHERE usuario_id = ? AND pelicula_id = ? "
                "ORDER BY fecha_nueva", (MI_USUARIO, pid)).fetchall()
        except sqlite3.OperationalError:
            historial = []
        fila = bd.execute("SELECT marca FROM marcas WHERE pelicula_id = ?", (pid,)).fetchone()
        marca = fila[0] if fila else None

        almas = [{"nombre": nombre, "nota": nota} for nombre, nota in bd.execute(
            "SELECT COALESCE(a.nombre, 'usuario ' || v.usuario_id), v.nota "
            "FROM votos v LEFT JOIN almas a ON a.usuario_id = v.usuario_id "
            "WHERE v.pelicula_id = ? AND v.usuario_id <> ? ORDER BY v.nota DESC",
            (pid, MI_USUARIO))]

        donde = defaultdict(list)
        for modalidad, plataforma in bd.execute(
                "SELECT modalidad, plataforma FROM tmdb_plataformas WHERE fa_id = ?", (pid,)):
            donde[modalidad].append(plataforma)

        # Parecidas: las de FilmAffinity si las tenemos; si no, las que recomienda TMDb
        parecidas = [s for (s,) in bd.execute(
            "SELECT similar_id FROM similares WHERE pelicula_id = ? "
            "ORDER BY similitud DESC LIMIT 12", (pid,))]
        if not parecidas:
            parecidas = [c for (c,) in bd.execute(
                "SELECT c.fa_id FROM tmdb_recomendadas r JOIN correspondencias c "
                "ON (r.tipo = 'pelicula' AND c.tmdb_pelicula = r.tmdb_id) "
                "OR (r.tipo = 'serie' AND c.tmdb_serie = r.tmdb_id) "
                "WHERE r.fa_id = ? ORDER BY r.posicion LIMIT 12", (pid,))]
        parecidas = [{"id": s,
                      "titulo": self.fichas.get(s, (None,))[0] or self.titulos_tmdb.get(s),
                      "poster": self.poster(s),
                      "vista": s in self.votos}
                     for s in parecidas]
        parecidas = [p for p in parecidas if p["titulo"]]

        if not anio and fecha_t:
            anio = int(fecha_t[:4])
        return {
            "id": pid, "titulo": titulo or self.titulos_tmdb.get(pid) or f"Película {pid}",
            "titulo_original": titulo_original, "anio": anio, "pais": pais,
            "duracion": duracion, "tipo": tipo,
            "directores": directores, "guion": guion, "musica": musica,
            "fotografia": fotografia, "reparto": reparto, "sinopsis": sinopsis,
            "nota_fa": nota_fa, "votos_fa": votos_fa, "nota_tmdb": nota_t, "votos_tmdb": votos_t,
            "generos": generos, "temas": temas, "grupos": grupos, "palabras": palabras[:15],
            "tu_nota": tu_nota, "tu_fecha": tu_fecha, "historial": historial, "marca": marca,
            "almas": almas, "donde": dict(donde), "parecidas": parecidas,
            "poster": self.poster(pid),
            "url": f"https://www.filmaffinity.com/es/film{pid}.html",
        }

    def lista_almas(self):
        almas = self.almas
        orden = sorted(almas["comunes"], key=lambda u: almas["afinidad"].get(u, -99),
                       reverse=True)
        return [{"id": uid, "nombre": nombre_alma(almas, uid),
                 "afinidad": almas["afinidad"].get(uid),
                 "comunes": almas["comunes"][uid],
                 "tu_media": almas["tu_media"].get(uid)} for uid in orden]


# ---------------------------------------------------------------------------
# Consola
# ---------------------------------------------------------------------------

def imprimir_volver(lista):
    if not lista:
        return
    print("Para volver a ver\n")
    for v in lista:
        print(f"  * {v['titulo']} ({v['anio']})  [{v['id']}]")
        print(f"    {v['motivo']}")
        print()


def main():
    op = leer_argumentos()
    rec = Recomendador()

    if op["almas"]:
        print(f"Tus almas gemelas, de más a menos afín (tu nota media: {rec.media:.1f})\n")
        for a in rec.lista_almas():
            if a["afinidad"] is not None:
                print(f"  {a['afinidad']:+.2f}  {a['nombre']}: de sus favoritas has visto "
                      f"{a['comunes']}, y les das de media un {nota_es(a['tu_media'])}")
            else:
                print(f"     ?   {a['nombre']}: solo {a['comunes']} favoritas en común, "
                      f"aún no sé cuánto os parecéis")
        return

    if op["volver"]:
        imprimir_volver(rec.volver_a_ver(10))
        return

    filtros = [modo for modo in ("series", "documentales") if op[modo]]
    if op["joyas"]:
        filtros.append("joyas poco conocidas")
    if op["antes_de"]:
        filtros.append(f"anteriores a {op['antes_de']}")
    detalle = f" ({', '.join(filtros)})" if filtros else ""
    print(f"Tus {CUANTAS} recomendaciones{detalle} - tu nota media: {rec.media:.1f}\n")

    for i, r in enumerate(rec.recomendar(op), 1):
        datos = ", ".join(str(x) for x in (r["anio"], r["pais"]) if x)
        print(f"{i:>2}. {r['titulo']} ({datos}) - {r['nota_txt']}  [{r['id']}]")
        if r["razones"]:
            print(f"    Por: {'; '.join(r['razones'])}")
        if r["plataformas"]:
            print(f"    Ver en: {', '.join(r['plataformas'][:3])}")
        print()

    imprimir_volver(rec.volver_a_ver(3))


if __name__ == "__main__":
    main()
