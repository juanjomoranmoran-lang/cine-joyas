"""
Recomendador, versión 0.18 (sirve para cualquier usuario de FilmAffinity).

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
import contextlib
import csv
import json
import math
import random
import sqlite3
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

import diario
from descargar_votos import RUTA_BD

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
CUANTAS = 20

# --- Ajustes a tu gusto ---
ANEJO_HASTA = 1990            # extra para el cine anterior a este año...
BONUS_ANEJO = 0.3
RECIENTE_DESDE = 2010         # ...y una pequeña penalización para lo posterior a este
PENALIZACION_RECIENTE = 0.2
NOTA_MINIMA = 5.8             # en escala FilmAffinity
AJUSTE_TMDB = 0.7             # TMDb suele puntuar algo más alto que FilmAffinity
PESO_CONTENIDO = 1.0          # peso de tu perfil: lo que suelen tener las que votas alto
PESO_APOYOS = 0.6             # peso de "te gustó X y se parece"
PESO_ALMAS = 0.8              # peso de lo que adoran tus almas gemelas afines
MOTIVO_MINIMO = 1.2           # solo se menciona "porque te gustó X" si el vínculo es fuerte
AVAL_TMDB_DOCUMENTAL = 1.0      # parecido que necesita un documental que solo conocemos por TMDb
JOYA_MAX_VOTOS_FA = 5000      # en modo joyas, máximo de votos en FilmAffinity...
JOYA_MAX_VOTOS_TMDB = 500     # ...o en TMDb, si no tenemos la de FilmAffinity
TIPOS_EXCLUIDOS = {"Interactivo", "Videoclip", "Vídeo musical", "Cortometraje", "Corto", "Episodio"}
MAX_POR_ALMA = 4              # recomendaciones como mucho por alma gemela cuando es la única que la avala
REDONDEO_FA = "arriba"        # cómo pasar tu nota con decimales a FilmAffinity: "arriba" o "abajo"
REENCUENTRO_ANOS = 5          # años desde que votaste con 8 o más
REENCUENTRO_SIETE_ANOS = 12   # ...o con un 7, si hace muchos años
SEGUNDA_OPORTUNIDAD_ANOS = 5  # años desde que votaste con 6 o menos...
SEGUNDA_OPORTUNIDAD_FA = 6.8  # ...a una película que FilmAffinity puntúa al menos así
VOLVER_RECIENTES = 40         # en «Volver a ver», las que salieron arriba hace poco bajan
CLAVE_VOLVER_RECIENTES = "volver_vistas_recientes"   # ajustes (tabla ajustes, config.py)
CLAVE_VOLVER_DESTACADAS = "volver_destacadas_recientes"
CLAVE_VOLVER_RETIRADAS = "volver_retiradas"

# --- Cómo aprende tu perfil ---
MINIMO_PELICULAS = 3          # un rasgo necesita al menos 3 películas tuyas
SUAVIZADO = 2.5               # prudencia antes de fiarse de un rasgo
VIDA_MEDIA = 10               # años: un voto de hace 10 años pesa la mitad

# --- Almas gemelas ---
ALMAS_NOTA_FAN = 8            # a partir de qué nota consideramos que una película le encanta
ALMAS_MINIMO_COMUNES = 5      # películas en común necesarias para fiarse de su afinidad

POSTER_TMDB = "https://image.tmdb.org/t/p/w342"
FOTO_TMDB = "https://image.tmdb.org/t/p/w185"
ROLES_ORDEN = ["Dirección", "Guion", "Obra original", "Música", "Fotografía", "Montaje",
               "Diseño de producción", "Vestuario", "Producción", "Reparto"]
ROLES_RASGO = ("Guion", "Obra original", "Música", "Fotografía")   # además del reparto principal
PESO_PREFERIDAS = 0.4     # empujón por cada género o corriente favorita que tenga (hasta dos)
CUOTA_PREFERIDAS = 4      # y, como poco, una de cada 4 recomendaciones es de tus favoritos
POR_QUE_SUGERENCIAS = 12  # estanterías «porque te gustó X» en Sugerencias
MODOS = ("joyas", "volver", "almas", "series", "documentales")


def opciones_vacias():
    opciones = {modo: False for modo in MODOS}
    opciones["antes_de"] = None
    opciones["decada"] = None      # p. ej. 1970 para los años 70
    opciones["pais"] = None        # tal como lo escribe FilmAffinity: "Italia", "Japón"...
    return opciones


def leer_argumentos():
    opciones = opciones_vacias()
    for a in sys.argv[1:]:
        a = a.lower()
        if a.startswith("decada="):
            opciones["decada"] = int(a.split("=", 1)[1]) // 10 * 10
        elif a.startswith("pais="):
            opciones["pais"] = a.split("=", 1)[1]
        elif a.isdigit():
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


def sin_acentos(texto):
    """'Vértigo' -> 'vertigo', para buscar sin preocuparse de tildes ni mayúsculas."""
    if not texto:
        return ""
    if texto.isascii():                 # la mayoría: mucho más rápido
        return texto.lower()
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn").lower()


def nota_es(valor):
    return f"{valor:.1f}".replace(".", ",")


def nota_corta(valor):
    """7.0 -> '7'   6.5 -> '6,5'"""
    if valor is None:
        return "--"
    return str(int(valor)) if float(valor).is_integer() else nota_es(valor)


def nota_para_fa(valor):
    """La nota entera que corresponde votar en FilmAffinity."""
    if float(valor).is_integer():
        return int(valor)
    return math.ceil(valor) if REDONDEO_FA == "arriba" else math.floor(valor)


# ---------------------------------------------------------------------------
# Cálculos
# ---------------------------------------------------------------------------

# Lo que no cambia entre una recarga y otra (rasgos, fichas...) se guarda aquí y se
# reutiliza mientras la base de datos no tenga películas o datos nuevos: recargar es
# mucho más rápido y no se duplica la memoria
_CACHE = {}
TABLAS_HUELLA = ("peliculas", "tmdb", "tmdb_palabras", "pelicula_etiqueta", "creditos",
                 "etiquetas", "personas", "similares", "tmdb_recomendadas", "correspondencias")


def huella(bd):
    """Cuántas filas tiene cada tabla de datos (rápido): si no cambia, no hay nada nuevo."""
    partes = []
    for tabla in TABLAS_HUELLA:
        try:
            partes.append(bd.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0])
        except sqlite3.OperationalError:
            partes.append(None)
    return tuple(partes)


def cargar_rasgos(bd):
    """Para cada película, el conjunto de sus rasgos: 'palabra:neo-noir', 'tema:150356'...
    Los textos repetidos se comparten (un único objeto por rasgo): con
    decenas de miles de películas, ocupa la mitad de memoria."""
    unico = {}
    rasgos = defaultdict(set)
    _add = set.add

    def poner(pid, rasgo):
        _add(rasgos[pid], unico.setdefault(rasgo, rasgo))
    for pid, palabra in bd.execute("SELECT fa_id, palabra FROM tmdb_palabras"):
        poner(pid, f"palabra:{palabra}")
    for pid, generos in bd.execute("SELECT fa_id, generos FROM tmdb WHERE generos <> ''"):
        for g in generos.split(", "):
            poner(pid, f"genero:{g}")
    for pid, etiqueta in bd.execute(
            "SELECT pelicula_id, etiqueta_id FROM pelicula_etiqueta "
            "WHERE etiqueta_id NOT LIKE 'genero:%'"):
        poner(pid, etiqueta)
    for pid, directores, pais, anio in bd.execute(
            "SELECT id, directores, pais, anio FROM peliculas"):
        for d in (directores or "").split(", "):
            if d:
                poner(pid, f"director:{d}")
        if pais:
            poner(pid, f"pais:{pais}")
        if anio:
            poner(pid, f"decada:{anio // 10 * 10}")
    for pid, fecha in bd.execute(
            "SELECT fa_id, fecha FROM tmdb WHERE fecha IS NOT NULL AND fecha <> ''"):
        poner(pid, f"decada:{int(fecha[:4]) // 10 * 10}")
    # Guionistas, compositores, directores de fotografía y los tres primeros actores
    try:
        marcas = ",".join("?" * len(ROLES_RASGO))
        for pid, persona in bd.execute(
                f"SELECT fa_id, persona_id FROM creditos WHERE rol IN ({marcas}) "
                f"OR (rol = 'Reparto' AND orden < 3)", ROLES_RASGO):
            poner(pid, f"persona:{persona}")
    except sqlite3.OperationalError:
        pass   # aún no se ha lanzado completar_creditos.py
    return rasgos


# TMDb deja en inglés algunos géneros de series
GENEROS_TMDB = {
    "Sci-Fi & Fantasy": "Ciencia ficción y fantasía", "Action & Adventure": "Acción y aventura",
    "War & Politics": "Bélica y política", "Kids": "Infantil", "News": "Noticias",
    "Reality": "Telerrealidad", "Soap": "Telenovela", "Talk": "Entrevistas",
}


def nombre_rasgo(rasgo, nombres_etiquetas):
    tipo, valor = rasgo.split(":", 1)
    if tipo == "palabra":
        return TRADUCCIONES.get(valor, valor)
    if tipo in ("tema", "grupo", "persona"):
        return nombres_etiquetas.get(rasgo, rasgo)
    if tipo == "decada":
        return f"los años {valor[-2:]}" if int(valor) < 2000 else f"los {valor}"
    if tipo == "pais":
        return f"cine de {valor}"
    if tipo == "genero":
        return GENEROS_TMDB.get(valor, valor)
    return valor


def calcular_perfil(votos, rasgos):
    hoy = date.today()
    media = sum(n for n, _ in votos.values()) / len(votos) if votos else 6.0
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
                apuntar(destino, (votos[pid][0] - media) / math.sqrt(max(posicion or 1, 1)), pid)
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


MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


MESES_LARGOS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                "septiembre", "octubre", "noviembre", "diciembre")


def fecha_larga(fecha):
    """'2021-03-07' -> '7 de marzo de 2021'."""
    if not fecha or len(fecha) < 10:
        return None
    return f"{int(fecha[8:10])} de {MESES_LARGOS[int(fecha[5:7]) - 1]} de {fecha[:4]}"


def fecha_corta(fecha):
    """'2026-11-07' -> '7 nov'."""
    if not fecha or len(fecha) < 10:
        return None
    return f"{int(fecha[8:10])} {MESES[int(fecha[5:7]) - 1]}"


def nombre_alma(almas, uid):
    return almas["nombres"].get(uid) or f"tu alma gemela {uid}"


class Recomendador:
    """Carga los datos una vez y responde rápido a distintas peticiones (útil para la ventana)."""

    def __init__(self, ruta=RUTA_BD):
        # El usuario se lee al crear el recomendador (puede haberse elegido en la bienvenida)
        global MI_USUARIO
        config.preparar_tablas(ruta)
        MI_USUARIO = self.usuario = config.mi_usuario(ruta)
        # Con espera: el gestor escribe a la vez y, sin ella, un voto podía fallar con
        # «database is locked» a los 5 segundos
        self.bd = sqlite3.connect(ruta, check_same_thread=False, timeout=30)
        # La conexión se comparte entre hilos: las escrituras van de una en una y nunca
        # dejan una transacción abierta (eso bloqueaba al gestor y a la propia ventana)
        self._cerrojo = threading.RLock()
        bd = self.bd
        diario.preparar(bd)     # votos y marcas de la aplicación, con su historial
        self.votos = {pid: (nota, fecha) for pid, nota, fecha in bd.execute(
            "SELECT pelicula_id, nota, fecha FROM votos WHERE usuario_id = ?", (MI_USUARIO,))}
        self.quitar_en_fa = self._aplicar_quitados()
        self.votos_fa = dict((pid, v[0]) for pid, v in self.votos.items())
        self.locales = self._cargar_votos_locales()
        marca = (str(ruta), huella(bd))
        if _CACHE.get("marca") != marca:
            _CACHE.clear()               # suelta lo anterior antes de cargar lo nuevo
            _CACHE.update(self._cargar_fijos(bd), marca=marca)
        self.rasgos = _CACHE["rasgos"]
        self.nombres_etiquetas = _CACHE["nombres_etiquetas"]
        self.fichas = _CACHE["fichas"]
        self.datos_tmdb = _CACHE["datos_tmdb"]
        self.media, self.afinidad = calcular_perfil(self.votos, self.rasgos)
        import universos            # tus géneros y corrientes favoritos (bienvenida, Ajustes)
        universos.aplicar_preferidas(self)
        self.almas = calcular_almas(bd, self.votos, self.media)
        self.apoyos, self.mejor_motivo, self.titulos_tmdb = calcular_apoyos(
            bd, self.votos, self.media)
        self.jellyfin = self._cargar_jellyfin()

    @staticmethod
    def _cargar_fijos(bd):
        """Lo que solo cambia cuando llegan películas o datos nuevos."""
        nombres = dict(bd.execute("SELECT id, nombre FROM etiquetas"))
        try:
            nombres.update(
                (f"persona:{i}", n) for i, n in bd.execute("SELECT id, nombre FROM personas"))
        except sqlite3.OperationalError:
            pass
        return {
            "rasgos": cargar_rasgos(bd),
            "nombres_etiquetas": nombres,
            "fichas": {fila[0]: fila[1:] for fila in bd.execute(
                "SELECT id, titulo, anio, pais, tipo, nota_media, num_votos, directores "
                "FROM peliculas")},
            # Sin las sinopsis (ocupan mucho): se leen al enseñar cada película
            "datos_tmdb": {fila[0]: fila[1:] + (None,) for fila in bd.execute(
                "SELECT fa_id, fecha, nota_tmdb, votos_tmdb, tipo, generos, poster "
                "FROM tmdb")},
        }

    def sinopsis(self, pid):
        fila = self.bd.execute("SELECT sinopsis FROM tmdb WHERE fa_id = ?", (pid,)).fetchone()
        return fila[0] if fila else None

    # ----- tu biblioteca de Jellyfin -----

    def _cargar_jellyfin(self):
        """{fa_id: {"jf": id en Jellyfin, "vista": bool, "ultima_vez": fecha}}"""
        biblioteca = {}
        try:
            filas = self.bd.execute(
                "SELECT fa_id, jf_id, nombre, anio, vista, ultima_vez, tipo FROM jellyfin "
                "WHERE fa_id IS NOT NULL").fetchall()
        except sqlite3.OperationalError:
            return biblioteca          # aún no se ha conectado Jellyfin
        for fa_id, jf_id, nombre, anio, vista, ultima, tipo in filas:
            biblioteca[fa_id] = {"jf": jf_id, "vista": bool(vista), "ultima_vez": ultima,
                                 "serie": tipo == "serie"}
            if fa_id not in self.fichas and nombre:
                self.titulos_tmdb.setdefault(fa_id, nombre)
        return biblioteca

    def paises(self):
        """Países de las películas que conozco, de más a menos frecuente."""
        cuenta = defaultdict(int)
        for titulo, anio, pais, *_ in self.fichas.values():
            if pais:
                cuenta[pais] += 1
        return sorted(cuenta, key=lambda p: (-cuenta[p], p))

    def decadas(self):
        """Décadas con películas conocidas, de la más antigua a la más reciente."""
        anios = {f[1] for f in self.fichas.values() if f[1]}
        anios |= {int(d[0][:4]) for d in self.datos_tmdb.values() if d[0]}
        return sorted({a // 10 * 10 for a in anios if a >= 1890})

    def pagina_jellyfin(self, filtros=None):
        """Qué ver de tu biblioteca, qué has visto allí sin votar y tus favoritas a mano."""
        ids = list(self.jellyfin)
        por_ver = [p for p in ids if p not in self.votos and not self.jellyfin[p]["vista"]]
        pelis = [p for p in por_ver if not self.jellyfin[p]["serie"]]
        series = [p for p in por_ver if self.jellyfin[p]["serie"]]
        op = opciones_vacias()
        op.update(filtros or {})
        recomendadas = self.recomendar(op, cuantas=25, solo=pelis)
        recomendadas_series = self.recomendar(op, cuantas=12, solo=series)

        sin_votar = [p for p in ids if self.jellyfin[p]["vista"] and p not in self.votos]
        sin_votar.sort(key=lambda p: self.jellyfin[p]["ultima_vez"] or "", reverse=True)

        hoy = date.today()
        favoritas = [p for p in ids if p in self.votos and self.votos[p][0] >= 8]
        favoritas.sort(key=lambda p: (-self.votos[p][0], self.votos[p][1] or ""))

        def con_cuando(p):
            fila = self._fila(p)
            fecha = self.votos[p][1]
            if fecha:
                anos = hoy.year - int(fecha[:4])
                fila["cuando"] = f"hace {anos} años" if anos > 1 else None
            return fila

        try:
            sin_ficha = self.bd.execute(
                "SELECT COUNT(*) FROM jellyfin WHERE fa_id IS NULL").fetchone()[0]
        except sqlite3.OperationalError:
            sin_ficha = 0
        return {"total": len(ids) + sin_ficha, "emparejadas": len(ids), "sin_ficha": sin_ficha,
                "vistas": len([p for p in ids if p in self.votos]),
                "por_ver": len(por_ver), "recomendadas": recomendadas,
                "recomendadas_series": recomendadas_series,
                "sin_votar": [self._fila(p) for p in sin_votar],
                "favoritas": [con_cuando(p) for p in favoritas[:40]]}

    @contextlib.contextmanager
    def guardando(self):
        """Para escribir en la base de datos: de una en una, y o se guarda todo o nada."""
        with self._cerrojo:
            self._empezar_escritura()
            try:
                yield self.bd
                self.bd.commit()
            except BaseException:
                try:
                    self.bd.rollback()
                except sqlite3.Error:
                    pass
                raise

    def _empezar_escritura(self):
        """Se queda con el turno de escritura antes de tocar nada. Si otro programa está
        escribiendo, espera (hasta 30 s); si la lectura de otro hilo se había quedado
        con una foto vieja de la base de datos, lo vuelve a intentar en un momento."""
        for intento in range(6):
            try:
                if not self.bd.in_transaction:
                    self.bd.execute("BEGIN IMMEDIATE")
                return
            except sqlite3.OperationalError as error:
                if "locked" not in str(error) and "busy" not in str(error):
                    raise
                if intento == 5:
                    raise
                time.sleep(0.3 * (intento + 1))

    def marcadas(self):
        return {pid for (pid,) in self.bd.execute("SELECT pelicula_id FROM marcas")}

    def marcar(self, pid, marca):
        """marca: 'vista', 'descartar' o 'interesa' (tu lista «Me interesan»)."""
        with self.guardando():
            diario.apuntar(self.bd, "marca", pid, marca)
            self.bd.execute("INSERT OR REPLACE INTO marcas VALUES (?, ?, ?)",
                            (pid, marca, date.today().isoformat()))

    def marca(self, pid):
        fila = self.bd.execute("SELECT marca FROM marcas WHERE pelicula_id = ?", (pid,)).fetchone()
        return fila[0] if fila else None

    def quitar_marca(self, pid):
        with self.guardando():
            diario.apuntar(self.bd, "marca", pid, None)
            self.bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (pid,))

    def cuantas_interesan(self):
        return self.bd.execute("SELECT COUNT(*) FROM marcas WHERE marca = 'interesa'"
                               ).fetchone()[0]

    def me_interesan(self, orden="fecha"):
        """Tu lista de películas que quieres ver pronto. orden: 'fecha' (las últimas que
        añadiste, primero) o 'gustos' (las que más probablemente te gusten, primero)."""
        self._emparejar_marcas_tmdb()
        fechas, turno = {}, {}
        for pid, fecha, n in self.bd.execute(
                "SELECT pelicula_id, fecha, rowid FROM marcas WHERE marca = 'interesa'"):
            fechas[pid], turno[pid] = fecha, n
        if not fechas:
            return []
        # recomendar() deja fuera lo marcado: aquí se calculan solo estas
        marcadas = self.marcadas
        self.marcadas = lambda: set()
        try:
            datos = {r["id"]: r for r in self.recomendar(opciones_vacias(), cuantas=len(fechas),
                                                          solo=[p for p in fechas if p > 0])}
        finally:
            self.marcadas = marcadas
        lista = []
        for pid, fecha in fechas.items():
            r = datos.get(pid) or dict(self._fila(pid), razones=[], puntos=0)
            r["añadida"] = fecha
            lista.append(r)
        if orden == "gustos":
            lista.sort(key=lambda r: -r.get("puntos", 0))
        else:
            lista.sort(key=lambda r: (r["añadida"] or "", turno.get(r["id"], 0)), reverse=True)
        return lista

    def plataformas(self, pid):
        return [p for (p,) in self.bd.execute(
            "SELECT plataforma FROM tmdb_plataformas "
            "WHERE fa_id = ? AND modalidad = 'Suscripción'", (pid,))]

    # ----- dónde verla (donde_ver.py) -----

    def _disponibles(self):
        """{película: plataformas de las habituales donde se puede ver sin pagar aparte}."""
        if getattr(self, "_cache_disponibles", None) is None:
            import donde_ver
            disponibles = defaultdict(set)
            for pid, nombre in self.bd.execute(
                    "SELECT fa_id, plataforma FROM tmdb_plataformas WHERE modalidad IN "
                    "(?, ?, ?)", donde_ver.PARA_VER_HOY):
                visible = donde_ver.canonica(nombre)
                if visible:
                    disponibles[pid].add(visible)
            gratis = defaultdict(dict)        # {película: {plataforma: 'gratis'|'quizas'}}
            for pid, nombre, modalidad in self.bd.execute(
                    "SELECT fa_id, plataforma, modalidad FROM tmdb_plataformas"):
                g = donde_ver.gratuidad(nombre, modalidad)
                if g:
                    visible = donde_ver.nombre_visible(nombre)
                    if gratis[pid].get(visible) != "gratis":
                        gratis[pid][visible] = g
            self._cache_gratis = gratis
            self._cache_disponibles = disponibles
            self.mis_plataformas = donde_ver.mis_plataformas()
        return self._cache_disponibles

    def gratis_en(self, pid):
        """(plataformas donde es gratis, plataformas donde puede serlo), ordenadas."""
        self._disponibles()
        g = self._cache_gratis.get(pid, {})
        import donde_ver
        return (sorted((n for n, t in g.items() if t == "gratis"), key=donde_ver.orden_gratis),
                sorted((n for n, t in g.items() if t == "quizas"), key=donde_ver.orden_gratis))

    def es_gratis(self, pid):
        self._disponibles()
        return "gratis" in self._cache_gratis.get(pid, {}).values()

    def recargar_plataformas(self):
        """Tras cambiar «Mis plataformas» o llegar datos nuevos."""
        self._cache_disponibles = None
        self._disponibles()

    def en_mis_plataformas(self, pid):
        """Las plataformas tuyas donde se puede ver hoy (suscripción o gratis)."""
        return sorted(self._disponibles().get(pid, set()) & self.mis_plataformas)

    def puedo_ver(self, pid):
        """En tus plataformas o gratis."""
        return bool(self.en_mis_plataformas(pid)) or self.es_gratis(pid)

    def poster(self, pid):
        datos = self.datos_tmdb.get(pid)
        return f"{POSTER_TMDB}{datos[5]}" if datos and datos[5] else None

    def _explicar(self, r):
        """Razones y nota de una recomendación ya elegida (antes se calculaban para todas
        las candidatas, miles, aunque solo se enseñen unas pocas)."""
        if "razones" in r:
            return r
        c, almas = r["id"], self.almas
        fuente, nota_fa, votos_fa = r.pop("_fuente"), r["nota_fa"], r["votos_fa"]
        nota_t, votos_t = r.pop("_nota_t"), r.pop("_votos_t")
        aportes = sorted(r.pop("_aportes"), reverse=True)
        fans = sorted(r.pop("_fans") or [], reverse=True)
        joya = r.pop("_joya")
        # Explicación: almas gemelas primero, luego los rasgos, y el "porque te gustó" si es fuerte
        razones = []
        if len(fans) == 1:
            razones.append(f"{nombre_alma(almas, fans[0][2])} le da un {fans[0][0]}")
        elif fans:
            razones.append(f"{len(fans)} almas gemelas le dan {fans[-1][0]} o más")
        favoritas = [x for a, x in aportes if x in self.preferidas]
        if favoritas:
            razones.append("de tus favoritos: " + ", ".join(
                nombre_rasgo(x, self.nombres_etiquetas) for x in favoritas[:2]))
        razones += [nombre_rasgo(x, self.nombres_etiquetas) for a, x in aportes
                    if a > 0 and x not in self.preferidas][:3]
        if joya:
            razones.append("joya poco conocida")
        if c in self.mejor_motivo and self.mejor_motivo[c][0] >= MOTIVO_MINIMO:
            origen = self.mejor_motivo[c][1]
            razones.append(f"porque te gustó {self.fichas.get(origen, ('?',))[0]}")
        pariente = (getattr(self, "familia", None) or {}).get(c)
        if pariente and pariente[0] >= 0.15:
            razones.append(f"de la familia de {self.fichas.get(pariente[1], ('?',))[0]}")
        prima = (getattr(self, "estetica", None) or {}).get(c)
        if prima and prima[1] and prima[0] >= 0.15:
            razones.append(f"de estética parecida a {self.fichas.get(prima[1], ('?',))[0]}")
        if fuente == "FA":
            nota_txt = f"FA {nota_es(nota_fa)}"
            nota_txt += f" ({votos_fa:,} votos)".replace(",", ".") if votos_fa else ""
        elif fuente == "TMDb":
            nota_txt = f"TMDb {nota_es(nota_t)} ({votos_t} votos)"
        else:
            nota_txt = None
        r["razones"], r["nota_txt"] = razones, nota_txt
        r["sinopsis"] = self.sinopsis(c)
        return r

    def _con_cuota_preferidas(self, resultados):
        """Tus géneros y corrientes favoritos tienen sitio asegurado: una de cada
        CUOTA_PREFERIDAS recomendaciones es de alguno de ellos (por turnos, y dentro de cada
        uno, la que mejor encaja con tus votos). Un empujón fijo en la nota no basta: a un
        nicho como el giallo no lo sube nada, y a un género enorme como la comedia lo
        sube tanto que lo inunda todo."""
        colas = {p: [] for p in self.preferidas}
        for i, r in enumerate(resultados):
            for p in self.preferidas.intersection(self.rasgos.get(r["id"], ())):
                colas[p].append(i)
        turno = [p for p in sorted(colas) if colas[p]]
        if not turno:
            return resultados
        punteros = dict.fromkeys(turno, 0)
        usados, salida, siguiente, t = set(), [], 0, 0
        while len(salida) < len(resultados):
            if len(salida) % CUOTA_PREFERIDAS == CUOTA_PREFERIDAS - 2 and turno:
                # Si la siguiente ya es de tus favoritos, entra sola; si no, se adelanta una
                while siguiente < len(resultados) and siguiente in usados:
                    siguiente += 1
                ya_es = (siguiente < len(resultados) and self.preferidas.intersection(
                    self.rasgos.get(resultados[siguiente]["id"], ())))
                if not ya_es:
                    elegida = None
                    for _ in range(len(turno)):
                        p = turno[t % len(turno)]
                        t += 1
                        cola = colas[p]
                        while punteros[p] < len(cola) and cola[punteros[p]] in usados:
                            punteros[p] += 1
                        if punteros[p] < len(cola):
                            elegida = cola[punteros[p]]
                            break
                    if elegida is not None:
                        usados.add(elegida)
                        salida.append(resultados[elegida])
                        continue
                    turno = []           # no quedan: sigue el orden normal
            while siguiente in usados:
                siguiente += 1
            usados.add(siguiente)
            salida.append(resultados[siguiente])
        return salida

    def recomendar(self, op, cuantas=CUANTAS, solo=None, variado=True):
        """Devuelve una lista de diccionarios con las recomendaciones.
        solo: si se indica, ordena solo esas películas (las de un alma gemela, una corriente...)
        sin filtros de tipo, de nota ni de variedad.
        variado=False: sin el límite de una por director y de unas pocas por alma gemela
        (las Sugerencias reparten luego por estanterías)."""
        almas = self.almas
        libre = solo is not None
        base = set(solo) if libre else (set(self.fichas) | set(self.apoyos) | set(almas["apoyo"]))
        candidatas = base - set(self.votos) - self.marcadas()
        pais_buscado = sin_acentos(op.get("pais")) if op.get("pais") else None
        familia = getattr(self, "familia", None)      # genealogia.familia_de_favoritas
        estetica = getattr(self, "estetica", None)    # estilo.estetica_de_favoritas
        resultados = []
        for c in candidatas:
            titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
                self.fichas.get(c, (None,) * 7)
            titulo = titulo or self.titulos_tmdb.get(c)
            fecha_t, nota_t, votos_t, tipo_t, generos_t, _, _ = \
                self.datos_tmdb.get(c, (None,) * 7)
            if not anio and fecha_t:
                anio = int(fecha_t[:4])
            if tipo in TIPOS_EXCLUIDOS or not titulo:
                continue

            # Películas, series y documentales, cada uno en su lista
            # (una serie documental, como «Planeta Tierra», va con los documentales)
            es_documental = tipo == "Documental" or "Documental" in (generos_t or "")
            es_serie = ((tipo_t == "serie" or "serie" in (tipo or "").lower())
                        and not es_documental)
            if not libre:
                if es_serie != op["series"]:
                    continue
                if not es_serie and es_documental != op["documentales"]:
                    continue
            if op["antes_de"] and (not anio or anio >= op["antes_de"]):
                continue
            if op.get("decada") and (not anio or not op["decada"] <= anio < op["decada"] + 10):
                continue
            if pais_buscado and sin_acentos(pais) != pais_buscado:
                continue
            if op.get("gratis") and not self.es_gratis(c):
                continue
            if op.get("hoy") and not self.puedo_ver(c):
                continue

            # Nota de referencia: la de FilmAffinity si la hay; si no, la de TMDb rebajada
            if nota_fa:
                nota_ref, fuente = nota_fa, "FA"
            elif nota_t and votos_t and votos_t >= 50:
                nota_ref, fuente = nota_t - AJUSTE_TMDB, "TMDb"
            elif libre:
                nota_ref, fuente = 6.0, None
            else:
                continue
            if nota_ref < NOTA_MINIMA and not libre:
                continue

            muy_conocida = ((fuente == "FA" and votos_fa and votos_fa >= JOYA_MAX_VOTOS_FA) or
                            (fuente == "TMDb" and votos_t >= JOYA_MAX_VOTOS_TMDB))
            if op["joyas"] and muy_conocida:
                continue

            propios = self.rasgos.get(c, ())
            afinidad = self.afinidad
            aportes = [(afinidad[r], r) for r in propios if r in afinidad]
            apoyo = self.apoyos.get(c, 0)
            apoyo_almas = almas["apoyo"].get(c, 0)
            if not aportes and not apoyo and not apoyo_almas and not libre:
                continue
            # Lo que solo conocemos por TMDb necesita un aval: un alma gemela o una favorita muy parecida
            # (los documentales, que pocos votan, se conforman con un parecido menor)
            aval = AVAL_TMDB_DOCUMENTAL if es_documental else 2 * MOTIVO_MINIMO
            if (fuente == "TMDb" and not apoyo_almas and not libre
                    and self.mejor_motivo.get(c, (0,))[0] < aval):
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
            # Tus géneros y corrientes favoritos (bienvenida, Ajustes): pesan siempre a favor
            # (menos cuanto más amplio es el género: «Comedia» no puede empujar como «Giallo»)
            favoritas = sorted((self.peso_preferidas.get(x, 1.0)
                                for x in self.preferidas.intersection(propios)),
                               reverse=True)[:2] if self.preferidas else ()
            # De la familia (árbol genealógico) de una que te gustó mucho: un empujón moderado
            pariente = familia.get(c) if familia else None
            # De estética parecida a una que te gustó mucho, y tus gustos visuales
            prima = estetica.get(c) if estetica else None
            puntos = (PESO_CONTENIDO * contenido + PESO_PREFERIDAS * sum(favoritas)
                      + PESO_APOYOS * math.log1p(apoyo)
                      + PESO_ALMAS * math.log1p(apoyo_almas)
                      + calidad + (0.3 if joya else 0) + epoca
                      + (pariente[0] if pariente else 0)
                      + (prima[0] if prima else 0))

            fans = almas["fans"].get(c)
            # Lo caro (explicaciones, textos) se prepara luego solo para las que se enseñan
            resultados.append({
                "puntos": puntos, "id": c, "titulo": titulo, "anio": anio, "pais": pais,
                "_fuente": fuente, "_nota_t": nota_t, "_votos_t": votos_t,
                "_aportes": aportes, "_fans": fans, "_joya": joya,
                "nota_fa": nota_fa, "votos_fa": votos_fa,
                "directores": [d for d in (directores or "").split(", ") if d],
                "solo_alma": fans[0][2] if fans and len(fans) == 1 else None,
                "jellyfin": self.jellyfin.get(c, {}).get("jf"),
            })

        # Variedad: al principio, como mucho una por director y unas pocas por alma gemela
        # cuando avala sola; según se baja por la lista (scroll infinito), el límite se afloja
        resultados.sort(key=lambda r: r["puntos"], reverse=True)
        if self.preferidas and not libre:
            resultados = self._con_cuota_preferidas(resultados)
        elegidas, por_director, por_alma = [], defaultdict(int), defaultdict(int)
        saltadas = []
        for r in resultados:
            holgura = len(elegidas) // 60
            if variado and not libre and any(por_director[d] > holgura
                                             for d in r["directores"]):
                saltadas.append(r)
                continue
            if (variado and not libre and r["solo_alma"]
                    and por_alma[r["solo_alma"]] >= MAX_POR_ALMA * (1 + holgura)):
                saltadas.append(r)
                continue
            self._explicar(r)
            r["plataformas"] = self.plataformas(r["id"])
            r["poster"] = self.poster(r["id"])
            elegidas.append(r)
            for d in r["directores"]:
                por_director[d] += 1
            if r["solo_alma"]:
                por_alma[r["solo_alma"]] += 1
            if len(elegidas) == cuantas:
                break
        # Si se piden muchas (scroll infinito), al final van las que la variedad dejó fuera
        for r in saltadas[:max(0, cuantas - len(elegidas))]:
            self._explicar(r)
            r["plataformas"] = self.plataformas(r["id"])
            r["poster"] = self.poster(r["id"])
            elegidas.append(r)
        return elegidas

    def sugerencias(self, azar=None, cuantos_porque=POR_QUE_SUGERENCIAS):
        """Estanterías de la sección Sugerencias: «porque te gustó X» (una docena de tus
        favoritas que arrastran recomendaciones, distintas cada vez que entras), lo que
        adoran tus almas gemelas y los estrenos recientes que encajan con tu perfil.
        azar: random.Random para elegirlas (por defecto, uno nuevo: cambian a cada visita)."""
        azar = azar or random.Random()
        base = self.recomendar(opciones_vacias(), cuantas=600, variado=False)

        def variar(pelis, n, por_director=2):
            """Como mucho dos de cada director en una misma estantería."""
            cuenta, elegidas = defaultdict(int), []
            for r in pelis:
                if any(cuenta[d] >= por_director for d in r["directores"]):
                    continue
                for d in r["directores"]:
                    cuenta[d] += 1
                elegidas.append(r)
                if len(elegidas) == n:
                    break
            return elegidas
        usadas = set()

        def pie(r):
            partes = [str(r["anio"]) if r.get("anio") else None,
                      f"FA {nota_es(r['nota_fa'])}" if r.get("nota_fa") else None]
            return " · ".join(p for p in partes if p)

        # Porque te gustó X: agrupadas por la favorita tuya que más las avala
        grupos = defaultdict(list)
        for r in base:
            motivo = self.mejor_motivo.get(r["id"])
            if motivo and motivo[0] >= MOTIVO_MINIMO and motivo[1] in self.fichas:
                grupos[motivo[1]].append(r)
        candidatos = sorted(
            (o for o, rs in grupos.items() if len(rs) >= 3),
            key=lambda o: -sum(r["puntos"] for r in grupos[o][:5]))[:60]
        # Cada visita, otra selección: más probables las que más arrastran, pero todas
        # pueden salir (sorteo ponderado por su posición)
        pesos = {o: 1 / (1 + i / 8) for i, o in enumerate(candidatos)}
        elegidos = sorted(candidatos, key=lambda o: -azar.random() ** (1 / pesos[o]))
        elegidos = elegidos[:cuantos_porque + 4]
        porque = []
        for origen in elegidos:
            if len(porque) == cuantos_porque:
                break
            pelis = variar([r for r in grupos[origen] if r["id"] not in usadas], 10)
            if len(pelis) < 3:
                continue
            usadas |= {r["id"] for r in pelis}
            tu_nota = self.votos.get(origen, (None,))[0]
            porque.append({
                "origen": origen, "titulo": self.fichas[origen][0],
                "anio": self.fichas[origen][1], "tu_nota": tu_nota,
                "peliculas": [dict(r, pie=pie(r)) for r in pelis]})

        # Lo que adoran tus almas gemelas (y aún no has visto)
        almas = self.almas
        de_almas = variar(sorted(
            (r for r in base if r["id"] in almas["fans"] and r["id"] not in usadas),
            key=lambda r: -almas["apoyo"].get(r["id"], 0)), 12)
        for r in de_almas:
            fans = sorted(almas["fans"][r["id"]], reverse=True)
            r["pie"] = (f"{nombre_alma(almas, fans[0][2])}: {fans[0][0]}" if len(fans) == 1
                        else f"{len(fans)} almas gemelas")
        usadas |= {r["id"] for r in de_almas}

        return {"porque": porque, "almas": de_almas, "estrenos": self.estrenos()}

    def estrenos(self, cuantas=14):
        """Estrenos recientes (estrenos.py) que encajan con tu perfil, sin las que ya has
        votado o marcado."""
        try:
            filas = self.bd.execute(
                "SELECT tmdb_id, titulo, fecha, sinopsis, nota_tmdb, votos_tmdb, poster, "
                "directores, rasgos, plataformas, en_cines FROM estrenos").fetchall()
        except sqlite3.OperationalError:
            return []                      # aún no se han descargado
        a_fa = dict(self.bd.execute(
            "SELECT tmdb_pelicula, fa_id FROM correspondencias WHERE tmdb_pelicula IS NOT NULL"))
        fuera = set(self.votos) | self.marcadas()
        # También por título y año, por si Wikidata aún no la conoce
        vistas_titulo = {(sin_acentos(self.fichas[p][0] or "").lower(), self.fichas[p][1])
                         for p in self.votos if p in self.fichas}
        # «Porque te gustó X»: lo que TMDb recomienda a quien vio tus favoritas
        avales = {}
        for pid, tmdb_id in self.bd.execute(
                "SELECT fa_id, tmdb_id FROM tmdb_recomendadas WHERE tipo = 'pelicula'"):
            if pid in self.votos and self.votos[pid][0] >= self.media + 1.5:
                if self.votos[pid][0] > avales.get(tmdb_id, (0,))[0]:
                    avales[tmdb_id] = (self.votos[pid][0], pid)
        resultado = []
        for (tmdb_id, titulo, fecha, sinopsis, nota, votos_t, poster, directores, rasgos,
             plataformas, en_cines) in filas:
            anio = int(fecha[:4]) if fecha else None
            if a_fa.get(tmdb_id) in fuera or \
                    (sin_acentos(titulo or "").lower(), anio) in vistas_titulo:
                continue
            propios = set(json.loads(rasgos or "[]"))
            aportes = sorted(((self.afinidad[r], r) for r in propios if r in self.afinidad),
                             reverse=True)
            contenido = sum(a for a, _ in aportes) / math.sqrt(len(propios)) if propios else 0
            calidad = 0.4 * (nota - AJUSTE_TMDB - 6.0) if nota and votos_t >= 50 else 0
            aval = avales.get(tmdb_id)
            puntos = contenido + calidad + (0.8 if aval else 0)
            if puntos <= 0.15 and not aval:
                continue
            razones = [nombre_rasgo(r, self.nombres_etiquetas) for a, r in aportes
                       if a > 0 and not r.startswith("decada:")][:3]
            if aval:
                razones.insert(0, f"porque te gustó {self.fichas.get(aval[1], ('?',))[0]}")
            plataformas = json.loads(plataformas or "[]")
            if en_cines:
                donde = "en cines"
            elif plataformas:
                donde = plataformas[0]
            else:
                donde = None
            resultado.append({
                "puntos": puntos, "id": a_fa.get(tmdb_id), "tmdb_id": tmdb_id,
                "titulo": titulo, "anio": anio, "fecha": fecha, "sinopsis": sinopsis,
                "razones": razones, "directores": directores, "plataformas": plataformas,
                "en_cines": bool(en_cines),
                "poster": f"{POSTER_TMDB}{poster}" if poster else None,
                "pie": " · ".join(x for x in (fecha_corta(fecha), donde) if x),
            })
        resultado.sort(key=lambda r: r["puntos"], reverse=True)
        return resultado[:cuantas]

    # ----- Volver a ver -----

    def _volver_ids(self, clave):
        try:
            return [int(x) for x in json.loads(config.leer(clave) or "[]")]
        except (ValueError, TypeError):
            return []

    def volver_retiradas(self):
        """Las que retiraste de «Volver a ver», de la última a la primera."""
        return [self._fila(p) for p in reversed(self._volver_ids(CLAVE_VOLVER_RETIRADAS))
                if p in self.fichas]

    def retirar_de_volver(self, pid):
        ids = [p for p in self._volver_ids(CLAVE_VOLVER_RETIRADAS) if p != pid] + [pid]
        config.guardar(CLAVE_VOLVER_RETIRADAS, json.dumps(ids))

    def devolver_a_volver(self, pid):
        ids = [p for p in self._volver_ids(CLAVE_VOLVER_RETIRADAS) if p != pid]
        config.guardar(CLAVE_VOLVER_RETIRADAS, json.dumps(ids))

    def _rasgos_que_gustan(self, propios, azar=None, n=2, sin=(), umbral=0.5):
        """Rasgos de la película con mucha afinidad tuya (directores, corrientes, temas...);
        con azar, dos cualesquiera de los mejores, para que no salgan siempre los mismos."""
        buenos = sorted(((self.afinidad[r], r) for r in propios
                         if self.afinidad.get(r, 0) >= umbral
                         and r.split(":", 1)[0] not in ("decada", "pais", "genero")
                         and r not in sin),
                        reverse=True)[:5]
        if azar and len(buenos) > n:
            buenos = sorted(azar.sample(buenos, n), reverse=True)
        return [nombre_rasgo(r, self.nombres_etiquetas) for _, r in buenos[:n]]

    def _parecida_favorita(self, pid, propios):
        """Una película que te encantó (9 o más) y que comparte mucho con esta."""
        utiles = {r for r in propios if r.split(":", 1)[0] not in ("decada", "pais", "genero")}
        if len(utiles) < 3:
            return None
        mejor, mejor_valor = None, 0.25
        for otra, (nota, _) in self.votos.items():
            if nota < 9 or otra == pid:
                continue
            suyos = self.rasgos.get(otra)
            if not suyos:
                continue
            comunes = len(utiles & suyos)
            if comunes < 3:
                continue
            valor = comunes / len(utiles | suyos)
            if valor > mejor_valor:
                mejor, mejor_valor = otra, valor
        return mejor

    def volver_a_ver(self, cuantas=None, azar=None, recordar=True):
        """Reencuentros con tus favoritas de hace años y segundas oportunidades para las que
        no te gustaron y FilmAffinity aprecia mucho más. Distintas en cada visita: azar
        ponderado por puntos y, abajo, las que salieron arriba las últimas veces.

        Devuelve {"destacada": una segunda oportunidad para arriba (o None),
                  "lista": el resto, intercalando ~1 segunda oportunidad de cada 4,
                  "reencuentros": n, "segundas": n, "retiradas": n}"""
        hoy = date.today()
        azar = azar or random.Random()
        retiradas = set(self._volver_ids(CLAVE_VOLVER_RETIRADAS))
        recientes = self._volver_ids(CLAVE_VOLVER_RECIENTES)
        bajar = set(recientes)
        destacadas_antes = self._volver_ids(CLAVE_VOLVER_DESTACADAS)

        # Tus votos por director, para «desde entonces te han gustado X y Y»
        por_director = defaultdict(list)
        for pid, (nota, fecha) in self.votos.items():
            for d in (self.fichas.get(pid, (None,) * 7)[6] or "").split(", "):
                if d:
                    por_director[d].append((pid, nota, fecha or ""))

        reencuentros, segundas = [], []
        for pid, (nota, fecha) in self.votos.items():
            if pid in retiradas:
                continue
            titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
                self.fichas.get(pid, (None,) * 7)
            propios = self.rasgos.get(pid, set())
            if not fecha or not titulo or tipo in TIPOS_EXCLUIDOS or not propios:
                continue
            anos = (hoy - date.fromisoformat(fecha)).days / 365.25
            encaje = sum(self.afinidad.get(r, 0) for r in propios) / math.sqrt(len(propios))
            datos = {"pid": pid, "titulo": titulo, "anio": anio, "nota": nota, "fecha": fecha,
                     "anos": anos, "nota_fa": nota_fa, "directores": directores,
                     "propios": propios}
            if (nota >= 8 and anos >= REENCUENTRO_ANOS) or \
                    (nota >= 7 and anos >= REENCUENTRO_SIETE_ANOS):
                datos["puntos"] = encaje + 0.3 * (nota - 8) + 0.12 * anos
                reencuentros.append(datos)
            elif (nota <= 6 and anos >= SEGUNDA_OPORTUNIDAD_ANOS and nota_fa
                  and nota_fa >= SEGUNDA_OPORTUNIDAD_FA and nota_fa - nota >= 1.0
                  and encaje >= 0):
                datos["puntos"] = encaje + 0.5 * (nota_fa - nota) + 0.03 * anos
                segundas.append(datos)

        def barajar(lista):
            # Azar ponderado (Gumbel): las de más puntos suelen ir arriba, pero no siempre;
            # las que salieron arriba hace poco bajan
            for d in lista:
                ruido = -math.log(-math.log(azar.random() or 1e-12))
                d["orden"] = d["puntos"] / 0.7 + ruido - (2.5 if d["pid"] in bajar else 0)
            lista.sort(key=lambda d: d["orden"], reverse=True)
            return lista

        barajar(reencuentros)
        barajar(segundas)

        destacada = None
        if segundas:
            # La destacada rota: no repite ninguna de las últimas destacadas mientras haya otras
            libres = [d for d in segundas if d["pid"] not in destacadas_antes] or segundas
            destacada = libres[0]
            segundas.remove(destacada)

        lista = []
        resto_s = list(segundas)
        for i, d in enumerate(reencuentros):
            if i % 3 == 2 and resto_s:          # 3 reencuentros, 1 segunda oportunidad...
                lista.append(("segunda", resto_s.pop(0)))
            lista.append(("reencuentro", d))
        lista += [("segunda", d) for d in resto_s]
        if cuantas is not None:
            lista = lista[:cuantas]

        if recordar:
            arriba = [d["pid"] for _, d in lista[:12]]
            nuevas = [p for p in recientes if p not in arriba] + arriba
            config.guardar(CLAVE_VOLVER_RECIENTES, json.dumps(nuevas[-VOLVER_RECIENTES:]))
            if destacada:
                tope = max(0, min(5, len(segundas)))     # con pocas, que pueda repetir
                antes = [p for p in destacadas_antes if p != destacada["pid"]]
                config.guardar(CLAVE_VOLVER_DESTACADAS,
                               json.dumps((antes + [destacada["pid"]])[-tope:] if tope else []))

        def tarjeta_de(clase, d, destacar=False):
            if clase == "reencuentro":
                motivo = self._motivo_reencuentro(d, por_director, azar)
            else:
                motivo = self._motivo_segunda(d, por_director, azar, destacar)
            pid = d["pid"]
            return {"id": pid, "titulo": d["titulo"], "anio": d["anio"], "clase": clase,
                    "directores": d["directores"], "nota_fa": d["nota_fa"],
                    "votos_fa": self.fichas.get(pid, (None,) * 7)[5],
                    "tu_nota": d["nota"], "tu_fecha": d["fecha"],
                    "motivo": motivo, "poster": self.poster(pid),
                    "plataformas": self.plataformas(pid)}

        return {"destacada": tarjeta_de("segunda", destacada, True) if destacada else None,
                "lista": [tarjeta_de(c, d) for c, d in lista],
                "reencuentros": len(reencuentros),
                "segundas": len(segundas) + (1 if destacada else 0),
                "retiradas": len(retiradas)}

    def _amadas_del_director(self, d, por_director, despues=True):
        """Otras películas de su director que te gustaron (8 o más), votadas después."""
        amadas = []
        for director in (d["directores"] or "").split(", "):
            for otra, nota, fecha in por_director.get(director, ()):
                if (otra != d["pid"] and nota >= 8 and (not despues or fecha > d["fecha"])
                        and self.fichas.get(otra, (None,) * 4)[3] not in TIPOS_EXCLUIDOS
                        and "episodio" not in (self.fichas.get(otra, ("",))[0] or "").lower()):
                    amadas.append((nota, otra, director))
        amadas.sort(reverse=True)
        return amadas

    def _motivo_reencuentro(self, d, por_director, azar):
        nota, cuando, anos = nota_corta(d["nota"]), int(d["fecha"][:4]), int(d["anos"])
        plantillas = [
            f"Le diste un {nota} en {cuando}, hace {anos} años. ¿Qué tal un reencuentro?",
            f"La votaste en {cuando} con un {nota}. Han pasado {anos} años.",
        ]
        if d["nota"] >= 8:
            plantillas.append(f"Una de tus favoritas de {cuando} (le diste un {nota}). "
                              f"Hace {anos} años que la votaste.")
        fijas = len(plantillas)
        amadas = self._amadas_del_director(d, por_director)
        if amadas:
            titulos = [self.fichas[o][0] for _, o, _ in amadas[:2]]
            y = " y ".join(f"«{t}»" for t in titulos)
            verbo = "te han gustado" if len(titulos) > 1 else "te ha gustado"
            plantillas.append(f"Hace {anos} años que la votaste con un {nota} y desde entonces "
                              f"{verbo} {y}, del mismo director.")
        gustos = self._rasgos_que_gustan(d["propios"], azar)
        if gustos:
            plantillas.append(f"Le diste un {nota} hace {anos} años, y tiene cosas que hoy "
                              f"te gustan mucho: {' y '.join(gustos)}.")
        # Las más personales salen más a menudo
        pesos = [1] * fijas + [2] * (len(plantillas) - fijas)
        return azar.choices(plantillas, weights=pesos)[0]

    def _motivo_segunda(self, d, por_director, azar, destacar=False):
        nota, cuando = nota_corta(d["nota"]), int(d["fecha"][:4])
        base = (f"Le diste un {nota} en {cuando}, pero en FilmAffinity tiene un "
                f"{nota_es(d['nota_fa'])}.")
        extras = []
        amadas = self._amadas_del_director(d, por_director, despues=False)
        sin = set()
        if amadas:
            _, otra, director = amadas[0]
            sin.add(f"director:{director}")       # ya se nombra: no repetirlo en los rasgos
            extras.append(f"De {director} te gustó mucho «{self.fichas[otra][0]}» "
                          f"(le diste un {nota_corta(self.votos[otra][0])}).")
        gustos = self._rasgos_que_gustan(d["propios"], azar, sin=sin,
                                         umbral=0.25 if destacar else 0.5)
        if gustos:
            extras.append(f"Tiene cosas que hoy valoras: {' y '.join(gustos)}.")
        if destacar or not extras:
            parecida = self._parecida_favorita(d["pid"], d["propios"])
            if parecida:
                extras.append(f"Se parece a «{self.fichas[parecida][0]}», a la que diste un "
                              f"{nota_corta(self.votos[parecida][0])}.")
        if destacar:
            cierre = f"Han pasado {int(d['anos'])} años: quizá merezca otra oportunidad."
            return " ".join([base] + extras + [cierre])
        if extras:
            return f"{base} {azar.choice(extras)} ¿Una segunda oportunidad?"
        return f"{base} ¿Una segunda oportunidad?"

    def ficha(self, pid):
        """Todo lo que sabemos de una película, para mostrar su ficha."""
        bd = self.bd
        titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
            self.fichas.get(pid, (None,) * 7)
        fecha_t, nota_t, votos_t, tipo_t, generos_t, _, _ = \
            self.datos_tmdb.get(pid, (None,) * 7)
        sinopsis = self.sinopsis(pid)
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
        for eid, tipo_e, nombre in bd.execute(
                "SELECT e.id, e.tipo, e.nombre FROM pelicula_etiqueta pe "
                "JOIN etiquetas e ON e.id = pe.etiqueta_id WHERE pe.pelicula_id = ?", (pid,)):
            destino = {"genero": generos, "tema": temas, "grupo": grupos}.get(tipo_e, temas)
            destino.append({"id": eid, "nombre": nombre})
        if not generos and generos_t:
            generos = [{"id": f"tmdbgen:{g}", "nombre": GENEROS_TMDB.get(g, g)}
                       for g in generos_t.split(", ")]
        # Solo las traducidas: una palabra clave de TMDb en inglés no se enseña
        palabras = [{"id": f"palabra:{p}", "nombre": TRADUCCIONES.get(p, p)} for (p,) in bd.execute(
            "SELECT palabra FROM tmdb_palabras WHERE fa_id = ?", (pid,))
            if p in TRADUCCIONES]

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

        almas = [{"id": uid, "nombre": nombre, "nota": nota} for uid, nombre, nota in bd.execute(
            "SELECT v.usuario_id, COALESCE(a.nombre, 'usuario ' || v.usuario_id), v.nota "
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
        personas, productoras = defaultdict(list), []
        try:
            for persona, nombre, rol, personaje in bd.execute(
                    "SELECT c.persona_id, p.nombre, c.rol, c.personaje FROM creditos c "
                    "JOIN personas p ON p.id = c.persona_id WHERE c.fa_id = ? "
                    "ORDER BY c.orden", (pid,)):
                personas[rol].append({"id": persona, "nombre": nombre, "personaje": personaje})
            productoras = [{"id": i, "nombre": n} for i, n in bd.execute(
                "SELECT pr.id, pr.nombre FROM pelicula_productora pp "
                "JOIN productoras pr ON pr.id = pp.productora_id WHERE pp.fa_id = ?", (pid,))]
        except sqlite3.OperationalError:
            pass

        return {
            "voto": self.estado_voto(pid),
            "personas": {rol: personas[rol] for rol in ROLES_ORDEN if personas.get(rol)},
            "productoras": productoras,
            "saga": self.saga(pid), "relaciones": self.relaciones(pid),
            "id": pid,
            "titulo": titulo or self.titulos_tmdb.get(pid) or self._titulo_wikidata(pid)
                      or f"Película {pid}",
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
            "jellyfin": self.jellyfin.get(pid, {}).get("jf"),
            **self._ids_externos(pid),
        }

    def _ids_externos(self, pid):
        """TMDb e IMDb de la película (para encontrarla en los Jellyfin de tus amigos)."""
        ids = {"tmdb_id": None, "imdb": None, "serie": False}
        try:
            fila = self.bd.execute("SELECT tmdb_id, tipo FROM tmdb WHERE fa_id = ?",
                                   (pid,)).fetchone()
            if fila:
                ids["tmdb_id"], ids["serie"] = fila[0], fila[1] == "serie"
            fila = self.bd.execute("SELECT imdb FROM correspondencias WHERE fa_id = ?",
                                   (pid,)).fetchone()
            if fila:
                ids["imdb"] = fila[0]
        except sqlite3.OperationalError:
            pass
        return ids

    def refrescar_pelicula(self, pid):
        """Tras completar una película con TMDb al momento (al_momento.py): relee sus datos
        de TMDb y sus rasgos, sin recargar todo."""
        fila = self.bd.execute(
            "SELECT fecha, nota_tmdb, votos_tmdb, tipo, generos, poster, sinopsis "
            "FROM tmdb WHERE fa_id = ?", (pid,)).fetchone()
        if fila:
            self.datos_tmdb[pid] = fila
        rasgos = {r for r in self.rasgos.get(pid, set())
                  if not r.startswith(("palabra:", "genero:", "persona:"))}
        rasgos |= {f"palabra:{p}" for (p,) in self.bd.execute(
            "SELECT palabra FROM tmdb_palabras WHERE fa_id = ?", (pid,))}
        if fila and fila[4]:
            rasgos |= {f"genero:{g}" for g in fila[4].split(", ")}
        marcas = ",".join("?" * len(ROLES_RASGO))
        try:
            for persona, nombre in self.bd.execute(
                    f"SELECT c.persona_id, p.nombre FROM creditos c JOIN personas p "
                    f"ON p.id = c.persona_id WHERE c.fa_id = ? AND (c.rol IN ({marcas}) "
                    f"OR (c.rol = 'Reparto' AND c.orden < 3))", (pid, *ROLES_RASGO)):
                rasgos.add(f"persona:{persona}")
                self.nombres_etiquetas[f"persona:{persona}"] = nombre
        except sqlite3.OperationalError:
            pass
        self.rasgos[pid] = rasgos
        self._frecuencias = None

    def relacionadas(self, pid, cuantas=12):
        """Películas relacionadas con esta que probablemente te gusten: las parecidas según
        FilmAffinity y TMDb y las que comparten dirección, reparto, equipo o temas,
        ordenadas por lo relacionadas que están y por tus gustos."""
        relacion, motivos = defaultdict(float), defaultdict(list)
        for similar, similitud in self.bd.execute(
                "SELECT similar_id, similitud FROM similares WHERE pelicula_id = ?", (pid,)):
            relacion[similar] += 1.5 * (similitud or 50) / 100
            motivos[similar].append("FilmAffinity la ve parecida")
        for c, posicion in self.bd.execute(
                "SELECT c.fa_id, r.posicion FROM tmdb_recomendadas r JOIN correspondencias c "
                "ON (r.tipo = 'pelicula' AND c.tmdb_pelicula = r.tmdb_id) "
                "OR (r.tipo = 'serie' AND c.tmdb_serie = r.tmdb_id) WHERE r.fa_id = ?", (pid,)):
            relacion[c] += 1.2 / math.sqrt(posicion or 1)
            motivos[c].append("quien la vio, vio también esta")

        # Rasgos en común, pesando más los raros (un director pesa más que «drama»)
        propios = self.rasgos.get(pid, set())
        if propios:
            if not getattr(self, "_frecuencias", None):
                frecuencias = defaultdict(int)
                for rasgos in self.rasgos.values():
                    for r in rasgos:
                        frecuencias[r] += 1
                self._frecuencias = frecuencias
            total = max(len(self.rasgos), 1)
            pesos = {"director": 2.0, "persona": 1.2, "palabra": 0.8, "tema": 1.0,
                     "grupo": 1.0, "genero": 0.2, "pais": 0.2, "decada": 0.1}
            for otra, rasgos in self.rasgos.items():
                if otra == pid:
                    continue
                comunes = propios & rasgos
                if not comunes:
                    continue
                valor = 0.0
                for r in comunes:
                    tipo = r.split(":", 1)[0]
                    valor += pesos.get(tipo, 0.5) * math.log(total / self._frecuencias[r]) / 8
                if valor > 0.25:
                    relacion[otra] += valor
                    mejores = sorted(comunes, key=lambda r: -pesos.get(r.split(":", 1)[0], .5))
                    for r in mejores[:2]:
                        tipo, nombre = r.split(":", 1)
                        if tipo == "director":
                            motivos[otra].append(f"también de {nombre}")
                        elif tipo == "persona":
                            motivos[otra].append(
                                f"con {self.nombres_etiquetas.get(r, 'el mismo equipo')}")
                        elif tipo in ("tema", "grupo", "palabra"):
                            motivos[otra].append(nombre_rasgo(r, self.nombres_etiquetas))

        candidatas = sorted(relacion, key=lambda c: -relacion[c])[:120]
        if not candidatas:
            return []
        recomendadas = self.recomendar(opciones_vacias(), cuantas=120, solo=candidatas)
        maximo = max(relacion[c] for c in candidatas)
        for r in recomendadas:
            r["orden"] = r["puntos"] + 2.0 * relacion[r["id"]] / maximo
        recomendadas.sort(key=lambda r: -r["orden"])
        elegidas = []
        for r in recomendadas[:cuantas]:
            vistos = []
            for m in motivos[r["id"]]:
                if m not in vistos:
                    vistos.append(m)
            r["motivo"] = vistos[0] if vistos else None
            r["razones"] = vistos[:3] + [x for x in r["razones"] if x not in vistos][:2]
            partes = [str(r["anio"]) if r.get("anio") else None,
                      f"FA {nota_es(r['nota_fa'])}" if r.get("nota_fa") else None]
            r["pie"] = " · ".join(p for p in partes if p)
            elegidas.append(r)
        return elegidas

    def buscar(self, texto, limite=60):
        """Busca por título (en español u original), director o reparto."""
        consulta = sin_acentos(texto).strip()
        if len(consulta) < 2:
            return []
        if not hasattr(self, "_indice"):
            # El de las películas de la base de datos se guarda entre recargas; el de las
            # que solo conocemos por TMDb (pocas) se hace cada vez
            if "indice" not in _CACHE:
                originales = dict(self.bd.execute(
                    "SELECT fa_id, titulo_original FROM tmdb WHERE titulo_original IS NOT NULL"))
                indice = []
                for pid, titulo, d, r in self.bd.execute(
                        "SELECT id, titulo, directores, reparto FROM peliculas"):
                    if titulo:
                        indice.append((pid, titulo, sin_acentos(titulo),
                                       sin_acentos(originales.get(pid)),
                                       sin_acentos(f"{d or ''}, {r or ''}")))
                _CACHE["indice"] = indice
            self._indice = _CACHE["indice"] + [
                (pid, t, sin_acentos(t), "", "") for pid, t in self.titulos_tmdb.items()
                if t and pid not in self.fichas]

        encontradas = []
        for pid, titulo, normal, original, gente in self._indice:
            original = original or ""
            if normal.startswith(consulta) or original.startswith(consulta):
                orden = 0          # el título empieza por lo buscado
            elif consulta in normal or consulta in original:
                orden = 1          # el título lo contiene
            elif consulta in gente:
                orden = 2          # lo ha dirigido o sale en el reparto
            else:
                continue
            ficha = self.fichas.get(pid, (None,) * 7)
            popularidad = ficha[5] or (self.datos_tmdb.get(pid, (None,) * 7)[2] or 0)
            encontradas.append((orden, -(popularidad or 0), pid, titulo))
        encontradas.sort()

        resultados = []
        for _, _, pid, titulo in encontradas[:limite]:
            _, anio, pais, tipo, nota_fa, votos_fa, directores = self.fichas.get(pid, (None,) * 7)
            fecha_t = self.datos_tmdb.get(pid, (None,) * 7)[0]
            if not anio and fecha_t:
                anio = int(fecha_t[:4])
            resultados.append({
                "id": pid, "titulo": titulo, "anio": anio, "pais": pais,
                "directores": directores,
                "nota_txt": f"FA {nota_es(nota_fa)}" if nota_fa else None,
                "tu_nota": self.votos.get(pid, (None,))[0],
                "poster": self.poster(pid),
            })
        return resultados

    # ----- sagas, almas gemelas y etiquetas -----

    def saga(self, pid):
        """La colección de TMDb a la que pertenece la película, en orden, si la hay."""
        try:
            fila = self.bd.execute(
                "SELECT c.id, c.nombre FROM tmdb_coleccion tc "
                "JOIN colecciones c ON c.id = tc.coleccion_id WHERE tc.fa_id = ?",
                (pid,)).fetchone()
        except sqlite3.OperationalError:
            return None
        if not fila:
            return None
        coleccion, nombre = fila
        partes = []
        for tmdb_id, titulo, fecha, poster, fa_id in self.bd.execute(
                "SELECT p.tmdb_id, p.titulo, p.fecha, p.poster, c.fa_id "
                "FROM coleccion_partes p "
                "LEFT JOIN correspondencias c ON c.tmdb_pelicula = p.tmdb_id "
                "WHERE p.coleccion_id = ? GROUP BY p.tmdb_id "
                "ORDER BY COALESCE(NULLIF(p.fecha, ''), '9999')",
                (coleccion,)):
            if fa_id:
                titulo = self.fichas.get(fa_id, (None,))[0] or titulo
            partes.append({
                "id": fa_id, "titulo": titulo,
                "anio": int(fecha[:4]) if fecha else None,
                "poster": f"{POSTER_TMDB}{poster}" if poster else None,
                "tu_nota": self.votos.get(fa_id, (None,))[0] if fa_id else None,
                "actual": fa_id == pid,
            })
        return {"nombre": nombre, "partes": partes} if len(partes) > 1 else None

    def _emparejar_marcas_tmdb(self):
        """Las películas que marcaste desde una ficha de TMDb se guardan con el id de TMDb en
        negativo. Cuando ya las tenemos de FilmAffinity, la marca pasa a su ficha de siempre."""
        try:
            filas = self.bd.execute(
                "SELECT m.pelicula_id, c.fa_id FROM marcas m JOIN correspondencias c "
                "ON c.tmdb_pelicula = -m.pelicula_id WHERE m.pelicula_id < 0").fetchall()
        except sqlite3.OperationalError:
            return
        filas = [(negativo, fa) for negativo, fa in filas if fa in self.fichas]
        if not filas:
            return
        try:
            with self.guardando():
                for negativo, fa in filas:
                    self.bd.execute("UPDATE OR IGNORE marcas SET pelicula_id = ? "
                                    "WHERE pelicula_id = ?", (fa, negativo))
                    self.bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (negativo,))
        except sqlite3.OperationalError:
            pass        # base de datos ocupada: se hará la próxima vez, no es urgente

    def _fila_tmdb(self, pid):
        """Datos breves de una película que solo conocemos por TMDb (id en negativo)."""
        try:
            fila = self.bd.execute("SELECT datos FROM fichas_tmdb WHERE tmdb_id = ?",
                                   (-pid,)).fetchone()
        except sqlite3.OperationalError:
            fila = None
        d = json.loads(fila[0]) if fila else {}
        directores = ", ".join(x["nombre"] for x in (d.get("equipo") or {}).get("Dirección", []))
        return {
            "id": pid, "tmdb_id": -pid, "titulo": d.get("titulo") or f"Película {-pid}",
            "anio": d.get("anio"), "pais": (d.get("paises") or [None])[0],
            "directores": directores or None, "sinopsis": d.get("sinopsis"),
            "nota_txt": f"TMDb {nota_es(d['nota'])}" if d.get("nota") else None,
            "tu_nota": None, "tu_fecha": None, "jellyfin": None,
            "poster": f"{POSTER_TMDB}{d['poster']}" if d.get("poster") else None,
        }

    def _fila(self, pid):
        """Datos breves de una película, para listas compactas."""
        if pid < 0:
            return self._fila_tmdb(pid)
        titulo, anio, pais, tipo, nota_fa, votos_fa, directores = \
            self.fichas.get(pid, (None,) * 7)
        fecha_t = self.datos_tmdb.get(pid, (None,) * 7)[0]
        if not anio and fecha_t:
            anio = int(fecha_t[:4])
        return {
            "id": pid, "titulo": titulo or self.titulos_tmdb.get(pid) or f"Película {pid}",
            "anio": anio, "pais": pais, "directores": directores,
            "nota_txt": f"FA {nota_es(nota_fa)}" if nota_fa else None,
            "tu_nota": self.votos.get(pid, (None,))[0],
            "tu_fecha": self.votos.get(pid, (None, None))[1],
            "poster": self.poster(pid),
            "jellyfin": self.jellyfin.get(pid, {}).get("jf"),
        }

    def _vistas(self, ids):
        """Las películas de la lista que has votado, de tu mejor nota a la peor."""
        vistas = [pid for pid in ids if pid in self.votos]
        vistas.sort(key=lambda p: (-self.votos[p][0], self.fichas.get(p, (None, 0))[1] or 0))
        return [self._fila(p) for p in vistas]

    def pagina_alma(self, uid):
        almas = self.almas
        sus = {pid: nota for pid, nota in self.bd.execute(
            "SELECT pelicula_id, nota FROM votos WHERE usuario_id = ?", (uid,))}
        favoritas = [p for p, n in sus.items() if n >= ALMAS_NOTA_FAN]
        op = opciones_vacias()
        recomendadas = self.recomendar(op, cuantas=40, solo=favoritas)
        for r in recomendadas:
            r["su_nota"] = sus[r["id"]]

        comunes = [p for p in favoritas if p in self.votos]
        coincidencias = sorted((p for p in comunes if self.votos[p][0] >= 8),
                               key=lambda p: -(sus[p] + self.votos[p][0]))
        discrepancias = sorted((p for p in comunes if self.votos[p][0] <= 5),
                               key=lambda p: self.votos[p][0])

        def con_su_nota(p):
            fila = self._fila(p)
            fila["su_nota"] = sus[p]
            return fila

        return {
            "id": uid, "nombre": nombre_alma(almas, uid),
            "afinidad": almas["afinidad"].get(uid), "tu_media": almas["tu_media"].get(uid),
            "comunes": len(comunes), "favoritas": len(favoritas),
            "recomendadas": recomendadas,
            "coincidencias": [con_su_nota(p) for p in coincidencias[:30]],
            "discrepancias": [con_su_nota(p) for p in discrepancias[:15]],
            "url": f"https://www.filmaffinity.com/es/userratings.php?user_id={uid}",
        }

    def pagina_etiqueta(self, eid, nombre=None):
        """Un género, tema, corriente o grupo: lo que te falta ordenado para ti y lo que has visto."""
        if eid.startswith("tmdbgen:"):
            genero = eid.split(":", 1)[1]
            ids = [p for (p,) in self.bd.execute(
                "SELECT fa_id FROM tmdb WHERE ', ' || generos || ', ' LIKE ?",
                (f"%, {genero}, %",))]
            url = None
            nombre = nombre or GENEROS_TMDB.get(genero, genero)
        elif eid.startswith("palabra:"):
            palabra = eid.split(":", 1)[1]
            ids = [p for (p,) in self.bd.execute(
                "SELECT fa_id FROM tmdb_palabras WHERE palabra = ?", (palabra,))]
            url = None
            nombre = nombre or TRADUCCIONES.get(palabra, palabra)
            nombre = nombre[:1].upper() + nombre[1:]
        else:
            ids = [p for (p,) in self.bd.execute(
                "SELECT pelicula_id FROM pelicula_etiqueta WHERE etiqueta_id = ?", (eid,))]
            fila = self.bd.execute("SELECT nombre, tipo, fa_id FROM etiquetas WHERE id = ?",
                                   (eid,)).fetchone()
            nombre = nombre or (fila[0] if fila else eid)
            tipo, fa_id = (fila[1], fila[2]) if fila else (None, None)
            url = {"tema": f"https://www.filmaffinity.com/es/movietopic.php?topic={fa_id}",
                   "grupo": f"https://www.filmaffinity.com/es/movie-group.php?group-id={fa_id}",
                   "genero": f"https://www.filmaffinity.com/es/moviegenre.php?genre={fa_id}",
                   }.get(tipo)
        if not eid.startswith(("tmdbgen:", "palabra:")):
            tipo, fa_id = (fila[1], fila[2]) if fila else (None, None)
        else:
            tipo = fa_id = None
        vistas = self._vistas(ids)
        media = (sum(v["tu_nota"] for v in vistas) / len(vistas)) if vistas else None
        # Su universo: las corrientes vecinas, las películas que hacen de puente y los
        # nombres que más se repiten (universos.py; todo con datos que ya tenemos)
        import universos
        vecinas = universos.vecinas(self, eid, 10, set(ids))
        return {
            "id": eid, "nombre": nombre, "total": len(ids), "vistas": vistas,
            "tu_media": media, "url": url, "tipo": tipo, "fa_id": fa_id,
            "recomendadas": self.recomendar(opciones_vacias(), cuantas=40,
                                            solo=self._solo_peliculas(ids)),
            "vecinas": vecinas,
            "puentes": universos.puentes(self, eid, vecinas),
            "nombres_clave": universos.nombres_clave(self, eid),
        }

    def _solo_peliculas(self, ids):
        """De una corriente, lo que te falta son películas: fuera series, cortos y
        videojuegos, salvo que la corriente sea casi toda de eso (una de series de TV)."""
        def es_pelicula(p):
            tipo = (self.fichas.get(p) or (None,) * 7)[3]
            tipo_t = (self.datos_tmdb.get(p) or (None,) * 7)[3]
            return (tipo not in TIPOS_EXCLUIDOS and tipo not in ("Mediometraje", "Concierto")
                    and tipo_t != "serie" and "serie" not in (tipo or "").lower())
        pelis = [p for p in ids if es_pelicula(p)]
        return pelis if len(pelis) >= 10 or len(pelis) * 2 >= len(ids) else ids

    def _titulo_wikidata(self, pid):
        try:
            fila = self.bd.execute(
                "SELECT titulo_otra FROM relaciones WHERE otra_id = ? AND titulo_otra IS NOT NULL "
                "UNION SELECT titulo FROM relaciones WHERE pelicula_id = ? AND titulo IS NOT NULL "
                "UNION SELECT titulo FROM series_wd WHERE pelicula_id = ? AND titulo IS NOT NULL "
                "LIMIT 1", (pid, pid, pid)).fetchone()
        except sqlite3.OperationalError:
            return None
        return fila[0] if fila else None

    def _mini(self, pid, titulo=None, relacion=None):
        """Lo mínimo para mostrar una película relacionada en una tira de pósters."""
        f = self._fila(pid)
        if f["titulo"].startswith("Película ") and titulo:
            f["titulo"] = titulo
        f["relacion"] = relacion
        f["vista"] = pid in self.votos
        return f

    def relaciones(self, pid):
        """Precuelas, secuelas, remakes, adaptaciones y series de películas (de Wikidata)."""
        grupos = []
        try:
            consultas = [
                ("Anterior", "SELECT otra_id, titulo_otra FROM relaciones "
                             "WHERE pelicula_id = ? AND tipo = 'sigue_a'"),
                ("Continuación", "SELECT pelicula_id, titulo FROM relaciones "
                                 "WHERE otra_id = ? AND tipo = 'sigue_a'"),
                ("Basada en", "SELECT otra_id, titulo_otra FROM relaciones "
                              "WHERE pelicula_id = ? AND tipo = 'basada_en'"),
                ("Versión o remake", "SELECT pelicula_id, titulo FROM relaciones "
                                     "WHERE otra_id = ? AND tipo = 'basada_en'"),
            ]
            vistos = {pid}
            peliculas = []
            for nombre, sql in consultas:
                for otra, titulo in self.bd.execute(sql, (pid,)):
                    if otra not in vistos:
                        vistos.add(otra)
                        peliculas.append(self._mini(otra, titulo, nombre))
            if peliculas:
                grupos.append({"nombre": "Precuelas, secuelas y versiones",
                               "peliculas": peliculas})

            for serie, nombre in self.bd.execute(
                    "SELECT serie, nombre FROM series_wd WHERE pelicula_id = ?", (pid,)):
                miembros = [self._mini(o, t) for o, t in self.bd.execute(
                    "SELECT pelicula_id, titulo FROM series_wd WHERE serie = ?", (serie,))]
                miembros.sort(key=lambda m: m["anio"] or 9999)
                for m in miembros:
                    m["actual"] = m["id"] == pid
                if len(miembros) > 1:
                    grupos.append({"nombre": nombre or "Serie de películas",
                                   "peliculas": miembros})
        except sqlite3.OperationalError:
            pass   # aún no se ha lanzado relaciones_wikidata.py
        return grupos

    # ----- personas y productoras -----

    def _pagina_lista(self, ids):
        """Lo común a las páginas de persona y productora."""
        vistas = self._vistas(ids)
        media = (sum(v["tu_nota"] for v in vistas) / len(vistas)) if vistas else None
        return {"total": len(set(ids)), "vistas": vistas, "tu_media": media,
                "recomendadas": self.recomendar(opciones_vacias(), cuantas=40, solo=ids)}

    def pagina_persona(self, persona):
        fila = self.bd.execute("SELECT nombre, foto FROM personas WHERE id = ?",
                               (persona,)).fetchone()
        nombre, foto = fila if fila else (f"Persona {persona}", None)
        roles = defaultdict(set)
        for fa_id, rol in self.bd.execute(
                "SELECT fa_id, rol FROM creditos WHERE persona_id = ?", (persona,)):
            roles[rol].add(fa_id)
        ids = {p for conjunto in roles.values() for p in conjunto}
        # Lo que TMDb sabe de su filmografía (al_momento.filmografia, guardada un mes)
        fuera = []
        try:
            fila = self.bd.execute("SELECT datos FROM filmografias WHERE persona_id = ?",
                                   (persona,)).fetchone()
        except sqlite3.OperationalError:
            fila = None
        if fila:
            a_fa = dict(self.bd.execute("SELECT tmdb_pelicula, fa_id FROM correspondencias "
                                        "WHERE tmdb_pelicula IS NOT NULL"))
            for p in json.loads(fila[0]):
                fa = a_fa.get(p["tmdb_id"])
                if fa and (fa in self.fichas or fa in self.datos_tmdb):
                    ids.add(fa)
                    roles[p["rol"]].add(fa)
                elif p["votos"] >= 20:
                    fuera.append({
                        "titulo": p["titulo"], "anio": p["anio"],
                        "poster": f"{POSTER_TMDB}{p['poster']}" if p["poster"] else None,
                        "pie": " · ".join(x for x in (str(p["anio"]) if p["anio"] else None,
                                                      p["rol"]) if x),
                        "votos": p["votos"], "tmdb_id": p["tmdb_id"], "id": None})
            fuera.sort(key=lambda p: -p["votos"])
        ids = list(ids)
        pagina = self._pagina_lista(ids)
        pagina["fuera"] = fuera[:24]
        pagina.update({
            "id": persona, "nombre": nombre,
            "foto": f"{FOTO_TMDB}{foto}" if foto else None,
            "roles": [(rol, len(roles[rol])) for rol in ROLES_ORDEN if roles.get(rol)],
            "url": f"https://www.themoviedb.org/person/{persona}?language=es",
        })
        return pagina

    def pagina_productora(self, productora):
        fila = self.bd.execute("SELECT nombre, pais FROM productoras WHERE id = ?",
                               (productora,)).fetchone()
        nombre, pais = fila if fila else (f"Productora {productora}", None)
        ids = [p for (p,) in self.bd.execute(
            "SELECT fa_id FROM pelicula_productora WHERE productora_id = ?", (productora,))]
        pagina = self._pagina_lista(ids)
        pagina.update({"id": productora, "nombre": nombre, "pais": pais,
                       "url": f"https://www.themoviedb.org/company/{productora}?language=es"})
        return pagina

    def buscar_personas(self, texto, limite=12):
        """Personas cuyo nombre contiene lo buscado, de las que más películas tenemos primero."""
        consulta = sin_acentos(texto).strip()
        if len(consulta) < 3:
            return []
        if "indice_personas" in _CACHE:
            self._indice_personas = _CACHE["indice_personas"]
        if not hasattr(self, "_indice_personas"):
            self._indice_personas = _CACHE["indice_personas"] = []
            try:
                filas = self.bd.execute("""
                    SELECT p.id, p.nombre, p.foto, COUNT(DISTINCT c.fa_id),
                           (SELECT rol FROM creditos c2 WHERE c2.persona_id = p.id
                            GROUP BY rol ORDER BY COUNT(*) DESC LIMIT 1)
                    FROM personas p JOIN creditos c ON c.persona_id = p.id
                    GROUP BY p.id
                """).fetchall()
            except sqlite3.OperationalError:
                filas = []
            for pid, nombre, foto, n, rol in filas:
                self._indice_personas.append((pid, nombre, sin_acentos(nombre), foto, n, rol))
        encontradas = []
        for pid, nombre, normal, foto, n, rol in self._indice_personas:
            if consulta in normal:
                if normal.startswith(consulta):
                    orden = 0
                elif (" " + consulta) in normal:
                    orden = 1          # empieza una palabra: «robert» en «Julia Roberts»
                else:
                    orden = 2
                encontradas.append((orden, -n, pid, nombre, foto, rol))
        encontradas.sort()
        return [{"id": pid, "nombre": nombre, "rol": rol, "peliculas": -n,
                 "foto": f"{FOTO_TMDB}{foto}" if foto else None}
                for _, n, pid, nombre, foto, rol in encontradas[:limite]]

    # ----- tus votos desde la aplicación -----

    def _cargar_votos_locales(self):
        """Tus votos con decimales. Ganan a los de FilmAffinity salvo que allí hayas
        cambiado de opinión después (una diferencia de un punto o más, votada allí otro día
        posterior). Antes bastaba la diferencia: al cambiar una nota aquí, hasta que
        llegaba a FilmAffinity, al recargar volvía la de antes."""
        self.bd.execute("CREATE TABLE IF NOT EXISTS votos_locales "
                        "(pelicula_id INTEGER PRIMARY KEY, nota REAL, fecha TEXT)")
        locales = {}
        for pid, nota, fecha in self.bd.execute(
                "SELECT pelicula_id, nota, fecha FROM votos_locales"):
            en_fa = self.votos_fa.get(pid)
            fecha_fa = self.votos.get(pid, (None, None))[1]
            if en_fa is not None and abs(en_fa - nota) >= 1 and (fecha_fa or "") > (fecha or ""):
                continue        # en la web pusiste otra nota: manda la de FilmAffinity
            locales[pid] = nota
            self.votos[pid] = (nota, fecha)
        return locales

    def _aplicar_quitados(self):
        """Las películas a las que quitaste la nota no cuentan como vistas, aunque el gestor
        vuelva a traer de FilmAffinity la nota de antes (si aún no se ha podido quitar allí).
        Si en FilmAffinity la has votado de nuevo después (otra nota, u otro día), manda esa.
        Devuelve {película: nota que FilmAffinity aún tiene y hay que quitar allí}."""
        pendientes = {}
        for pid, momento, nota_antes in self.bd.execute(
                "SELECT pelicula_id, momento, nota_fa FROM quitados").fetchall():
            v = self.votos.get(pid)
            if v is None:
                continue
            if nota_antes is not None:
                sigue = v[0] == nota_antes
            else:
                sigue = (v[1] or "") <= (momento or "")[:10]
            if sigue:
                del self.votos[pid]
                pendientes[pid] = v[0]
        return pendientes

    def votar(self, pid, nota):
        hoy = date.today().isoformat()
        with self.guardando():
            diario.apuntar(self.bd, "voto", pid, nota)
            self.bd.execute("INSERT OR REPLACE INTO votos_locales VALUES (?, ?, ?)",
                            (pid, nota, hoy))
            self.bd.execute("DELETE FROM marcas WHERE pelicula_id = ?", (pid,))
            self.bd.execute("DELETE FROM quitados WHERE pelicula_id = ?", (pid,))
        self.locales[pid] = nota
        self.votos[pid] = (nota, hoy)
        # Si FilmAffinity aún tenía la nota que quitaste, ahora vuelve a contar (y si es
        # distinta de la nueva, se corrige allí como cualquier otro voto)
        nota_fa = self.quitar_en_fa.pop(pid, None)
        if nota_fa is not None:
            self.votos_fa[pid] = nota_fa

    def quitar_voto(self, pid):
        """Deja la película sin tu nota: la de la aplicación y la que venía de FilmAffinity.
        Ya no cuenta como vista. Queda en el diario (para los demás equipos, por Google
        Drive) y, si FilmAffinity la tenía, pendiente de quitarla también allí."""
        en_fa = self.votos_fa.get(pid, self.quitar_en_fa.get(pid))
        with self.guardando():
            momento = diario.apuntar(self.bd, "quitar", pid, en_fa)
            self.bd.execute("DELETE FROM votos_locales WHERE pelicula_id = ?", (pid,))
            self.bd.execute("INSERT OR REPLACE INTO quitados VALUES (?, ?, ?)",
                            (pid, momento, en_fa))
        self.locales.pop(pid, None)
        self.votos.pop(pid, None)
        self.votos_fa.pop(pid, None)
        if en_fa is not None:
            self.quitar_en_fa[pid] = en_fa
        return en_fa is not None

    def quitado_en_fa(self, pid):
        """votar_fa.py ya ha quitado la nota en FilmAffinity: deja de estar pendiente."""
        with self.guardando():
            self.bd.execute("DELETE FROM votos WHERE usuario_id = ? AND pelicula_id = ?",
                            (MI_USUARIO, pid))
        self.quitar_en_fa.pop(pid, None)

    def voto_en_fa(self, pid, nota):
        """votar_fa.py ha puesto ya este voto en FilmAffinity: queda igual que si lo hubiera
        descargado el gestor, así que deja de estar pendiente."""
        hoy = date.today().isoformat()
        with self.guardando():
            self.bd.execute("INSERT OR REPLACE INTO votos (usuario_id, pelicula_id, nota, fecha) "
                            "VALUES (?, ?, ?, ?)", (MI_USUARIO, pid, nota, hoy))
        self.votos_fa[pid] = nota

    def cerrar(self, espera=0):
        """espera: segundos antes de cerrar, para que terminen los hilos que aún la usan
        (al recargar, la ventana puede estar pintando con el recomendador anterior)."""
        if espera:
            temporizador = threading.Timer(espera, self.cerrar)
            temporizador.daemon = True
            temporizador.start()
            return
        with self._cerrojo:
            try:
                self.bd.close()
            except Exception:
                pass

    def borrar_voto(self, pid):
        with self.guardando():
            diario.apuntar(self.bd, "voto", pid, None)
            self.bd.execute("DELETE FROM votos_locales WHERE pelicula_id = ?", (pid,))
        self.locales.pop(pid, None)
        if pid in self.votos_fa:
            fila = self.bd.execute("SELECT nota, fecha FROM votos WHERE usuario_id = ? "
                                   "AND pelicula_id = ?", (MI_USUARIO, pid)).fetchone()
            self.votos[pid] = tuple(fila)
        else:
            self.votos.pop(pid, None)

    def votos_pendientes_fa(self):
        """Lo que has votado en la aplicación y aún falta votar (o corregir) en FilmAffinity."""
        pendientes = []
        for pid, en_fa in self.quitar_en_fa.items():
            fila = self._fila(pid)
            momento = self.bd.execute("SELECT momento FROM quitados WHERE pelicula_id = ?",
                                      (pid,)).fetchone()
            fila.update({"para_fa": None, "en_fa": en_fa, "quitar": True,
                         "url": f"https://www.filmaffinity.com/es/film{pid}.html",
                         "fecha_voto": (momento[0] or "")[:10] if momento else ""})
            pendientes.append(fila)
        for pid in self.locales:
            v = self.estado_voto(pid)
            if v["pendiente_fa"]:
                fila = self._fila(pid)
                fila.update({"para_fa": v["para_fa"], "en_fa": v["en_fa"],
                             "url": f"https://www.filmaffinity.com/es/film{pid}.html",
                             "fecha_voto": self.votos[pid][1]})
                pendientes.append(fila)
        pendientes.sort(key=lambda f: f["fecha_voto"] or "", reverse=True)
        return pendientes

    def estado_voto(self, pid):
        """Tu nota y si coincide con la de FilmAffinity."""
        nota = self.votos.get(pid, (None,))[0]
        en_fa = self.votos_fa.get(pid)
        local = pid in self.locales
        # Si en FilmAffinity ya tienes una de las dos notas enteras más cercanas, vale
        compatibles = {math.floor(nota), math.ceil(nota)} if nota is not None else set()
        pendiente = local and (en_fa is None or en_fa not in compatibles)
        return {"nota": nota, "en_fa": en_fa, "local": local,
                "para_fa": nota_para_fa(nota) if nota is not None else None,
                "pendiente_fa": pendiente,
                # Le quitaste la nota y FilmAffinity aún la tiene (la que sería)
                "quitar_fa": self.quitar_en_fa.get(pid)}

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

def imprimir_volver(volver, cuantas=None):
    lista = volver["lista"][:cuantas] if cuantas else volver["lista"]
    if not lista and not volver["destacada"]:
        return
    print(f"Para volver a ver: {volver['reencuentros']} reencuentros y "
          f"{volver['segundas']} segundas oportunidades"
          + (f" ({volver['retiradas']} retiradas)" if volver["retiradas"] else "") + "\n")
    if volver["destacada"]:
        v = volver["destacada"]
        print("  Esta no la disfrutaste demasiado...")
        print(f"  >> {v['titulo']} ({v['anio']})  [{v['id']}]")
        print(f"     {v['motivo']}\n")
    for v in lista:
        marca = "2ª" if v["clase"] == "segunda" else " *"
        print(f"  {marca} {v['titulo']} ({v['anio']})  [{v['id']}]")
        print(f"     {v['motivo']}")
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
        imprimir_volver(rec.volver_a_ver(), 30)
        return

    filtros = [modo for modo in ("series", "documentales") if op[modo]]
    if op["joyas"]:
        filtros.append("joyas poco conocidas")
    if op["antes_de"]:
        filtros.append(f"anteriores a {op['antes_de']}")
    if op["decada"]:
        filtros.append(f"años {op['decada'] % 100:02d}")
    if op["pais"]:
        filtros.append(f"de {op['pais']}")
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

    imprimir_volver(rec.volver_a_ver(3, recordar=False))


if __name__ == "__main__":
    main()
