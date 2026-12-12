"""
La huella de estilo de cada película, y las películas de estética parecida.

Junta tres cosas:
  - Autoría: quién la dirige, la fotografía, el montaje, el diseño de producción, el
    vestuario y la música (créditos de TMDb).
  - Estética visual medida en sus fotogramas (completar_estilo.py): blanco y negro o color,
    saturación, brillo, contraste, temperatura de color, en qué tonos se reparte el color.
  - Rasgos de estilo de sus palabras clave y temas (surrealista, onírica, contemplativa,
    expresionista, neo-noir...), y su época.

Cada bloque da una similitud entre 0 y 1; la suma ponderada (autoría y estética visual
pesan más, el estilo algo menos, la época poco) dice cuánto se parecen dos películas en
cómo están hechas, aunque sean de corrientes distintas. Todo sale de la base de datos: no
pide nada a internet.

Lo usan la ficha («De estética parecida»), el árbol (las «primas de estilo»), el
recomendador («de estética parecida a X», y tus gustos visuales) y Sugerencias.
"""
import json
import math
import time
from collections import defaultdict

import genealogia

# --- pesos de cada bloque en la similitud ---
PESO_AUTORIA = 0.35
PESO_VISUAL = 0.35
PESO_ESTILO = 0.20
PESO_EPOCA = 0.10
SIN_VISUAL = 0.85            # si a una de las dos le falta la huella visual, se fía menos

# --- autoría: lo que pesa compartir a cada persona ---
PAPELES = {"Dirección": ("dir", 0.8), "Fotografía": ("foto", 1.0),
           "Montaje": ("montaje", 0.6), "Diseño de producción": ("arte", 0.7),
           "Vestuario": ("vestuario", 0.4), "Música": ("musica", 0.5)}
NOMBRE_PAPEL = {"dir": "mismo director", "foto": "misma fotografía",
                "montaje": "mismo montaje", "arte": "mismo diseño de producción",
                "vestuario": "mismo vestuario", "musica": "misma música"}

MINIMO = 0.38                # similitud mínima para enseñarla como «de estética parecida»
POR_DIRECTOR = 2             # en una lista, como mucho 2 del mismo director
ESCALA_EPOCA = 15            # años: a 15 años, la época se parece un 37 %

