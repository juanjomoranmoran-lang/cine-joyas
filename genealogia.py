"""
El árbol genealógico de una película: las que vinieron antes (sus antepasados) y las que
vinieron después (sus descendientes), unidas por parentesco.

El parentesco respeta ante todo las corrientes y los géneros: dos películas solo son
parientes si comparten una corriente (un tema o grupo de FilmAffinity, o una palabra clave
concreta de TMDb), o un género y además a alguien de la dirección o de la fotografía. Sobre
eso suman el director (mucho), el director de fotografía (bastante), el guion y la música
(poco) y el país (muy poco). Entre parientes igual de cercanos, gana la que está más cerca
en el tiempo: el árbol va de generación en generación.

  - Generación 1: los parientes directos más cercanos (antes o después).
  - Generación 2: los parientes de esos (sus «padres» o sus «hijos»), y así.

Todo sale de la base de datos (créditos de TMDb ya descargados): no pide nada a internet.
Lo usan la ficha («Su árbol»), la vista del árbol completo, el cronograma de corrientes y
maratones y, con un empujón moderado, el recomendador («de la familia de X»).
"""
import math
from collections import defaultdict

import recomendador as R
import universos

PESO_DIRECTOR = 1.6
PESO_FOTOGRAFIA = 1.2
PESO_GUION = 0.5
PESO_MUSICA = 0.4
PESO_PAIS = 0.3
PESO_PALABRA = 0.6            # una palabra clave pesa menos que un tema o grupo de FA
MAXIMO_CORRIENTE = 1500       # una corriente con más películas no sirve para buscar parientes
ESCALA_TIEMPO = 12            # años: a 12 años de distancia, un parentesco vale 2/3
POR_GENERACION = (6, 5, 4)    # cuántas en cada generación del árbol completo
MINIMO_PARENTESCO = 0.9
PARENTESCO_RAIZ = 0.8          # de la generación 2 en adelante, parentesco mínimo con la de partida
RAIZ_MAXIMO = 600             # tamaño máximo de una corriente que guía el árbol
POR_DIRECTOR = 2              # en cada generación, como mucho 2 del mismo director

# Palabras clave de TMDb que describen el tono, no el contenido: no hacen parientes
TONOS = set("""reflective thoughtful audacious admiring empathetic ambiguous mysterious amused
suspenseful dramatic intense tense sad hopeful whimsical romantic inspirational melancholy
cautionary philosophical provocative frightened horrified bold sincere exhilarated powerful
approving compassionate depressing grim joyous absurd anxious awestruck bewildered
celebratory cheerful complicated critical defiant disdainful dreary embarrassed enchanted
excited familiar farcical forceful frantic gentle harsh hilarious incredulous informative
inquisitive introspective ironic lighthearted loving mocking nostalgic playful pretentious
rebellious respectful sarcastic sentimental shocking sympathetic urgent vibrant witty
zealous angry appreciative arrogant callous comforting condescending curious demeaning
derisive disgusted distressing earnest enthusiastic euphoric foreboding hateful horrifying
impassioned kafkaesque malicious mournful negative optimistic outrageous pessimistic
regretful sweet tragic uplifting vindictive""".split())

ROLES = {"Dirección": "dir", "Fotografía": "foto", "Guion": "guion", "Música": "musica"}

_DATOS = {}


# ---------- datos de cada película ----------

def _datos(rec):
    """Por película: año, corrientes, géneros, personas por papel y país. Se rehace solo
    cuando cambian los datos del recomendador."""
    clave = id(rec.rasgos)
    if _DATOS.get("clave") == clave:
        return _DATOS
    inv = universos.indice(rec)
    total = max(len(rec.rasgos), 1)
    # Lo que pesa cada corriente: cuanto más concreta (menos películas), más
    peso_corriente = {}
    for r, pelis in inv.items():
        tipo = r.split(":", 1)[0]
        valor = r.split(":", 1)[1]
        if (tipo == "genero" or universos._generico(r, len(pelis))
                or len(pelis) < universos.MINIMO_PELICULAS
                or (tipo == "palabra" and (valor not in R.TRADUCCIONES or valor in TONOS))):
            continue
        peso = math.log(total / len(pelis)) / math.log(total / universos.MINIMO_PELICULAS)
        peso_corriente[r] = max(0.15, peso) * (PESO_PALABRA if tipo == "palabra" else 1.0)
    anio, corrientes, generos, pais = {}, {}, {}, {}
    for pid, rasgos in rec.rasgos.items():
        ficha = rec.fichas.get(pid) or (None,) * 7
        t = rec.datos_tmdb.get(pid) or (None,) * 7
        a = ficha[1] or (int(t[0][:4]) if t[0] else None)
        if not a or ficha[3] in universos.NO_MARATON or universos._es_serie(rec, pid):
            continue                     # el árbol es de películas
        anio[pid] = a
        corrientes[pid] = frozenset(r for r in rasgos if r in peso_corriente)
        generos[pid] = frozenset(r for r in rasgos if r.startswith("genero:"))
        pais[pid] = ficha[2]
    personas = defaultdict(lambda: defaultdict(set))
    obras = defaultdict(set)              # (papel, persona) -> películas
    nombres = {}
    for pid, persona, rol, nombre in rec.bd.execute(
            "SELECT c.fa_id, c.persona_id, c.rol, p.nombre FROM creditos c "
            "JOIN personas p ON p.id = c.persona_id WHERE c.rol IN (?, ?, ?, ?)",
            tuple(ROLES)):
        if pid in anio:
            papel = ROLES[rol]
            personas[pid][papel].add(persona)
            obras[(papel, persona)].add(pid)
            nombres[persona] = nombre
    # Si TMDb no trae la dirección, la de FilmAffinity (por nombre)
    for pid in anio:
        if not personas[pid]["dir"]:
            for d in (rec.fichas.get(pid, (None,) * 7)[6] or "").split(", "):
                if d:
                    personas[pid]["dir"].add(d)
                    obras[("dir", d)].add(pid)
                    nombres[d] = d
    _DATOS.clear()
    _DATOS.update(clave=clave, inv=inv, peso=peso_corriente, anio=anio,
                  corrientes=corrientes, generos=generos, pais=pais,
                  personas=personas, obras=obras, nombres=nombres)
    return _DATOS


