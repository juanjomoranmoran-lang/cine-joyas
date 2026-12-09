"""
Cine Joyas: ventana de escritorio, versión 0.13 (bienvenida para cualquier usuario y ajustes).
Estilo claro de ficha clásica: barra azul, paneles blancos, enlaces en azul y cajas de nota.

Uso:  python ventana.py
"""
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import flet as ft

import config
import jellyfin
import nube

from recomendador import Recomendador, opciones_vacias, nota_corta

# ---------- paleta ----------
FONDO = "#eceef1"        # fondo general
PANEL = "#ffffff"        # paneles y tarjetas
BARRA = "#1f3d66"        # barra superior
PESTANAS = "#dfe5ec"     # barra de secciones
TEXTO = "#222222"
GRIS = "#6b6b6b"
ETIQUETA = "#555555"     # nombres de los campos de la ficha
AZUL = "#1f5aa6"         # enlaces
AZUL_OSCURO = "#0b2a55"  # enlaces al pasar el ratón
JELLYFIN = "#7b4fb0"     # morado de Jellyfin
LINEA = "#d9dde2"
CAJA_MEDIA = "#2f6aa8"   # caja de la nota media
CAJA_TUYA = "#d2561d"    # caja de tu nota
FUENTE = "Segoe UI"

SECCIONES = [
    ("Películas", {}),
    ("Joyas", {"joyas": True}),
    ("Clásicos", {"antes_de": 1970}),
    ("Documentales", {"documentales": True}),
    ("Series", {"series": True}),
    ("Volver a ver", {"volver": True}),
    ("Mi Jellyfin", {"jellyfin": True}),
    ("Almas gemelas", {"almas": True}),
    ("Por votar en FA", {"pendientes": True}),
]
# Secciones donde se puede filtrar por década y país
FILTRABLES = {"Películas", "Joyas", "Clásicos", "Documentales", "Series", "Mi Jellyfin"}
CARPETA = Path(__file__).resolve().parent


def nota_es(valor):
    return f"{valor:.1f}".replace(".", ",")


def miles(n):
    return f"{n:,}".replace(",", ".")