# Rasgos de estilo: palabras clave de TMDb (en inglés) -> cómo lo decimos
PALABRAS_ESTILO = {
    "surrealism": "surrealista", "surreal": "surrealista", "dreams": "onírica",
    "dream sequence": "onírica", "dreamlike": "onírica", "hallucination": "alucinada",
    "hallucinations": "alucinada", "psychedelic": "psicodélica",
    "black and white": "en blanco y negro", "silent film": "cine mudo",
    "film noir": "cine negro", "neo-noir": "neo-noir", "french noir": "cine negro",
    "tech noir": "neo-noir", "nordic noir": "neo-noir",
    "giallo": "giallo", "gothic": "gótica", "gothic horror": "gótica",
    "gothic romance": "gótica", "southern gothic": "gótica", "urban gothic": "gótica",
    "german expressionism": "expresionista", "expressionism": "expresionista",
    "magic realism": "realismo mágico", "avant-garde": "experimental",
    "avant garde": "experimental", "experimental film": "experimental",
    "experimental cinema": "experimental", "found footage": "metraje encontrado",
    "mockumentary": "falso documental", "breaking the fourth wall": "rompe la cuarta pared",
    "nonlinear timeline": "narración no lineal", "lyrical": "lírica", "poetic": "lírica",
    "existentialism": "existencial", "absurd": "absurda", "absurdism": "absurda",
    "absurdist": "absurda", "kafkaesque": "kafkiana", "deadpan": "humor seco",
    "kitchen sink realism": "realismo social", "social realism": "realismo social",
    "neo realism": "neorrealista", "czech new wave": "nueva ola checa",
    "french new wave": "nouvelle vague", "nouvelle vague": "nouvelle vague",
    "stop motion": "stop motion", "hand drawn animation": "animación dibujada",
    "minimalism": "minimalista", "minimal": "minimalista", "long take": "plano secuencia",
    "one take": "plano secuencia", "single take": "plano secuencia",
    "handheld camera": "cámara en mano", "contemplative": "contemplativa",
    "contemplative cinema": "contemplativa", "slow cinema": "contemplativa",
    "reflective": "contemplativa", "introspective": "contemplativa",
    "thoughtful": "contemplativa", "philosophical": "filosófica",
    "melancholy": "melancólica", "mournful": "melancólica", "nostalgic": "nostálgica",
    "whimsical": "caprichosa", "playful": "juguetona", "mysterious": "misteriosa",
    "dreary": "sombría", "grim": "sombría", "depressing": "sombría",
    "neon": "neón", "neon light": "neón", "neon lights": "neón",
    "voice-over": "voz en off", "voiceover": "voz en off",
    "voiceover narration": "voz en off", "slow motion": "cámara lenta",
    "split screen": "pantalla partida", "stylized violence": "violencia estilizada",
    "dogme 95": "Dogma 95", "atmospheric": "atmosférica", "slow burn": "a fuego lento",
    "art house": "cine de autor", "arthouse": "cine de autor",
}
# Temas y géneros de FilmAffinity (por su nombre) -> cómo lo decimos
ETIQUETAS_ESTILO = {
    "Surrealismo": "surrealista", "Cine experimental": "experimental", "Giallo": "giallo",
    "Neo-noir": "neo-noir", "Cine negro": "cine negro", "Cine mudo": "cine mudo",
    "Nouvelle vague": "nouvelle vague", "Neorrealismo": "neorrealista",
    "Nueva Ola Checoslovaca": "nueva ola checa", "Expresionismo alemán": "expresionista",
    "Realismo poético francés": "realismo poético", "Free Cinema": "free cinema",
    "Falso documental": "falso documental", "Metraje encontrado": "metraje encontrado",
    "Realismo mágico": "realismo mágico", "Dogma": "Dogma 95", "Stop Motion": "stop motion",
    "Animación": "animación", "Animación para adultos": "animación",
}
ANIMACION = {"animación", "stop motion", "animación dibujada"}

TONOS_NOMBRE = ["rojos", "naranjas", "ocres", "amarillos", "verdes", "verdes",
                "turquesas", "azules", "azules", "violetas", "magentas", "rosas"]

_DATOS = {}


# ---------- datos ----------

