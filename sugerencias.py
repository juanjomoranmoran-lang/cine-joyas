"""
Las estanterías de la sección Sugerencias, sin fin y distintas en cada visita.

Una «baraja» va sacando estanterías por tandas (la ventana pide la siguiente cuando llegas
cerca del final), mezclando tipos:
  - «Porque te gustó X»: de entre todas tus películas de 8 o más (sorteo que favorece las
    de más nota y las votadas hace menos).
  - «Más de [director]» y «Con la fotografía de [nombre]»: la gente cuyas películas
    puntúas alto.
  - «Si te gustó la estética de X» (estilo.py) y «Su familia: el árbol de X» (genealogia.py).
  - «Joyas poco conocidas de [corriente]» y «Cine de [país] de los [década]».
  - Una vez cada una: estrenos para ti y lo que adoran tus almas gemelas.

Cada visita usa una semilla nueva y evita las estanterías de las últimas visitas (se
recuerdan las 40 últimas en los ajustes). Dentro de una visita no se repite ninguna
película, y nunca salen las que has visto o marcado.
"""
import json
import math
import random
from collections import defaultdict
from datetime import date

import config
import estilo
import genealogia
import recomendador as R
import universos

RECORDADAS = 40           # estanterías de visitas anteriores que se evitan repetir
MINIMO = 4                # películas que necesita una estantería para salir
POR_ESTANTERIA = 12
CLAVE_AJUSTE = "sugerencias_recientes"
# Cómo se reparten los tipos: de cada 10 estanterías, más o menos...
REPARTO = {"porque": 3, "director": 1.2, "fotografia": 1, "estetica": 1.2, "familia": 0.8,
           "joyas": 1, "pais": 0.8}


def _decada(anio):
    return f"los años {str(anio)[2]}0" if anio < 2000 else f"los {anio // 10 * 10}"


