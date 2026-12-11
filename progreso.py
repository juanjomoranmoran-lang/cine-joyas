"""
Cine Joyas: traduce lo que va escribiendo el gestor de descargas a un progreso que se
pueda enseñar bonito: en qué paso está, un título («Sincronizando tus 2.050 votos»),
un detalle («650 de 2.050 · quedan unos 12 min») y la fracción hecha.

No depende de la interfaz, así que se puede probar sin abrir la ventana.
"""
import re
import time

# Pasos de la primera descarga, en orden (los usa la pantalla «Preparando...»)
PASOS = [
    ("votos", "Tus votos"),
    ("almas", "Lo que más adoran tus almas gemelas"),
    ("tmdb", "Pósters, géneros y repartos (TMDb y Wikidata)"),
    ("listo", "Tus recomendaciones"),
]


def miles(n):
    return f"{n:,}".replace(",", ".")


def duracion(segundos):
    minutos = round(segundos / 60)
    if minutos < 1:
        return "menos de un minuto"
    if minutos < 60:
        return f"{minutos} min"
    horas, resto = divmod(minutos, 60)
    return f"{horas} h {resto:02d} min"


# Las listas de cada alma, como las anuncia el gestor (LISTAS_ALMA)
LISTAS = {"Películas": 0, "Series": 1, "Documentales": 2}

