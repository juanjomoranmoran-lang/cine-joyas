"""
Mide de una sola vez los límites de FilmAffinity y escribe un informe con conclusiones.

Uso:  python medir_limites.py

Hace, en este orden y sin intervención:
  D. Tamaño de página: prueba unas pocas vistas y parámetros de tu lista de votos.
  A. Ritmo rápido (una petición cada 6 s) hasta el primer freno.
  B. Recuperación: una petición cada 5 min hasta que vuelva a dejar pasar.
  C. Ritmo lento (una cada 20 s) durante 2 horas como máximo, o hasta el primer freno.
  B2. Si C frena, vuelve a medir la recuperación.

Reglas: para siempre al primer freno, y cada petición es útil: descarga páginas de tus
corrientes, fichas de tus películas y, si hiciera falta, las listas completas de tus almas
gemelas; todo se guarda comprimido en cache/ para aprovecharlo después.
Todo se anota en mediciones.csv y el resumen final en informe_limites.txt.
Puede tardar varias horas: lánzalo y déjalo trabajar (mejor de noche).
Mientras funciona, que nada más use FilmAffinity (ni otros scripts ni el navegador).
"""
import csv
import gzip
import hashlib
import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from descargar_votos import CABECERAS, RUTA_BD, URL as URL_VOTOS
from descargar_corrientes import CORRIENTES, direccion

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
REGISTRO = Path("mediciones.csv")
CACHE = Path("cache")
INFORME = Path("informe_limites.txt")

ESCALA = 1   # factor de las esperas (solo se cambia para probar el script contra un servidor falso)

PAUSA_A = 6            # segundos entre peticiones en el ritmo rápido
PAUSA_C = 20           # segundos entre peticiones en el ritmo lento
MAX_A_MIN = 180        # el experimento A dura como mucho 3 horas
MAX_C_MIN = 120        # el C, 2 horas
SONDEO_MIN = 5         # en la recuperación, una petición cada 5 minutos
MAX_RECUP_MIN = 8 * 60 # y como mucho 8 horas
MARGEN_MIN = 15        # tras recuperarse, 15 minutos más de descanso antes del C


def dormir(segundos):
    time.sleep(segundos * ESCALA)


# ---------------------------------------------------------------------------
# Registro y caché
# ---------------------------------------------------------------------------

def anotar(experimento, url, codigo, tamano, segundos, peliculas="", nota=""):
    nuevo = not REGISTRO.exists()
    with REGISTRO.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        if nuevo:
            w.writerow(["hora", "experimento", "url", "codigo", "bytes", "segundos",
                        "peliculas", "nota"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), experimento, url, codigo,
                    tamano, f"{segundos:.2f}", peliculas, nota])


def guardar_cache(url, html):
    CACHE.mkdir(exist_ok=True)
    nombre = hashlib.sha1(url.encode()).hexdigest()[:16] + ".html.gz"
    with gzip.open(CACHE / nombre, "wt", encoding="utf-8") as f:
        f.write(f"<!-- {url} -->\n{html}")


def contar_peliculas(soup):
    return len({e["data-movie-id"] for e in soup.select("[data-movie-id]")})


def total_paginas(soup):
    paginas = [int(a.get_text()) for a in soup.select(".pager-bs a.page-link")
               if a.get_text().strip().isdigit()]
    return max(paginas, default=1)


# ---------------------------------------------------------------------------
# Peticiones útiles: páginas de corrientes y, después, fichas de tus películas
# ---------------------------------------------------------------------------

