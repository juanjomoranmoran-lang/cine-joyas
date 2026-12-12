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


def _clave_persona(nombre):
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
                clave = _clave_persona(d)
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
            ids.setdefault(_clave_persona(nom), int(r.split(":", 1)[1]))
    salida = [{"nombre": como_se_escribe[d], "persona": ids.get(d), "cuantas": n,
               "rol": "Dirección"}
              for d, n in directores.most_common(cuantos) if n >= 2]
    ya = {_clave_persona(s["nombre"]) for s in salida}
    for r, n in otros.most_common(cuantos * 2):
        nom = rec.nombres_etiquetas.get(r)
        if n < 2 or not nom or _clave_persona(nom) in ya:
            continue
        ya.add(_clave_persona(nom))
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
# Unas pocas películas para ver seguidas. El id de una maratón es el de una corriente
# ('tema:150356', 'palabra:giallo', 'tmdbgen:Terror'), el de un director
# ('director:Mario Bava') o el cruce de dos corrientes vecinas
# ('cruce:tema:150356|tema:471512': las películas que son de las dos).

MINIMO_MARATON = 3            # sin al menos 3 películas sin ver, no hay maratón
TOPE_CRUCES = 3               # en «Maratones para ti», como mucho 3 cruces...
TOPE_DIRECTORES = 1           # ...y un ciclo de director
_DIRECTORES = {}
NO_MARATON = FORMATOS | R.TIPOS_EXCLUIDOS     # ni cortos, ni videojuegos, ni videoclips


def _clave_maraton(eid):
    return f"maraton:{eid}"


def partes_cruce(eid):
    """Las dos corrientes de un cruce; la palabra clave, si la hay, en segundo lugar
    («Giallo + Whodunit»)."""
    return sorted(eid.split(":", 1)[1].split("|", 1), key=lambda p: p.startswith("palabra:"))


def id_cruce(a, b):
    return "cruce:" + "|".join(sorted((a, b)))


def _por_director(rec):
    """{director: set(películas)}; se rehace solo cuando cambian los datos."""
    clave = id(rec.rasgos)
    if _DIRECTORES.get("clave") != clave:
        inverso = defaultdict(set)
        for pid, (titulo, anio, pais, tipo, *_resto) in rec.fichas.items():
            for d in (_resto[-1] or "").split(", "):
                if d:
                    inverso[d].add(pid)
        _DIRECTORES.clear()
        _DIRECTORES.update(clave=clave, inverso=dict(inverso))
    return _DIRECTORES["inverso"]


def miembros_maraton(rec, eid):
    if eid.startswith("cruce:"):
        a, b = partes_cruce(eid)
        return miembros(rec, a) & miembros(rec, b)
    if eid.startswith("director:"):
        return set(_por_director(rec).get(eid.split(":", 1)[1], ()))
    return miembros(rec, eid)


def nombre_maraton(rec, eid):
    if eid.startswith("cruce:"):
        return " + ".join(nombre(rec, rasgo_de(p)) for p in partes_cruce(eid))
    if eid.startswith("director:"):
        return "Ciclo " + eid.split(":", 1)[1]
    return nombre(rec, rasgo_de(eid))


def corrientes_de(eid):
    """Las corrientes que hay detrás de una maratón (para enlazar a su página)."""
    if eid.startswith("cruce:"):
        return partes_cruce(eid)
    if eid.startswith("director:"):
        return []
    return [eid]


def _sin_ver(rec, pelis, fuera=None):
    """Las películas (no series, salvo que falten películas) que aún no has visto."""
    fuera = rec.marcadas() if fuera is None else fuera
    libres = {p for p in pelis - set(rec.votos) - fuera
              if (rec.fichas.get(p) or (None,) * 7)[3] not in NO_MARATON}
    solo_pelis = {p for p in libres if not _es_serie(rec, p)}
    return solo_pelis if len(solo_pelis) >= MINIMO_MARATON else libres


