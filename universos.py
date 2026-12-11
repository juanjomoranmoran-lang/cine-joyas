"""
Universos de corrientes: cómo se relacionan entre sí los géneros, temas, grupos y palabras
clave, y las películas que los unen.

Todo sale de lo que ya hay en la base de datos (los rasgos del recomendador): no pide nada
a internet. Lo usa la ventana para:
  - la estantería «Corrientes para ti» de Sugerencias,
  - el mapa de corrientes (todas, con sus vecinas),
  - el universo de cada corriente (vecinas, puentes, nombres clave),
  - las maratones (unas pocas películas de una corriente para ver seguidas).

Ids de corriente: los de la tabla etiquetas ('tema:150356', 'grupo:933', 'genero:...'),
'tmdbgen:Terror' para un género de TMDb y 'palabra:giallo' para una palabra clave de TMDb.
"""
import json
import math
import random
from collections import Counter, defaultdict

import config
import recomendador as R

# Rasgos que pueden ser una corriente (los de década, país o persona no lo son)
TIPOS_CORRIENTE = ("tema", "grupo", "palabra", "genero")
MINIMO_PELICULAS = 6          # por debajo, no merece la pena como corriente
MAXIMO_GENERICO = 0.20        # un rasgo en más del 20 % de las películas no dice nada
TAM_MARATON = 5

_INDICE = {}


# ---------- ids y nombres ----------

def rasgo_de(eid):
    """El id de la ventana -> el rasgo del recomendador."""
    if eid.startswith("tmdbgen:"):
        return "genero:" + eid.split(":", 1)[1]
    return eid


def eid_de(rasgo):
    """El rasgo del recomendador -> el id que entiende la ventana."""
    if rasgo.startswith("genero:"):
        return "tmdbgen:" + rasgo.split(":", 1)[1]
    return rasgo


def nombre(rec, rasgo):
    # Los géneros de FilmAffinity ('genero:DR') tienen su nombre en la tabla etiquetas
    texto = rec.nombres_etiquetas.get(rasgo) or R.nombre_rasgo(rasgo, rec.nombres_etiquetas)
    if rasgo.startswith("palabra:"):
        texto = texto[:1].upper() + texto[1:]
    return texto


def tipo_legible(rasgo):
    return {"tema": "Tema de FilmAffinity", "grupo": "Grupo de FilmAffinity",
            "palabra": "Palabra clave", "genero": "Género"}.get(rasgo.split(":", 1)[0], "")


# ---------- índice: de cada rasgo, sus películas ----------

# Formatos y datos técnicos, no corrientes: no salen como vecinas ni en el mapa
FORMATOS = {"Cortometraje", "Mediometraje", "Interactivo", "Vídeo musical", "Videoclip",
            "Episodio", "Concierto", "Show"}
NOMBRES_NO_CORRIENTE = {"escena durante los créditos", "escena tras los créditos", "secuela",
                        "precuela", "remake", "cortometraje", "mediometraje", "videoclip",
                        "dirigida por mujeres", "basada en una novela o libro"}


def indice(rec):
    """{rasgo: set(películas)}; se rehace solo cuando cambian los datos."""
    clave = id(rec.rasgos)
    if _INDICE.get("clave") != clave:
        inverso = defaultdict(set)
        for pid, rasgos in rec.rasgos.items():
            for r in rasgos:
                if r.split(":", 1)[0] in TIPOS_CORRIENTE:
                    inverso[r].add(pid)
        # Fuera lo que es un formato (la mitad o más son cortos, videojuegos, videoclips...)
        # o un dato técnico («escena tras los créditos», «secuela»)
        for r in list(inverso):
            pelis = inverso[r]
            formato = sum(1 for p in pelis
                          if (rec.fichas.get(p) or (None,) * 7)[3] in FORMATOS)
            if formato * 2 >= len(pelis) or nombre(rec, r).lower() in NOMBRES_NO_CORRIENTE:
                del inverso[r]
        _INDICE.clear()
        _INDICE.update(clave=clave, inverso=dict(inverso),
                       total=max(len(rec.rasgos), 1))
    return _INDICE["inverso"]


def miembros(rec, eid):
    pelis = indice(rec).get(rasgo_de(eid))
    if pelis is None and not eid.startswith(("tmdbgen:", "palabra:")):
        # Los géneros de FilmAffinity no son rasgos del recomendador: a la base de datos
        pelis = {p for (p,) in rec.bd.execute(
            "SELECT pelicula_id FROM pelicula_etiqueta WHERE etiqueta_id = ?", (eid,))}
    return pelis or set()