def preparar(rec):
    """Prepara los datos de parentesco (medio segundo) para que la ficha no espere."""
    try:
        _datos(rec)
    except Exception:
        pass


def anio_de(rec, pid):
    return _datos(rec)["anio"].get(pid)


# ---------- parentesco ----------

def _parentesco(d, a, b):
    """(puntos, motivo) del parentesco entre dos películas; (0, None) si no lo son."""
    comunes = d["corrientes"][a] & d["corrientes"][b]
    pa, pb = d["personas"][a], d["personas"][b]
    gente = []
    for papel, peso in (("dir", PESO_DIRECTOR), ("foto", PESO_FOTOGRAFIA),
                        ("guion", PESO_GUION), ("musica", PESO_MUSICA)):
        mismos = pa[papel] & pb[papel]
        if mismos:
            gente.append((peso, papel, next(iter(mismos))))
    clave_gente = any(papel in ("dir", "foto") for _, papel, _ in gente)
    # Respeto a corrientes y géneros: o comparten una corriente, o un género y además
    # dirección o fotografía
    if not comunes and not (clave_gente and d["generos"][a] & d["generos"][b]):
        return 0.0, None
    puntos_corrientes = sum(sorted((d["peso"][r] for r in comunes), reverse=True)[:4])
    puntos = puntos_corrientes + sum(p for p, _, _ in gente)
    if d["pais"][a] and d["pais"][a] == d["pais"][b]:
        puntos += PESO_PAIS
    return puntos, (comunes, gente)


def _texto_motivo(rec, d, motivo, a, b):
    comunes, gente = motivo
    partes = []
    for peso, papel, persona in sorted(gente, key=lambda g: -g[0])[:1]:
        nombre = d["nombres"].get(persona, persona)
        partes.append({"dir": f"mismo director: {nombre}",
                       "foto": f"mismo director de fotografía: {nombre}",
                       "guion": f"mismo guionista: {nombre}",
                       "musica": f"misma música: {nombre}"}[papel])
    if comunes:
        mejor = max(comunes, key=lambda r: d["peso"][r])
        partes.append(universos.nombre(rec, mejor))
    distancia = abs(d["anio"][a] - d["anio"][b])
    cuando = ("el mismo año" if not distancia else
              f"{distancia} año{'s' if distancia != 1 else ''} "
              f"{'antes' if d['anio'][b] < d['anio'][a] else 'después'}")
    return " · ".join(partes + [cuando])


def parientes(rec, pid, sentido, cuantos=8, excluir=(), corrientes=None):
    """Los parientes más cercanos de una película hacia atrás (sentido=-1) o hacia
    delante (+1): [(puntos, otra, motivo)], de más a menos cercano.
    corrientes: si se da, solo valen las que comparten alguna de ellas (para que el árbol
    no se vaya de la corriente de la película de partida generación tras generación)."""
    d = _datos(rec)
    if pid not in d["anio"]:
        return []
    anio = d["anio"][pid]
    candidatas = set()
    for r in d["corrientes"][pid]:
        pelis = d["inv"].get(r, ())
        if len(pelis) <= MAXIMO_CORRIENTE:
            candidatas |= pelis
    for papel, gente in d["personas"][pid].items():
        if papel in ("dir", "foto"):
            for persona in gente:
                candidatas |= d["obras"][(papel, persona)]
    candidatas.discard(pid)
    candidatas.difference_update(excluir)
    salida = []
    for otra in candidatas:
        a = d["anio"].get(otra)
        if a is None or (a - anio) * sentido <= 0:
            continue
        if corrientes and not corrientes & d["corrientes"][otra]:
            continue
        puntos, motivo = _parentesco(d, pid, otra)
        if puntos < MINIMO_PARENTESCO:
            continue
        # Entre parientes igual de cercanos, la más próxima en el tiempo
        cercania = puntos / (1 + abs(a - anio) / (2 * ESCALA_TIEMPO))
        salida.append((cercania, otra, motivo))
    salida.sort(key=lambda x: -x[0])
    return salida[:cuantos]