def _cargar(rec):
    """Lee de la base de datos todo lo necesario (un segundo, más o menos)."""
    g = genealogia._datos(rec)
    pelis = set(g["anio"])
    bd = rec.bd
    # Autoría
    autoria = defaultdict(dict)                 # pid -> {(papel, persona): peso}
    nombres = {}
    obras = defaultdict(set)
    for pid, persona, rol, nombre in bd.execute(
            "SELECT c.fa_id, c.persona_id, c.rol, p.nombre FROM creditos c "
            "JOIN personas p ON p.id = c.persona_id WHERE c.rol IN (%s)"
            % ",".join("?" * len(PAPELES)), tuple(PAPELES)):
        if pid in pelis:
            papel = PAPELES[rol][0]
            autoria[pid][(papel, persona)] = PAPELES[rol][1]
            obras[(papel, persona)].add(pid)
            nombres[persona] = nombre
    for clave, conjunto in obras.items():   # alguien con cientos de películas pesa menos
        if len(conjunto) > 25:
            factor = 1 / (1 + 0.3 * math.log(len(conjunto) / 25))
            for pid in conjunto:
                autoria[pid][clave] *= factor
    # Rasgos de estilo
    estilo = defaultdict(set)
    for pid, palabra in bd.execute("SELECT fa_id, palabra FROM tmdb_palabras"):
        if pid in pelis and palabra in PALABRAS_ESTILO:
            estilo[pid].add(PALABRAS_ESTILO[palabra])
    try:
        for pid, nombre in bd.execute(
                "SELECT pe.pelicula_id, e.nombre FROM pelicula_etiqueta pe "
                "JOIN etiquetas e ON e.id = pe.etiqueta_id"):
            if pid in pelis and nombre in ETIQUETAS_ESTILO:
                estilo[pid].add(ETIQUETAS_ESTILO[nombre])
    except Exception:
        pass
    df = defaultdict(int)
    for rasgos in estilo.values():
        for r in rasgos:
            df[r] += 1
    n = max(len(pelis), 1)
    peso_rasgo = {r: max(0.3, math.log(n / k) / math.log(n / 5)) for r, k in df.items()}
    # Estética visual
    visual, paletas = {}, {}
    try:
        filas = bd.execute("SELECT fa_id, bn, saturacion, brillo, contraste, calidez, tonos, "
                           "paleta FROM estilo_visual WHERE fotogramas > 0").fetchall()
    except Exception:
        filas = []
    for pid, bn, sat, brillo, contraste, calidez, tonos, paleta in filas:
        if pid in pelis:
            visual[pid] = [bn >= 0.5, sat, brillo, contraste, calidez, json.loads(tonos)]
            paletas[pid] = json.loads(paleta)
    # Tipificar (media 0, desviación 1) saturación, brillo, contraste y calidez
    escalas = []
    for i in (1, 2, 3, 4):
        valores = [v[i] for v in visual.values() if not (v[0] and i in (1, 4))]
        if len(valores) > 1:
            m = sum(valores) / len(valores)
            s = math.sqrt(sum((x - m) ** 2 for x in valores) / len(valores)) or 1
        else:
            m, s = 0.0, 1.0
        escalas.append((m, s))
    for v in visual.values():
        v.append(tuple((v[i] - escalas[i - 1][0]) / escalas[i - 1][1] for i in (1, 2, 3, 4)))
    norma = {pid: math.sqrt(sum(w * w for w in a.values())) for pid, a in autoria.items()}
    return dict(escalas=escalas, pelis=pelis, anio=g["anio"], autoria=autoria, norma=norma, obras=obras,
                nombres=nombres, estilo=estilo, peso_rasgo=peso_rasgo, visual=visual,
                paletas=paletas, personas_g=g["personas"], generos=g["generos"])


def _datos(rec):
    """Se rehace cuando cambian los datos del recomendador o, como mucho cada dos minutos,
    si el gestor ha añadido huellas visuales nuevas."""
    clave = id(rec.rasgos)
    ahora = time.time()
    if _DATOS.get("clave") == clave and ahora - _DATOS.get("mirado", 0) < 120:
        return _DATOS["d"]
    try:
        cuantas = rec.bd.execute("SELECT COUNT(*) FROM estilo_visual").fetchone()[0]
    except Exception:
        cuantas = 0
    if _DATOS.get("clave") != clave or _DATOS.get("cuantas") != cuantas:
        _DATOS.update(d=_cargar(rec), clave=clave, cuantas=cuantas)
    _DATOS["mirado"] = ahora
    return _DATOS["d"]


def preparar(rec):
    try:
        _datos(rec)
    except Exception:
        pass


def anadir(rec, pid):
    """Incorpora la huella recién medida de una película (la de la ficha abierta) sin
    volver a leerlo todo."""
    d = _datos(rec)
    if pid not in d["pelis"]:
        return
    fila = rec.bd.execute("SELECT bn, saturacion, brillo, contraste, calidez, tonos, paleta "
                          "FROM estilo_visual WHERE fa_id = ? AND fotogramas > 0",
                          (pid,)).fetchone()
    if fila:
        bn, sat, brillo, contraste, calidez, tonos, pal = fila
        v = [bn >= 0.5, sat, brillo, contraste, calidez, json.loads(tonos)]
        v.append(tuple((v[i] - d["escalas"][i - 1][0]) / d["escalas"][i - 1][1]
                       for i in (1, 2, 3, 4)))
        d["visual"][pid] = v
        d["paletas"][pid] = json.loads(pal)
    for persona, rol, nombre in rec.bd.execute(
            "SELECT c.persona_id, c.rol, p.nombre FROM creditos c JOIN personas p "
            "ON p.id = c.persona_id WHERE c.fa_id = ? AND c.rol IN (?, ?)",
            (pid, "Diseño de producción", "Vestuario")):
        papel, peso = PAPELES[rol]
        d["autoria"][pid][(papel, persona)] = peso
        d["obras"][(papel, persona)].add(pid)
        d["nombres"][persona] = nombre
    if d["autoria"].get(pid):
        d["norma"][pid] = math.sqrt(sum(w * w for w in d["autoria"][pid].values()))
    try:
        _DATOS["cuantas"] = rec.bd.execute("SELECT COUNT(*) FROM estilo_visual").fetchone()[0]
    except Exception:
        pass