def _clave_nombre(texto):
    """Para no repetir la misma corriente con dos nombres: «Asesinos en serie» y «asesino
    en serie», «Surrealismo» y «surrealista», «Nochevieja» y «Nochevieja / Año nuevo»."""
    palabras = R.sin_acentos(texto).lower().replace("/", " ").replace("-", " ").split()
    return " ".join(p[:7] for p in palabras)


def _repetida(clave, vistas):
    return any(clave == v or clave.startswith(v + " ") or v.startswith(clave + " ")
               for v in vistas)


def _generico(rasgo, n):
    return n > MAXIMO_GENERICO * _INDICE["total"]


# ---------- vecinas y puentes ----------

def _legible(rasgo):
    """Una frase de TMDb sin traducir («black gloves») no se enseña como corriente; una sola
    palabra sí, que suele ser un nombre propio («django», «eurowestern»)."""
    if not rasgo.startswith("palabra:"):
        return True
    valor = rasgo.split(":", 1)[1]
    return valor in R.TRADUCCIONES or " " not in valor


def vecinas(rec, eid, cuantas=8, pelis=None, tipos=TIPOS_CORRIENTE):
    """Las corrientes que más comparten con esta, más allá de lo esperable por azar.
    tipos: de qué clase pueden ser (el mapa solo usa temas, grupos y géneros).
    [{id, nombre, tipo, comunes, total}]"""
    inv = indice(rec)
    propio = rasgo_de(eid)
    pelis = pelis if pelis is not None else miembros(rec, eid)
    if not pelis:
        return []
    total = _INDICE["total"]
    cuenta = Counter()
    for pid in pelis:
        for r in rec.rasgos.get(pid, ()):
            if r != propio and r.split(":", 1)[0] in tipos and _legible(r):
                cuenta[r] += 1
    minimo = max(2, math.ceil(0.03 * len(pelis)))
    puntuadas = []
    for r, comunes in cuenta.items():
        tam = len(inv.get(r, ()))
        if comunes < minimo or tam < MINIMO_PELICULAS or _generico(r, tam):
            continue
        sorpresa = comunes * total / (len(pelis) * tam)     # > 1: más de lo esperable
        if sorpresa <= 1.5:
            continue
        # Cuánto se solapan de verdad (coseno): así un género enorme como «Terror» no
        # gana a «Whodunit» solo por tamaño
        puntuadas.append((comunes / math.sqrt(len(pelis) * tam), r, comunes, tam))
    puntuadas.sort(reverse=True)
    # Ni ella misma con otro nombre, ni la misma vecina dos veces (el tema «Giallo» y la
    # palabra «giallo»), y como mucho dos géneros, que dicen poco
    vistos, salida, generos = {_clave_nombre(nombre(rec, propio))}, [], 0
    for _, r, comunes, tam in puntuadas:
        n = nombre(rec, r)
        clave = _clave_nombre(n)
        if _repetida(clave, vistos):
            continue
        if r.startswith("genero:"):
            if generos == 2:
                continue
            generos += 1
        vistos.add(clave)
        salida.append({"id": eid_de(r), "nombre": n, "tipo": tipo_legible(r),
                       "comunes": comunes, "total": tam})
        if len(salida) == cuantas:
            break
    return salida


def puentes(rec, eid, lista_vecinas, cuantos=6):
    """Para las vecinas más fuertes, la película que mejor une las dos corrientes
    (la que más te puede gustar de las que no has visto; si ya las viste todas, tu favorita)."""
    propias = miembros(rec, eid)
    salida, usadas = [], set()
    for v in lista_vecinas:
        comunes = (propias & miembros(rec, v["id"])) - usadas
        if not comunes:
            continue
        mejor = rec.recomendar(R.opciones_vacias(), cuantas=1, solo=comunes)
        if mejor:
            pid = mejor[0]["id"]
        else:
            vistas = [p for p in comunes if p in rec.votos]
            if not vistas:
                continue
            pid = max(vistas, key=lambda p: rec.votos[p][0])
        usadas.add(pid)
        fila = rec._fila(pid)
        fila["pie"] = f"también {v['nombre']}"
        fila["vista"] = pid in rec.votos
        salida.append(fila)
        if len(salida) == cuantos:
            break
    return salida


def _es_serie(rec, pid):
    tipo = (rec.fichas.get(pid) or (None,) * 7)[3]
    tipo_t = (rec.datos_tmdb.get(pid) or (None,) * 7)[3]
    return tipo_t == "serie" or "serie" in (tipo or "").lower()