class Progreso:
    def __init__(self, n_almas=0, total_votos=None, reloj=time.time):
        self.n_almas = n_almas
        self.total_votos = total_votos
        self.reloj = reloj
        self.completo = ""        # el texto completo de la última línea importante
        self.paso = None          # votos, almas, novedades, corrientes, fichas, tmdb, listo
        self.titulo = "Conectando con FilmAffinity..."
        self.detalle = ""
        self.fraccion = None      # None = en marcha, sin cifras
        self.alma = 0
        self.nombre_alma = ""
        self.vuelta = 1
        self.lista = 0            # dentro de cada alma: 0 películas, 1 series, 2 documentales
        self.hechos = set()       # pasos de PASOS ya terminados
        self._inicio = None
        self._paginas = None
        self._ultima = None       # hora de la última página leída
        self._intervalos = []     # segundos entre páginas (el ritmo real)
        self._esperas = []        # lo que dice el gestor: «(espero N s)»
        self._restantes = None    # peticiones que faltan en el paso actual
        self.rafaga = None        # (peticiones, segundos) si el gestor va en ráfagas
        self._horas = []          # cuándo se leyó cada página (para las ráfagas)
        self.siguiente = None     # modo continuo: hora de la próxima revisión

    def olvidar_ritmo(self):
        """Tras leer de golpe lo que el gestor ya había escrito (al abrir la ventana con el
        gestor en marcha), esas líneas no dicen nada del ritmo: se descartan sus horas."""
        self._ultima = None
        self._intervalos.clear()
        self._horas.clear()

    # ----- cuánto queda -----

    def _empieza(self, paso):
        if self.paso in ("votos", "almas") and paso != self.paso:
            self.hechos.add(self.paso)
        if paso == "listo":
            self.hechos.update({"votos", "almas", "tmdb"})
        self.paso = paso
        self._inicio = self.reloj()
        self.fraccion = None
        self._restantes = None

    def intervalo(self):
        """Segundos por petición: la mediana de las últimas páginas; si aún no hay
        bastantes, lo que dijo el gestor que iba a esperar."""
        for lista in (self._intervalos, self._esperas):
            ultimos = sorted(lista[-7:])
            if len(ultimos) >= 2 or (ultimos and lista is self._esperas):
                return ultimos[len(ultimos) // 2]
        return None

    def queda(self):
        """Lo que falta del paso actual: peticiones pendientes por el ritmo real.
        "" si aún no se puede calcular con un mínimo de fiabilidad."""
        intervalo = self.intervalo()
        if not intervalo or self._restantes is None:
            return ""
        if self._restantes <= 0:
            return "casi listo"
        segundos = self._restantes * intervalo
        if self.rafaga:
            # En ráfagas: cada bloque completo de peticiones ocupa una ventana entera
            maximo, ventana = self.rafaga
            ahora = self.reloj()
            en_ventana = [h for h in self._horas if h > ahora - ventana]
            libres = max(0, maximo - len(en_ventana))
            if self._restantes <= libres:
                segundos = self._restantes * intervalo
            else:
                # Lo que cabe en esta ventana, la pausa hasta que se libere y el resto
                segundos = max(libres * intervalo,
                               (en_ventana[0] + ventana - ahora) if en_ventana else 0)
                bloques, resto = divmod(self._restantes - libres, maximo)
                segundos += bloques * ventana + resto * intervalo
        return "quedan unos " + duracion(segundos)

    def _con_queda(self, texto):
        q = self.queda()
        return f"{texto} · {q}" if q else texto

    # ----- lectura de líneas -----

    def linea(self, texto):
        """Lee una línea del gestor. Devuelve True si ha cambiado algo que enseñar."""
        t = texto.strip()
        if not t:
            return False

        if t.startswith("1. "):
            self._empieza("votos")
            self.titulo = ("Sincronizando tus " + miles(self.total_votos) + " votos"
                           if self.total_votos else "Sincronizando tus votos")
            self.detalle = "Leyendo tus votaciones de FilmAffinity..."
            return True
        m = re.match(r"Total: ([\d.]+) votos", t)
        if m and self.paso == "votos":
            self.total_votos = int(m.group(1).replace(".", ""))
            self.titulo = f"Sincronizando tus {miles(self.total_votos)} votos"
            return True
        m = re.match(r"La lista tiene (\d+) páginas", t)
        if m:
            self._paginas = int(m.group(1))
            return False
        m = re.match(r"\(espero (\d+) s\)", t)
        if m:
            segundos = int(m.group(1))
            if self.rafaga and segundos > 60:
                # Pausa entre ráfagas: no es el ritmo normal, no cuenta para la mediana
                self.detalle = f"{self.detalle.split(' · ')[0]} · pausa breve, sigo en " \
                               f"{duracion(segundos)}"
                self._ultima = None
                return True
            self._esperas.append(segundos)
            return False
        m = re.match(r"Arranque rápido: hasta (\d+) peticiones cada (\d+) min", t)
        if m:
            self.rafaga = (int(m.group(1)), int(m.group(2)) * 60)
            return False
        m = re.match(r"P[áa]gina (\d+)/(\d+): (\d+) votos", t)
        if m:
            pagina, paginas, votos = (int(x) for x in m.groups())
            ahora = self.reloj()
            self._horas.append(ahora)
            if self._ultima is not None:
                self._intervalos.append(ahora - self._ultima)
            self._ultima = ahora
            if self.paso == "votos":
                total = self.total_votos or paginas * 50
                hechos = min(total, (pagina - 1) * 50 + votos)
                self.fraccion = min(1.0, hechos / total) if total else None
                self._restantes = paginas - pagina
                self.detalle = self._con_queda(f"{miles(hechos)} de {miles(total)}")
            elif self.paso == "almas" and self.n_almas:
                # Dentro de cada alma, las páginas cuentan como una fracción de su parte
                # (en las dos vueltas, 3 listas por alma: películas, series y documentales)
                parte = (self.lista + (min(1.0, pagina / paginas) if paginas else 0)) / 3
                self.fraccion = min(1.0, (self.alma - 1 + parte) / self.n_almas)
                self._restantes = ((self.n_almas - self.alma) * 3 + (2 - self.lista)
                                   + (paginas - pagina))
                self.detalle = self._con_queda(
                    f"{self.nombre_alma} · {self.alma} de {self.n_almas}")
            else:
                self.fraccion = min(1.0, pagina / paginas) if paginas else None
                self.detalle = f"Página {pagina} de {paginas}"
            return True

        m = re.match(r"3\. (Lo que más adora|Resto de favoritas de) (.+?)(?: \(.*\))?$", t)
        if m:
            vuelta = 1 if m.group(1) == "Lo que más adora" else 2
            if self.paso != "almas" or vuelta != self.vuelta:
                self._empieza("almas")
                self.alma = 0
                self.vuelta = vuelta
            self.alma += 1
            self.lista = 0
            self.nombre_alma = m.group(2)
            self._restantes = (self.n_almas - self.alma + 1) * 3
            self.titulo = ("Lo que más adoran tus almas gemelas" if vuelta == 1
                           else "El resto de favoritas de tus almas gemelas")
            if self.n_almas:
                self.fraccion = min(1.0, (self.alma - 1) / self.n_almas)
                self.detalle = self._con_queda(
                    f"{self.nombre_alma} · {self.alma} de {self.n_almas}")
            else:
                self.detalle = self.nombre_alma
            return True
        if self.paso == "almas" and t in LISTAS:
            self.lista = LISTAS[t]
            return False
        m = re.match(r"2\. Novedades de (.+)", t)
        if m:
            if self.paso != "novedades":
                self._empieza("novedades")
            self.titulo = "Novedades de tus almas gemelas"
            self.detalle = m.group(1)
            return True
        m = re.match(r"4\. Corriente:\s*(.*)", t)
        if m:
            self._empieza("corrientes")
            self.titulo = "Corrientes de cine"
            self.detalle = m.group(1) or "..."
            return True
        m = re.match(r"5\. Fichas de tus películas \((\d+) pendientes\)", t)
        if m:
            self._empieza("fichas")
            self.titulo = f"Fichas de tus {miles(int(m.group(1)))} películas"
            self.detalle = "Empezando por las que mejor has votado"
            return True
        m = re.match(r"(\d+)/(\d+) fichas", t)
        if m:
            hechas, total = int(m.group(1)), int(m.group(2))
            self.fraccion = hechas / total if total else None
            self._restantes = total - hechas
            self._intervalos.clear()          # aquí no hay una línea por petición
            self.detalle = self._con_queda(f"{miles(hechas)} de {miles(total)}")
            return True

        if re.match(r"(Correspondencias|Completando con TMDb|Créditos|Sagas|Secuelas|Estrenos recientes)", t):
            if self.paso != "tmdb":
                self._empieza("tmdb")
            self.titulo = "Completando con TMDb y Wikidata"
            self.detalle = t.rstrip(".")
            return True
        m = re.fullmatch(r"(\d+)/(\d+)", t)
        if m and self.paso == "tmdb":
            hechas, total = int(m.group(1)), int(m.group(2))
            self.fraccion = hechas / total if total else None
            self.detalle = self._con_queda(f"Películas: {miles(hechas)} de {miles(total)}")
            return True

        if t.startswith("Primeras recomendaciones listas"):
            self._empieza("listo")
            self.titulo = "¡Tus recomendaciones están listas!"
            self.detalle = "Sigo con el resto en segundo plano"
            self.fraccion = 1.0
            return True
        if t.startswith(("FilmAffinity ha frenado", "Hubo un freno")):
            # Pausa obligada: texto corto con la hora a la que se sigue
            self.paso = "pausa"
            self.titulo = "FilmAffinity ha pedido una pausa"
            self.completo = t
            m = re.search(r"hasta las (\d{1,2}:\d{2}) del (\d{2})/(\d{2})", t)
            if m:
                ahora = self.reloj()
                fecha = f"{m.group(2)}/{m.group(3)}"
                if fecha == time.strftime("%d/%m", time.localtime(ahora)):
                    dia = "hoy"
                elif fecha == time.strftime("%d/%m", time.localtime(ahora + 86400)):
                    dia = "mañana"
                else:
                    dia = f"el {int(m.group(2))}/{int(m.group(3))}"
                self.detalle = f"Sigo {dia} a las {m.group(1)}. Lo descargado está a salvo."
            else:
                m = re.search(r"código (\d+)", t)
                self.detalle = ("Paro unas horas para no molestar"
                                + (f" (código {m.group(1)})" if m else "") + ".")
            self.fraccion = 0
            return True
        m = re.match(r"Pasada terminada a las (\d{1,2}:\d{2})\.?(?: Siguiente revisión a las "
                     r"(\d{1,2}:\d{2}))?", t)
        if m:
            self.paso = "al_dia"
            self.siguiente = m.group(2)
            self.titulo = "Todo al día"
            self.detalle = (f"Revisado a las {m.group(1)}"
                            + (f" · próxima revisión a las {m.group(2)}" if m.group(2) else ""))
            self.fraccion = 1.0
            return True
        if t.startswith("Parado."):
            self.paso = "parado"
            self.titulo = "Sincronización detenida"
            self.detalle = "Seguirá por donde iba la próxima vez."
            return True
        if t.startswith("Empiezo a "):
            self.titulo = "Sincronizando con FilmAffinity"
            self.detalle = "A ritmo tranquilo, como lo haría una persona"
            return True
        return False

    def porcentaje(self):
        return f"{round(self.fraccion * 100)} %" if self.fraccion is not None else ""