class PaginasUtiles:
    """Va dando, sin repetir, la siguiente página que nos interesa descargar."""

    def __init__(self):
        self.corrientes = list(CORRIENTES)
        self.actual = None          # (nombre, tipo, fa_id, pagina, total)
        self.fichas = self._fichas_pendientes()
        self.listas = self._listas_almas()      # (descripción, user_id, página, total)

    def _fichas_pendientes(self):
        try:
            bd = sqlite3.connect(RUTA_BD)
            filas = bd.execute("""
                SELECT v.pelicula_id FROM votos v
                WHERE v.usuario_id = ?
                  AND v.pelicula_id NOT IN (SELECT pelicula_id FROM fichas)
                ORDER BY v.nota DESC, v.fecha DESC
            """, (MI_USUARIO,)).fetchall()
            bd.close()
            return [p for (p,) in filas]
        except sqlite3.Error:
            return []

    def _listas_almas(self):
        try:
            bd = sqlite3.connect(RUTA_BD)
            ids = [u for (u,) in bd.execute("SELECT usuario_id FROM almas")]
            bd.close()
            return ids
        except sqlite3.Error:
            return []

    def siguiente(self):
        """Devuelve (descripción, url, params) o None si no queda nada."""
        if self.actual and self.actual[3] < self.actual[4]:
            nombre, tipo, fa_id, pagina, total = self.actual
            self.actual = (nombre, tipo, fa_id, pagina + 1, total)
            url, params = direccion(tipo, fa_id, pagina + 1)
            return f"{nombre} p{pagina + 1}/{total}", url, params
        if self.corrientes:
            tipo, fa_id, nombre = self.corrientes.pop(0)
            self.actual = (nombre, tipo, fa_id, 1, None)   # el total se sabe al leer la p1
            url, params = direccion(tipo, fa_id, 1)
            return f"{nombre} p1", url, params
        self.actual = None
        if self.fichas:
            pid = self.fichas.pop(0)
            return f"ficha {pid}", f"https://www.filmaffinity.com/es/film{pid}.html", None
        # Por último, las listas completas de tus almas gemelas (también las notas bajas)
        if getattr(self, "lista_actual", None) and self.lista_actual[1] < self.lista_actual[2]:
            uid, pagina, total = self.lista_actual
            self.lista_actual = (uid, pagina + 1, total)
            return (f"alma {uid} p{pagina + 1}/{total}", URL_VOTOS,
                    {"user_id": uid, "p": pagina + 1, "orderby": "rating", "chv": "list"})
        if self.listas:
            uid = self.listas.pop(0)
            self.lista_actual = (uid, 1, None)
            return (f"alma {uid} p1", URL_VOTOS,
                    {"user_id": uid, "p": 1, "orderby": "rating", "chv": "list"})
        return None

    def leida(self, soup):
        """Tras leer la primera página de una corriente, apunta cuántas tiene."""
        if self.actual and self.actual[4] is None:
            nombre, tipo, fa_id, pagina, _ = self.actual
            self.actual = (nombre, tipo, fa_id, pagina, total_paginas(soup))
        elif getattr(self, "lista_actual", None) and self.lista_actual[2] is None:
            uid, pagina, _ = self.lista_actual
            self.lista_actual = (uid, pagina, total_paginas(soup))


def nueva_sesion():
    sesion = requests.Session()
    sesion.headers.update(CABECERAS)
    return sesion


def pedir(sesion, url, params=None):
    inicio = time.time()
    try:
        r = sesion.get(url, params=params, timeout=30)
        return r, time.time() - inicio
    except requests.RequestException as e:
        return e, time.time() - inicio


# ---------------------------------------------------------------------------
# Experimentos
# ---------------------------------------------------------------------------

def experimento_pagina(sesion):
    """D. Cuántas películas trae cada vista o parámetro de tu lista de votos."""
    print("\n=== D. Tamaño de página ===")
    variantes = [
        ("lista normal", {"chv": "list"}),
        ("vista de pósters", {"chv": "posters"}),
        ("parámetro items=100", {"chv": "list", "items": 100}),
        ("parámetro limit=200", {"chv": "list", "limit": 200}),
        ("parámetro num=100", {"chv": "list", "num": 100}),
    ]
    resultados = {}
    for nombre, extra in variantes:
        params = {"user_id": MI_USUARIO, "p": 1, "orderby": "rating-date", **extra}
        r, seg = pedir(sesion, URL_VOTOS, params)
        if isinstance(r, Exception) or r.status_code != 200:
            codigo = getattr(r, "status_code", "error")
            anotar("D", URL_VOTOS, codigo, 0, seg, nota=nombre)
            print(f"  {nombre}: código {codigo}. Paro este experimento.")
            resultados[nombre] = None
            return resultados, codigo
        soup = BeautifulSoup(r.text, "html.parser")
        pelis = contar_peliculas(soup)
        anotar("D", r.url, 200, len(r.content), seg, pelis, nombre)
        resultados[nombre] = {"peliculas": pelis, "kb": len(r.content) // 1024,
                              "segundos": round(seg, 2)}
        print(f"  {nombre}: {pelis} películas, {len(r.content) // 1024} KB, {seg:.1f} s")
        dormir(10)
    return resultados, 200