def es_pelicula(rec, pid):
    return pid in _datos(rec)["pelis"]


def tiene_huella(rec, pid):
    return pid in _datos(rec)["visual"]


def paleta(rec, pid):
    """[(«#rrggbb», proporción)] de los colores dominantes de sus fotogramas, o []."""
    return _datos(rec)["paletas"].get(pid, [])


def cobertura(rec):
    d = _datos(rec)
    return {"peliculas": len(d["pelis"]), "con_huella": len(d["visual"]),
            "con_autoria": len(d["autoria"]), "con_rasgos": len(d["estilo"])}


# ---------- describir y comparar ----------

def rasgos_visuales(v):
    """Lo que se ve de una película, en palabras: {"bn", "cálida", "oscura", "dominan los
    rojos"...}. v: su huella visual."""
    bn, sat, brillo, contraste, calidez, tonos, z = v
    zsat, zbri, zcon, zcal = z
    salida = set()
    if bn:
        salida.add("en blanco y negro")
    else:
        if zcal > 0.7:
            salida.add("cálida")
        elif zcal < -0.7:
            salida.add("fría")
        if zsat > 0.8:
            salida.add("saturada")
        elif zsat < -0.8:
            salida.add("de color apagado")
        juntos = defaultdict(float)
        for i, t in enumerate(tonos):
            juntos[TONOS_NOMBRE[i]] += t
        nombre, cuanto = max(juntos.items(), key=lambda x: x[1])
        if cuanto > 0.45 and sat > 0.3 and nombre not in ("naranjas", "ocres"):
            salida.add(f"dominan los {nombre}")
    if zbri < -0.8:
        salida.add("en penumbra")
    elif zbri > 0.9:
        salida.add("luminosa")
    if zcon > 0.8:
        salida.add("contrastada")
    return salida


# Looks con nombre (etalonaje): se reconocen por la luz y el reparto de tonos
LOOKS = ["teal & orange", "noir de alto contraste", "blanco y negro suave", "sepia y ámbar",
         "verdoso", "neón nocturno", "frío y desaturado", "pastel luminoso",
         "tecnicolor", "penumbra cálida", "azul nocturno", "ámbar intenso"]


def looks(v):
    """El etalonaje de una película en palabras («teal & orange», «sepia y ámbar»...).
    v: su huella visual. Lista, del más claro al menos claro (puede estar vacía)."""
    bn, sat, brillo, contraste, calidez, tonos, z = v
    zsat, zbri, zcon, zcal = z
    if bn:
        if zcon > 0.6:
            return ["noir de alto contraste"]
        if zcon < -0.5:
            return ["blanco y negro suave"]
        return []
    t = defaultdict(float)
    for i, x in enumerate(tonos):
        t[TONOS_NOMBRE[i]] += x
    calidos = t["rojos"] + t["naranjas"] + t["ocres"] + t["amarillos"]
    frios = t["turquesas"] + t["azules"]
    salida = []
    if frios > 0.2 and t["naranjas"] + t["ocres"] > 0.25 and zsat > -0.3:
        salida.append("teal & orange")
    if zsat > 0.6 and zbri < -0.4 and t["magentas"] + t["violetas"] + t["rosas"] + \
            t["azules"] > 0.45:
        salida.append("neón nocturno")
    if t["verdes"] > 0.25 and t["verdes"] + t["turquesas"] > 0.55 and zsat < 0.3:
        salida.append("verdoso")
    if zcal > 0.8 and zsat < -0.3 and calidos > 0.6:
        salida.append("sepia y ámbar")
    elif zcal > 0.5 and zbri < -0.6:
        salida.append("penumbra cálida")
    if zcal < -0.5 and zsat < -0.5:
        salida.append("frío y desaturado")
    elif frios > 0.5 and zbri < -0.5:
        salida.append("azul nocturno")
    if zbri > 0.8 and -0.8 < zsat < 0.6 and zcon < 0.3:
        salida.append("pastel luminoso")
    if zcal > 1.5 and zsat > 1.0:
        salida.append("ámbar intenso")
    elif zsat > 1.0 and zbri > 0.0:
        salida.append("tecnicolor")
    return salida