def _clave_nombre(nombre):
    """«Jean-Pierre Melville» y «Jean Pierre Melville» son la misma persona."""
    return " ".join(R.sin_acentos(nombre).replace("-", " ").replace(".", " ").split())


def nombres_clave(rec, eid, cuantos=8):
    """Directores y demás nombres que más se repiten en la corriente.
    [{nombre, persona (id o None), cuantas, rol}]"""
    pelis = miembros(rec, eid)
    directores, como_se_escribe = Counter(), {}
    for pid in pelis:
        for d in (rec.fichas.get(pid, (None,) * 7)[6] or "").split(", "):
            if d:
                clave = _clave_nombre(d)
                directores[clave] += 1
                como_se_escribe.setdefault(clave, d)
    otros = Counter()
    for pid in pelis:
        for r in rec.rasgos.get(pid, ()):
            if r.startswith("persona:"):
                otros[r] += 1
    # El id de persona (para abrir su página) de quien también aparece entre los rasgos
    ids = {}
    for r in otros:
        nom = rec.nombres_etiquetas.get(r)
        if nom:
            ids.setdefault(_clave_nombre(nom), int(r.split(":", 1)[1]))
    salida = [{"nombre": como_se_escribe[d], "persona": ids.get(d), "cuantas": n,
               "rol": "Dirección"}
              for d, n in directores.most_common(cuantos) if n >= 2]
    ya = {_clave_nombre(s["nombre"]) for s in salida}
    for r, n in otros.most_common(cuantos * 2):
        nom = rec.nombres_etiquetas.get(r)
        if n < 2 or not nom or _clave_nombre(nom) in ya:
            continue
        ya.add(_clave_nombre(nom))
        salida.append({"nombre": nom, "persona": int(r.split(":", 1)[1]), "cuantas": n,
                       "rol": None})
        if len(salida) >= cuantos * 2:
            break
    return salida


# ---------- corrientes para ti y mapa ----------

def _resumen(rec, rasgo, pelis, fuera):
    vistas = [p for p in pelis if p in rec.votos]
    faltan = len(pelis - set(rec.votos) - fuera)
    media = sum(rec.votos[p][0] for p in vistas) / len(vistas) if vistas else None
    # Póster: tu favorita de la corriente o, si no has visto ninguna, la mejor valorada
    candidatas = sorted(vistas, key=lambda p: -rec.votos[p][0])[:3] or sorted(
        pelis, key=lambda p: -((rec.fichas.get(p) or (None,) * 7)[4] or 0))[:3]
    poster = next((rec.poster(p) for p in candidatas if rec.poster(p)), None)
    return {"id": eid_de(rasgo), "nombre": nombre(rec, rasgo), "tipo": tipo_legible(rasgo),
            "total": len(pelis), "vistas": len(vistas), "faltan": faltan,
            "media": media, "afinidad": rec.afinidad.get(rasgo), "poster": poster}


def corrientes_para_ti(rec, cuantas=12):
    """Las corrientes (temas y grupos de FilmAffinity, y palabras clave muy concretas) que
    más encajan contigo y en las que aún te queda mucho por ver."""
    inv = indice(rec)
    fuera = rec.marcadas()
    puntuadas = []
    for r, pelis in inv.items():
        tipo = r.split(":", 1)[0]
        if (tipo == "genero" or len(pelis) < MINIMO_PELICULAS or _generico(r, len(pelis))
                or not _legible(r)):
            continue
        afinidad = rec.afinidad.get(r)
        if afinidad is None or afinidad <= 0:
            continue
        faltan = len(pelis - set(rec.votos) - fuera)
        if faltan < 3:
            continue
        # Los temas y grupos de FilmAffinity pesan más que una palabra clave suelta
        peso = 1.0 if tipo in ("tema", "grupo") else 0.6
        puntuadas.append((peso * afinidad * math.log1p(faltan), r))
    puntuadas.sort(reverse=True)
    vistos, salida, palabras = set(), [], 0
    for _, r in puntuadas:
        n = _clave_nombre(nombre(rec, r))
        if _repetida(n, vistos):
            continue
        if r.startswith("palabra:"):          # pocas: los temas y grupos dicen más
            if palabras == 3:
                continue
            palabras += 1
        vistos.add(n)
        salida.append(_resumen(rec, r, inv[r], fuera))
        if len(salida) == cuantas:
            break
    return salida