def experimento_ritmo(sesion, paginas, etiqueta, pausa, minutos_max):
    """A y C. Peticiones útiles a ritmo fijo hasta el primer freno o el tiempo máximo."""
    print(f"\n=== {etiqueta}. Una petición cada {pausa} s (máximo {minutos_max} min) ===")
    inicio = time.time()
    n, errores, tiempos = 0, 0, []
    while True:
        minutos = (time.time() - inicio) / 60 / ESCALA
        if minutos > minutos_max:
            print(f"  Tiempo máximo alcanzado sin freno: {n} peticiones.")
            return {"frenado": False, "peticiones": n, "minutos": round(minutos, 1),
                    "errores_red": errores, "tiempo_medio": media(tiempos)}
        siguiente = paginas.siguiente()
        if siguiente is None:
            print(f"  No quedan páginas útiles: {n} peticiones sin freno.")
            return {"frenado": False, "peticiones": n, "minutos": round(minutos, 1),
                    "errores_red": errores, "tiempo_medio": media(tiempos), "agotado": True}
        descripcion, url, params = siguiente
        r, seg = pedir(sesion, url, params)
        if isinstance(r, Exception):
            errores += 1
            anotar(etiqueta, url, "error", 0, seg, nota=type(r).__name__)
            print(f"  fallo de red ({type(r).__name__}); espero 60 s")
            dormir(60)
            continue
        n += 1
        tiempos.append(seg)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paginas.leida(soup)
            pelis = contar_peliculas(soup)
            guardar_cache(r.url, r.text)
            anotar(etiqueta, r.url, 200, len(r.content), seg, pelis, descripcion)
            if n % 10 == 0 or n <= 3:
                print(f"  [{n}] {descripcion}: {pelis} películas, {seg:.1f} s "
                      f"({minutos:.0f} min)")
        else:
            anotar(etiqueta, r.url, r.status_code, len(r.content), seg,
                   nota=f"freno tras {n} peticiones y {minutos:.1f} min")
            print(f"  FRENO: código {r.status_code} tras {n} peticiones "
                  f"y {minutos:.1f} minutos.")
            return {"frenado": True, "codigo": r.status_code, "peticiones": n,
                    "minutos": round(minutos, 1), "errores_red": errores,
                    "tiempo_medio": media(tiempos[:-1])}
        dormir(pausa)


def experimento_recuperacion(sesion, etiqueta):
    """B. Una petición cada pocos minutos hasta que vuelva a dejar pasar."""
    print(f"\n=== {etiqueta}. Recuperación: una petición cada {SONDEO_MIN} min ===")
    inicio = time.time()
    params = {"user_id": MI_USUARIO, "p": 1, "orderby": "rating-date", "chv": "list"}
    sondeos = 0
    while True:
        dormir(SONDEO_MIN * 60)
        minutos = (time.time() - inicio) / 60 / ESCALA
        r, seg = pedir(sesion, URL_VOTOS, params)
        sondeos += 1
        codigo = r.status_code if hasattr(r, "status_code") else "error"
        anotar(etiqueta, URL_VOTOS, codigo, len(getattr(r, "content", b"")), seg,
               nota=f"{minutos:.0f} min tras el freno")
        print(f"  {datetime.now():%H:%M} -> {codigo} ({minutos:.0f} min tras el freno)")
        if codigo == 200:
            return {"recuperado": True, "minutos": round(minutos), "sondeos": sondeos}
        if minutos > MAX_RECUP_MIN:
            return {"recuperado": False, "minutos": round(minutos), "sondeos": sondeos}


def media(valores):
    return round(sum(valores) / len(valores), 2) if valores else None


# ---------------------------------------------------------------------------
# Conclusiones
# ---------------------------------------------------------------------------