def _gusto(rec, rasgo):
    """Cuánto te gusta una corriente según tus votos (sin el empujón de tus favoritas),
    y si la marcaste como favorita."""
    base = getattr(rec, "afinidad_votos", None) or rec.afinidad
    return base.get(rasgo, 0.0), rasgo in getattr(rec, "preferidas", ())


def _media(rec, pelis):
    vistas = [rec.votos[p][0] for p in pelis if p in rec.votos]
    return (sum(vistas) / len(vistas), len(vistas)) if vistas else (None, 0)


def porque_maraton(rec, eid, pelis=None):
    """Una o dos frases: por qué te propongo esta maratón."""
    pelis = miembros_maraton(rec, eid) if pelis is None else pelis
    media, vistas = _media(rec, pelis)
    sobre = (f"les das un {R.nota_es(media)} de media (tu media general es "
             f"{R.nota_es(rec.media)})" if media is not None and vistas >= 3 else None)
    if eid.startswith("cruce:"):
        a, b = (nombre(rec, rasgo_de(p)) for p in partes_cruce(eid))
        favoritas = [nombre(rec, rasgo_de(p)) for p in partes_cruce(eid)
                     if rasgo_de(p) in getattr(rec, "preferidas", ())]
        texto = f"Donde se cruzan {a} y {b}: películas que son de las dos corrientes."
        if favoritas:
            texto += f" {' y '.join(favoritas)} {'está' if len(favoritas) == 1 else 'están'} " \
                     "entre tus favoritas."
        elif sobre:
            texto += f" De las que has visto, {sobre}."
        return texto
    if eid.startswith("director:"):
        quien = eid.split(":", 1)[1]
        return (f"Has visto {vistas} de {quien} y {sobre}." if sobre else
                f"Un ciclo de {quien}, de quien aún te queda mucho por ver.")
    gusto, favorita = _gusto(rec, rasgo_de(eid))
    if favorita and sobre:
        return f"La marcaste entre tus favoritas y, de las que has visto, {sobre}."
    if favorita:
        return "La marcaste entre tus favoritas."
    if sobre:
        return f"De las que has visto, {sobre}."
    return "Encaja con lo que sueles votar alto."


def _elegir(rec, eid, pelis, quitar=(), cuantas=TAM_MARATON, ya=()):
    """Las mejores para ti entre las que no has visto, con algo de azar entre las primeras
    y como mucho una por director (salvo en un ciclo de director)."""
    candidatas = rec.recomendar(R.opciones_vacias(), cuantas=30,
                                solo=_sin_ver(rec, pelis) - set(quitar) - set(ya))
    if not candidatas:
        return []
    mejores = candidatas[:12]
    random.Random().shuffle(mejores)
    ciclo = eid.startswith("director:")
    directores = Counter(d for pid in ya
                         for d in ((rec.fichas.get(pid) or (None,) * 7)[6] or "").split(", ")
                         if d)
    elegidas = []
    for r in mejores + candidatas[12:]:
        if not ciclo and any(directores[d] for d in r["directores"]):
            continue
        elegidas.append(r["id"])
        for d in r["directores"]:
            directores[d] += 1
        if len(elegidas) == cuantas:
            break
    return elegidas


def _leer_guardada(eid):
    try:
        guardada = json.loads(config.leer(_clave_maraton(eid)) or "null")
    except ValueError:
        guardada = None
    return guardada if isinstance(guardada, dict) and guardada.get("ids") else None