def mapa(rec, tipos=("tema", "grupo")):
    """Todas las corrientes de FilmAffinity que conozco con algo de peso, de la que más
    te gusta a la que menos, con sus vecinas más claras."""
    inv = indice(rec)
    fuera = rec.marcadas()
    salida = []
    for r, pelis in inv.items():
        if r.split(":", 1)[0] not in tipos or len(pelis) < MINIMO_PELICULAS:
            continue
        fila = _resumen(rec, r, pelis, fuera)
        fila["vecinas"] = vecinas(rec, fila["id"], 4, pelis, ("tema", "grupo", "genero"))
        salida.append(fila)
    salida.sort(key=lambda c: (-(c["afinidad"] or 0) if c["afinidad"] is not None else 1,
                               -c["total"]))
    return salida


# ---------- maratones ----------

def _clave_maraton(eid):
    return f"maraton:{eid}"


def maraton(rec, eid, nueva=False, orden=None):
    """Unas pocas películas de la corriente para verlas seguidas. Se guarda (en ajustes) para
    que no cambie cada vez que entras; con nueva=True se monta otra.
    orden: 'entrada' (de la más accesible a la más rara) o 'cronologico'.
    -> {"orden", "peliculas": [fila + "vista"], "vistas": n} o None si no hay bastantes."""
    try:
        guardada = json.loads(config.leer(_clave_maraton(eid)) or "null")
    except ValueError:
        guardada = None
    if nueva or not guardada or not guardada.get("ids"):
        pelis = miembros(rec, eid)
        anteriores = set((guardada or {}).get("ids", [])) if nueva else set()
        # Una maratón es de películas: las series solo entran si no hay bastantes películas
        solo_pelis = {p for p in pelis if not _es_serie(rec, p)}
        if len(solo_pelis) >= 3:
            pelis = solo_pelis
        candidatas = rec.recomendar(R.opciones_vacias(), cuantas=24, solo=pelis - anteriores)
        if len(candidatas) < 3 and anteriores:          # se acabaron: vuelve a empezar
            candidatas = rec.recomendar(R.opciones_vacias(), cuantas=24, solo=pelis)
        if len(candidatas) < 3:
            return None
        azar = random.Random()
        mejores = candidatas[:12]
        azar.shuffle(mejores)
        elegidas, directores = [], Counter()
        for r in mejores + candidatas[12:]:          # como mucho una por director
            if any(directores[d] for d in r["directores"]):
                continue
            elegidas.append(r["id"])
            for d in r["directores"]:
                directores[d] += 1
            if len(elegidas) == TAM_MARATON:
                break
        guardada = {"ids": elegidas, "orden": orden or (guardada or {}).get("orden", "entrada")}
    elif orden:
        guardada["orden"] = orden
    config.guardar(_clave_maraton(eid), json.dumps(guardada))

    filas = []
    for pid in guardada["ids"]:
        f = rec._fila(pid)
        f["vista"] = pid in rec.votos
        datos = rec.fichas.get(pid) or (None,) * 7
        t = rec.datos_tmdb.get(pid) or (None,) * 7
        f["_conocida"] = datos[5] or (t[2] or 0) * 3       # votos FA (o TMDb, que son menos)
        filas.append(f)
    if guardada["orden"] == "cronologico":
        filas.sort(key=lambda f: f["anio"] or 9999)
    else:
        filas.sort(key=lambda f: -(f["_conocida"] or 0))
    for i, f in enumerate(filas, 1):
        partes = [f"{i}.", str(f["anio"]) if f["anio"] else None]
        if f["tu_nota"] is None and f["vista"]:
            partes.append("· vista")
        if f["tu_nota"] is not None:
            partes.append(f"· tu nota {R.nota_corta(f['tu_nota'])}")
        f["pie"] = " ".join(p for p in partes if p)
    return {"orden": guardada["orden"], "peliculas": filas,
            "vistas": sum(1 for f in filas if f["vista"])}


# ---------- corrientes que descarga el gestor ----------

CLAVE_EXTRA = "corrientes_extra"


def extra():
    """Corrientes añadidas por ti: [(tipo, fa_id, nombre)]."""
    try:
        return [tuple(c) for c in json.loads(config.leer(CLAVE_EXTRA) or "[]")]
    except ValueError:
        return []


def todas_las_corrientes():
    """Las de serie (descargar_corrientes.CORRIENTES) y las tuyas, sin repetir."""
    from descargar_corrientes import CORRIENTES
    vistas, salida = set(), []
    for c in list(CORRIENTES) + extra():
        if (c[0], c[1]) not in vistas:
            vistas.add((c[0], c[1]))
            salida.append(c)
    return salida