def conclusiones(res):
    lineas = []
    d, a, b, c = res.get("D"), res.get("A"), res.get("B"), res.get("C")

    if d:
        validas = {k: v for k, v in d.items() if v}
        normal = validas.get("lista normal", {}).get("peliculas")
        mejor = max(validas.items(), key=lambda kv: kv[1]["peliculas"], default=None)
        if mejor and normal and mejor[1]["peliculas"] > normal:
            lineas.append(f"- Tamaño de página: «{mejor[0]}» trae {mejor[1]['peliculas']} "
                          f"películas frente a {normal} de la lista normal. "
                          f"Conviene usarla: cada petición rinde más.")
        elif normal:
            lineas.append(f"- Tamaño de página: ninguna variante mejora las {normal} "
                          f"películas por página de la lista normal.")

    if a and a.get("frenado"):
        por_hora = a["peticiones"] / max(a["minutos"], 0.1) * 60
        lineas.append(f"- Ritmo rápido ({PAUSA_A} s): frena tras {a['peticiones']} peticiones "
                      f"en {a['minutos']} min (a unas {por_hora:.0f} por hora).")
    elif a:
        lineas.append(f"- Ritmo rápido ({PAUSA_A} s): {a['peticiones']} peticiones en "
                      f"{a['minutos']} min sin freno.")

    if b and b.get("recuperado"):
        lineas.append(f"- El freno dura entre {max(b['minutos'] - SONDEO_MIN, 0)} y "
                      f"{b['minutos']} minutos.")
    elif b:
        lineas.append(f"- Tras {b['minutos']} minutos seguía frenado.")

    if c:
        ritmo_c = c["peticiones"] / max(c["minutos"], 0.1) * 60
        if not c.get("frenado"):
            lineas.append(f"- Ritmo lento ({PAUSA_C} s): {c['peticiones']} peticiones en "
                          f"{c['minutos']} min SIN freno (unas {ritmo_c:.0f} por hora).")
            if a and a.get("frenado") and c["peticiones"] > a["peticiones"] * 1.5:
                lineas.append("  => El límite depende sobre todo del RITMO: yendo despacio "
                              "se pueden hacer muchas más peticiones seguidas.")
                lineas.append(f"  => Propuesta: ritmo sostenido de una cada {PAUSA_C} s "
                              f"(unas {ritmo_c * 0.9:.0f} por hora con margen), sin "
                              f"descansos largos.")
        else:
            lineas.append(f"- Ritmo lento ({PAUSA_C} s): frena tras {c['peticiones']} "
                          f"peticiones en {c['minutos']} min.")
            if a and a.get("frenado"):
                parecido = abs(c["peticiones"] - a["peticiones"]) <= 0.3 * a["peticiones"]
                if parecido:
                    ventana = c["minutos"]
                    lineas.append(f"  => El límite parece por CANTIDAD: unas "
                                  f"{min(a['peticiones'], c['peticiones'])} peticiones por "
                                  f"ventana, vaya rápido o despacio.")
                    lineas.append(f"  => Propuesta: tandas de "
                                  f"{int(min(a['peticiones'], c['peticiones']) * 0.8)} "
                                  f"peticiones y luego un descanso de la duración del freno.")
                else:
                    lineas.append("  => Ir despacio ayuda, pero no evita el freno: el límite "
                                  "combina ritmo y cantidad.")
                    lineas.append(f"  => Propuesta: tandas de {int(c['peticiones'] * 0.8)} "
                                  f"peticiones a ritmo lento y descanso entre tandas.")
    if not lineas:
        lineas.append("- No hay datos suficientes para sacar conclusiones.")
    return lineas


def escribir_informe(res):
    lineas = [f"Informe de límites de FilmAffinity - {datetime.now():%Y-%m-%d %H:%M}", ""]
    lineas += ["Conclusiones:"] + conclusiones(res) + ["", "Datos completos:",
                                                        json.dumps(res, indent=2,
                                                                   ensure_ascii=False)]
    INFORME.write_text("\n".join(lineas), encoding="utf-8")
    print("\n" + "\n".join(lineas[:2] + ["Conclusiones:"] + conclusiones(res)))
    print(f"\nInforme guardado en {INFORME} y cada petición en {REGISTRO}.")


def main():
    resultados = {"inicio": datetime.now().isoformat(timespec="seconds")}
    sesion = nueva_sesion()
    paginas = PaginasUtiles()

    try:
        resultados["D"], codigo = experimento_pagina(sesion)
        if codigo != 200:
            print("\nFilmAffinity ya está frenando antes de empezar. "
                  "Espera unas horas y vuelve a lanzarlo.")
            return

        resultados["A"] = experimento_ritmo(sesion, paginas, "A", PAUSA_A, MAX_A_MIN)
        if resultados["A"].get("frenado"):
            resultados["B"] = experimento_recuperacion(sesion, "B")
            if not resultados["B"]["recuperado"]:
                return
            print(f"\nDescanso de {MARGEN_MIN} min antes del ritmo lento...")
            dormir(MARGEN_MIN * 60)

        sesion = nueva_sesion()
        resultados["C"] = experimento_ritmo(sesion, paginas, "C", PAUSA_C, MAX_C_MIN)
        if resultados["C"].get("frenado"):
            resultados["B2"] = experimento_recuperacion(sesion, "B2")
    except KeyboardInterrupt:
        print("\nInterrumpido. Escribo el informe con lo medido hasta ahora.")
    finally:
        resultados["fin"] = datetime.now().isoformat(timespec="seconds")
        escribir_informe(resultados)


if __name__ == "__main__":
    main()
