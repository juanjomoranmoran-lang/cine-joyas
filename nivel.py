"""
Cine Joyas: tu nivel de cinéfilo, a lo juego de rol.

  - Nivel de 1 a 300: unos 240 puntos por cuántas películas has votado (en escala
    logarítmica: pasar de 100 a 1.000 votos cuenta lo mismo que de 1.000 a 10.000) y
    hasta 60 por la variedad (décadas, países, cine mudo, joyas poco conocidas,
    directores distintos).
  - Rango con nombre de oficio de cine, según el nivel.
  - Clase según lo que más te gusta (tus rasgos con más afinidad y más películas), con un
    guiño a una película; y entre qué películas tuyas la has ganado.
  - Atributos de 0 a 100 y logros (hitos y retos completados).

La curva se ha calibrado con usuarios reales de FilmAffinity: los recuentos de votos de
tus almas gemelas (muestras/almas_gemelas.html, 20 usuarios: mediana 1.027 votos, de 596 a
2.210; con 2.047 votos quedas por encima del 90 % de ellas). Ojo: las almas son usuarios muy activos (FilmAffinity las elige por tener muchas
películas en común contigo), así que el percentil frente a ellas es frente a cinéfilos
que votan mucho, no frente a todos los registrados.

Uso en la consola:
    python nivel.py
"""
import math
import re
from collections import Counter
from datetime import date

import config

NIVEL_MAXIMO = 300
PUNTOS_CANTIDAD = 240
PUNTOS_VARIEDAD = 60
VOTOS_TOPE = 10000          # con 10.000 votos, los 240 puntos de cantidad
CLAVE_ALIAS = "alias_cinefilo"

# Votos de 20 almas gemelas reales (FilmAffinity, «Tus almas gemelas», diciembre de 2026)
MUESTRA_ALMAS = [596, 647, 706, 727, 780, 786, 970, 999, 1015, 1018, 1027, 1060, 1156,
                 1163, 1226, 1497, 1534, 1696, 2142, 2210]

RANGOS = [
    (1, "Espectador de la última fila del Cinema Paradiso"), (20, "Figurante de Cinecittà"),
    (40, "Acomodador de La rosa púrpura de El Cairo"),
    (60, "Doble de acción de Rick Dalton"), (80, "Script de La noche americana"),
    (100, "Proyeccionista de Sherlock Jr."), (130, "Ayudante de rodaje de Ed Wood"),
    (160, "Operador de El hombre de la cámara"), (190, "Productor de Babylon"),
    (220, "Director de Fellini, ocho y medio"), (250, "Señor de Xanadú"),
    (280, "Ciudadano Kane"),
]