def maraton(rec, eid, nueva=False, orden=None, cambiar=None, guardar=True, evitar=()):
    """Unas pocas películas para verlas seguidas. Se guarda (en ajustes) para que no cambie
    cada vez que entras; con nueva=True se monta otra; con cambiar=pid se sustituye solo esa.
    evitar: películas que, al montarla por primera vez, mejor no repetir (las de otras
    maratones de la misma estantería).
    orden: 'entrada' (de la más conocida, la puerta de entrada, a la más rara) o
    'cronologico'.
    -> {"id", "nombre", "porque", "orden", "peliculas": [fila + "vista"], "vistas": n,
        "corrientes": [ids]} o None si no hay bastantes."""
    guardada = _leer_guardada(eid)
    pelis = None
    if nueva or not guardada:
        pelis = miembros_maraton(rec, eid)
        anteriores = set(guardada["ids"]) if (nueva and guardada) else set()
        elegidas = _elegir(rec, eid, pelis, quitar=anteriores | set(evitar))
        if len(elegidas) < TAM_MARATON and evitar:
            elegidas = _elegir(rec, eid, pelis, quitar=anteriores)
        if len(elegidas) < MINIMO_MARATON and anteriores:      # se acabaron: vuelve a empezar
            elegidas = _elegir(rec, eid, pelis)
        if len(elegidas) < MINIMO_MARATON:
            return None
        por_defecto = "cronologico" if eid.startswith("director:") else "entrada"
        guardada = {"ids": elegidas,
                    "orden": orden or (guardada or {}).get("orden", por_defecto)}
    elif cambiar in guardada["ids"]:
        pelis = miembros_maraton(rec, eid)
        descartadas = set(guardada.get("descartadas", [])) | {cambiar}
        resto = [p for p in guardada["ids"] if p != cambiar]
        nueva_peli = _elegir(rec, eid, pelis, quitar=descartadas, cuantas=1, ya=resto)
        if not nueva_peli:
            return maraton(rec, eid, guardar=False)              # no hay otra: se queda igual
        guardada["ids"] = [nueva_peli[0] if p == cambiar else p for p in guardada["ids"]]
        guardada["descartadas"] = sorted(descartadas)[-40:]
    if orden:
        guardada["orden"] = orden
    if guardar:
        config.guardar(_clave_maraton(eid), json.dumps(guardada))

    filas = []
    for pid in guardada["ids"]:
        f = rec._fila(pid)
        f["vista"] = pid in rec.votos or rec.marca(pid) == "vista"
        datos = rec.fichas.get(pid) or (None,) * 7
        t = rec.datos_tmdb.get(pid) or (None,) * 7
        f["_conocida"] = datos[5] or (t[2] or 0) * 3       # votos FA (o TMDb, que son menos)
        filas.append(f)
    if guardada["orden"] == "cronologico":
        filas.sort(key=lambda f: f["anio"] or 9999)
    else:
        filas.sort(key=lambda f: -(f["_conocida"] or 0))
    for i, f in enumerate(filas, 1):
        f["numero"] = i
        partes = [f"{i}.", str(f["anio"]) if f["anio"] else None]
        if f["tu_nota"] is not None:
            partes.append(f"· tu nota {R.nota_corta(f['tu_nota'])}")
        elif f["vista"]:
            partes.append("· vista")
        f["pie"] = " ".join(p for p in partes if p)
    return {"id": eid, "nombre": nombre_maraton(rec, eid),
            "porque": porque_maraton(rec, eid, pelis),
            "orden": guardada["orden"], "peliculas": filas,
            "vistas": sum(1 for f in filas if f["vista"]),
            "corrientes": corrientes_de(eid)}


def cruces(rec, eid, cuantos=3, lista_vecinas=None):
    """Las corrientes vecinas con las que esta da para una maratón cruzada:
    [{id (de la maratón), nombre, faltan}]."""
    if eid.startswith(("cruce:", "director:")):
        return []
    propias = miembros(rec, eid)
    fuera = rec.marcadas()
    if lista_vecinas is None:
        lista_vecinas = vecinas(rec, eid, 8, propias, ("tema", "grupo", "palabra"))
    salida = []
    for v in lista_vecinas:
        if v["id"].startswith("tmdbgen:") or v["total"] > 0.04 * _INDICE["total"]:
            continue                     # cruzar con algo muy amplio («Crimen») no dice nada
        faltan = len(_sin_ver(rec, propias & miembros(rec, v["id"]), fuera))
        if faltan >= TAM_MARATON:
            salida.append({"id": id_cruce(eid, v["id"]), "nombre": v["nombre"],
                           "faltan": faltan})
            if len(salida) == cuantos:
                break
    return salida