def looks_de(rec, pid):
    v = _datos(rec)["visual"].get(pid)
    return looks(v) if v else []


def gusto_por_look(rec):
    """{look: (desviación sobre tu media, cuántas has visto así)}, para los looks de los
    que has visto al menos 8."""
    d = _datos(rec)
    notas = [n for p, (n, _) in rec.votos.items() if p in d["visual"]]
    if len(notas) < 30:
        return {}
    media = sum(notas) / len(notas)
    suma, cuenta = defaultdict(float), defaultdict(int)
    for p, (n, _) in rec.votos.items():
        v = d["visual"].get(p)
        if v:
            for l in looks(v):
                suma[l] += n - media
                cuenta[l] += 1
    return {l: (suma[l] / (cuenta[l] + SUAVIZADO_LOOK), cuenta[l])
            for l in suma if cuenta[l] >= 8}


SUAVIZADO_LOOK = 6


def estanteria_look(rec, cuantas=14):
    """«Por su look»: un etalonaje que te gusta (cambia cada día entre tus tres favoritos)
    y tus recomendaciones sin ver que lo tienen. (look, [pid]) o None."""
    import datetime
    import recomendador as R
    orden = [l for g, l in sorted(((g, l) for l, (g, n) in gusto_por_look(rec).items()),
                                  reverse=True)]
    if not orden:
        return None
    d = _datos(rec)
    if getattr(rec, "_cand_look", None) is None:
        rec._cand_look = [r["id"] for r in rec.recomendar(R.opciones_vacias(), cuantas=2500)]
    posibles = []
    for look in orden:
        pids = [p for p in rec._cand_look if p in d["visual"] and look in looks(d["visual"][p])]
        if len(pids) >= 4:
            posibles.append((look, pids[:cuantas]))
        if len(posibles) == 3:
            break
    if not posibles:
        return None
    return posibles[datetime.date.today().toordinal() % len(posibles)]


def _sim_visual(va, vb):
    if va[0] != vb[0]:                       # blanco y negro frente a color
        return 0.08
    za, zb = va[6], vb[6]
    if va[0]:                                # las dos en blanco y negro
        d2 = (za[1] - zb[1]) ** 2 + (za[2] - zb[2]) ** 2
        return 0.35 + 0.6 * math.exp(-d2 / 1.0)
    d2 = (1.2 * (za[0] - zb[0]) ** 2 + (za[1] - zb[1]) ** 2 + 0.8 * (za[2] - zb[2]) ** 2
          + 1.2 * (za[3] - zb[3]) ** 2)
    escalares = math.exp(-d2 / 3.0)
    tonos = sum(min(x, y) for x, y in zip(va[5], vb[5]))
    return 0.55 * escalares + 0.45 * tonos


def _sim_autoria(d, a, b):
    aa, ab = d["autoria"].get(a), d["autoria"].get(b)
    if not aa or not ab:
        return 0.0, []
    comunes = aa.keys() & ab.keys()
    if not comunes:
        return 0.0, []
    producto = sum(aa[k] * ab[k] for k in comunes)
    # Coseno, pero sin castigar mucho a la que tiene más equipo apuntado
    sim = min(1.0, 1.6 * producto / (d["norma"][a] * d["norma"][b]))
    return sim, sorted(comunes, key=lambda k: -aa[k])


def _sim_estilo(d, a, b, con_visual=False):
    ea, eb = d["estilo"].get(a), d["estilo"].get(b)
    if not ea or not eb:
        return 0.0, []
    if con_visual:            # el blanco y negro ya lo dicen los fotogramas: no contarlo dos veces
        ea, eb = ea - {"en blanco y negro"}, eb - {"en blanco y negro"}
        if not ea or not eb:
            return 0.0, []
    comunes = ea & eb
    if not comunes:
        return 0.0, []
    w = d["peso_rasgo"]
    sim = (sum(w[r] for r in comunes) /
           math.sqrt(sum(w[r] for r in ea) * sum(w[r] for r in eb)))
    return sim, sorted(comunes, key=lambda r: -w[r])