def cuantas_de_serie():
    from descargar_corrientes import CORRIENTES
    return len(CORRIENTES)


def leer_enlace(texto):
    """Un enlace (o un id) de FilmAffinity -> ('tema', 150356) / ('grupo', 933), o None."""
    import re
    texto = (texto or "").strip()
    m = re.search(r"topic=(\d+)", texto) or re.search(r"^tema:(\d+)$", texto)
    if m:
        return "tema", int(m.group(1))
    m = re.search(r"group-id=(\d+)", texto) or re.search(r"^grupo:(\d+)$", texto)
    if m:
        return "grupo", int(m.group(1))
    return None


def descargando(tipo, fa_id):
    return any((c[0], c[1]) == (tipo, int(fa_id)) for c in todas_las_corrientes())


def anadir(tipo, fa_id, nombre_corriente):
    lista = extra()
    if any((c[0], c[1]) == (tipo, int(fa_id)) for c in lista):
        return False
    lista.append((tipo, int(fa_id), nombre_corriente or f"{tipo} {fa_id}"))
    config.guardar(CLAVE_EXTRA, json.dumps(lista, ensure_ascii=False))
    return True


def quitar(tipo, fa_id):
    lista = [c for c in extra() if (c[0], c[1]) != (tipo, int(fa_id))]
    config.guardar(CLAVE_EXTRA, json.dumps(lista, ensure_ascii=False))


# ---------- tus géneros y corrientes favoritos ----------
# Se eligen al empezar (y en Ajustes). Le dan al recomendador una pista desde el primer
# minuto, antes de que tus votos digan nada, y pesan siempre un poco a favor.

CLAVE_PREFERIDAS = "preferidas"
EMPUJE_PREFERIDA = 1.0        # en las mismas unidades que la afinidad (puntos sobre tu media)
AMPLITUD_NICHO = 0.05         # hasta un 5 % de las películas, una favorita empuja entera
# (además, recomendador.CUOTA_PREFERIDAS les asegura una de cada 4 recomendaciones)

# Los géneros tal como los escribe TMDb en español
GENEROS = ["Drama", "Comedia", "Suspense", "Terror", "Crimen", "Misterio", "Ciencia ficción",
           "Fantasía", "Aventura", "Acción", "Romance", "Bélica", "Western", "Historia",
           "Animación", "Música", "Documental", "Familia"]
NOMBRE_GENERO = {"Suspense": "Suspense / thriller"}   # TMDb en español llama así al thriller


def opciones_preferidas():
    """[(grupo, [(rasgo, nombre)])] para el selector."""
    corrientes = [(f"{t}:{i}", n) for t, i, n in todas_las_corrientes()]
    return [("Géneros", [(f"genero:{g}", NOMBRE_GENERO.get(g, g)) for g in GENEROS]),
            ("Corrientes", corrientes)]


def preguntadas():
    """¿Has elegido ya (aunque fuera ninguna)?"""
    return config.leer(CLAVE_PREFERIDAS) is not None


def preferidas():
    try:
        return set(json.loads(config.leer(CLAVE_PREFERIDAS) or "[]"))
    except ValueError:
        return set()


def guardar_preferidas(rasgos, rec=None):
    config.guardar(CLAVE_PREFERIDAS, json.dumps(sorted(rasgos), ensure_ascii=False))
    if rec is not None:
        aplicar_preferidas(rec)


def aplicar_preferidas(rec):
    """La afinidad del recomendador = la que sale de tus votos + un empujón a tus favoritas."""
    base = getattr(rec, "afinidad_votos", None)
    if base is None:
        base = rec.afinidad_votos = dict(rec.afinidad)
    elegidas = preferidas()
    afinidad = dict(base)
    for r in elegidas:
        afinidad[r] = max(afinidad.get(r, 0.0), 0.0) + EMPUJE_PREFERIDA
    rec.afinidad = afinidad
    rec.preferidas = frozenset(elegidas)
    # Cuánto empuja cada una en la nota: entera una corriente concreta (Giallo, 1 % de las
    # películas); menos un género enorme (Comedia, 20 %), que si no lo inunda todo
    total = max(len(rec.rasgos), 1)
    cuantas = Counter()
    for rasgos in rec.rasgos.values():
        for r in elegidas.intersection(rasgos):
            cuantas[r] += 1
    rec.peso_preferidas = {r: min(1.0, math.sqrt(AMPLITUD_NICHO * total / max(cuantas[r], 1)))
                           for r in elegidas}
