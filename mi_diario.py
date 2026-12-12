"""
Cine Joyas: tu diario de cine. Lo que has visto (votado) cada mes y cada año, con un resumen.

Usa los votos ya cargados en el recomendador: los de FilmAffinity y los hechos en la
aplicación, cada uno con la fecha del voto. Las películas marcadas «La vi, pero no la
recuerdo» no tienen nota y no cuentan. (No confundir con diario.py, que apunta los cambios
hechos en la aplicación para pasarlos entre dispositivos.)

Uso en la consola:
    python mi_diario.py              -> resumen de tu último año completo
    python mi_diario.py 2025         -> resumen de 2025
    python mi_diario.py 2026-04      -> resumen de abril de 2026
"""
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

import recomendador as R

TOP = 5                    # cuántos directores, géneros... se enseñan en cada lista
GENERICOS = {"Drama"}
NO_CINE = {"Interactivo", "Videoclip", "Vídeo musical"}      # géneros demasiado amplios para la frase de resumen


def nombre_periodo(periodo):
    """('mes', '2026-04') -> 'abril de 2026'   ('anio', '2025') -> '2025'."""
    tipo, valor = periodo
    if tipo == "anio":
        return valor
    return f"{R.MESES_LARGOS[int(valor[5:7]) - 1]} de {valor[:4]}"


def _mes_siguiente(valor, paso):
    anio, mes = int(valor[:4]), int(valor[5:7]) + paso
    anio, mes = anio + (mes - 1) // 12, (mes - 1) % 12 + 1
    return f"{anio:04d}-{mes:02d}"


def _minuscula(texto):
    """'Cine negro' -> 'cine negro' (sin tocar siglas ni nombres propios de después)."""
    if len(texto) > 1 and texto[1:2].isupper():
        return texto
    return texto[:1].lower() + texto[1:]