def similitud(d, a, b, detalle=False):
    """Cuánto se parecen en estilo dos películas (0 a 1). Si no las une nada más que el
    aspecto (ni equipo ni rasgos de estilo), solo cuenta cuando se ven muy parecidas.
    Con detalle: (sim, autoría común, rasgos comunes, rasgos visuales comunes, sim visual)."""
    va, vb = d["visual"].get(a), d["visual"].get(b)
    s_aut, gente = _sim_autoria(d, a, b)
    s_est, rasgos = _sim_estilo(d, a, b, bool(va and vb))
    ya, yb = d["anio"].get(a), d["anio"].get(b)
    s_epo = math.exp(-abs(ya - yb) / ESCALA_EPOCA) if ya and yb else 0.0
    if va and vb:
        s_vis = _sim_visual(va, vb)
        sim = (PESO_AUTORIA * s_aut + PESO_VISUAL * s_vis + PESO_ESTILO * s_est
               + PESO_EPOCA * s_epo)
    else:
        s_vis = None
        resto = PESO_AUTORIA + PESO_ESTILO + PESO_EPOCA
        sim = SIN_VISUAL * (PESO_AUTORIA * s_aut + PESO_ESTILO * s_est
                            + PESO_EPOCA * s_epo) / resto
    # La animación y la imagen real son mundos distintos
    if (bool(d["estilo"].get(a, set()) & ANIMACION) !=
            bool(d["estilo"].get(b, set()) & ANIMACION)):
        sim *= 0.5
    # Sin un solo género en común (una comedia frente a un drama), el parecido se resiente
    ga, gb = d["generos"].get(a), d["generos"].get(b)
    if ga and gb and not ga & gb:
        sim *= 0.8
    # Unidas solo por el aspecto: cuenta si se ven muy parecidas y comparten género
    if not s_aut and not s_est:
        sim *= 0.75 if (s_vis or 0) >= 0.75 and ga and gb and ga & gb else 0.5
    if not detalle:
        return sim
    comunes_v = (rasgos_visuales(va) & rasgos_visuales(vb)) if va and vb else set()
    return sim, gente, rasgos, comunes_v, s_vis


def _texto(d, gente, rasgos, comunes_v, s_vis):
    partes = []
    if comunes_v:
        orden = ["en blanco y negro", "en penumbra", "luminosa", "contrastada", "cálida",
                 "fría", "saturada", "de color apagado"]
        lista = sorted(comunes_v, key=lambda x: orden.index(x) if x in orden else 99)
        if lista[0] == "en blanco y negro":
            partes.append("misma luz: blanco y negro" +
                          ("".join(f" {x}" for x in lista[1:3]) if len(lista) > 1 else ""))
        else:
            partes.append("misma luz: " + ", ".join(lista[:3]))
    elif s_vis is not None and s_vis > 0.7:
        partes.append("paleta parecida")
    usados = set()
    for papel, persona in gente:
        if papel in usados or len(usados) == 2:
            continue
        usados.add(papel)
        partes.append(f"{NOMBRE_PAPEL[papel]}: {d['nombres'].get(persona, persona)}")
    if rasgos:
        partes.append(" y ".join(rasgos[:2]) if len(rasgos) > 1 else rasgos[0])
    return " · ".join(partes)


# ---------- buscar las parecidas ----------

