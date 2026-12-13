"""
Kinora: el muro de tus amigos de FilmAffinity, lo que han ido votando, del más nuevo al
más antiguo y agrupado por días («Hoy», «Ayer», el día de la semana, «La semana pasada»...).

Cada voto lleva, si viene a cuento, un comentario breve con algo de cotilleo:
  - coincidencias contigo («Coincidís: los dos le disteis un 9»),
  - desacuerdos fuertes («Tú le diste un 9»),
  - lo que aún no has visto y le ha encantado,
  - la primera película que vota de un director que te encanta.
Y, entre los votos, rachas: «Bitax lleva 6 películas este fin de semana».

Solo lee lo guardado (votos_amigos, que baja el gestor): no pide nada a nadie.
Las fechas son las del voto en FilmAffinity (día, sin hora).

Uso en la consola:
    python muro.py           -> las primeras entradas del muro
"""
from collections import Counter, defaultdict
from datetime import date, timedelta

import amigos

DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")
DESACUERDO = 4          # puntos de diferencia para que sea «desacuerdo»
RACHA = 5               # votos en un día o un fin de semana para que sea «racha»
NOTA_DIRECTOR = 8       # «un director que te encanta»: tu media con él, de aquí arriba...
MINIMO_DIRECTOR = 3     # ...con al menos estas películas votadas
NOTA_ENCANTA = 9        # «le ha encantado» (y aún no la has visto)


def _num(n):
    """9.0 -> «9», 7.5 -> «7,5»."""
    try:
        return f"{float(n):g}".replace(".", ",")
    except (TypeError, ValueError):
        return str(n)


def etiqueta_dia(fecha, hoy=None):
    """«Hoy», «Ayer», «El jueves» (esta semana), «La semana pasada», «Noviembre de 2026»."""
    hoy = hoy or date.today()
    try:
        d = date.fromisoformat(fecha)
    except (TypeError, ValueError):
        return "Sin fecha"
    dias = (hoy - d).days
    if dias <= 0:
        return "Hoy"
    if dias == 1:
        return "Ayer"
    lunes = hoy - timedelta(days=hoy.weekday())
    if d >= lunes:
        return f"El {DIAS_SEMANA[d.weekday()]}"
    if d >= lunes - timedelta(days=7):
        return "La semana pasada"
    if d.year == hoy.year and d.month == hoy.month:
        return "Este mes"
    return f"{MESES[d.month - 1].capitalize()} de {d.year}"


def cuando(fecha, hoy=None):
    """«Ayer», «El jueves»... para meter en una frase (en minúscula si no va al principio)."""
    e = etiqueta_dia(fecha, hoy)
    return e if e in ("Hoy", "Ayer") or e.startswith("El ") else ""