# Títulos de personaje: (año, comienzos del título en FilmAffinity, título). Solo se
# ofrecen los de películas que has votado con 8 o más.
TITULOS = [
    (1982, ("blade runner",), "Replicante Nexus-6 de la lluvia de Los Ángeles"),
    (1972, ("el padrino",), "Consigliere de la familia Corleone"),
    (1979, ("apocalypse now",), "Navegante del río Nung"),
    (1968, ("2001",), "Tripulante del Discovery One"),
    (1968, ("hasta que llego su hora",), "Pistolero de la armónica"),
    (1978, ("el cazador",), "Cazador de ciervos de Clairton"),
    (1988, ("cinema paradiso",), "Proyeccionista del Cinema Paradiso"),
    (1990, ("twin peaks",), "Habitante de la Habitación Roja"),
    (1992, ("dracula de bram stoker",), "Huésped del castillo de Drácula"),
    (2003, ("old boy", "oldboy"), "Prisionero de los quince años"),
    (2004, ("kill bill",), "Portador de la espada de Hattori Hanzo"),
    (2003, ("kill bill",), "Portador de la espada de Hattori Hanzo"),
    (2006, ("infiltrados",), "Topo de la policía de Boston"),
    (2010, ("origen",), "Arquitecto de sueños del limbo"),
    (2014, ("interstellar",), "Piloto del Endurance"),
    (2016, ("la llegada",), "Traductor de los heptápodos"),
    (2022, ("el hombre del norte",), "Berserker de la venganza de Amleth"),
    (2022, ("babylon",), "Superviviente de las fiestas de Babylon"),
    (2019, ("death stranding",), "Porteador de Bridges"),
    (2004, ("metal gear solid 3",), "Agente Snake Eater de Tselinoyarsk"),
    (1998, ("metal gear solid",), "Soldado de Shadow Moses"),
    (2010, ("red dead redemption",), "Forajido de la banda de Van der Linde"),
    (2011, ("juego de tronos",), "Hermano juramentado de la Guardia de la Noche"),
    (1984, ("erase una vez en america",), "Miembro de la banda de Noodles"),
    (1983, ("el precio del poder",), "Socio de Tony Montana"),
    (2007, ("hacia rutas salvajes",), "Inquilino del autobús mágico"),
    (2001, ("amelie",), "Vecino de Montmartre de Amélie"),
    (2014, ("gomorra",), "Soldado del clan Savastano"),
    (1974, ("el hombre y la tierra",), "Rastreador de lobos de Sierra Morena"),
    (1946, ("que bello es vivir",), "Ángel de segunda clase de Bedford Falls"),
    (2009, ("las vidas posibles de mr. nobody",), "Viajero de las vidas de Mr. Nobody"),
    (2008, ("en tierra hostil",), "Artificiero de Bagdad"),
    (2007, ("american gangster",), "Distribuidor de Blue Magic en Harlem"),
    (2019, ("demasiado viejo para morir joven",), "Justiciero de neón de Los Ángeles"),
    (2017, ("el cuento de la criada",), "Rebelde de Gilead"),
    (1993, ("la lista de schindler",), "Salvador de la lista de Schindler"),
    (1992, ("leolo",), "Soñador de Léolo"),
    (2005, ("desayuno en pluton",), "Viajero de Desayuno en Plutón"),
    (1999, ("el club de la lucha",), "Miembro fundador del Club de la Lucha"),
    (1980, ("el resplandor",), "Vigilante del Hotel Overlook"),
    (2015, ("mad max",), "Jinete de la Furia en la carretera"),
    (1957, ("el septimo sello",), "Caballero del séptimo sello"),
    (1941, ("ciudadano kane",), "Buscador de Rosebud"),
    (1949, ("el tercer hombre",), "Sombra de las alcantarillas de Viena"),
    (1954, ("la ventana indiscreta",), "Vecino de la ventana indiscreta"),
    (1966, ("el bueno, el feo y el malo",), "Cazador del oro de Sad Hill"),
    (1974, ("chinatown",), "Detective de Chinatown"),
    (1979, ("alien",), "Superviviente del Nostromo"),
    (1979, ("stalker",), "Guía de la Zona"),
    (1984, ("dune",), "Jinete de gusanos de Arrakis"),
    (2024, ("dune: parte dos",), "Fremen del desierto de Arrakis"),
    (1988, ("akira",), "Motorista de Neo-Tokio"),
    (1994, ("pulp fiction",), "Guardián del maletín de Marsellus"),
    (1995, ("heat",), "Atracador de la banda de McCauley"),
    (1995, ("seven",), "Investigador de los siete pecados"),
    (1999, ("matrix",), "Despierto de la píldora roja"),
    (2001, ("mulholland drive",), "Espectador del Club Silencio"),
    (2008, ("el caballero oscuro",), "Vigilante de Gotham"),
    (2011, ("drive",), "Conductor de la chaqueta del escorpión"),
    (2008, ("breaking bad",), "Cocinero de Albuquerque"),
    (2014, ("true detective",), "Detective de los pantanos de Luisiana"),
    (2019, ("parasitos",), "Inquilino del sótano de los Park"),
    (2014, ("whiplash",), "Batería del Shaffer Conservatory"),
    (2009, ("malditos bastardos",), "Cazador de nazis de los Bastardos"),
    (2007, ("no es pais para viejos",), "Superviviente de la moneda de Chigurh"),
    (1994, ("cadena perpetua",), "Preso de Shawshank"),
    (1975, ("alguien volo sobre el nido del cuco",), "Interno del pabellón de la enfermera Ratched"),
    (2006, ("hijos de los hombres",), "Escolta de la última esperanza"),
    (1990, ("uno de los nuestros",), "Uno de los nuestros"),
    (2023, ("oppenheimer",), "Científico de Los Álamos"),
    (1957, ("senderos de gloria",), "Soldado de las trincheras de Senderos de gloria"),
    (1962, ("harakiri",), "Ronin de Harakiri"),
    (1984, ("terminator",), "Resistencia contra Skynet"),
    (2005, ("sin city",), "Duro de Ciudad del Pecado"),
    (2017, ("blade runner 2049",), "Replicante de la nieve de 2049"),
    (2010, ("shutter island",), "Agente federal de Shutter Island"),
    (2013, ("el lobo de wall street",), "Corredor de Stratton Oakmont"),
    (1986, ("terciopelo azul",), "Vecino de Lumberton"),
    (2019, ("midsommar",), "Invitado al solsticio de Hårga"),
    (1931, ("m, el vampiro",), "Perseguidor del vampiro de Düsseldorf"),
    (1936, ("tiempos modernos",), "Obrero de Tiempos modernos"),
    (1931, ("luces de la ciudad",), "Vagabundo de Luces de la ciudad"),
    (2000, ("deseando amar",), "Vecino de Deseando amar"),
]