class Diario:
    def __init__(self, rec):
        self.rec = rec
        # (fecha, pid, nota), de la más reciente a la más antigua
        # (sin videojuegos ni videoclips: esto es un diario de cine)
        self.entradas = sorted(((f, pid, n) for pid, (n, f) in rec.votos.items()
                                if f and rec.fichas.get(pid, (None,) * 4)[3] not in NO_CINE),
                               reverse=True)
        self.generos = defaultdict(list)        # géneros de FilmAffinity de cada película
        nombres = rec.nombres_etiquetas
        for pid, eid in rec.bd.execute(
                "SELECT pelicula_id, etiqueta_id FROM pelicula_etiqueta "
                "WHERE etiqueta_id LIKE 'genero:%'"):
            if pid in rec.votos:
                self.generos[pid].append(nombres.get(eid, eid))
        # Primera película de cada director que votaste
        self.primera_de = {}
        for f, pid, _ in reversed(self.entradas):
            if self.clase(pid) != "pelicula":
                continue
            for d in self._directores(pid):
                self.primera_de.setdefault(d, (f, pid))
        self.meses_con_votos = Counter(f[:7] for f, _, _ in self.entradas)
        self.anios_con_votos = Counter(f[:4] for f, _, _ in self.entradas)

    # ----- clasificar -----

    def _ficha(self, pid):
        return self.rec.fichas.get(pid, (None,) * 7)

    def _directores(self, pid):
        return [d for d in (self._ficha(pid)[6] or "").split(", ") if d]

    def clase(self, pid):
        """'pelicula', 'serie', 'documental' u 'otro' (cortos, episodios, videojuegos...)."""
        titulo, anio, pais, tipo, *_ = self._ficha(pid)
        tipo_t, generos_t = (self.rec.datos_tmdb.get(pid) or (None,) * 7)[3:5]
        if tipo in R.TIPOS_EXCLUIDOS or tipo in ("Mediometraje", "TV"):
            return "otro"
        if tipo == "Documental" or "Documental" in (generos_t or ""):
            return "documental"
        if tipo_t == "serie" or "serie" in (tipo or "").lower():
            return "serie"
        return "pelicula"

    def es_joya(self, pid):
        """El mismo criterio que el filtro «Solo joyas poco conocidas»."""
        votos_fa = self._ficha(pid)[5]
        if votos_fa:
            return votos_fa < R.JOYA_MAX_VOTOS_FA
        votos_t = (self.rec.datos_tmdb.get(pid) or (None,) * 7)[2]
        return votos_t is not None and votos_t < R.JOYA_MAX_VOTOS_TMDB

    # ----- periodos -----

    def este_mes(self):
        return ("mes", date.today().strftime("%Y-%m"))

    def ultimo_anio_completo(self):
        hoy = str(date.today().year)
        anios = sorted((a for a in self.anios_con_votos if a < hoy), reverse=True)
        return ("anio", anios[0] if anios else hoy)

    def limites(self, tipo):
        """El primer y el último periodo por los que se puede navegar con las flechas."""
        if tipo == "anio":
            primero = min(self.anios_con_votos, default=str(date.today().year))
            return primero, str(date.today().year)
        primero = min(self.meses_con_votos, default=date.today().strftime("%Y-%m"))
        return primero, date.today().strftime("%Y-%m")

    def vecino(self, periodo, paso):
        """El periodo anterior (paso -1) o siguiente (+1), o None si se sale de tus votos."""
        tipo, valor = periodo
        nuevo = str(int(valor) + paso) if tipo == "anio" else _mes_siguiente(valor, paso)
        primero, ultimo = self.limites(tipo)
        return (tipo, nuevo) if primero <= nuevo <= ultimo else None

    def con_votos(self, tipo):
        """Los periodos con votos, del más reciente al más antiguo: [(periodo, cuántos)]."""
        cuenta = self.anios_con_votos if tipo == "anio" else self.meses_con_votos
        return [((tipo, v), n) for v, n in sorted(cuenta.items(), reverse=True)]

    def del_periodo(self, periodo):
        tipo, valor = periodo
        return [e for e in self.entradas if e[0].startswith(valor)]

    # ----- resumen -----

    def resumen(self, periodo):
        rec = self.rec
        entradas = self.del_periodo(periodo)
        res = {"periodo": periodo, "nombre": nombre_periodo(periodo), "total": len(entradas),
               "entradas": entradas}
        if not entradas:
            return res
        por_clase = defaultdict(list)
        for f, pid, n in entradas:
            por_clase[self.clase(pid)].append((f, pid, n))
        pelis = por_clase["pelicula"]
        res.update({
            "peliculas": len(pelis), "series": por_clase["serie"],
            "documentales": por_clase["documental"], "otros": len(por_clase["otro"]),
            "media": sum(n for _, _, n in entradas) / len(entradas),
            "media_general": rec.media,
        })
        if pelis:
            def clave_mejor(e):
                return (e[2], self._ficha(e[1])[4] or 0)
            res["mejor"] = max(pelis, key=clave_mejor)
            peor = min(pelis, key=lambda e: (e[2], -(self._ficha(e[1])[4] or 0)))
            res["peor"] = peor if peor[2] < res["mejor"][2] else None

        directores, generos, corrientes, decadas, paises = (Counter() for _ in range(5))
        for _, pid, _ in pelis:
            titulo, anio, pais, *_ = self._ficha(pid)
            for d in self._directores(pid):
                directores[d] += 1
            for g in self.generos.get(pid, ()):
                generos[g] += 1
            for r in rec.rasgos.get(pid, ()):
                if r.startswith("grupo:"):
                    corrientes[R.nombre_rasgo(r, rec.nombres_etiquetas)] += 1
            if anio:
                decadas[anio // 10 * 10] += 1
            if pais:
                paises[pais] += 1
        minimo = 2 if len(pelis) >= 6 else 1
        res["directores"] = [(d, n) for d, n in directores.most_common(TOP) if n >= minimo]
        res["generos"] = generos.most_common(TOP)
        res["corrientes"] = [(c, n) for c, n in corrientes.most_common(TOP) if n >= minimo]
        res["decadas"] = [(R.nombre_rasgo(f"decada:{d}", {}), n)
                          for d, n in decadas.most_common(4)]
        res["paises"] = paises.most_common(4)
        res["descubrimientos"] = sorted(
            [e for e in pelis if e[2] >= 8 and self.es_joya(e[1])],
            key=lambda e: (-e[2], e[0]))
        # Primeras veces: directores de los que viste su primera película en este periodo
        primeras = []
        for d, (f, pid) in self.primera_de.items():
            if f.startswith(periodo[1]):
                primeras.append((rec.votos[pid][0], d, pid))
        primeras.sort(key=lambda x: (-x[0], x[1]))
        res["primeras"] = [(d, pid) for _, d, pid in primeras]
        if periodo[0] == "anio":
            meses = Counter(int(f[5:7]) for f, _, _ in entradas)
            res["por_mes"] = [meses.get(m, 0) for m in range(1, 13)]
        res["frase"] = self._frase(res)
        return res

    def _frase(self, res):
        """«Tu 2025 en cine: 74 películas, sobre todo cine negro y Kurosawa»."""
        n = res["peliculas"]
        inicio = f"Tu {res['nombre']} en cine"
        partes = [f"{n} película{'s' if n != 1 else ''}"] if n else []
        for clave, nombre in (("series", "serie"), ("documentales", "documental")):
            k = len(res[clave])
            if k:
                plural = "es" if nombre == "documental" else "s"
                partes.append(f"{k} {nombre}{plural if k != 1 else ''}")
        if not partes:
            partes = [f"{res['total']} cortos, episodios u otros formatos" if res["total"] > 1
                      else "un corto, episodio u otro formato"]
        texto = f"{inicio}: " + (", ".join(partes[:-1]) + " y " + partes[-1]
                                 if len(partes) > 1 else partes[0])
        if n >= 4:
            temas = []
            corrientes = [c for c, k in res["corrientes"] if k >= 3]
            generos = [g for g, k in res["generos"] if g not in GENERICOS and k >= 2]
            if corrientes:
                temas.append(_minuscula(corrientes[0]))
            elif generos:
                temas.append(_minuscula(generos[0]))
            if res["directores"] and res["directores"][0][1] >= 2:
                temas.append(res["directores"][0][0])
            if temas:
                texto += ", sobre todo " + " y ".join(temas)
        return texto + "."


# ---------------------------------------------------------------------------
# Consola
# ---------------------------------------------------------------------------

def imprimir(diario, periodo):
    res = diario.resumen(periodo)
    rec = diario.rec
    titulo = lambda pid: rec.fichas.get(pid, ("?",))[0]
    print(f"Diario de cine: {res['nombre']}\n")
    if not res["total"]:
        print("  No votaste nada en este periodo.")
        return
    print(f"  {res['frase']}")
    print(f"  Nota media {R.nota_es(res['media'])} (tu media general: "
          f"{R.nota_es(res['media_general'])})")
    if res.get("mejor"):
        print(f"  La mejor: {titulo(res['mejor'][1])} ({R.nota_corta(res['mejor'][2])})")
    if res.get("peor"):
        print(f"  La peor:  {titulo(res['peor'][1])} ({R.nota_corta(res['peor'][2])})")
    for clave, nombre in (("directores", "Directores"), ("generos", "Géneros"),
                          ("corrientes", "Corrientes y sagas"), ("decadas", "Décadas"),
                          ("paises", "Países")):
        if res.get(clave):
            print(f"  {nombre}: " + ", ".join(f"{x} ({n})" for x, n in res[clave]))
    if res.get("descubrimientos"):
        print("  Descubrimientos: " + ", ".join(
            f"{titulo(p)} ({R.nota_corta(n)})" for _, p, n in res["descubrimientos"][:8]))
    if res.get("primeras"):
        print(f"  Primeras veces ({len(res['primeras'])}): " + ", ".join(
            f"{d} con {titulo(p)}" for d, p in res["primeras"][:8]))
    for clave, nombre in (("series", "Series"), ("documentales", "Documentales")):
        if res.get(clave):
            print(f"  {nombre}: " + ", ".join(titulo(p) for _, p, _ in res[clave][:8]))
    if res.get("por_mes"):
        print("  Por meses: " + " ".join(f"{R.MESES[i]} {n}" for i, n in
                                         enumerate(res["por_mes"])))


if __name__ == "__main__":
    diario = Diario(R.Recomendador())
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        imprimir(diario, ("mes", arg) if "-" in arg else ("anio", arg))
    else:
        imprimir(diario, diario.ultimo_anio_completo())
