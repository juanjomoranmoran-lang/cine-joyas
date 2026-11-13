"""
Cine Joyas: ventana de escritorio, versión 0.2 (con la ficha de cada película).

Uso:  python ventana.py
"""
import flet as ft

from recomendador import Recomendador, opciones_vacias

# Paleta: fondo oscuro, crema para el texto, un dorado apagado para los acentos
FONDO = "#121110"
TARJETA = "#1d1b19"
LINEA = "#3a3530"
TEXTO = "#ece4d4"
SUAVE = "#9a917f"
DORADO = "#c9a45c"
SERIF = "Georgia"

SECCIONES = [
    ("Películas", {}),
    ("Joyas", {"joyas": True}),
    ("Clásicos", {"antes_de": 1970}),
    ("Documentales", {"documentales": True}),
    ("Series", {"series": True}),
    ("Volver a ver", {"volver": True}),
    ("Almas gemelas", {"almas": True}),
]


def nota_es(valor):
    return f"{valor:.1f}".replace(".", ",")


def miles(n):
    return f"{n:,}".replace(",", ".")


def main(page: ft.Page):
    page.title = "Cine Joyas"
    page.bgcolor = FONDO
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0
    try:
        page.window.width = 1150
        page.window.height = 900
    except Exception:
        pass

    estado = {"rec": None, "seccion": "Películas"}
    lista = ft.ListView(expand=True, spacing=14, padding=ft.Padding(24, 8, 24, 24))
    subtitulo = ft.Text("", color=SUAVE, size=13, italic=True)
    botones = ft.Row(wrap=True, spacing=6)

    # ---------- piezas pequeñas ----------

    def poster(url, ancho=110, alto=165):
        hueco = ft.Container(width=ancho, height=alto, bgcolor="#2a2724", border_radius=6,
                             alignment=ft.Alignment(0, 0),
                             content=ft.Text("sin póster", color=SUAVE, size=11))
        if not url:
            return hueco
        return ft.Image(src=url, width=ancho, height=alto, fit=ft.BoxFit.COVER,
                        border_radius=6, error_content=hueco)

    def etiqueta(texto, color=TEXTO):
        return ft.Container(
            content=ft.Text(texto, size=12, color=color),
            padding=ft.Padding(10, 4, 10, 4), border_radius=12,
            border=ft.Border.all(1, LINEA))

    def apartado(titulo, contenido):
        return ft.Column([
            ft.Text(titulo, font_family=SERIF, size=18, color=DORADO),
            contenido,
        ], spacing=8)

    def dato(nombre, valor):
        if not valor:
            return None
        return ft.Text(spans=[
            ft.TextSpan(f"{nombre}: ", ft.TextStyle(color=SUAVE)),
            ft.TextSpan(str(valor), ft.TextStyle(color=TEXTO)),
        ], size=13)

    def botones_marca(pid, marca_actual):
        fila = ft.Row(spacing=4)
        if marca_actual:
            texto = "Marcada como vista" if marca_actual == "vista" else "Marcada como «no me interesa»"
            fila.controls.append(ft.Text(texto, color=SUAVE, italic=True, size=13))
            return fila

        def marcar(marca):
            estado["rec"].marcar(pid, marca)
            texto = "Marcada como vista" if marca == "vista" else "Marcada como «no me interesa»"
            fila.controls = [ft.Text(texto, color=SUAVE, italic=True, size=13)]
            page.update()

        fila.controls = [
            ft.TextButton("Ya la he visto", style=ft.ButtonStyle(color=DORADO),
                          on_click=lambda e: marcar("vista")),
            ft.TextButton("No me interesa", style=ft.ButtonStyle(color=SUAVE),
                          on_click=lambda e: marcar("descartar")),
        ]
        return fila

    # ---------- tarjetas de las listas ----------

    def tarjeta(r, texto_motivo, con_marcas=True):
        datos = " · ".join(str(x) for x in (r.get("anio"), r.get("pais"), r.get("nota_txt")) if x)
        columna = [
            ft.Text(r["titulo"], font_family=SERIF, size=20, weight=ft.FontWeight.BOLD,
                    color=TEXTO),
            ft.Text(datos, color=DORADO, size=13),
            ft.Text(texto_motivo, color=SUAVE, size=13, italic=True),
        ]
        if r.get("sinopsis"):
            columna.append(ft.Text(r["sinopsis"], color=TEXTO, size=12, max_lines=3,
                                   overflow=ft.TextOverflow.ELLIPSIS))
        if r.get("plataformas"):
            columna.append(ft.Text("Ver en: " + ", ".join(r["plataformas"][:3]),
                                   color=SUAVE, size=12))

        caja = ft.Container(bgcolor=TARJETA, border_radius=10, padding=14,
                            on_click=lambda e: abrir_ficha(r["id"]), ink=True)

        if con_marcas:
            def marcar(marca):
                estado["rec"].marcar(r["id"], marca)
                lista.controls.remove(caja)
                page.update()
            columna.append(ft.Row([
                ft.TextButton("Ya la he visto", style=ft.ButtonStyle(color=DORADO),
                              on_click=lambda e: marcar("vista")),
                ft.TextButton("No me interesa", style=ft.ButtonStyle(color=SUAVE),
                              on_click=lambda e: marcar("descartar")),
            ], spacing=4))

        caja.content = ft.Row([poster(r.get("poster")),
                               ft.Column(columna, spacing=6, expand=True)],
                              vertical_alignment=ft.CrossAxisAlignment.START, spacing=16)
        return caja

    # ---------- la ficha de una película ----------

    def abrir_ficha(pid):
        f = estado["rec"].ficha(pid)
        lista.controls.clear()
        subtitulo.value = ""

        cabecera = [
            ft.Text(f["titulo"], font_family=SERIF, size=30, weight=ft.FontWeight.BOLD,
                    color=TEXTO),
        ]
        if f["titulo_original"] and f["titulo_original"] != f["titulo"]:
            cabecera.append(ft.Text(f["titulo_original"], italic=True, color=SUAVE, size=14))
        linea = " · ".join(x for x in (
            str(f["anio"]) if f["anio"] else None, f["pais"],
            f"{f['duracion']} min" if f["duracion"] else None,
            f["tipo"] if f["tipo"] and f["tipo"] != "Película" else None) if x)
        cabecera.append(ft.Text(linea, color=DORADO, size=14))

        notas = []
        if f["nota_fa"]:
            notas.append(f"FilmAffinity {nota_es(f['nota_fa'])}"
                         + (f" ({miles(f['votos_fa'])} votos)" if f["votos_fa"] else ""))
        if f["nota_tmdb"]:
            notas.append(f"TMDb {nota_es(f['nota_tmdb'])}")
        if notas:
            cabecera.append(ft.Text(" · ".join(notas), color=TEXTO, size=14))

        if f["tu_nota"] is not None:
            tuya = f"Tu nota: {f['tu_nota']}"
            if f["tu_fecha"]:
                tuya += f" (votada en {f['tu_fecha'][:4]})"
            for anterior, fecha_ant, nueva, fecha_nueva in f["historial"]:
                tuya += f" · antes le diste un {anterior}"
            cabecera.append(ft.Text(tuya, color=DORADO, size=15, weight=ft.FontWeight.BOLD))
        else:
            cabecera.append(botones_marca(pid, f["marca"]))

        for d in (dato("Dirección", f["directores"]), dato("Guion", f["guion"]),
                  dato("Música", f["musica"]), dato("Fotografía", f["fotografia"]),
                  dato("Reparto", f["reparto"])):
            if d:
                cabecera.append(d)
        cabecera.append(ft.TextButton("Abrir en FilmAffinity", url=f["url"],
                                      style=ft.ButtonStyle(color=DORADO)))

        bloques = [
            ft.TextButton(f"Volver a {estado['seccion']}", icon=ft.Icons.ARROW_BACK,
                          style=ft.ButtonStyle(color=SUAVE),
                          on_click=lambda e: mostrar(estado["seccion"])),
            ft.Row([poster(f["poster"], 220, 330),
                    ft.Column(cabecera, spacing=6, expand=True)],
                   vertical_alignment=ft.CrossAxisAlignment.START, spacing=24),
        ]

        if f["sinopsis"]:
            bloques.append(apartado("Sinopsis", ft.Text(f["sinopsis"], color=TEXTO, size=14)))

        if f["almas"]:
            bloques.append(apartado(
                f"Tus almas gemelas ({len(f['almas'])})",
                ft.Row([etiqueta(f"{a['nombre']} · {a['nota']}") for a in f["almas"]],
                       wrap=True, spacing=6, run_spacing=6)))
        else:
            bloques.append(apartado("Tus almas gemelas", ft.Text(
                "Ninguna la tiene entre sus favoritas.", color=SUAVE, italic=True, size=13)))

        etiquetas = ([etiqueta(g, DORADO) for g in f["generos"]]
                     + [etiqueta(t) for t in f["temas"]]
                     + [etiqueta(g, DORADO) for g in f["grupos"]])
        if etiquetas:
            bloques.append(apartado("Géneros, temas y corrientes",
                                    ft.Row(etiquetas, wrap=True, spacing=6, run_spacing=6)))
        if f["palabras"]:
            bloques.append(apartado("Palabras clave", ft.Text(
                " · ".join(f["palabras"]), color=SUAVE, size=13, italic=True)))

        if f["donde"]:
            bloques.append(apartado("Dónde verla", ft.Column([
                dato(modalidad, ", ".join(plataformas))
                for modalidad, plataformas in f["donde"].items()], spacing=4)))

        if f["parecidas"]:
            tiras = []
            for p in f["parecidas"]:
                tiras.append(ft.Container(
                    width=120, on_click=lambda e, s=p["id"]: abrir_ficha(s), ink=True,
                    border_radius=6,
                    content=ft.Column([
                        poster(p["poster"], 120, 180),
                        ft.Text(p["titulo"], size=12, color=TEXTO, max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text("vista" if p["vista"] else "", size=11, color=SUAVE,
                                italic=True),
                    ], spacing=4)))
            bloques.append(apartado("Si te gusta, prueba también",
                                    ft.Row(tiras, spacing=12, scroll=ft.ScrollMode.AUTO)))

        lista.controls.append(ft.Container(
            content=ft.Column(bloques, spacing=22), padding=ft.Padding(0, 0, 0, 30)))
        page.update()

    # ---------- secciones ----------

    def mostrar(nombre):
        estado["seccion"] = nombre
        pintar_botones()
        lista.controls.clear()
        rec = estado["rec"]
        op = opciones_vacias()
        op.update(dict(SECCIONES)[nombre])

        if op["almas"]:
            subtitulo.value = "De más a menos afín, según cómo puntúas lo que ellas adoran"
            for a in rec.lista_almas():
                if a["afinidad"] is None:
                    detalle = f"solo {a['comunes']} favoritas en común; aún no sé cuánto os parecéis"
                else:
                    detalle = (f"de sus favoritas has visto {a['comunes']} "
                               f"y les das de media un {nota_es(a['tu_media'])}")
                lista.controls.append(ft.Container(
                    bgcolor=TARJETA, border_radius=10, padding=14,
                    content=ft.Column([
                        ft.Text(a["nombre"], font_family=SERIF, size=18, color=TEXTO),
                        ft.Text(detalle, color=SUAVE, size=13, italic=True),
                    ], spacing=4)))
        elif op["volver"]:
            subtitulo.value = "Reencuentros y segundas oportunidades"
            for v in rec.volver_a_ver(10):
                lista.controls.append(tarjeta(v, v["motivo"], con_marcas=False))
        else:
            subtitulo.value = f"Tu nota media: {nota_es(rec.media)}"
            for r in rec.recomendar(op):
                lista.controls.append(tarjeta(r, " · ".join(r["razones"])))
        page.update()

    def pintar_botones():
        botones.controls.clear()
        for nombre, _ in SECCIONES:
            activo = nombre == estado["seccion"]
            botones.controls.append(ft.TextButton(
                nombre,
                style=ft.ButtonStyle(color=DORADO if activo else SUAVE),
                on_click=lambda e, n=nombre: mostrar(n)))

    # ---------- arranque ----------

    cabecera = ft.Container(
        padding=ft.Padding(24, 20, 24, 4),
        content=ft.Column([
            ft.Text("Cine Joyas", font_family=SERIF, size=34, color=TEXTO,
                    weight=ft.FontWeight.BOLD),
            botones,
            subtitulo,
        ], spacing=6))

    cargando = ft.Container(
        expand=True, alignment=ft.Alignment(0, 0),
        content=ft.Column([ft.ProgressRing(color=DORADO),
                           ft.Text("Preparando tus recomendaciones...", color=SUAVE)],
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                          alignment=ft.MainAxisAlignment.CENTER))
    pintar_botones()
    page.add(ft.Column([cabecera, cargando], expand=True, spacing=0))

    def cargar():
        estado["rec"] = Recomendador()
        page.controls[0].controls[1] = lista
        mostrar("Películas")

    page.run_thread(cargar)


if __name__ == "__main__":
    ft.run(main)