def maratones_para_ti(rec, cuantas=8):
    """Las maratones que más encajan contigo: de tus corrientes favoritas y de las que mejor
    votas, algunos cruces entre dos corrientes vecinas y, si lo hay, el ciclo de un director
    que te gusta del que aún te queda mucho por ver. Nunca de un género amplio.
    -> [maratón (como maraton())]"""
    inv = indice(rec)
    fuera = rec.marcadas()
    total = _INDICE["total"]
    puntuadas = []
    for r, pelis in inv.items():
        tipo = r.split(":", 1)[0]
        if (tipo == "genero" or len(pelis) < MINIMO_PELICULAS or _generico(r, len(pelis))
                or not _legible(r)):
            continue
        gusto, favorita = _gusto(rec, r)
        if gusto <= 0 and not favorita:
            continue
        faltan = len(_sin_ver(rec, pelis, fuera))
        if faltan < TAM_MARATON:
            continue
        # Lo que más pesa son tus votos; marcarla como favorita suma, y los temas y grupos
        # de FilmAffinity dicen más que una palabra clave suelta
        peso = 1.0 if tipo in ("tema", "grupo") else 0.6
        puntos = peso * (gusto + (0.8 if favorita else 0)) + 0.05 * math.log1p(faltan)
        puntuadas.append((puntos, r))
    puntuadas.sort(reverse=True)

    # Las corrientes, sin repetir la misma con dos nombres y con pocas palabras clave
    sueltas, vistos, palabras = [], set(), 0
    for puntos, r in puntuadas:
        clave = _clave_nombre(nombre(rec, r))
        if _repetida(clave, vistos):
            continue
        if r.startswith("palabra:"):
            if palabras == 2:
                continue
            palabras += 1
        vistos.add(clave)
        sueltas.append((puntos, eid_de(r)))
        if len(sueltas) == cuantas + 4:
            break

    # Cruces: dos corrientes que se tocan (vecinas, o dos de las tuyas que comparten
    # películas), las dos a tu gusto y concretas: «Neo-noir + Crimen» dice poco
    puntos_de = {eid_de(r): p for p, r in puntuadas}
    candidatos = {}
    arriba = [e for _, e in sueltas[:10]]
    for i, eid in enumerate(arriba[:8]):
        otras = [c["id"] for c in cruces(rec, eid, 5)]
        otras += [id_cruce(eid, o) for o in arriba[i + 1:]
                  if len(_sin_ver(rec, miembros(rec, eid) & miembros(rec, o), fuera))
                  >= TAM_MARATON]
        for cid in otras:
            if cid in candidatos:
                continue
            a, b = partes_cruce(cid)
            puntos = []
            for parte in (a, b):
                gusto, favorita = _gusto(rec, rasgo_de(parte))
                tam = len(miembros(rec, parte))
                if (gusto < 0 and not favorita) or tam > 0.04 * total:
                    break
                puntos.append(puntos_de.get(parte, gusto + (0.8 if favorita else 0))
                              - (0.3 if tam > 0.02 * total else 0))
            else:
                candidatos[cid] = sum(puntos) / 2
    cruzadas, usadas = [], Counter()
    for cid, puntos in sorted(candidatos.items(), key=lambda x: -x[1]):
        a, b = partes_cruce(cid)
        if usadas[a] or usadas[b]:           # cada corriente, en un solo cruce
            continue
        usadas.update((a, b))
        cruzadas.append((puntos, cid))

    # Un ciclo de director: el que mejor votas con al menos 3 vistas y 5 sin ver
    directores = []
    base = getattr(rec, "afinidad_votos", None) or rec.afinidad
    por_director = _por_director(rec)
    for r, gusto in base.items():
        if not r.startswith("director:") or gusto <= 0.5:
            continue
        pelis = {p for p in por_director.get(r.split(":", 1)[1], ())
                 if (rec.fichas.get(p) or (None,) * 7)[3] not in NO_MARATON
                 and not _es_serie(rec, p)}
        if _media(rec, pelis)[1] >= 3 and len(_sin_ver(rec, pelis, fuera)) >= TAM_MARATON:
            directores.append((gusto, r))
    directores.sort(reverse=True)

    # Mezcla: las corrientes por delante, un cruce en el segundo puesto y el resto repartido
    orden = [e for _, e in sueltas]
    extra_ = [e for _, e in sorted(cruzadas, reverse=True)[:TOPE_CRUCES]]
    extra_ += [e for _, e in directores[:TOPE_DIRECTORES]]
    for i, e in enumerate(extra_):
        orden.insert(min(1 + 2 * i, len(orden)), e)
    salida, usadas_pelis = [], set()
    reserva = [e for _, e in directores[TOPE_DIRECTORES:TOPE_DIRECTORES + 3]]
    for eid in orden:
        m = maraton(rec, eid, evitar=usadas_pelis)
        if m and len(m["peliculas"]) < TAM_MARATON and not m["vistas"]:
            m = None                          # en la estantería, solo maratones completas
        while not m and eid.startswith("director:") and reserva:
            eid = reserva.pop(0)             # si no da para ciclo, el siguiente director
            m = maraton(rec, eid, evitar=usadas_pelis)
        if m:
            salida.append(m)
            usadas_pelis.update(f["id"] for f in m["peliculas"])
        if len(salida) == cuantas:
            break
    return salida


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