def main(page: ft.Page):
    page.title = "Cine Joyas"
    page.bgcolor = FONDO
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(font_family=FUENTE)
    page.padding = 0
    try:
        page.window.width = 1150
        page.window.height = 900
    except Exception:
        pass

    estado = {"rec": None, "seccion": "Películas", "pila": [], "actual": None,
              "nota_activa": None, "escribiendo": False,
              "modo": "cargando",          # bienvenida, primera (descarga) o normal
              "oyentes": []}               # quienes quieren ver las líneas del gestor
    lista = ft.ListView(expand=True, spacing=12, padding=ft.Padding(20, 12, 20, 24))
    subtitulo = ft.Text("", color=GRIS, size=13, italic=True)

    # ---------- navegación ----------

    def ir(funcion, *args):
        estado["nota_activa"] = None
        if estado["actual"]:
            estado["pila"].append(estado["actual"])
        estado["actual"] = (funcion, args)
        funcion(*args)

    def volver(e=None):
        estado["nota_activa"] = None
        if estado["pila"]:
            estado["actual"] = estado["pila"].pop()
            funcion, args = estado["actual"]
            funcion(*args)
        elif estado["modo"] != "normal":
            estado["actual"] = None
            pantalla_inicial()
        else:
            mostrar(estado["seccion"])

    def boton_volver():
        texto = ("Volver" if estado["pila"] or estado["modo"] != "normal"
                 else f"Volver a {estado['seccion']}")
        return ft.TextButton(texto, icon=ft.Icons.ARROW_BACK,
                             style=ft.ButtonStyle(color=AZUL), on_click=volver)

    def pintar_vista(controles):
        barra_filtros.visible = False          # los filtros son de las listas, no de las vistas
        lista.controls.clear()
        lista.controls.append(ft.Column(controles, spacing=12,
                                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH))
        subtitulo.value = ""
        page.update()
        try:
            page.run_task(lista.scroll_to, offset=0)
        except Exception:
            pass

    # ---------- piezas ----------

    def poster(url, ancho=90, alto=135, borde=None):
        hueco = ft.Container(width=ancho, height=alto, bgcolor="#d7dbe0",
                             alignment=ft.Alignment(0, 0),
                             content=ft.Text("sin póster", color=GRIS, size=11)
                             if ancho >= 80 else None)
        imagen = hueco if not url else ft.Image(
            src=url, width=ancho, height=alto, fit=ft.BoxFit.COVER, error_content=hueco)
        if borde:
            return ft.Container(content=imagen, border=ft.Border.all(3, borde))
        return imagen

    def caja_nota(valor, pie=None, color=CAJA_MEDIA, grande=False):
        """Recuadro con la nota, al estilo de las fichas clásicas."""
        lado = 86 if grande else 62
        texto = nota_es(valor) if isinstance(valor, float) else (str(valor) if valor else "--")
        contenido = [ft.Container(
            width=lado, height=lado * 0.85, bgcolor=color, border_radius=4,
            alignment=ft.Alignment(0, 0),
            content=ft.Text(texto, color="#ffffff", size=30 if grande else 22,
                            weight=ft.FontWeight.BOLD))]
        if pie:
            contenido.append(ft.Text(pie, size=11, color=GRIS, text_align=ft.TextAlign.CENTER,
                                     width=lado + 30))
        return ft.Column(contenido, spacing=3,
                         horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    def enlace(texto, al_pulsar=None, url=None, tamano=13, negrita=False):
        """Enlace azul que se oscurece y se subraya al pasar el ratón, como en FA."""
        if url:
            return ft.TextButton(texto, url=url, style=ft.ButtonStyle(
                color={ft.ControlState.HOVERED: AZUL_OSCURO, ft.ControlState.DEFAULT: AZUL},
                overlay_color="#00000000",
                text_style={ft.ControlState.HOVERED: ft.TextStyle(
                                decoration=ft.TextDecoration.UNDERLINE),
                            ft.ControlState.DEFAULT: ft.TextStyle()},
                padding=ft.Padding(0, 0, 0, 0)))
        etiqueta = ft.Text(texto, color=AZUL, size=tamano,
                           weight=ft.FontWeight.BOLD if negrita else None)

        def encima(si):
            etiqueta.color = AZUL_OSCURO if si else AZUL
            etiqueta.style = ft.TextStyle(
                decoration=ft.TextDecoration.UNDERLINE if si else ft.TextDecoration.NONE,
                decoration_color=AZUL_OSCURO)
            etiqueta.update()

        return ft.GestureDetector(content=etiqueta, on_tap=al_pulsar,
                                  mouse_cursor=ft.MouseCursor.CLICK,
                                  on_enter=lambda e: encima(True),
                                  on_exit=lambda e: encima(False))

    def panel(contenido, titulo=None):
        """Panel blanco; con título, lleva una barra gris arriba, como las fichas clásicas."""
        partes = []
        if titulo:
            partes.append(ft.Container(
                bgcolor=PESTANAS, padding=ft.Padding(14, 8, 14, 8),
                content=ft.Text(titulo, size=15, weight=ft.FontWeight.BOLD, color=TEXTO)))
        partes.append(ft.Container(content=contenido, padding=14))
        return ft.Container(bgcolor=PANEL, border=ft.Border.all(1, LINEA),
                            content=ft.Column(partes, spacing=0,
                                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH))

    def campo(nombre, valor):
        """Una fila de la ficha técnica: nombre a la izquierda, valor a la derecha."""
        if not valor:
            return None
        contenido = valor if isinstance(valor, ft.Control) else ft.Text(
            str(valor), size=13, color=TEXTO)
        return ft.Row([
            ft.Text(nombre, width=130, size=13, weight=ft.FontWeight.BOLD, color=ETIQUETA,
                    text_align=ft.TextAlign.RIGHT),
            ft.Container(content=contenido, expand=True),
        ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START)

    def botones_marca(pid, marca_actual):
        fila = ft.Row(spacing=12)

        def texto_marca(marca):
            return "Marcada como vista" if marca == "vista" else "Marcada como «no me interesa»"

        if marca_actual:
            fila.controls.append(ft.Text(texto_marca(marca_actual), color=GRIS, italic=True,
                                         size=12))
            return fila

        def marcar(marca):
            estado["rec"].marcar(pid, marca)
            fila.controls = [ft.Text(texto_marca(marca), color=GRIS, italic=True, size=12)]
            page.update()

        fila.controls = [enlace("Ya la he visto", lambda e: marcar("vista")),
                         enlace("No me interesa", lambda e: marcar("descartar"))]
        return fila

    # ---------- tarjetas y filas ----------

    def tarjeta(r, texto_motivo, con_marcas=True):
        datos = " · ".join(str(x) for x in (r.get("anio"), r.get("pais")) if x)
        columna = [
            ft.Text(r["titulo"], size=17, weight=ft.FontWeight.BOLD, color=AZUL),
            ft.Text(datos, color=GRIS, size=13),
        ]
        if r.get("directores"):
            directores = r["directores"]
            if isinstance(directores, list):
                directores = ", ".join(directores)
            columna.append(ft.Text(directores, color=TEXTO, size=13))
        if texto_motivo:
            columna.append(ft.Text(texto_motivo, color=GRIS, size=12, italic=True))
        if r.get("sinopsis"):
            columna.append(ft.Text(r["sinopsis"], color=TEXTO, size=12, max_lines=2,
                                   overflow=ft.TextOverflow.ELLIPSIS))
        if r.get("plataformas"):
            columna.append(ft.Text("Ver en: " + ", ".join(r["plataformas"][:3]),
                                   color=GRIS, size=12))
        if r.get("jellyfin"):
            columna.append(boton_jellyfin(r["jellyfin"]))

        caja = ft.Container(bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=12,
                            ink=True, on_click=lambda e: ir(abrir_ficha, r["id"]))

        if con_marcas:
            def marcar(marca):
                estado["rec"].marcar(r["id"], marca)
                lista.controls.remove(caja)
                page.update()
            columna.append(ft.Row([enlace("Ya la he visto", lambda e: marcar("vista")),
                                   enlace("No me interesa", lambda e: marcar("descartar"))],
                                  spacing=14))

        derecha = []
        if r.get("nota_fa"):
            derecha.append(caja_nota(r["nota_fa"],
                                     f"{miles(r['votos_fa'])} votos" if r.get("votos_fa") else None))
        caja.content = ft.Row([poster(r.get("poster")),
                               ft.Column(columna, spacing=4, expand=True)] + derecha,
                              vertical_alignment=ft.CrossAxisAlignment.START, spacing=14)
        return caja

    def boton_jellyfin(jf_id):
        """Etiqueta morada «La tienes en Jellyfin» que la abre en tu servidor."""
        return ft.Container(
            content=ft.Row([ft.Icon(ft.Icons.PLAY_CIRCLE_FILL, color="#ffffff", size=16),
                            ft.Text("La tienes en Jellyfin", color="#ffffff", size=12,
                                    weight=ft.FontWeight.BOLD)], spacing=5, tight=True),
            bgcolor=JELLYFIN, border_radius=4, padding=ft.Padding(8, 3, 10, 3),
            url=jellyfin.enlace(jf_id), tooltip="Abrir en tu Jellyfin")

    def fila(r, derecha=None):
        """Fila compacta: póster pequeño, título y datos; al pulsar abre la ficha."""
        detalle = " · ".join(str(x) for x in (r.get("anio"), r.get("pais"), r.get("directores"))
                             if x)
        if derecha is None and r.get("tu_nota") is not None:
            derecha = caja_nota(nota_corta(r["tu_nota"]), "tu nota", CAJA_TUYA)
        elif isinstance(derecha, str):
            derecha = ft.Text(derecha, color=TEXTO, size=13, weight=ft.FontWeight.BOLD)
        return ft.Container(
            bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=8, ink=True,
            on_click=lambda e, pid=r["id"]: ir(abrir_ficha, pid),
            content=ft.Row([
                poster(r.get("poster"), 46, 69),
                ft.Column([
                    ft.Text(r["titulo"], size=15, weight=ft.FontWeight.BOLD, color=AZUL),
                    ft.Text(detalle, color=GRIS, size=12),
                ], spacing=2, expand=True),
                derecha or ft.Text(""),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def tira(peliculas):
        """Fila horizontal de pósters pulsables (sagas, relaciones, parecidas)."""
        piezas = []
        for p in peliculas:
            piezas.append(ft.Container(
                width=110, ink=bool(p.get("id")),
                on_click=(lambda e, s=p["id"]: ir(abrir_ficha, s)) if p.get("id") else None,
                content=ft.Column([
                    poster(p.get("poster"), 110, 165, CAJA_TUYA if p.get("actual") else None),
                    ft.Text(p["titulo"], size=12, color=AZUL, weight=ft.FontWeight.BOLD,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(p.get("pie", ""), size=11, color=GRIS),
                ], spacing=3)))
        return ft.Row(piezas, spacing=12, scroll=ft.ScrollMode.AUTO)

    def pie_de(p, primero=None):
        partes = [x for x in (primero, str(p["anio"]) if p.get("anio") else None) if x]
        if p.get("tu_nota") is not None:
            partes.append(f"tu nota {nota_corta(p['tu_nota'])}")
        elif p.get("vista"):
            partes.append("vista")
        return " · ".join(partes)

    # ---------- votar ----------

    def bloque_voto(pid, f):
        """Tu nota en la ficha: se ve, se cambia y se vota con medios puntos."""
        caja = ft.Column(spacing=6)

        def refrescar():
            try:
                caja.update()
            except Exception:
                pass      # aún no está en pantalla

        def pintar(editando=False):
            v = estado["rec"].estado_voto(pid)
            estado["nota_activa"] = None
            controles = []
            if v["nota"] is not None and not editando:
                pie = "tu nota"
                if v["local"] and v["en_fa"] is not None and v["en_fa"] != v["nota"]:
                    pie += f" (en FA: {v['en_fa']})"
                elif f["tu_fecha"] and not v["local"]:
                    pie += f" ({f['tu_fecha'][:4]})"
                controles.append(caja_nota(nota_corta(v["nota"]), pie, CAJA_TUYA, grande=True))
                if v["pendiente_fa"]:
                    controles.append(ft.Text(f"Falta votarla en FilmAffinity: un {v['para_fa']}",
                                             size=12, color=CAJA_TUYA,
                                             weight=ft.FontWeight.BOLD))
                    controles.append(enlace("Votar en FilmAffinity", url=f["url"]))
                acciones = [enlace("Cambiar mi nota", lambda e: pintar(True))]
                if v["local"]:
                    acciones.append(enlace("Borrar", lambda e: borrar()))
                controles.append(ft.Row(acciones, spacing=14))
            else:
                inicial = v["nota"] if v["nota"] is not None else 7
                cifra = ft.Text(nota_corta(inicial), size=30, weight=ft.FontWeight.BOLD,
                                color=CAJA_TUYA)

                def mover(e):
                    cifra.value = nota_corta(round(e.control.value * 2) / 2)
                    cifra.update()

                def con_teclado(paso):
                    # Flechas izquierda/derecha: medio punto menos o más
                    nuevo = min(10, max(1, round(deslizador.value * 2) / 2 + paso))
                    deslizador.value = nuevo
                    cifra.value = nota_corta(nuevo)
                    deslizador.update()
                    cifra.update()

                deslizador = ft.Slider(min=1, max=10, divisions=18, value=inicial, width=220,
                                       active_color=CAJA_TUYA, on_change=mover)

                def guardar(e=None):
                    estado["rec"].votar(pid, round(deslizador.value * 2) / 2)
                    pintar()

                estado["nota_activa"] = {"mover": con_teclado, "guardar": guardar}

                botones_fila = [ft.Button("Guardar nota", on_click=guardar,
                                          style=ft.ButtonStyle(bgcolor=CAJA_TUYA,
                                                               color="#ffffff"))]
                if editando:
                    botones_fila.append(enlace("Cancelar", lambda e: pintar()))
                controles += [ft.Text("Tu nota", size=13, color=ETIQUETA,
                                      weight=ft.FontWeight.BOLD),
                              cifra, deslizador,
                              ft.Text("Teclado: flechas izquierda/derecha (con Mayús, de 1 en 1) e Intro para guardar",
                                      size=11, color=GRIS, italic=True),
                              ft.Row(botones_fila, spacing=14,
                                     vertical_alignment=ft.CrossAxisAlignment.CENTER)]
                if v["nota"] is None:
                    controles.append(botones_marca(pid, f["marca"]))
            caja.controls = controles
            refrescar()

        def borrar():
            estado["rec"].borrar_voto(pid)
            pintar()

        pintar()
        return caja

    # ---------- ficha de una película ----------

    def abrir_ficha(pid):
        rec = estado["rec"]
        f = rec.ficha(pid)

        # Columna izquierda: póster, notas y enlaces
        izquierda = [poster(f["poster"], 220, 330)]
        notas = []
        if f["nota_fa"]:
            notas.append(caja_nota(f["nota_fa"],
                                   f"{miles(f['votos_fa'])} votos" if f["votos_fa"] else None,
                                   grande=True))
        if notas:
            izquierda.append(ft.Row(notas, spacing=10))
        izquierda.append(bloque_voto(pid, f))
        if f["historial"]:
            antes = ", ".join(str(h[0]) for h in f["historial"])
            izquierda.append(ft.Text(f"Antes le diste: {antes}", size=12, color=GRIS))
        if f["nota_tmdb"]:
            izquierda.append(ft.Text(f"TMDb: {nota_es(f['nota_tmdb'])}", size=12, color=GRIS))
        if f.get("jellyfin"):
            izquierda.append(boton_jellyfin(f["jellyfin"]))
        izquierda.append(enlace("Abrir en FilmAffinity", url=f["url"]))

        # Columna derecha: ficha técnica
        def enlaces_etiquetas():
            piezas = []
            todas = f["generos"] + f["temas"] + f["grupos"]
            for i, et in enumerate(todas):
                if i:
                    piezas.append(ft.Text("|", color=GRIS, size=13))
                piezas.append(enlace(et["nombre"],
                                     lambda e, i=et["id"], n=et["nombre"]: ir(abrir_etiqueta, i, n)))
            return ft.Row(piezas, wrap=True, spacing=6, run_spacing=4) if piezas else None

        def enlaces_almas():
            if not f["almas"]:
                return None
            piezas = []
            for i, a in enumerate(f["almas"]):
                if i:
                    piezas.append(ft.Text("·", color=GRIS, size=13))
                piezas.append(enlace(f"{a['nombre']} ({a['nota']})",
                                     lambda e, u=a["id"]: ir(abrir_alma, u)))
            return ft.Row(piezas, wrap=True, spacing=6, run_spacing=4)

        def enlaces_lista(elementos, al_pulsar, maximo=None):
            piezas = []
            for i, el in enumerate(elementos[:maximo]):
                if i:
                    piezas.append(ft.Text(",", color=GRIS, size=13))
                piezas.append(enlace(el["nombre"], lambda e, x=el["id"]: al_pulsar(x)))
            return ft.Row(piezas, wrap=True, spacing=4, run_spacing=4) if piezas else None

        def personas(rol, texto_fa=None, maximo=None):
            lista = f["personas"].get(rol)
            if lista:
                return enlaces_lista(lista, lambda x: ir(abrir_persona, x), maximo)
            return texto_fa

        duracion = f"{f['duracion']} min." if f["duracion"] else None
        campos = [c for c in (
            campo("Título original", f["titulo_original"]),
            campo("Año", f["anio"]),
            campo("Duración", duracion),
            campo("País", f["pais"]),
            campo("Dirección", personas("Dirección", f["directores"])),
            campo("Guion", personas("Guion", f["guion"])),
            campo("Obra original", personas("Obra original")),
            campo("Música", personas("Música", f["musica"])),
            campo("Fotografía", personas("Fotografía", f["fotografia"])),
            campo("Montaje", personas("Montaje")),
            campo("Reparto", personas("Reparto", f["reparto"])),
            campo("Productora", enlaces_lista(f["productoras"],
                                               lambda x: ir(abrir_productora, x), 4)),
            campo("Género", enlaces_etiquetas()),
            campo("Almas gemelas", enlaces_almas()),
            campo("Sinopsis", f["sinopsis"]),
        ) if c]

        principal = panel(ft.Column([
            ft.Text(f["titulo"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Row([ft.Column(izquierda, spacing=10, width=230),
                    ft.Column(campos, spacing=10, expand=True)],
                   vertical_alignment=ft.CrossAxisAlignment.START, spacing=20),
        ], spacing=14))

        bloques = [ft.Row([boton_volver()]), principal]

        if f["saga"]:
            partes = [{**p, "pie": pie_de(p)} for p in f["saga"]["partes"]]
            bloques.append(panel(tira(partes), f["saga"]["nombre"]))

        for grupo in f["relaciones"]:
            partes = [{**p, "pie": pie_de(p, p.get("relacion"))} for p in grupo["peliculas"]]
            bloques.append(panel(tira(partes), grupo["nombre"]))

        if f["donde"]:
            bloques.append(panel(ft.Column(
                [campo(modalidad, ", ".join(plataformas))
                 for modalidad, plataformas in f["donde"].items()], spacing=6),
                "Dónde verla"))

        if f["palabras"]:
            bloques.append(panel(ft.Text(" · ".join(f["palabras"]), color=GRIS, size=13),
                                 "Palabras clave"))

        if f["parecidas"]:
            bloques.append(panel(tira([{**p, "pie": "vista" if p["vista"] else ""}
                                       for p in f["parecidas"]]),
                                 "Si te gusta, prueba también"))

        pintar_vista(bloques)

    # ---------- página de un alma gemela ----------

    def abrir_alma(uid):
        a = estado["rec"].pagina_alma(uid)
        if a["afinidad"] is not None:
            linea = (f"De sus {a['favoritas']} favoritas has visto {a['comunes']}, "
                     f"y les das de media un {nota_es(a['tu_media'])}")
        else:
            linea = f"De sus {a['favoritas']} favoritas has visto {a['comunes']}"
        controles = [ft.Row([boton_volver()]), panel(ft.Column([
            ft.Text(a["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Text(linea, color=GRIS, size=14),
            enlace("Ver sus votaciones en FilmAffinity", url=a["url"]),
        ], spacing=6))]

        if a["recomendadas"]:
            controles.append(ft.Text("Sus favoritas que no has visto, ordenadas para ti",
                                     size=17, weight=ft.FontWeight.BOLD, color=TEXTO))
            for r in a["recomendadas"]:
                otras = [x for x in r["razones"]
                         if not x.startswith(a["nombre"]) and "almas gemelas le dan" not in x]
                controles.append(tarjeta(r, " · ".join([f"Le da un {r['su_nota']}"] + otras)))
        if a["coincidencias"]:
            controles.append(ft.Text("En lo que coincidís", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r, f"Tú {r['tu_nota']} · {r['su_nota']}")
                          for r in a["coincidencias"]]
        if a["discrepancias"]:
            controles.append(ft.Text("En lo que no coincidís", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r, f"Tú {r['tu_nota']} · {r['su_nota']}")
                          for r in a["discrepancias"]]
        pintar_vista(controles)

    # ---------- página de un género, tema o corriente ----------

    def abrir_etiqueta(eid, nombre):
        g = estado["rec"].pagina_etiqueta(eid, nombre)
        linea = f"Conozco {g['total']} películas · has visto {len(g['vistas'])}"
        if g["tu_media"] is not None:
            linea += f" · tu nota media: {nota_es(g['tu_media'])}"
        cabecera = [ft.Text(g["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                    ft.Text(linea, color=GRIS, size=14)]
        if g["url"]:
            cabecera.append(enlace("Ver la lista completa en FilmAffinity", url=g["url"]))
        controles = [ft.Row([boton_volver()]), panel(ft.Column(cabecera, spacing=6))]
        if g["recomendadas"]:
            controles.append(ft.Text("Lo que te falta, ordenado para ti", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [tarjeta(r, " · ".join(r["razones"])) for r in g["recomendadas"]]
        if g["vistas"]:
            controles.append(ft.Text("Las que has visto", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r) for r in g["vistas"]]
        pintar_vista(controles)

    # ---------- páginas de persona y de productora ----------

    def vista_lista(cabecera, pagina):
        controles = [ft.Row([boton_volver()]), panel(cabecera)]
        if pagina["recomendadas"]:
            controles.append(ft.Text("Lo que te falta, ordenado para ti", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [tarjeta(r, " · ".join(r["razones"])) for r in pagina["recomendadas"]]
        if pagina["vistas"]:
            controles.append(ft.Text("Las que has visto", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r) for r in pagina["vistas"]]
        pintar_vista(controles)

    def resumen(pagina):
        linea = f"Conozco {pagina['total']} títulos · has visto {len(pagina['vistas'])}"
        if pagina["tu_media"] is not None:
            linea += f" · tu nota media: {nota_es(pagina['tu_media'])}"
        return linea

    def abrir_persona(persona):
        pagina = estado["rec"].pagina_persona(persona)
        roles = " · ".join(f"{rol} ({n})" for rol, n in pagina["roles"])
        datos = ft.Column([
            ft.Text(pagina["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Text(roles, color=TEXTO, size=14),
            ft.Text(resumen(pagina), color=GRIS, size=14),
            enlace("Ver su ficha completa en TMDb", url=pagina["url"]),
        ], spacing=6, expand=True)
        cabecera = ft.Row([poster(pagina["foto"], 120, 180), datos], spacing=20,
                          vertical_alignment=ft.CrossAxisAlignment.START)
        vista_lista(cabecera, pagina)

    def abrir_productora(productora):
        pagina = estado["rec"].pagina_productora(productora)
        lineas = [ft.Text(pagina["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO)]
        if pagina["pais"]:
            lineas.append(ft.Text(f"Productora · {pagina['pais']}", color=TEXTO, size=14))
        lineas += [ft.Text(resumen(pagina), color=GRIS, size=14),
                   enlace("Ver en TMDb", url=pagina["url"])]
        vista_lista(ft.Column(lineas, spacing=6), pagina)

    # ---------- Google Drive ----------

    def abrir_drive():
        cuerpo = ft.Column(spacing=12)
        aviso = ft.Text("", size=13, color=TEXTO)
        barra_progreso = ft.ProgressBar(width=360, color=AZUL, bgcolor=LINEA, visible=False)
        datos_copia = ft.Text("", size=13, color=GRIS)
        ocupado = {"si": False}

        def boton(texto, icono, al_pulsar, color=AZUL):
            return ft.Button(texto, icon=icono, on_click=lambda e: al_pulsar(),
                             style=ft.ButtonStyle(bgcolor=color, color="#ffffff"))

        def progreso(texto, fraccion=None):
            aviso.value = texto
            barra_progreso.visible = True
            barra_progreso.value = fraccion
            try:
                aviso.update()
                barra_progreso.update()
            except Exception:
                pass

        def trabajo(funcion, fin):
            """Ejecuta una tarea de Drive sin bloquear la ventana."""
            if ocupado["si"]:
                return
            ocupado["si"] = True

            def tarea():
                try:
                    resultado = funcion()
                    texto = fin(resultado)
                except nube.ErrorNube as error:
                    texto = str(error)
                except Exception as error:
                    texto = f"No se pudo: {error.__class__.__name__}. ¿Hay conexión a internet?"
                ocupado["si"] = False
                pintar(texto)
            page.run_thread(tarea)

        def conectar():
            progreso("Abriendo el navegador...")
            trabajo(nube.conectar,
                    lambda correo: f"Conectado como {correo or 'tu cuenta'}. "
                                   "Ya puedes hacer la primera copia.")

        def copia():
            progreso("Preparando la copia...", 0)
            trabajo(lambda: (nube.intercambiar_cambios(avisar=progreso),
                             nube.hacer_copia(avisar=progreso))[1],
                    lambda tamano: f"Copia guardada ({megas(tamano)}).")

        def cambios():
            progreso("Intercambiando votos...")

            def fin(nuevas):
                if nuevas:
                    recargar_sin_mover()
                return (f"Hecho: {nuevas} cambios nuevos de tus otros equipos." if nuevas
                        else "Hecho: tus votos y marcas ya estaban al día.")
            trabajo(lambda: nube.intercambiar_cambios(avisar=progreso), fin)

        def restaurar(confirmado=False):
            if estado.get("proceso"):
                pintar("Espera a que termine «Sincronizar» antes de restaurar.")
                return
            if not confirmado:
                pintar("Esto sustituye los datos de este equipo por la copia de Drive. "
                       "Tus votos y marcas no se pierden: se vuelven a mezclar después. "
                       "La base de datos actual se guarda como cine.db.antes.",
                       confirmar=True)
                return
            progreso("Bajando la copia...", 0)
            if estado["rec"]:
                estado["rec"].cerrar()

            def fin(nuevas):
                if estado["modo"] != "normal":
                    estado["pila"].clear()
                    estado["actual"] = None
                    pantalla_inicial()
                    return "Copia restaurada."
                estado["rec"] = Recomendador()
                pintar_botones()
                botones.update()
                return "Copia restaurada. Ya tienes los datos de la copia en este equipo."

            def hacer():
                try:
                    return nube.restaurar_copia(avisar=progreso)
                except Exception:
                    if estado["modo"] == "normal":
                        estado["rec"] = Recomendador()      # vuelve a abrir la que había
                    raise
            trabajo(hacer, fin)

        def desconectar():
            nube.desconectar()
            pintar("Cuenta desconectada en este equipo. Las copias siguen en tu Drive.")

        def recargar_sin_mover():
            anterior = estado["rec"]
            estado["rec"] = Recomendador()
            anterior.cerrar()
            pintar_botones()
            botones.update()

        def leer_copia():
            try:
                c = nube.info_copia()
                datos_copia.value = (
                    f"Última copia: {fecha_local(c['fecha'])}, desde «{c['dispositivo']}» "
                    f"({megas(c['tamano'])})." if c else "Todavía no hay ninguna copia en Drive.")
            except Exception:
                datos_copia.value = "No se pudo consultar la copia (¿hay conexión?)."
            try:
                datos_copia.update()
            except Exception:
                pass

        def pintar(texto="", confirmar=False):
            aviso.value = texto
            barra_progreso.visible = False
            controles = [ft.Text("Copia en Google Drive", size=26, weight=ft.FontWeight.BOLD,
                                 color=TEXTO),
                         ft.Text("Como WhatsApp: tus datos se guardan en una carpeta oculta de "
                                 "tu propio Google Drive, que solo ve esta aplicación. Sirve de "
                                 "copia de seguridad y para tener lo mismo en el ordenador y en "
                                 "el móvil.", size=14, color=TEXTO)]
            if not nube.configurada():
                controles.append(ft.Text(
                    "Falta preparar el acceso a Google: añade GOOGLE_CLIENT_ID y "
                    "GOOGLE_CLIENT_SECRET al archivo .env y vuelve a abrir la ventana.",
                    size=14, color=CAJA_TUYA, weight=ft.FontWeight.BOLD))
            elif not nube.conectada():
                controles += [
                    ft.Text("Al conectar, Google te preguntará si permites a Cine Joyas "
                            "guardar sus propios datos en tu Drive. No podrá ver ni tocar "
                            "el resto de tus archivos.", size=13, color=GRIS),
                    ft.Row([boton("Conectar con Google Drive", ft.Icons.LOGIN, conectar)])]
            else:
                datos_copia.value = "Consultando la última copia..."
                controles += [
                    ft.Text(f"Cuenta: {nube.cuenta() or 'conectada'}", size=14, color=TEXTO,
                            weight=ft.FontWeight.BOLD),
                    datos_copia,
                    ft.Text("Se hace sola: al abrir la ventana se traen los votos hechos en "
                            "otros equipos, y al terminar «Sincronizar» se sube una copia "
                            "completa.", size=13, color=GRIS),
                    ft.Row([boton("Hacer copia ahora", ft.Icons.CLOUD_UPLOAD, copia),
                            boton("Intercambiar votos", ft.Icons.SYNC_ALT, cambios)],
                           spacing=12, wrap=True)]
                if confirmar:
                    controles.append(ft.Row([
                        boton("Sí, restaurar la copia", ft.Icons.RESTORE,
                              lambda: restaurar(True), color=CAJA_TUYA),
                        enlace("Cancelar", lambda e: pintar())], spacing=14,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER))
                else:
                    controles.append(ft.Row([
                        enlace("Restaurar la copia en este equipo", lambda e: restaurar()),
                        enlace("Desconectar la cuenta", lambda e: desconectar())],
                        spacing=24))
                page.run_thread(leer_copia)
            controles += [aviso, barra_progreso]
            cuerpo.controls = controles
            try:
                cuerpo.update()
            except Exception:
                pass

        pintar()
        pintar_vista([ft.Row([boton_volver()]), panel(cuerpo)])

    def megas(n):
        return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")

    def fecha_local(texto):
        try:
            momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
            return momento.astimezone().strftime("%d/%m/%Y a las %H:%M")
        except (ValueError, AttributeError):
            return texto or "?"

    # ---------- buscador ----------

    def al_escribir(valor):
        """Espera a que dejes de teclear un momento antes de buscar."""
        estado["pulsacion"] = estado.get("pulsacion", 0) + 1
        mia = estado["pulsacion"]

        def tarea():
            time.sleep(0.35)
            if mia == estado["pulsacion"]:
                buscar(valor)
        page.run_thread(tarea)

    # ---------- filtros por década y país ----------

    estado_filtros = {"decada": None, "pais": None}

    def al_filtrar(clave, valor):
        estado_filtros[clave] = valor or None
        mostrar(estado["seccion"], vaciar_buscador=False)

    def quitar_filtros(e=None):
        estado_filtros.update(decada=None, pais=None)
        filtro_decada.value = TODAS
        filtro_pais.value = TODOS
        mostrar(estado["seccion"], vaciar_buscador=False)

    TODAS, TODOS = "todas", "todos"
    filtro_decada = ft.Dropdown(
        label="Década", width=170, dense=True, value=TODAS, text_size=13,
        bgcolor=PANEL, border_color=LINEA,
        options=[ft.DropdownOption(key=TODAS, text="Todas")],
        on_select=lambda e: al_filtrar(
            "decada", None if e.control.value == TODAS else int(e.control.value)))
    filtro_pais = ft.Dropdown(
        label="País", width=230, dense=True, value=TODOS, text_size=13,
        bgcolor=PANEL, border_color=LINEA, editable=True, enable_filter=True,
        menu_height=420, options=[ft.DropdownOption(key=TODOS, text="Todos")],
        on_select=lambda e: al_filtrar(
            "pais", None if e.control.value == TODOS else e.control.value))
    quitar = enlace("Quitar filtros", quitar_filtros)
    barra_filtros = ft.Container(
        padding=ft.Padding(20, 10, 20, 0), visible=False,
        content=ft.Row([filtro_decada, filtro_pais, quitar], spacing=14,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def rellenar_filtros(rec):
        """Las opciones salen de las películas que conozco."""
        filtro_decada.options = [ft.DropdownOption(key=TODAS, text="Todas")] + [
            ft.DropdownOption(key=str(d), text=f"Años {d % 100:02d}" if d >= 1900 else f"{d}s")
            for d in reversed(rec.decadas())]
        filtro_pais.options = [ft.DropdownOption(key=TODOS, text="Todos")] + [
            ft.DropdownOption(key=p, text=p) for p in rec.paises()]

    def filtros_activos():
        return {k: v for k, v in estado_filtros.items() if v}

    def texto_filtros():
        partes = []
        if estado_filtros["decada"]:
            partes.append(f"años {estado_filtros['decada'] % 100:02d}")
        if estado_filtros["pais"]:
            partes.append(f"de {estado_filtros['pais']}")
        return " · solo " + " y ".join(partes) if partes else ""
    botones = ft.Row(spacing=0, wrap=True)

    def refrescar_lista():
        # Solo se redibuja la lista, no la caja de texto, para no interferir al escribir
        for control in (botones, barra_filtros, subtitulo, lista):
            control.update()

    def buscar(texto):
        if estado["rec"] is None:
            return
        texto = (texto or "").strip()
        if len(texto) < 2:
            if estado.get("buscando"):
                mostrar(estado["seccion"], vaciar_buscador=False)
            return
        estado["buscando"] = True
        barra_filtros.visible = False
        estado["pila"], estado["actual"] = [], None
        resultados = estado["rec"].buscar(texto)
        personas = estado["rec"].buscar_personas(texto)
        lista.controls.clear()
        total = len(resultados) + len(personas)
        subtitulo.value = (f"{total} resultados para «{texto}»" if total
                           else f"No encuentro nada con «{texto}»")
        for p in personas:
            lista.controls.append(ft.Container(
                bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=8, ink=True,
                on_click=lambda e, x=p["id"]: ir(abrir_persona, x),
                content=ft.Row([
                    poster(p["foto"], 46, 69),
                    ft.Column([
                        ft.Text(p["nombre"], size=15, weight=ft.FontWeight.BOLD, color=AZUL),
                        ft.Text(f"{p['rol'] or 'Persona'} · {p['peliculas']} títulos en tu "
                                f"base de datos", color=GRIS, size=12),
                    ], spacing=2, expand=True),
                ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        lista.controls.extend(fila(r) for r in resultados)
        refrescar_lista()

    # ---------- secciones ----------

    def mostrar(nombre, vaciar_buscador=True, completo=False):
        estado["seccion"] = nombre
        estado["nota_activa"] = None
        estado["buscando"] = False
        estado["pila"], estado["actual"] = [], None
        if vaciar_buscador and buscador.value:
            buscador.value = ""
            buscador.update()
        pintar_botones()
        lista.controls.clear()
        rec = estado["rec"]
        op = opciones_vacias()
        op.update(dict(SECCIONES)[nombre])
        barra_filtros.visible = nombre in FILTRABLES
        quitar.visible = bool(filtros_activos())
        if nombre in FILTRABLES:
            op.update(filtros_activos())

        if op["almas"]:
            subtitulo.value = "De más a menos afín, según cómo puntúas lo que ellas adoran"
            for a in rec.lista_almas():
                if a["afinidad"] is None:
                    detalle = f"solo {a['comunes']} favoritas en común; aún no sé cuánto os parecéis"
                    derecha = ft.Text("")
                else:
                    detalle = f"de sus favoritas has visto {a['comunes']}"
                    derecha = caja_nota(a["tu_media"], "tu media", CAJA_TUYA)
                lista.controls.append(ft.Container(
                    bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=12, ink=True,
                    on_click=lambda e, u=a["id"]: ir(abrir_alma, u),
                    content=ft.Row([
                        ft.Column([
                            ft.Text(a["nombre"], size=17, weight=ft.FontWeight.BOLD, color=AZUL),
                            ft.Text(detalle, color=GRIS, size=13),
                        ], spacing=3, expand=True),
                        derecha,
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        elif op.get("pendientes"):
            pendientes = rec.votos_pendientes_fa()
            subtitulo.value = (f"{len(pendientes)} películas votadas aquí que faltan en FilmAffinity. "
                               f"Desaparecerán de esta lista en la siguiente sincronización."
                               if pendientes else "Todo al día: no tienes votos pendientes en FilmAffinity.")
            for r in pendientes:
                if r["en_fa"] is None:
                    accion = f"Vota un {r['para_fa']} en FilmAffinity"
                else:
                    accion = f"En FilmAffinity tienes un {r['en_fa']}: cámbialo a {r['para_fa']}"
                lista.controls.append(ft.Container(
                    bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=8, ink=True,
                    on_click=lambda e, pid=r["id"]: ir(abrir_ficha, pid),
                    content=ft.Row([
                        poster(r.get("poster"), 46, 69),
                        ft.Column([
                            ft.Text(r["titulo"], size=15, weight=ft.FontWeight.BOLD, color=AZUL),
                            ft.Text(accion, color=CAJA_TUYA, size=13, weight=ft.FontWeight.BOLD),
                        ], spacing=2, expand=True),
                        caja_nota(nota_corta(r["tu_nota"]), "tu nota", CAJA_TUYA),
                        ft.Button("Votar en FilmAffinity", url=r["url"],
                                  style=ft.ButtonStyle(bgcolor=CAJA_MEDIA, color="#ffffff")),
                    ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        elif op.get("jellyfin"):
            pintar_jellyfin(rec)
        elif op["volver"]:
            subtitulo.value = "Reencuentros y segundas oportunidades"
            for v in rec.volver_a_ver(10):
                lista.controls.append(tarjeta(v, v["motivo"], con_marcas=False))
        else:
            subtitulo.value = f"Tu nota media: {nota_es(rec.media)}{texto_filtros()}"
            recomendadas = rec.recomendar(op)
            for r in recomendadas:
                lista.controls.append(tarjeta(r, " · ".join(r["razones"])))
            if not recomendadas and filtros_activos():
                lista.controls.append(ft.Text(
                    "No encuentro nada que recomendarte con esos filtros. "
                    "Prueba con otra década u otro país.", color=GRIS, size=14))
        if completo:
            page.update()
        else:
            refrescar_lista()

    def titulo_bloque(texto):
        return ft.Text(texto, size=17, weight=ft.FontWeight.BOLD, color=TEXTO)

    def pintar_jellyfin(rec):
        pagina = rec.pagina_jellyfin(filtros_activos())
        if not pagina["total"]:
            subtitulo.value = ("Aún no he leído tu biblioteca. Pulsa «Actualizar biblioteca»."
                               if jellyfin.configurado() else
                               "Añade JELLYFIN_URL y JELLYFIN_CLAVE al archivo .env para conectar.")
        else:
            subtitulo.value = (f"{pagina['total']} títulos en tu Jellyfin · has visto "
                               f"{pagina['vistas']} · {pagina['por_ver']} por ver")
            if pagina["sin_ficha"]:
                subtitulo.value += f" · {pagina['sin_ficha']} sin ficha en FilmAffinity"
            subtitulo.value += texto_filtros()
        if jellyfin.configurado():
            lista.controls.append(ft.Row([enlace("Actualizar biblioteca",
                                                 lambda e: jellyfin_en_segundo_plano(True))]))
        if pagina["recomendadas"]:
            lista.controls.append(titulo_bloque("Películas para ver"))
            lista.controls += [tarjeta(r, " · ".join(r["razones"])) for r in pagina["recomendadas"]]
        if pagina["recomendadas_series"]:
            lista.controls.append(titulo_bloque("Series para ver"))
            lista.controls += [tarjeta(r, " · ".join(r["razones"]))
                               for r in pagina["recomendadas_series"]]
        if pagina["sin_votar"]:
            lista.controls.append(titulo_bloque("Vistas en Jellyfin y sin votar"))
            lista.controls += [fila(r, "¿Qué nota le das?") for r in pagina["sin_votar"]]
        if pagina["favoritas"]:
            lista.controls.append(titulo_bloque("Tus favoritas, a mano para volver a verlas"))
            lista.controls += [fila(r, caja_nota(nota_corta(r["tu_nota"]), r.get("cuando") or
                                                 "tu nota", CAJA_TUYA))
                               for r in pagina["favoritas"]]

    def pintar_botones():
        botones.controls.clear()
        pendientes = len(estado["rec"].votos_pendientes_fa()) if estado["rec"] else 0
        for nombre, _ in SECCIONES:
            activo = nombre == estado["seccion"]
            texto = nombre
            if nombre == "Mi Jellyfin" and not (jellyfin.configurado() or
                                                 (estado["rec"] and estado["rec"].jellyfin)):
                continue
            if nombre == "Por votar en FA":
                if not pendientes:
                    continue
                texto = f"{nombre} ({pendientes})"
            botones.controls.append(ft.Container(
                padding=ft.Padding(14, 10, 14, 10),
                bgcolor=PANEL if activo else None,
                on_click=lambda e, n=nombre: mostrar(n), ink=True,
                content=ft.Text(texto, size=14,
                                color=TEXTO if activo else (CAJA_TUYA if nombre == "Por votar en FA"
                                                            else AZUL),
                                weight=ft.FontWeight.BOLD if activo else None)))

    # ---------- sincronizar ----------

    sync_texto = ft.Text("", color="#cfd8e3", size=12, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS, width=330)
    sync_boton = ft.Button("Sincronizar", icon=ft.Icons.SYNC,
                           style=ft.ButtonStyle(bgcolor="#2f5d93", color="#ffffff"),
                           on_click=lambda e: sincronizar())
    drive_boton = ft.IconButton(ft.Icons.CLOUD_OUTLINED, icon_color="#ffffff",
                                tooltip="Copia en Google Drive",
                                on_click=lambda e: ir(abrir_drive))
    ajustes_boton = ft.IconButton(ft.Icons.SETTINGS_OUTLINED, icon_color="#ffffff",
                                  tooltip="Ajustes", on_click=lambda e: ir(abrir_ajustes))

    def avisar_barra(texto, fraccion=None):
        sync_texto.value = texto
        try:
            sync_texto.update()
        except Exception:
            pass

    def recargar():
        """Vuelve a leer la base de datos; si estás en una lista, la redibuja."""
        anterior = estado["rec"]
        estado["rec"] = Recomendador()
        if anterior:
            anterior.cerrar()
        if not estado["actual"] and not estado.get("buscando"):
            mostrar(estado["seccion"])
        else:
            pintar_botones()
            botones.update()

    def jellyfin_en_segundo_plano(avisar_siempre=False):
        """Relee tu biblioteca de Jellyfin (es rápido: está en tu red)."""
        if not jellyfin.configurado():
            return

        def tarea():
            try:
                r = jellyfin.sincronizar(avisar=avisar_barra)
            except jellyfin.ErrorJellyfin as error:
                avisar_barra(f"Jellyfin: {error}")
                return
            except Exception as error:
                avisar_barra(f"Jellyfin no disponible ({error.__class__.__name__}).")
                return
            rec = estado["rec"]
            antes = {(p, d["vista"]) for p, d in rec.jellyfin.items()} if rec else set()
            avisar_barra(f"Jellyfin: {r['total']} títulos, {r['emparejadas']} reconocidos.")
            if avisar_siempre or r["completadas"] or antes != jellyfin.firma():
                recargar()
                if estado["seccion"] == "Mi Jellyfin" and not estado["actual"]:
                    mostrar("Mi Jellyfin")
        page.run_thread(tarea)

    def drive_en_segundo_plano(con_copia):
        """Intercambia votos con tus otros equipos y, si toca, sube la copia completa."""
        if not (nube.configurada() and nube.conectada()):
            return
        try:
            nuevas = nube.sincronizar_todo(avisar=avisar_barra, con_copia=con_copia)
        except nube.ErrorNube as error:
            avisar_barra(f"Google Drive: {error}")
            return
        except Exception as error:      # sin red, etc.: no debe romper la ventana
            avisar_barra(f"Google Drive no disponible ({error.__class__.__name__}).")
            return
        hora = f"{datetime.now():%H:%M}"
        if con_copia:
            avisar_barra(f"Sincronizado y copia guardada en Drive a las {hora}.")
        elif nuevas:
            avisar_barra(f"{nuevas} votos o marcas nuevos de tus otros equipos.")
        else:
            avisar_barra("Votos al día con Google Drive.")
        if nuevas:
            recargar()

    def sincronizar():
        proceso = estado.get("proceso")
        if proceso:                       # está en marcha: el botón sirve para detenerlo
            proceso.terminate()
            return

        def tarea():
            entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            proceso = subprocess.Popen(
                [sys.executable, "-u", "gestor_descargas.py"], cwd=CARPETA, env=entorno,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace", **extra)
            estado["proceso"] = proceso
            sync_boton.content = "Detener"
            sync_boton.icon = ft.Icons.STOP
            sync_texto.value = "Sincronizando con FilmAffinity a ritmo tranquilo..."
            page.update()
            for linea in proceso.stdout:
                linea = linea.strip()
                if linea:
                    sync_texto.value = linea
                    sync_texto.update()
                    for oyente in list(estado["oyentes"]):
                        oyente(linea)
            codigo = proceso.wait()
            estado["proceso"] = None
            sync_boton.content = "Sincronizar"
            sync_boton.icon = ft.Icons.SYNC
            if codigo == 2:
                sync_texto.value = "Ya hay un gestor en marcha en otra ventana."
            elif codigo == 0:
                sync_texto.value = f"Sincronizado a las {datetime.now():%H:%M}."
            else:
                sync_texto.value = f"Sincronización detenida a las {datetime.now():%H:%M}."
            page.update()
            for oyente in list(estado["oyentes"]):
                oyente(None)                 # aviso de que el gestor ha terminado
            if estado["modo"] != "normal":
                if codigo == 0 and estado["modo"] == "primera":
                    entrar_normal()
                return
            # Recarga los datos; si estás en una lista, la redibuja con lo nuevo
            recargar()
            if codigo == 0:
                drive_en_segundo_plano(con_copia=True)

        page.run_thread(tarea)

    # ---------- inicio: bienvenida, primera descarga o uso normal ----------

    selector = ft.FilePicker()
    page.services.append(selector)

    def mis_votos_guardados():
        usuario = config.mi_usuario()
        if not usuario or not config.RUTA_BD.exists():
            return 0
        bd = sqlite3.connect(config.RUTA_BD, timeout=30)
        try:
            return bd.execute("SELECT COUNT(*) FROM votos WHERE usuario_id = ?",
                              (usuario,)).fetchone()[0]
        except sqlite3.OperationalError:
            return 0
        finally:
            bd.close()

    def pantalla_inicial():
        """Decide qué enseñar al abrir: bienvenida, primera descarga o las recomendaciones."""
        if not config.mi_usuario():
            estado["modo"] = "bienvenida"
            modo_reducido()
            abrir_bienvenida()
        elif config.leer("primera_descarga") == "en_curso" or not mis_votos_guardados():
            estado["modo"] = "primera"
            modo_reducido()
            abrir_primera_descarga()
        else:
            entrar_normal()

    def modo_reducido():
        """Mientras no hay datos: sin pestañas, filtros ni buscador."""
        for control in (pestanas, barra_filtros, buscador):
            control.visible = False
        sync_boton.visible = estado["modo"] != "bienvenida"   # sin usuario no hay qué sincronizar
        subtitulo.value = ""
        page.update()

    def entrar_normal():
        if config.leer("primera_descarga") == "en_curso":
            config.guardar("primera_descarga", "hecha")
        estado["modo"] = "normal"
        estado["pila"].clear()
        estado["actual"] = None
        estado["oyentes"].clear()
        if estado["rec"]:
            estado["rec"].cerrar()
        lista.controls = [cargando_texto("Preparando tus recomendaciones...")]
        page.update()
        estado["rec"] = Recomendador()
        rellenar_filtros(estado["rec"])
        pestanas.visible = buscador.visible = sync_boton.visible = True
        mostrar("Películas", completo=True)
        drive_en_segundo_plano(con_copia=False)   # trae los votos hechos en el móvil
        jellyfin_en_segundo_plano()               # por si has añadido películas

    def cargando_texto(texto):
        return ft.Container(padding=40, alignment=ft.Alignment(0, 0), content=ft.Column(
            [ft.ProgressRing(color=AZUL), ft.Text(texto, color=GRIS)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER))

    def parrafo(texto, color=TEXTO, tamano=14, negrita=False):
        return ft.Text(texto, size=tamano, color=color,
                       weight=ft.FontWeight.BOLD if negrita else None)

    def boton_azul(texto, icono, al_pulsar, color=AZUL, url=None, desactivado=False):
        return ft.Button(texto, icon=icono, url=url, disabled=desactivado,
                         on_click=(lambda e: al_pulsar()) if al_pulsar else None,
                         style=ft.ButtonStyle(
                             bgcolor={ft.ControlState.DISABLED: "#c9ced6",
                                      ft.ControlState.DEFAULT: color},
                             color={ft.ControlState.DISABLED: "#f4f5f7",
                                    ft.ControlState.DEFAULT: "#ffffff"},
                             icon_color={ft.ControlState.DISABLED: "#f4f5f7",
                                         ft.ControlState.DEFAULT: "#ffffff"}))

    async def elegir_pagina_almas():
        """El usuario elige la página de almas gemelas que guardó con Ctrl+S."""
        archivos = await selector.pick_files(
            dialog_title="Elige la página de tus almas gemelas guardada",
            allowed_extensions=["html", "htm"], with_data=True)
        if not archivos:
            return None
        archivo = archivos[0]
        try:
            datos = archivo.bytes if archivo.bytes else Path(archivo.path).read_bytes()
        except (OSError, TypeError):
            return "No he podido leer ese archivo."
        leido = config.leer_pagina_almas(datos.decode("utf-8", errors="ignore"))
        if not leido:
            return ("Esa no parece la página «Tus Almas Gemelas». Ábrela en FilmAffinity con "
                    "tu sesión iniciada y guárdala con Ctrl+S (página web completa o solo HTML).")
        return leido

    # ----- bienvenida -----

    def abrir_bienvenida():
        elegido = {"usuario": None, "nombre": None, "almas": []}
        aviso_almas = parrafo("", GRIS, 13)
        campo_usuario = ft.TextField(
            label="O tu número de usuario (o el enlace de tus votaciones)",
            dense=True, width=560, text_size=13, bgcolor=PANEL, border_color=LINEA,
            on_change=lambda e: usuario_escrito(e.control.value))
        campo_tmdb = ft.TextField(
            label="Clave de TMDb (API Read Access Token)", dense=True, width=520,
            text_size=13, password=True, can_reveal_password=True, bgcolor=PANEL,
            border_color=LINEA, value=config.leer_env().get("TMDB_TOKEN", ""))
        empezar = boton_azul("Empezar", ft.Icons.PLAY_ARROW, lambda: comenzar(),
                             color=CAJA_TUYA, desactivado=True)
        aviso_final = parrafo("", CAJA_TUYA, 13)

        def actualizar():
            empezar.disabled = not elegido["usuario"]
            for control in (aviso_almas, empezar):
                control.update()

        def usuario_escrito(texto):
            if elegido["almas"]:
                return                      # manda la página de almas, que ya trae el usuario
            elegido["usuario"] = config.usuario_de_texto(texto)
            aviso_almas.value = (f"Usuario {elegido['usuario']}. Podrás añadir tus almas gemelas "
                                 "más tarde, en Ajustes." if elegido["usuario"] else "")
            actualizar()

        async def cargar_almas(e):
            leido = await elegir_pagina_almas()
            if leido is None:
                return
            if isinstance(leido, str):
                aviso_almas.value = leido
                aviso_almas.color = CAJA_TUYA
            else:
                elegido["usuario"], elegido["nombre"], elegido["almas"] = leido
                aviso_almas.value = (f"Hola, {elegido['nombre'] or elegido['usuario']}: "
                                     f"{len(elegido['almas'])} almas gemelas encontradas.")
                aviso_almas.color = AZUL
            actualizar()

        def comenzar():
            if not elegido["usuario"]:
                return
            config.preparar_tablas()
            config.guardar("usuario_fa", elegido["usuario"])
            if elegido["nombre"]:
                config.guardar("nombre_fa", elegido["nombre"])
            if elegido["almas"]:
                config.guardar_almas(elegido["almas"])
            if campo_tmdb.value.strip():
                config.guardar_env(TMDB_TOKEN=campo_tmdb.value.strip())
            config.guardar("primera_descarga", "en_curso")
            estado["modo"] = "primera"
            sync_boton.visible = True
            sync_boton.update()
            abrir_primera_descarga()
            if not estado.get("proceso"):
                sincronizar()

        restaurar = ([boton_azul("Restaurar mi copia de Google Drive", ft.Icons.RESTORE,
                                 lambda: ir(abrir_drive))]
                     if nube.configurada() else
                     [parrafo("Para restaurarla, primero rellena las claves de Google en Ajustes.",
                              GRIS, 13), enlace("Abrir Ajustes", lambda e: ir(abrir_ajustes))])

        pintar_vista([
            ft.Text("Bienvenido a Cine Joyas", size=28, weight=ft.FontWeight.BOLD, color=TEXTO),
            parrafo("Cine Joyas te recomienda películas a partir de tus votos de FilmAffinity y "
                    "de los de tus almas gemelas: joyas poco conocidas, clásicos, corrientes "
                    "de culto y películas que merece la pena volver a ver. Todo se guarda en "
                    "este equipo. FilmAffinity se consulta despacio, como lo haría una persona, "
                    "y lo demás se completa con TMDb y Wikidata."),
            panel(ft.Column([
                parrafo("Si ya usas Cine Joyas en otro equipo, recupera tu copia y en un par de "
                        "minutos lo tendrás todo aquí."),
                ft.Row(restaurar, spacing=14, wrap=True)], spacing=10),
                "¿Ya usas Cine Joyas en otro equipo?"),
            panel(ft.Column([
                parrafo("1. Tus almas gemelas", negrita=True),
                parrafo("Abre tu página de almas gemelas en FilmAffinity, con tu sesión iniciada, "
                        "y guárdala con Ctrl+S. Luego elígela aquí: de ella saco quién eres y "
                        "quiénes son tus almas gemelas.", GRIS, 13),
                ft.Row([boton_azul("Abrir mis almas gemelas", ft.Icons.OPEN_IN_NEW, None,
                                   url=config.URL_ALMAS),
                        ft.Button("Elegir la página guardada", icon=ft.Icons.UPLOAD_FILE,
                                  on_click=cargar_almas)], spacing=12, wrap=True),
                aviso_almas,
                campo_usuario,
                ft.Divider(color=LINEA),
                parrafo("2. Tu clave de TMDb", negrita=True),
                parrafo("TMDb aporta géneros, palabras clave, repartos y recomendaciones. La "
                        "clave es gratuita: crea una cuenta, entra en Ajustes > API y copia el "
                        "«API Read Access Token». Puedes ponerla más tarde, en Ajustes.",
                        GRIS, 13),
                ft.Row([campo_tmdb, enlace("Conseguir una clave", url=config.URL_CLAVE_TMDB)],
                       spacing=12, wrap=True),
                ft.Divider(color=LINEA),
                ft.Row([empezar, aviso_final], spacing=12),
            ], spacing=10), "Empezar desde cero"),
            ft.Row([enlace("Ajustes (Jellyfin, Google Drive, claves)",
                           lambda e: ir(abrir_ajustes))]),
        ])

    # ----- primera descarga -----

    def progreso_primera():
        usuario = config.mi_usuario()
        bd = sqlite3.connect(config.RUTA_BD, timeout=30)
        try:
            votos = bd.execute("SELECT COUNT(*) FROM votos WHERE usuario_id = ?",
                               (usuario,)).fetchone()[0]
            almas = bd.execute("SELECT COUNT(*) FROM almas").fetchone()[0]
            vuelta1 = bd.execute("SELECT COUNT(*) FROM gestor WHERE clave LIKE 'alma_vuelta1:%'"
                                 ).fetchone()[0]
            completas = bd.execute("SELECT COUNT(*) FROM almas WHERE actualizada IS NOT NULL"
                                   ).fetchone()[0]
            peliculas = bd.execute("SELECT COUNT(*) FROM peliculas").fetchone()[0]
        except sqlite3.OperationalError:
            votos = almas = vuelta1 = completas = peliculas = 0
        finally:
            bd.close()
        return votos, almas, vuelta1, completas, peliculas

    def abrir_primera_descarga():
        cifras = ft.Column(spacing=4)
        registro = ft.Column(spacing=2)
        lineas = []
        ver = boton_azul("Ver mis recomendaciones ya", ft.Icons.MOVIE, lambda: entrar_normal(),
                         color=CAJA_TUYA, desactivado=True)

        def pintar_cifras():
            votos, almas, vuelta1, completas, peliculas = progreso_primera()
            filas = [f"Tus votos descargados: {miles(votos)}",
                     f"Almas gemelas con sus 9 y 10: {min(vuelta1, almas)} de {almas}",
                     f"Almas gemelas completas (hasta el 7): {completas} de {almas}",
                     f"Películas conocidas: {miles(peliculas)}"]
            cifras.controls = [parrafo(f, TEXTO, 14) for f in filas]
            ver.disabled = not votos
            try:
                cifras.update()
                ver.update()
            except Exception:
                pass

        def oir(linea):
            if linea is None:
                pintar_cifras()
                return
            lineas.append(linea)
            del lineas[:-10]
            registro.controls = [ft.Text(x, size=12, color=GRIS, font_family="Consolas")
                                 for x in lineas]
            try:
                registro.update()
            except Exception:
                pass
            if "Página" in linea or "votos" in linea or linea.startswith(("2.", "3.", "4.")):
                pintar_cifras()

        estado["oyentes"][:] = [oir]
        nombre = config.mi_nombre() or config.mi_usuario()
        pintar_vista([
            ft.Text(f"Preparando Cine Joyas para {nombre}", size=26,
                    weight=ft.FontWeight.BOLD, color=TEXTO),
            parrafo("Primero bajo tus votos y lo que más adoran tus almas gemelas (de la más "
                    "afín a la menos); con eso ya hay recomendaciones. Después sigo con el resto "
                    "a un ritmo prudente, para que FilmAffinity no nos frene: puede llevar "
                    "horas, pero no hace falta esperar. Puedes cerrar la ventana y seguir otro "
                    "día: continuará por donde lo dejó al pulsar «Sincronizar»."),
            panel(cifras, "Cómo va"),
            ft.Row([ver]),
            panel(registro, "Lo último que ha hecho"),
        ])
        pintar_cifras()

    # ----- ajustes -----

    def abrir_ajustes():
        env = config.leer_env()
        aviso = parrafo("", AZUL, 13)

        def campo(etiqueta, clave, secreto=False, ancho=420):
            return ft.TextField(label=etiqueta, value=env.get(clave, ""), dense=True,
                                width=ancho, text_size=13, password=secreto,
                                can_reveal_password=secreto, bgcolor=PANEL, border_color=LINEA,
                                data=clave)

        tmdb = campo("TMDb: API Read Access Token", "TMDB_TOKEN", True)
        jf_url = campo("Jellyfin: dirección (p. ej. http://192.168.1.50:8096)", "JELLYFIN_URL")
        jf_clave = campo("Jellyfin: clave de API", "JELLYFIN_CLAVE", True)
        jf_usuario = campo("Jellyfin: usuario (opcional)", "JELLYFIN_USUARIO", ancho=260)
        g_id = campo("Google: ID de cliente", "GOOGLE_CLIENT_ID", ancho=520)
        g_secreto = campo("Google: secreto de cliente", "GOOGLE_CLIENT_SECRET", True)
        campos = [tmdb, jf_url, jf_clave, jf_usuario, g_id, g_secreto]

        def guardar_claves():
            config.guardar_env(**{c.data: c.value for c in campos})
            aviso.value = "Guardado."
            aviso.color = AZUL
            aviso.update()

        def probar_jellyfin():
            guardar_claves()
            aviso.value = "Probando Jellyfin..."
            aviso.update()

            def tarea():
                try:
                    usuario = jellyfin.Servidor().usuario()
                    aviso.value = f"Jellyfin responde: usuario «{usuario['Name']}»."
                    aviso.color = AZUL
                except jellyfin.ErrorJellyfin as error:
                    aviso.value = str(error)
                    aviso.color = CAJA_TUYA
                aviso.update()
                if estado["modo"] == "normal":
                    jellyfin_en_segundo_plano(True)
            page.run_thread(tarea)

        usuario = config.mi_usuario()
        bd = config.conectar()
        try:
            n_almas = bd.execute("SELECT COUNT(*) FROM almas").fetchone()[0]
            nombres = [n or str(u) for u, n in bd.execute(
                "SELECT usuario_id, nombre FROM almas ORDER BY afinidad IS NULL, afinidad DESC")]
        finally:
            bd.close()
        aviso_almas = parrafo("", AZUL, 13)

        async def importar_almas(e):
            leido = await elegir_pagina_almas()
            if leido is None:
                return
            if isinstance(leido, str):
                aviso_almas.value, aviso_almas.color = leido, CAJA_TUYA
            elif usuario and leido[0] != usuario:
                aviso_almas.value = (f"Esa página es de otro usuario ({leido[1] or leido[0]}), "
                                     "no la importo.")
                aviso_almas.color = CAJA_TUYA
            else:
                if not usuario:
                    config.guardar("usuario_fa", leido[0])
                    config.guardar("nombre_fa", leido[1])
                nuevas = config.guardar_almas(leido[2])
                aviso_almas.value = (f"{len(leido[2])} almas gemelas en la página; {nuevas} "
                                     "nuevas. Se descargarán en la próxima sincronización.")
                aviso_almas.color = AZUL
            aviso_almas.update()

        nombre = config.mi_nombre()
        pintar_vista([
            ft.Row([boton_volver()]),
            ft.Text("Ajustes", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            panel(ft.Column([
                parrafo(f"Usuario: {nombre + ' · ' if nombre else ''}{usuario or 'sin configurar'}"),
                ft.Row([enlace("Ver mis votaciones en FilmAffinity",
                               url=f"https://www.filmaffinity.com/es/userratings.php?user_id={usuario}")
                        ] if usuario else []),
                parrafo(f"Almas gemelas: {n_almas}" + (f" ({', '.join(nombres[:8])}"
                        f"{'...' if len(nombres) > 8 else ''})" if nombres else ""), GRIS, 13),
                parrafo("Para añadir almas nuevas o actualizar su afinidad, guarda otra vez tu "
                        "página de almas gemelas con Ctrl+S y elígela aquí.", GRIS, 13),
                ft.Row([boton_azul("Abrir mis almas gemelas", ft.Icons.OPEN_IN_NEW, None,
                                   url=config.URL_ALMAS),
                        ft.Button("Importar la página guardada", icon=ft.Icons.UPLOAD_FILE,
                                  on_click=importar_almas)], spacing=12, wrap=True),
                aviso_almas,
            ], spacing=8), "FilmAffinity"),
            panel(ft.Column([
                ft.Row([tmdb, enlace("Conseguir una clave gratis", url=config.URL_CLAVE_TMDB)],
                       spacing=12, wrap=True),
            ]), "TMDb"),
            panel(ft.Column([
                parrafo("Para recomendarte qué ver de tu biblioteca. La clave se crea en "
                        "Jellyfin: Panel de control > Claves de API > +.", GRIS, 13),
                jf_url, ft.Row([jf_clave, jf_usuario], spacing=12, wrap=True),
                ft.Row([enlace("Guardar y probar la conexión", lambda e: probar_jellyfin())]),
            ], spacing=8), "Jellyfin"),
            panel(ft.Column([
                parrafo("Para la copia de seguridad y para tener lo mismo en el ordenador y en "
                        "el móvil. Las claves salen de un proyecto de Google Cloud con la API "
                        "de Drive activada (ID de cliente de tipo «Aplicación de escritorio»).",
                        GRIS, 13),
                g_id, g_secreto,
                ft.Row([enlace("Ir a la copia en Google Drive", lambda e: ir(abrir_drive))]),
            ], spacing=8), "Google Drive"),
            ft.Row([boton_azul("Guardar", ft.Icons.SAVE, guardar_claves), aviso], spacing=14),
        ])

    # ---------- arranque ----------

    buscador = ft.TextField(
        hint_text="Buscar título, director o actor...", prefix_icon=ft.Icons.SEARCH,
        width=360, dense=True, text_size=14, border_radius=4, bgcolor=PANEL,
        border_color=PANEL, focused_border_color="#8fb3e0", cursor_color=AZUL, color=TEXTO,
        on_change=lambda e: al_escribir(e.control.value),
        on_submit=lambda e: buscar(e.control.value),
        on_focus=lambda e: estado.update(escribiendo=True),
        on_blur=lambda e: estado.update(escribiendo=False))

    def al_pulsar_tecla(e: ft.KeyboardEvent):
        # Con una ficha abierta y la barra de nota visible:
        # flechas = medio punto, Intro = guardar. No interfiere con el buscador.
        activa = estado.get("nota_activa")
        if not activa or estado["escribiendo"]:
            return
        if e.key == "Arrow Left":
            activa["mover"](-1 if e.shift else -0.5)
        elif e.key == "Arrow Right":
            activa["mover"](1 if e.shift else 0.5)
        elif e.key in ("Enter", "Numpad Enter"):
            activa["guardar"]()

    page.on_keyboard_event = al_pulsar_tecla

    barra = ft.Container(
        bgcolor=BARRA, padding=ft.Padding(20, 12, 20, 12),
        content=ft.Row([
            ft.Text("Cine Joyas", size=24, weight=ft.FontWeight.BOLD, color="#ffffff"),
            ft.Row([sync_boton, drive_boton, ajustes_boton, sync_texto], spacing=6,
                   expand=True),
            buscador,
        ], spacing=24, alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER))
    pestanas = ft.Container(bgcolor=PESTANAS, padding=ft.Padding(12, 0, 12, 0),
                            content=botones)
    cabecera = ft.Column([
        barra, pestanas, barra_filtros,
        ft.Container(content=subtitulo, padding=ft.Padding(20, 8, 20, 0)),
    ], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    cargando = ft.Container(
        expand=True, alignment=ft.Alignment(0, 0),
        content=ft.Column([ft.ProgressRing(color=AZUL),
                           ft.Text("Preparando tus recomendaciones...", color=GRIS)],
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                          alignment=ft.MainAxisAlignment.CENTER))
    pintar_botones()
    # Todo lo que hay en la ventana se puede seleccionar con el ratón y copiar (Ctrl+C)
    page.add(ft.SelectionArea(content=ft.Column([cabecera, cargando], expand=True, spacing=0),
                              expand=True))

    def cargar():
        page.controls[0].content.controls[1] = lista
        pantalla_inicial()

    page.run_thread(cargar)


if __name__ == "__main__":
    ft.run(main)