# Clase según lo que te gusta: (palabras que la activan en el nombre del rasgo, clase,
# película del guiño). Se mira de arriba abajo en tus rasgos más fuertes.
CLASES = [
    (("neo-noir", "cine negro", "polar", "michael mann", "noir"),
     "Guardián de la noche de Los Ángeles", "Collateral"),
    (("folk horror",), "Druida de Summerisle", "The Wicker Man"),
    (("giallo", "brivido", "argento", "tres madres"), "Asesino de guantes negros",
     "Rojo oscuro"),
    (("lovecraft",), "Sectario de Innsmouth", "La cosa"),
    (("terror", "horror", "romero", "zombi", "slasher"), "Superviviente del Overlook",
     "El resplandor"),
    (("quinqui",), "Fugitivo de la Mina", "Deprisa, deprisa"),
    (("expresionismo",), "Sonámbulo del doctor Caligari", "El gabinete del doctor Caligari"),
    (("neorrealismo",), "Ladrón de bicicletas", "Ladrón de bicicletas"),
    (("nueva ola", "nouvelle vague"), "Fugitivo de los cuatrocientos golpes",
     "Los cuatrocientos golpes"),
    (("samur", "kurosawa", "jidaigeki", "chanbara"), "Ronin errante", "Yojimbo"),
    (("western", "spaghetti"), "Pistolero de Monument Valley", "Centauros del desierto"),
    (("ciencia ficción", "cyberpunk", "distop"), "Replicante más allá de Orión",
     "Blade Runner"),
    (("bélic", "antibelicista", "guerra"), "Superviviente de la playa Omaha",
     "Senderos de gloria"),
    (("mafia", "gánster", "gangster", "yakuza"), "Consigliere de los Corleone",
     "El padrino"),
    (("tarantino", "grindhouse", "exploitation", "blaxploitation", "ozploitation"),
     "Guardaespaldas del maletín dorado", "Pulp Fiction"),
    (("lynch", "surreal", "onírico"), "Habitante de la Habitación Roja", "Terciopelo azul"),
    (("kojima", "videojuego", "sigilo", "mundo abierto"), "Porteador de Death Stranding",
     "Death Stranding"),
    (("chazelle", "jazz", "musical"), "Batería del Shaffer Conservatory", "Whiplash"),
    (("culto",), "Guardián de las películas de culto", "El club de la lucha"),
    (("animación", "anime", "ghibli"), "Espíritu del bosque", "Mi vecino Totoro"),
    (("mudo",), "Vagabundo de Chaplin", "Luces de la ciudad"),
    (("documental",), "Cronista de lo real", "Shoah"),
    (("comedia",), "Músico de Sugar Kane", "Con faldas y a lo loco"),
    (("thriller", "suspense", "intriga"), "Conspirador en la sombra",
     "La conversación"),
    (("romance", "romántic", "relación sentimental"), "Amante del café de Rick",
     "Casablanca"),
    (("fantástico", "fantasía"), "Caballero del laberinto", "El laberinto del fauno"),
    (("aventura",), "Arqueólogo del arca perdida", "En busca del arca perdida"),
    (("drama",), "Peregrino de las emociones", "Cuentos de Tokio"),
]


def _rango(nivel):
    nombre = RANGOS[0][1]
    for desde, n in RANGOS:
        if nivel >= desde:
            nombre = n
    return nombre


def _siguiente_rango(nivel):
    return next(((d, n) for d, n in RANGOS if d > nivel), None)


def percentil_almas(votos):
    """Qué parte de la muestra de almas tiene menos votos que tú (0-100)."""
    menos = sum(1 for v in MUESTRA_ALMAS if v < votos)
    iguales = sum(1 for v in MUESTRA_ALMAS if v == votos)
    return round(100 * (menos + iguales / 2) / len(MUESTRA_ALMAS))


def puntos_cantidad(votos):
    # Logarítmica a partir de 10 votos: 10 -> 24, 100 -> 83, 1.000 -> 160, 10.000 -> 240
    return PUNTOS_CANTIDAD * min(1.0, math.log10(votos / 10 + 1) /
                                 math.log10(VOTOS_TOPE / 10 + 1))