class Muro:
    """Se calcula una vez (con tus votos y los de tus amigos) y se lee por tandas."""

    def __init__(self, rec, hoy=None):
        self.rec = rec
        self.hoy = hoy or date.today()
        bd = amigos.conectar()
        try:
            self.nombres = {u: k or n or str(u) for u, n, k in bd.execute(
                "SELECT usuario_id, nombre, nick FROM amigos")}
            filas = bd.execute(
                "SELECT usuario_id, pelicula_id, nota, fecha FROM votos_amigos "
                "WHERE fecha IS NOT NULL ORDER BY fecha DESC, usuario_id").fetchall()
        finally:
            bd.close()
        self.votos = [(u, p, n, f) for u, p, n, f in filas
                      if u in self.nombres and self._vale(p)]
        self._directores_favoritos()
        self.entradas = self._construir()

    # ----- piezas -----

    def _vale(self, pid):
        f = self.rec.fichas.get(pid)
        return bool(f and f[0] and f[3] not in amigos.TIPOS_FUERA
                    and "episodio" not in (f[0] or "").lower())

    def _directores(self, pid):
        return [d for d in (self.rec.fichas.get(pid, (None,) * 7)[6] or "").split(", ") if d]

    def _directores_favoritos(self):
        notas = defaultdict(list)
        for pid, (nota, _) in self.rec.votos.items():
            for d in self._directores(pid):
                notas[d].append(nota)
        self.favoritos = {d for d, ns in notas.items()
                          if len(ns) >= MINIMO_DIRECTOR and sum(ns) / len(ns) >= NOTA_DIRECTOR}

    def _comentario(self, uid, pid, nota, primera_director):
        """(texto, clase) con el cotilleo de ese voto, o (None, None)."""
        mio = self.rec.votos.get(pid)
        if mio:
            tuya = mio[0]
            if round(tuya) == nota:
                return f"Coincidís: los dos le disteis un {nota}.", "coincide"
            if abs(tuya - nota) >= DESACUERDO:
                return (f"Tú le diste un {_num(tuya)}: " +
                        ("no podéis estar más lejos." if abs(tuya - nota) >= 6 else
                         "aquí no estáis de acuerdo."), "desacuerdo")
            return f"Tú le diste un {_num(tuya)}.", "vista"
        if primera_director:
            return (f"Es la primera de {primera_director} que vota, y a ti te encanta "
                    f"{primera_director}.", "director")
        if nota >= NOTA_ENCANTA:
            return "Le ha encantado, y tú aún no la has visto.", "encanta"
        return None, None

    def _construir(self):
        # La primera película de cada director (de los que te encantan) que vota cada uno:
        # se busca de la más antigua a la más nueva
        primera = {}
        vistos = set()
        for uid, pid, nota, fecha in reversed(self.votos):
            for d in self._directores(pid):
                if d in self.favoritos and (uid, d) not in vistos:
                    vistos.add((uid, d))
                    primera[(uid, pid)] = d
        # Rachas: muchos votos de un amigo el mismo día o el mismo fin de semana
        por_dia = Counter((u, f) for u, _, _, f in self.votos)
        por_finde = Counter()
        for u, _, _, f in self.votos:
            d = date.fromisoformat(f)
            if d.weekday() >= 5:
                por_finde[(u, (d - timedelta(days=d.weekday() - 5)).isoformat())] += 1
        rachas_puestas = set()
        entradas = []
        for uid, pid, nota, fecha in self.votos:
            d = date.fromisoformat(fecha)
            # La racha va delante de los votos de ese día (o de ese fin de semana)
            if d.weekday() >= 5:
                sabado = (d - timedelta(days=d.weekday() - 5)).isoformat()
                clave = (uid, "finde", sabado)
                if por_finde[(uid, sabado)] >= RACHA and clave not in rachas_puestas:
                    rachas_puestas.add(clave)
                    esta = (self.hoy - date.fromisoformat(sabado)).days <= 2
                    entradas.append({"tipo": "racha", "uid": uid, "fecha": fecha,
                                     "nombre": self.nombres[uid],
                                     "texto": f"{self.nombres[uid]} "
                                              f"{'lleva' if esta else 'vio'} "
                                              f"{por_finde[(uid, sabado)]} películas "
                                              f"{'este' if esta else 'aquel'} fin de semana."})
            elif por_dia[(uid, fecha)] >= RACHA and (uid, "dia", fecha) not in rachas_puestas:
                rachas_puestas.add((uid, "dia", fecha))
                entradas.append({"tipo": "racha", "uid": uid, "fecha": fecha,
                                 "nombre": self.nombres[uid],
                                 "texto": f"{self.nombres[uid]} votó "
                                          f"{por_dia[(uid, fecha)]} películas en un día."})
            comentario, clase = self._comentario(uid, pid, nota, primera.get((uid, pid)))
            entradas.append({"tipo": "voto", "uid": uid, "nombre": self.nombres[uid],
                             "pid": pid, "nota": nota, "fecha": fecha,
                             "comentario": comentario, "clase": clase})
        return entradas

    # ----- para la ventana -----

    def con_cabeceras(self):
        """Las entradas con una cabecera delante de cada día: {"tipo": "dia", "texto"}."""
        salida, ultima = [], None
        for e in self.entradas:
            etiqueta = etiqueta_dia(e["fecha"], self.hoy)
            if etiqueta != ultima:
                salida.append({"tipo": "dia", "texto": etiqueta})
                ultima = etiqueta
            salida.append(e)
        return salida

    def titulo(self, pid):
        f = self.rec.fichas.get(pid, (None,) * 7)
        return f[0] or self.rec.titulos_tmdb.get(pid) or str(pid), f[1]

    def frase(self, e):
        """«AJAR votó Perdida con un 9» (con «Ayer»/«El jueves» delante, si viene a cuento)."""
        if e["tipo"] != "voto":
            return e["texto"]
        titulo, _ = self.titulo(e["pid"])
        return f"{e['nombre']} votó {titulo} con un {e['nota']}"

    def jugosas(self, dias=3, cuantas=3):
        """Lo más jugoso de los últimos días, para «Hoy en Kinora»: rachas, desacuerdos,
        coincidencias en notas altas y primeras de tus directores favoritos.
        [(peso, entrada)], la más jugosa primero."""
        limite = (self.hoy - timedelta(days=dias)).isoformat()
        pesos = {"racha": 5, "desacuerdo": 4, "director": 4, "coincide": 3}
        candidatas = []
        for e in self.entradas:
            if e["fecha"] < limite:
                break
            clase = e["tipo"] if e["tipo"] == "racha" else e.get("clase")
            if clase == "coincide" and e["nota"] < 8:
                continue
            if clase in pesos:
                candidatas.append((pesos[clase], e))
        candidatas.sort(key=lambda x: x[1]["fecha"], reverse=True)   # lo más nuevo...
        candidatas.sort(key=lambda x: -x[0])                         # ...dentro de cada peso
        # Variado: primero la mejor de cada clase (una racha como mucho), luego el resto
        salida, usados, clases = [], set(), set()
        for vuelta in (1, 2):
            for peso, e in candidatas:
                clase = e["tipo"] if e["tipo"] == "racha" else e.get("clase")
                clave = e.get("pid") or ("racha", e["uid"])
                if clave in usados or (vuelta == 1 and clase in clases) or (
                        clase == "racha" and "racha" in clases):
                    continue
                usados.add(clave)
                clases.add(clase)
                salida.append((peso, e))
                if len(salida) >= cuantas:
                    return salida
        return salida


if __name__ == "__main__":
    from recomendador import Recomendador
    m = Muro(Recomendador())
    for e in m.con_cabeceras()[:60]:
        if e["tipo"] == "dia":
            print(f"\n== {e['texto']}")
        else:
            print(" ", m.frase(e) + (f"  ({e['comentario']})" if e.get("comentario") else ""))
    print("\nJugosas:")
    for peso, e in m.jugosas():
        print(" ", peso, m.frase(e), "|", e.get("comentario") or "")