def _candidatas(d, pid, visuales=True):
    """Las que pueden parecerse: comparten a alguien del equipo o un rasgo de estilo no
    muy común, o (si tiene huella visual) se ven parecidas."""
    cand = set()
    for clave in d["autoria"].get(pid, ()):
        if len(d["obras"][clave]) <= 400:
            cand |= d["obras"][clave]
    rasgos = d["estilo"].get(pid, set())
    if rasgos:
        for otra, suyos in d["estilo"].items():
            if suyos & rasgos:
                cand.add(otra)
    v = d["visual"].get(pid)
    if visuales and v:
        z = v[6]
        for otra, w in d["visual"].items():
            if w[0] != v[0]:
                continue
            zw = w[6]
            if v[0]:
                d2 = (z[1] - zw[1]) ** 2 + (z[2] - zw[2]) ** 2
                if d2 < 0.5:
                    cand.add(otra)
            elif ((z[0] - zw[0]) ** 2 + (z[1] - zw[1]) ** 2 + (z[2] - zw[2]) ** 2
                  + (z[3] - zw[3]) ** 2) < 1.2:
                cand.add(otra)
    cand.discard(pid)
    return cand


def parecidas(rec, pid, cuantas=8, excluir=(), visuales=True, minimo=MINIMO,
              distinto_director=False):
    """Las de estética más parecida: [(sim, otra, porqué)], de más a menos parecida. Como
    mucho POR_DIRECTOR del mismo director. distinto_director: solo de otros directores
    (para las primas de estilo del árbol)."""
    d = _datos(rec)
    if pid not in d["pelis"]:
        return []
    puntuadas = []
    for otra in _candidatas(d, pid, visuales) - set(excluir):
        s = similitud(d, pid, otra)
        if s >= minimo:
            puntuadas.append((s, otra))
    puntuadas.sort(reverse=True)
    mis_dir = d["personas_g"][pid]["dir"]
    salida, por_director = [], defaultdict(int)
    for s, otra in puntuadas:
        quien = d["personas_g"][otra]["dir"]
        if distinto_director and quien & mis_dir:
            continue
        if any(por_director[x] >= POR_DIRECTOR for x in quien):
            continue
        for x in quien:
            por_director[x] += 1
        _, gente, rasgos, comunes_v, s_vis = similitud(d, pid, otra, detalle=True)
        salida.append((s, otra, _texto(d, gente, rasgos, comunes_v, s_vis)))
        if len(salida) == cuantas:
            break
    return salida


def filas_parecidas(rec, pid, cuantas=8, **opciones):
    """Para la ficha: filas listas para pintar, con «porque», «paleta», «vista» y
    «para_ti» (las no vistas que más encajan contigo)."""
    import recomendador as R
    d = _datos(rec)
    filas = []
    for s, otra, porque in parecidas(rec, pid, cuantas, **opciones):
        f = rec._fila(otra)
        f["anio"] = d["anio"].get(otra) or f.get("anio")
        f["vista"] = otra in rec.votos or rec.marca(otra) == "vista"
        f["porque"] = porque
        f["paleta"] = d["paletas"].get(otra, [])
        f["parecido"] = s
        filas.append(f)
    sin_ver = [f["id"] for f in filas if not f["vista"]]
    if sin_ver:
        mejores = rec.recomendar(R.opciones_vacias(), cuantas=3, solo=sin_ver)
        destacadas = {r["id"] for r in mejores if r["puntos"] > 1.0}
        for f in filas:
            f["para_ti"] = f["id"] in destacadas
    return filas


def describir(rec, pid):
    """Una línea con cómo se ve una película («en blanco y negro, contrastada»), o None."""
    v = _datos(rec)["visual"].get(pid)
    if not v:
        return None
    orden = ["en blanco y negro", "en penumbra", "luminosa", "contrastada", "cálida", "fría",
             "saturada", "de color apagado"]
    lista = sorted(rasgos_visuales(v), key=lambda x: orden.index(x) if x in orden else 99)
    texto = ", ".join(lista).capitalize() if lista else "Color y luz sin extremos"
    nombres = looks(v)
    return (f"Look: {', '.join(nombres)} · {texto}" if nombres else texto)


# ---------- para el recomendador ----------

EMPUJE_ESTETICA = 0.35       # en las mismas unidades que los puntos del recomendador
NOTA_ESTETICA = 8            # a partir de qué nota tuya cuenta su estética
POR_FAVORITA = 4
PESO_GUSTO_VISUAL = 0.25     # tus gustos visuales (p. ej. el blanco y negro), por rasgo
SUAVIZADO = 8                # películas que hacen falta para fiarse de un gusto visual