def calcular(rec):
    """Todo lo de tu ficha de personaje."""
    import mi_diario
    diario = mi_diario.Diario(rec)
    pelis = [e for e in diario.entradas if diario.clase(e[1]) == "pelicula"]
    votos = len(rec.votos)
    ficha = lambda pid: rec.fichas.get(pid, (None,) * 7)
    anios = [ficha(p)[1] for _, p, _ in pelis if ficha(p)[1]]
    paises = Counter(ficha(p)[2] for _, p, _ in pelis if ficha(p)[2])
    decadas = {a // 10 * 10 for a in anios}
    mudas = sum(1 for a in anios if a < 1929)
    clasicas = sum(1 for a in anios if a < 1970)
    joyas = sum(1 for _, p, _ in pelis if diario.es_joya(p))
    directores = {d for _, p, _ in pelis for d in (ficha(p)[6] or "").split(", ") if d}

    variedad = {
        "decadas": min(1, len(decadas) / 11),
        "paises": min(1, len(paises) / 40),
        "mudo": min(1, mudas / 10),
        "joyas": min(1, joyas / 150),
        "directores": min(1, len(directores) / 800),
    }
    p_var = PUNTOS_VARIEDAD * sum(variedad.values()) / len(variedad)
    p_cant = puntos_cantidad(votos)
    nivel = max(1, min(NIVEL_MAXIMO, round(p_cant + p_var)))

    # Atributos (0-100)
    n = max(1, len(pelis))
    medias_fa = [(nota, ficha(p)[4]) for _, p, nota in pelis if ficha(p)[4]]
    exigencia = (sum(fa - nota for nota, fa in medias_fa) / len(medias_fa)
                 if medias_fa else 0)
    ultimo_anio = sum(1 for f, _, _ in pelis if f >= f"{date.today().year - 1}"
                      f"{date.today().strftime('-%m-%d')}")
    oscuras = 0
    for _, p, _ in pelis:
        nombres = " ".join(rec.nombres_etiquetas.get(r, r) for r in rec.rasgos.get(p, ()))
        if any(x in nombres.lower() for x in ("noir", "terror", "horror", "thriller",
                                               "asesin", "crimen", "giallo")):
            oscuras += 1
    atributos = [
        ("Erudición", round(100 * (variedad["decadas"] + variedad["paises"]
                                   + variedad["directores"]) / 3),
         f"{len(decadas)} décadas, {len(paises)} países, {len(directores)} directores"),
        ("Clasicismo", round(min(100, 250 * clasicas / n)),
         f"{clasicas} películas anteriores a 1970"),
        ("Riesgo", round(min(100, 400 * joyas / n)), f"{joyas} joyas poco conocidas"),
        ("Nocturnidad", round(min(100, 160 * oscuras / n)),
         f"{oscuras} de cine negro, terror o thriller"),
        ("Exigencia", round(max(0, min(100, 50 + 25 * exigencia))),
         ("puntúas como la media de FilmAffinity" if abs(exigencia) < 0.05 else
          "puntúas " + f"{abs(exigencia):.1f}".replace(".", ",") +
          (" por debajo" if exigencia > 0 else " por encima") +
          " de la media de FilmAffinity")),
        ("Constancia", round(min(100, 100 * ultimo_anio / 100)),
         f"{ultimo_anio} películas en el último año"),
    ]

    opciones = titulos_posibles(rec)
    if opciones:
        clase, guino, _ = opciones[0]          # siempre el mismo: cambia solo con tus gustos
        por = []
    else:
        clase, guino, por = _clase(rec)
    siguiente = _siguiente_rango(nivel)
    alias = (config.leer(CLAVE_ALIAS) or "").strip()
    rango = _rango(nivel)
    return {
        "nivel": nivel, "maximo": NIVEL_MAXIMO, "rango": rango, "clase": clase,
        "guino": guino, "por": por, "alias": alias,
        "titulo": f"{alias + ', ' if alias else ''}{clase}",
        "siguiente": siguiente, "votos": votos,
        "puntos": {"cantidad": round(p_cant), "variedad": round(p_var)},
        "percentil_almas": percentil_almas(votos),
        "atributos": atributos, "logros": _logros(votos, decadas, paises, mudas, joyas),
    }


CUANTOS_TITULOS = 8


def _normal(texto):
    import unicodedata
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[¡!¿?«»\"']", "", t).strip()


NUCLEO = 40                 # cuántos rasgos forman tu núcleo de gustos
RASGOS_MINIMOS = 15         # con menos rasgos conocidos, una película no te representa


def nucleo(rec, cuantos=NUCLEO):
    """Tus rasgos dominantes en todo tu historial: los que más te gustan (afinidad) pesados
    por cuántas películas te han gustado (8 o más) con ese rasgo. {rasgo: peso}"""
    gustadas = Counter()
    for pid, (nota, _) in rec.votos.items():
        if nota >= 8:
            gustadas.update(rec.rasgos.get(pid, ()))
    pesos = sorted(((rec.afinidad.get(r, 0) * math.log1p(n), r)
                    for r, n in gustadas.items() if n >= 3), reverse=True)
    return {r: p for p, r in pesos[:cuantos] if p > 0}


def titulos_posibles(rec):
    """Títulos de personaje de las películas que mejor encarnan el conjunto de tus gustos,
    de mejor a peor. Cuenta sobre todo cuántos de tus rasgos dominantes reúne la película;
    la nota solo desempata un poco (todas son de 8 o más). Una película suelta, con pocos
    rasgos conocidos o lejos de tu núcleo, no gana por llevar un 10. [(título, película, nota)]"""
    centro = nucleo(rec)
    puestos = []
    for pid, (nota, _) in rec.votos.items():
        if nota < 8 or pid not in rec.fichas:
            continue
        titulo, anio = rec.fichas[pid][0], rec.fichas[pid][1]
        if not anio:
            continue
        nt = _normal(titulo)
        for a, comienzos, texto in TITULOS:
            if abs(a - anio) <= 1 and any(nt.startswith(c) for c in comienzos):
                rasgos = rec.rasgos.get(pid, ())
                encaje = sum(centro.get(r, 0) for r in rasgos)
                if len(rasgos) < RASGOS_MINIMOS:
                    encaje *= len(rasgos) / RASGOS_MINIMOS
                puestos.append((encaje * (1 + 0.15 * (nota - 8)), texto, titulo, nota))
                break
    puestos.sort(reverse=True)
    vistos, salida = set(), []
    for _, texto, titulo, nota in puestos:
        if texto not in vistos:
            vistos.add(texto)
            salida.append((texto, titulo, nota))
    return salida[:CUANTOS_TITULOS]


def _clase(rec):
    """La clase que mejor te define: tus rasgos con más afinidad, pesados por cuántas
    películas te han gustado con ese rasgo."""
    gustadas = Counter()
    ejemplos = {}
    for pid, (nota, _) in rec.votos.items():
        if nota < 8:
            continue
        for r in rec.rasgos.get(pid, ()):
            gustadas[r] += 1
            ejemplos.setdefault(r, []).append((nota, pid))
    puntuados = sorted(((rec.afinidad.get(r, 0) * math.log1p(n), r)
                        for r, n in gustadas.items() if n >= 3), reverse=True)
    for _, r in puntuados[:60]:
        nombre = (rec.nombres_etiquetas.get(r) or r.split(":", 1)[1]).lower()
        for claves, clase, guino in CLASES:
            if any(c in nombre for c in claves):
                mejores = sorted(ejemplos[r], reverse=True)[:3]
                return clase, guino, [rec.fichas[p][0] for _, p in mejores if p in rec.fichas]
    return "Cinéfilo errante", "Cinema Paradiso", []


def _logros(votos, decadas, paises, mudas, joyas):
    logros = []
    for tope, nombre in ((100, "Cien películas"), (500, "Quinientas películas"),
                         (1000, "Mil películas"), (2000, "Dos mil películas"),
                         (5000, "Cinco mil películas")):
        if votos >= tope:
            logros.append(nombre)
    if len(decadas) >= 10:
        logros.append("Viajero en el tiempo: 10 décadas")
    if len(paises) >= 30:
        logros.append(f"Trotamundos: {len(paises)} países")
    if mudas >= 10:
        logros.append("Arqueólogo del cine mudo")
    if joyas >= 100:
        logros.append("Buscador de joyas")
    try:
        import retos
        for rid, st in retos.guardados().items():
            if st.get("completado"):
                logros.append("Reto: " + retos.titulo(rid, st))
    except Exception:
        pass
    return logros


if __name__ == "__main__":
    import recomendador as R
    rec = R.Recomendador()
    d = calcular(rec)
    print(f"Nivel {d['nivel']} de {d['maximo']}: {d['titulo']}")
    print(f"  (guiño: {d['guino']}; por {', '.join(d['por'])})")
    print(f"  puntos: {d['puntos']}; percentil frente a tus almas: {d['percentil_almas']}")
    for nombre, valor, detalle in d["atributos"]:
        print(f"  {nombre}: {valor} ({detalle})")
    print("  Logros:", "; ".join(d["logros"]))
    for votos in (50, 200, 500, 1000, 2047, 5000, 10000):
        print(f"  {votos} votos -> {puntos_cantidad(votos):.0f} puntos de cantidad")