# ---------- el árbol ----------

def _fila(rec, d, otra, motivo, desde, nivel, padre=None):
    f = rec._fila(otra)
    f["anio"] = d["anio"][otra]
    f["vista"] = otra in rec.votos or rec.marca(otra) == "vista"
    f["porque"] = _texto_motivo(rec, d, motivo, desde, otra)
    f["nivel"] = nivel
    f["padre"] = padre
    return f


def arbol(rec, pid, generaciones=3, por_generacion=POR_GENERACION):
    """{"antes": [[fila]...], "despues": [[fila]...]}: una lista por generación (la 1, la
    más cercana, primero). Cada fila trae «porque» (en una línea), «nivel», «padre» (de
    quién desciende en el árbol: su título) y «para_ti» si no la has visto y encaja mucho
    contigo."""
    d = _datos(rec)
    salida = {"antes": [], "despues": []}
    if pid not in d["anio"]:
        return salida
    usadas = {pid}
    # Las corrientes concretas de la película de partida: de la generación 2 en adelante,
    # todas tienen que compartir alguna (no vale «Película de culto», que es de todo)
    raiz = frozenset(r for r in d["corrientes"][pid]
                     if len(d["inv"].get(r, ())) <= RAIZ_MAXIMO) or None
    for clave, sentido in (("antes", -1), ("despues", +1)):
        frente = [(pid, None)]
        for nivel in range(1, generaciones + 1):
            n = por_generacion[min(nivel - 1, len(por_generacion) - 1)]
            propuestas = {}
            for i, (origen, _) in enumerate(frente):
                # De cada película de la generación anterior, sus parientes más cercanos;
                # las primeras (las más cercanas a la película de partida) pesan más
                for cercania, otra, motivo in parientes(
                        rec, origen, sentido, 6, usadas, raiz if nivel > 1 else None):
                    valor = cercania / (1 + 0.15 * i)
                    if nivel > 1:
                        # Sigue siendo de la familia de la película de partida
                        con_raiz = _parentesco(d, pid, otra)[0]
                        if con_raiz < PARENTESCO_RAIZ:
                            continue
                        valor *= 0.5 + min(1.0, con_raiz / 2)
                    if otra not in propuestas or propuestas[otra][0] < valor:
                        propuestas[otra] = (valor, origen, motivo)
            elegidas, por_director = [], defaultdict(int)
            for otra, datos in sorted(propuestas.items(), key=lambda x: -x[1][0]):
                quien = d["personas"][otra]["dir"]
                if any(por_director[x] >= POR_DIRECTOR for x in quien):
                    continue
                for x in quien:
                    por_director[x] += 1
                elegidas.append((otra, datos))
                if len(elegidas) == n:
                    break
            if not elegidas:
                break
            generacion = []
            for otra, (valor, origen, motivo) in elegidas:
                usadas.add(otra)
                padre = None if origen == pid else rec._fila(origen)["titulo"]
                generacion.append(_fila(rec, d, otra, motivo, origen, nivel, padre))
            generacion.sort(key=lambda f: f["anio"] * -sentido)     # la más cercana, antes
            salida[clave].append(generacion)
            frente = [(f["id"], None) for f in generacion]
    # Las que no has visto y más encajan contigo, destacadas
    sin_ver = [f["id"] for lado in salida.values() for g in lado for f in g if not f["vista"]]
    if sin_ver:
        mejores = rec.recomendar(R.opciones_vacias(), cuantas=3, solo=sin_ver)
        destacadas = {r["id"] for r in mejores if r["puntos"] > 1.0}
        for lado in salida.values():
            for g in lado:
                for f in g:
                    f["para_ti"] = f["id"] in destacadas
    return salida


def cercanos(rec, pid, cuantos=6):
    """Para la ficha: la primera generación hacia atrás y hacia delante."""
    return arbol(rec, pid, generaciones=1, por_generacion=(cuantos,))


# ---------- la familia de lo que te gustó (para el recomendador) ----------

EMPUJE_FAMILIA = 0.35         # en las mismas unidades que los puntos del recomendador
NOTA_FAMILIA = 8              # a partir de qué nota tuya una película «tiene familia»
POR_FAVORITA = 3              # parientes que reciben el empujón, hacia cada lado


def familia_de_favoritas(rec, votos=None):
    """{película: (empujón, título de tu favorita)} para las que no has visto y son
    parientes directos (antes o después) de las que votaste con NOTA_FAMILIA o más."""
    votos = rec.votos if votos is None else votos
    d = _datos(rec)
    salida = {}
    for pid, (nota, _) in votos.items():
        if nota < NOTA_FAMILIA or pid not in d["anio"]:
            continue
        for sentido in (-1, 1):
            for cercania, otra, _ in parientes(rec, pid, sentido, POR_FAVORITA):
                if otra in votos:
                    continue
                empuje = EMPUJE_FAMILIA * min(1.0, cercania / 4) * (1 + 0.2 * (nota - 8))
                if otra not in salida or salida[otra][0] < empuje:
                    salida[otra] = (empuje, pid)
    return salida