class Baraja:
    def __init__(self, rec, semilla=None):
        self.rec = rec
        self.azar = random.Random(semilla)
        self.fuera = set(rec.votos) | rec.marcadas()        # vistas, marcadas y ya enseñadas
        try:
            self.recientes = set(json.loads(config.leer(CLAVE_AJUSTE, "[]")))
        except (ValueError, TypeError):
            self.recientes = set()
        self.nuevas = []                    # claves de las estanterías de esta visita
        self.colas = {}
        self.fijas = []                     # estrenos y almas, que salen una vez
        self.contador = 0

    # ---------- semillas de cada tipo ----------

    def _favoritas(self, minimo=8):
        """Tus películas de `minimo` o más, en orden de sorteo: más probables las de más
        nota y las votadas hace menos."""
        hoy = date.today()
        pesos = {}
        for p, (nota, fecha) in self.rec.votos.items():
            if nota < minimo or p not in self.rec.fichas or not self._es_pelicula(p):
                continue
            try:
                anios = (hoy - date.fromisoformat(fecha[:10])).days / 365 if fecha else 10
            except ValueError:
                anios = 10
            pesos[p] = (1 + (nota - minimo)) * (0.5 + 0.5 * math.exp(-anios / 4))
        return self._sorteo(pesos)

    def _sorteo(self, pesos):
        """Ordena por sorteo ponderado (las de más peso suelen salir antes)."""
        return sorted(pesos, key=lambda k: -self.azar.random() ** (1 / max(pesos[k], 1e-6)))

    def _gente(self, papel):
        """Directores (o directores de fotografía) cuyas películas puntúas por encima de tu
        media, con al menos 3 vistas: [(id, nombre, vistas, media)] en orden de sorteo."""
        rec = self.rec
        notas, nombres, obras = defaultdict(list), {}, defaultdict(set)
        if papel == "dir":
            for p, ficha in rec.fichas.items():
                for d in (ficha[6] or "").split(", "):
                    if d:
                        obras[d].add(p)
                        nombres[d] = d
        else:
            for p, persona, nombre in rec.bd.execute(
                    "SELECT c.fa_id, c.persona_id, n.nombre FROM creditos c JOIN personas n "
                    "ON n.id = c.persona_id WHERE c.rol = 'Fotografía'"):
                obras[persona].add(p)
                nombres[persona] = nombre
        for persona, pelis in obras.items():
            for p in pelis:
                if p in rec.votos:
                    notas[persona].append(rec.votos[p][0])
        pesos, datos = {}, {}
        for persona, lista in notas.items():
            # (los nombres que TMDb solo tiene en otro alfabeto no se leerían)
            if len(lista) < 3 or not any("a" <= c <= "z" for c in nombres[persona].lower()):
                continue
            media = sum(lista) / len(lista)
            if media < rec.media + 0.7 or len(obras[persona] - self.fuera) < MINIMO:
                continue
            pesos[persona] = (media - rec.media) * math.log1p(len(lista))
            datos[persona] = (nombres[persona], len(lista), media, obras[persona])
        return [(persona, *datos[persona]) for persona in self._sorteo(pesos)]

    # ---------- cada tipo de estantería ----------

    def _es_pelicula(self, p):
        """Sugerencias es de películas (las series tienen su sección)."""
        tipo = (self.rec.fichas.get(p) or (None,) * 7)[3]
        tipo_t = (self.rec.datos_tmdb.get(p) or (None,) * 7)[3]
        return (tipo not in R.TIPOS_EXCLUIDOS and tipo_t != "serie"
                and "serie" not in (tipo or "").lower())

    def _ordenar(self, ids, n=POR_ESTANTERIA, minimo_nota=6.0, por_director=2):
        """Las mejores para ti de entre unas películas (sin vistas ni ya enseñadas)."""
        ids = [p for p in ids if p not in self.fuera and self._es_pelicula(p)]
        if len(ids) < MINIMO:
            return []
        pelis = self.rec.recomendar(R.opciones_vacias(), cuantas=n * 2, solo=ids)
        pelis = [r for r in pelis if not r.get("nota_fa") or r["nota_fa"] >= minimo_nota]
        cuenta, salida = defaultdict(int), []
        for r in pelis:
            if por_director and any(cuenta[d] >= por_director for d in r["directores"]):
                continue
            for d in r["directores"]:
                cuenta[d] += 1
            salida.append(r)
            if len(salida) == n:
                break
        return salida

    def _porque(self, pid):
        pelis = [r for r in self.rec.relacionadas(pid, 20)
                 if r["id"] not in self.fuera and self._es_pelicula(r["id"])]
        for r in pelis:
            r["ayuda"] = " · ".join(r.get("razones") or []) or None
        if len(pelis) < MINIMO:
            return None
        titulo = self.rec.fichas[pid][0]
        nota = self.rec.votos[pid][0]
        return {"titulo": f"Porque te gustó {titulo}",
                "explicacion": f"Le diste un {R.nota_corta(nota)}. Relacionadas con ella "
                               "que probablemente te gusten.", "peliculas": pelis[:POR_ESTANTERIA]}

    def _director(self, dato):
        _, nombre, vistas, media, obras = dato
        pelis = self._ordenar(obras, minimo_nota=0, por_director=None)
        if len(pelis) < MINIMO:
            return None
        return {"titulo": f"Más de {nombre}",
                "explicacion": f"Has visto {vistas} suyas y les das un "
                               f"{R.nota_es(media)} de media. Estas te faltan."
                               , "peliculas": pelis}

    def _fotografia(self, dato):
        _, nombre, vistas, media, obras = dato
        pelis = self._ordenar(obras)
        if len(pelis) < MINIMO:
            return None
        return {"titulo": f"Con la fotografía de {nombre}",
                "explicacion": f"Has visto {vistas} con su fotografía y les das un "
                               f"{R.nota_es(media)} de media.", "peliculas": pelis}

    def _estetica(self, pid):
        cerca = estilo.parecidas(self.rec, pid, 24, excluir=self.fuera, minimo=0.4)
        porque = {o: texto for _, o, texto in cerca}
        pelis = self._ordenar(list(porque))
        if len(pelis) < MINIMO:
            return None
        for r in pelis:
            r["ayuda"] = porque.get(r["id"])
        titulo = self.rec.fichas[pid][0]
        fotografia = sum(1 for t in porque.values() if t and "misma fotografía" in t)
        que = "la fotografía" if fotografia * 2 >= len(porque) else "la estética"
        return {"titulo": f"Si te gustó {que} de {titulo}",
                "explicacion": f"Le diste un {R.nota_corta(self.rec.votos[pid][0])}. Se le "
                               "parecen en cómo están hechas: la luz y el color, el equipo y "
                               "el estilo. Pasa el ratón para ver qué las une.",
                "peliculas": pelis}

    def _familia(self, pid):
        a = genealogia.cercanos(self.rec, pid, 8)
        filas = [f for lado in a.values() for g in lado for f in g]
        porque = {f["id"]: f["porque"] for f in filas}
        pelis = self._ordenar(list(porque))
        if len(pelis) < MINIMO:
            return None
        for r in pelis:
            r["ayuda"] = porque.get(r["id"])
        titulo = self.rec.fichas[pid][0]
        return {"titulo": f"Su familia: el árbol de {titulo}",
                "explicacion": "Lo que vino antes y después en su corriente, a menudo con el "
                               "mismo director o director de fotografía.",
                "peliculas": pelis, "arbol": pid}

    def _joyas(self, c):
        ids = [p for p in universos.indice(self.rec).get(c["id"], ())
               if (self.rec.fichas.get(p) or (None,) * 7)[5]
               and self.rec.fichas[p][5] < R.JOYA_MAX_VOTOS_FA]
        pelis = self._ordenar(ids, minimo_nota=6.5)
        if len(pelis) < MINIMO:
            return None
        return {"titulo": f"Joyas poco conocidas: {c['nombre']}",
                "explicacion": "De una corriente que encaja contigo, las que pocos han "
                               "visto y están bien valoradas.", "peliculas": pelis}

    def _pais(self, clave):
        pais, decada = clave
        ids = [p for p, f in self.rec.fichas.items()
               if f[2] == pais and f[1] and decada <= f[1] < decada + 10]
        pelis = self._ordenar(ids, minimo_nota=6.5)
        if len(pelis) < MINIMO:
            return None
        return {"titulo": f"Cine de {pais} de {_decada(decada)}",
                "explicacion": "Un país y una época que puntúas alto.", "peliculas": pelis}

    def _paises(self):
        cuenta, suma = defaultdict(int), defaultdict(float)
        for p, (nota, _) in self.rec.votos.items():
            f = self.rec.fichas.get(p)
            if f and f[2] and f[1]:
                k = (f[2], f[1] // 10 * 10)
                cuenta[k] += 1
                suma[k] += nota
        pesos = {k: (suma[k] / n - self.rec.media) * math.log1p(n)
                 for k, n in cuenta.items()
                 if n >= 4 and suma[k] / n >= self.rec.media + 0.5}
        return self._sorteo(pesos)

    # ---------- la baraja ----------

    def _preparar(self):
        favoritas = self._favoritas()
        con_huella = [p for p in favoritas if estilo.tiene_huella(self.rec, p)]
        self.colas = {
            "porque": [("porque", p) for p in favoritas],
            "director": [("director", d) for d in self._gente("dir")],
            "fotografia": [("fotografia", d) for d in self._gente("foto")],
            "estetica": [("estetica", p) for p in con_huella or favoritas],
            "familia": [("familia", p) for p in favoritas[::-1]],
            "joyas": [("joyas", c) for c in universos.corrientes_para_ti(self.rec, 30)],
            "pais": [("pais", k) for k in self._paises()],
        }
        self.azar.shuffle(self.colas["joyas"])
        # Las de visitas anteriores, al final de su cola
        for tipo, cola in self.colas.items():
            cola.sort(key=lambda s: self._clave(s) in self.recientes)

    @staticmethod
    def _clave(semilla):
        tipo, dato = semilla
        if tipo in ("director", "fotografia"):
            return f"{tipo}:{dato[0]}"
        if tipo == "joyas":
            return f"joyas:{dato['id']}"
        if tipo == "pais":
            return f"pais:{dato[0]}:{dato[1]}"
        return f"{tipo}:{dato}"

    def _siguiente_tipo(self):
        vivos = {t: w for t, w in REPARTO.items() if self.colas.get(t)}
        if not vivos:
            return None
        return self._sorteo(vivos)[0]

    def tanda(self, n=6):
        """Las siguientes n estanterías: [{titulo, explicacion, peliculas}]. Lista vacía
        cuando ya no quedan."""
        if not self.colas:
            self._preparar()
        salida = []
        intentos = 0
        while len(salida) < n and intentos < n * 6:
            intentos += 1
            tipo = self._siguiente_tipo()
            if not tipo:
                break
            semilla = self.colas[tipo].pop(0)
            try:
                e = getattr(self, f"_{tipo}")(semilla[1])
            except Exception:
                e = None
            if not e:
                continue
            # Que no se repita ninguna película dentro de esta visita
            e["peliculas"] = [r for r in e["peliculas"] if r["id"] not in self.fuera]
            if len(e["peliculas"]) < MINIMO:
                continue
            self.fuera |= {r["id"] for r in e["peliculas"]}
            e["tipo"] = tipo
            self.nuevas.append(self._clave(semilla))
            salida.append(e)
        self._recordar()
        return salida

    def _recordar(self):
        try:
            anteriores = [c for c in json.loads(config.leer(CLAVE_AJUSTE, "[]"))
                          if c not in self.nuevas]
        except (ValueError, TypeError):
            anteriores = []
        config.guardar(CLAVE_AJUSTE, json.dumps((anteriores + self.nuevas)[-RECORDADAS:],
                                                ensure_ascii=False))

    def apartar(self, ids):
        """Películas que ya salen en otro sitio de la sección (maratones, estrenos...)."""
        self.fuera |= set(ids)