def gustos_visuales(rec, votos=None):
    """Lo que te gusta ver, según tus votos: {rasgo visual: desviación sobre tu media}
    (positivo: puntúas más alto las películas así)."""
    votos = rec.votos if votos is None else votos
    d = _datos(rec)
    notas = [n for p, (n, _) in votos.items() if p in d["visual"]]
    if len(notas) < 30:
        return {}
    media = sum(notas) / len(notas)
    suma, cuenta = defaultdict(float), defaultdict(int)
    for p, (n, _) in votos.items():
        v = d["visual"].get(p)
        if not v:
            continue
        for r in rasgos_visuales(v):
            suma[r] += n - media
            cuenta[r] += 1
    return {r: suma[r] / (cuenta[r] + SUAVIZADO) for r in suma}


def estetica_de_favoritas(rec, votos=None, con_gustos=True):
    """{película: (empujón, id de tu favorita o None)} para las que no has visto:
    las de estética parecida a las que votaste con NOTA_ESTETICA o más, y (con_gustos) un
    empujón o freno según tus gustos visuales."""
    votos = rec.votos if votos is None else votos
    d = _datos(rec)
    salida = {}
    for pid, (nota, _) in votos.items():
        if nota < NOTA_ESTETICA or pid not in d["pelis"]:
            continue
        for s, otra, _ in parecidas(rec, pid, POR_FAVORITA, excluir=votos, visuales=False,
                                    minimo=0.5):
            empuje = EMPUJE_ESTETICA * min(1.0, (s - 0.4) / 0.3) * (1 + 0.2 * (nota - 8))
            if otra not in salida or salida[otra][0] < empuje:
                salida[otra] = (empuje, pid)
    if con_gustos:
        gustos = gustos_visuales(rec, votos)
        if gustos:
            for otra, v in d["visual"].items():
                if otra in votos:
                    continue
                extra = PESO_GUSTO_VISUAL * sum(gustos.get(r, 0) for r in rasgos_visuales(v))
                if extra:
                    empuje, origen = salida.get(otra, (0.0, None))
                    salida[otra] = (empuje + extra, origen)
    return salida


# ---------- para Sugerencias ----------

def estanteria(rec, minimo=5):
    """«Por su estética»: una de tus favoritas (cambia cada día) y las películas sin ver
    que más se le parecen en cómo están hechas, ordenadas para ti. None si no hay."""
    import datetime
    import recomendador as R
    d = _datos(rec)
    # Primero las de 9 y 10; si ninguna da para una estantería, las de 8
    nueves = sorted(p for p, (n, _) in rec.votos.items() if n >= 9 and p in d["visual"])
    ochos = sorted(p for p, (n, _) in rec.votos.items()
                   if NOTA_ESTETICA <= n < 9 and p in d["visual"])
    hoy = datetime.date.today().toordinal()
    orden = []
    for lista in (nueves, ochos):
        if lista:
            inicio = hoy % len(lista)
            orden += [lista[(inicio + k * 7) % len(lista)] for k in range(min(15, len(lista)))]
    vistas = set(rec.votos) | rec.marcadas()
    for fav in dict.fromkeys(orden):
        cerca = parecidas(rec, fav, 24, excluir=vistas, minimo=0.42)
        if len(cerca) < minimo:
            continue
        porque = {o: texto for _, o, texto in cerca}
        pelis = rec.recomendar(R.opciones_vacias(), cuantas=12, solo=list(porque))
        if len(pelis) < minimo:
            continue
        for r in pelis:
            r["ayuda"] = porque.get(r["id"])
        fotografia = [t for t in porque.values() if t and "misma fotografía" in t]
        nombre = rec._fila(fav)["titulo"]
        if len(fotografia) * 2 >= len(porque):
            titulo = f"Si te gustó la fotografía de {nombre}"
        else:
            titulo = f"Si te gustó la estética de {nombre}"
        nota = rec.votos[fav][0]
        return {"titulo": titulo, "id": fav, "peliculas": pelis,
                "explicacion": (f"Le diste un {R.nota_corta(nota)}. Estas se le parecen en "
                                "cómo están hechas: la luz y el color, el equipo y el estilo. "
                                "Pasa el ratón para ver qué las une.")}
    return None