# Más corrientes y temas que conviene ofrecer aunque el gestor no los descargue enteros:
# temas de FilmAffinity (llegan con la ficha de cada película) y palabras clave de TMDb
# («Cine negro» es un género de FilmAffinity que el recomendador no usa como rasgo)
OTRAS_CORRIENTES = [
    ("palabra:film noir", "Cine negro"), ("tema:124690", "Policíaco"),
    ("tema:959297", "Mafia"), ("tema:938448", "Robos & Atracos"),
    ("tema:405147", "Espionaje"), ("tema:997718", "Comedia negra"),
    ("tema:333692", "Sátira"), ("tema:135598", "Thriller psicológico"),
    ("tema:485586", "Cine independiente USA"), ("tema:416484", "Cine experimental"),
    ("tema:728806", "Cine mudo"), ("palabra:pre-code", "Pre-code"),
    ("palabra:jidaigeki", "Jidaigeki"), ("palabra:wuxia", "Wuxia"),
    ("palabra:kaiju", "Kaiju"), ("palabra:yakuza", "Yakuza"),
    ("tema:458310", "Artes marciales"), ("tema:307350", "Road movie"),
    ("tema:212308", "Distopía"), ("tema:874320", "Cyberpunk"),
    ("tema:856770", "Slasher"), ("tema:344682", "Vampiros"),
    ("tema:173777", "Zombis"), ("tema:696548", "Gore"),
]


def opciones_preferidas():
    """[(grupo, [(rasgo, nombre)])] para el selector."""
    corrientes = [(f"{t}:{i}", n) for t, i, n in todas_las_corrientes()]
    ya = {r for r, _ in corrientes}
    return [("Géneros", [(f"genero:{g}", NOMBRE_GENERO.get(g, g)) for g in GENEROS]),
            ("Corrientes", corrientes),
            ("Más corrientes y temas", [(r, n) for r, n in OTRAS_CORRIENTES if r not in ya])]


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
