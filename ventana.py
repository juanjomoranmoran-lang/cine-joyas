"""
Kinora: ventana de escritorio.
Aspecto de la marca Kinora: tema oscuro por defecto (claro opcional en Ajustes), letra
Outfit, acento ámbar, tarjetas redondeadas y auroras de fondo (assets/).

Uso:  python ventana.py
"""
import contextvars
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import flet as ft

import config
import jellyfin
import nube
import actualizar
import al_momento
import universos
import genealogia
import estilo
import sugerencias
import completar_estilo
import segundo_plano
import novedades
import mi_diario
import donde_ver
import listas
import retos
import amigos
import hoy as hoy_kinora
import letterboxd
import muro as muro_amigos
import nivel as nivel_rpg
import recordar
import sin_fa
from progreso import PASOS, Progreso

from recomendador import Recomendador, opciones_vacias, nota_corta, fecha_larga, sin_acentos

# ---------- paleta (marca Kinora) ----------
# Dos paletas: oscura (por defecto) y clara. Se elige al abrir la ventana según Ajustes
# («tema»: oscuro, claro o sistema) y aplicar_paleta() deja sus valores en estas constantes.
PALETAS = {
    "oscuro": dict(
        FONDO="#0B0B0C",        # fondo general (negro de la marca)
        PANEL="#16161A",        # paneles y tarjetas
        PANEL_ALTO="#1E1E23",   # chips, campos y cabeceras de panel
        BARRA="#00000000",      # barra superior: transparente, sobre la aurora
        PESTANAS="#1E1E23",     # cabecera de los paneles
        TEXTO="#F4F1EA",        # crema
        GRIS="#A29D94",         # texto secundario, gris cálido
        ETIQUETA="#BDB7AC",     # nombres de los campos de la ficha
        AZUL="#FFAA1F",         # enlaces y acento (ámbar dorado)
        AZUL_OSCURO="#FFC766",  # enlaces al pasar el ratón
        JELLYFIN="#9D72D9",
        LINEA="#26262C",        # bordes sutiles
        CAJA_MEDIA="#2C2C33",   # caja de la nota media
        CAJA_TUYA="#FFAA1F",    # caja de tu nota
        NARANJA="#FFAA1F",      # progreso
        VERDE="#5CC48C",        # pasos terminados
        SOBRE_ACENTO="#0B0B0C",  # texto sobre ámbar
        SOBRE_OSCURO="#F4F1EA",  # texto sobre cajas oscuras
        HUECO="#1E1E23",        # póster que falta
        PISTA="#2A2A31",        # fondo de las barras de progreso
        AVISO_FONDO="#1D1810",  # avisos (afinando, versión nueva)
        AVISO_BORDE="#3A2D15",
        AVISO_TEXTO="#F2C77A",
        DESACTIVADO="#2A2A30",
        DESACTIVADO_TEXTO="#77736B",
        FOCO="#FFAA1F",
        TONO_SUAVE="#211B11",   # fondo tintado de ámbar (columna central del árbol)
    ),
    "claro": dict(
        FONDO="#F4F1EA",        # crema de la marca
        PANEL="#FFFDF8",
        PANEL_ALTO="#EEE9DF",
        BARRA="#00000000",
        PESTANAS="#EEE9DF",
        TEXTO="#0B0B0C",
        GRIS="#6E6960",
        ETIQUETA="#57524A",
        AZUL="#A86800",         # enlaces: ámbar oscurecido para que se lea sobre crema
        AZUL_OSCURO="#7A4B00",
        JELLYFIN="#7B4FB0",
        LINEA="#E4DED2",
        CAJA_MEDIA="#26262B",
        CAJA_TUYA="#E59400",
        NARANJA="#E59400",
        VERDE="#2E8B57",
        SOBRE_ACENTO="#0B0B0C",
        SOBRE_OSCURO="#F4F1EA",
        HUECO="#E6E0D4",
        PISTA="#E6E0D4",
        AVISO_FONDO="#FBEFD6",
        AVISO_BORDE="#F0D9A8",
        AVISO_TEXTO="#6B4300",
        DESACTIVADO="#E2DDD2",
        DESACTIVADO_TEXTO="#A39E94",
        FOCO="#E59400",
        TONO_SUAVE="#FBF0DA",
    ),
}
TEMA = "oscuro"
globals().update(PALETAS[TEMA])
# Solo para revisar el aspecto: con KINORA_CAPTURAS=<carpeta> la ventana recorre sus
# pantallas, guarda una captura de cada una y se cierra, sin lanzar el gestor ni hablar
# con FilmAffinity. KINORA_TEMA fuerza «oscuro» o «claro» sin tocar los ajustes.
CAPTURAS = os.environ.get("KINORA_CAPTURAS")
POSTER_GRANDE = "https://image.tmdb.org/t/p/w342"
FOTO_GRANDE = "https://image.tmdb.org/t/p/w185"
FUENTE = "Outfit"
ASSETS = config.CARPETA_APP / "assets"
FUENTES = {"Outfit": "fonts/Outfit-Regular.ttf",
           "Outfit Medium": "fonts/Outfit-Medium.ttf",
           "Outfit SemiBold": "fonts/Outfit-SemiBold.ttf",
           "Outfit Bold": "fonts/Outfit-Bold.ttf"}
AURORAS = {"oscuro": ["aurora/aurora-oscura-1.jpg", "aurora/aurora-oscura-2.jpg",
                      "aurora/aurora-oscura-3.jpg"],
           "claro": ["aurora/aurora-clara-1.jpg", "aurora/aurora-clara-2.jpg"]}


def tema_del_sistema():
    """«oscuro» o «claro», según el modo de las aplicaciones de Windows."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "claro" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "oscuro"
    except (OSError, ImportError):
        return "oscuro"


def aplicar_paleta(preferencia):
    """Deja en las constantes de color la paleta elegida (oscuro, claro o sistema)."""
    global TEMA
    TEMA = tema_del_sistema() if preferencia == "sistema" else (
        preferencia if preferencia in PALETAS else "oscuro")
    globals().update(PALETAS[TEMA])
    return TEMA


def texto_sobre(fondo):
    """Color del texto que va encima de un fondo de la paleta: negro sobre el ámbar,
    crema sobre las cajas oscuras."""
    if fondo in (CAJA_TUYA, NARANJA, "#FFAA1F", "#E59400"):
        return SOBRE_ACENTO
    return "#FFFFFF" if fondo in (VERDE, JELLYFIN) else SOBRE_OSCURO


# Outfit va en cuatro archivos (un peso cada uno): un texto en negrita usa el archivo
# SemiBold en vez de engordar el Regular, que se ve borroso.
_FAMILIA_POR_PESO = {
    ft.FontWeight.W_500: "Outfit Medium",
    ft.FontWeight.W_600: "Outfit SemiBold",
    ft.FontWeight.BOLD: "Outfit SemiBold",
    ft.FontWeight.W_700: "Outfit SemiBold",
    ft.FontWeight.W_800: "Outfit Bold",
    ft.FontWeight.W_900: "Outfit Bold",
}
_antes_texto = ft.Text.before_update


def _texto_con_peso(self):
    _antes_texto(self)
    auto = getattr(self, "_familia_auto", None)
    if self.font_family is None or (auto and self.font_family == auto):
        familia = _FAMILIA_POR_PESO.get(self.weight)
        if familia or auto:
            self.font_family = familia
            self._familia_auto = familia


ft.Text.before_update = _texto_con_peso

_antes_contenedor = ft.Container.before_update


def _contenedor_redondeado(self):
    """Paneles y tarjetas con esquinas redondeadas, al estilo de la marca, sin tener que
    repetirlo en cada uno."""
    _antes_contenedor(self)
    if self.border_radius is None and self.bgcolor in (PANEL, PANEL_ALTO, HUECO):
        self.border_radius = 16


ft.Container.before_update = _contenedor_redondeado

SECCIONES = [
    ("Recomendadas", {}),
    ("Sugerencias", {"sugerencias": True}),
    ("Me interesan", {"interesan": True}),
    ("Documentales", {"documentales": True}),
    ("Series", {"series": True}),
    ("Volver a ver", {"volver": True}),
    ("Diario", {"diario": True}),
    ("Mi Jellyfin", {"jellyfin": True}),
    ("Almas gemelas", {"almas": True}),
    ("Por votar en FA", {"pendientes": True}),
]
# Secciones donde se puede filtrar por década y país
FILTRABLES = {"Recomendadas", "Documentales", "Series", "Mi Jellyfin"}
# Secciones con la casilla «Lo puedo ver hoy» (solo lo que está en tus plataformas)
CON_HOY = {"Recomendadas", "Documentales", "Series", "Volver a ver", "Me interesan"}
# Secciones sin pestaña propia: se abren desde otro sitio y su pestaña solo se ve mientras estás en ellas
SIN_PESTANA = {"Almas gemelas"}
CLASICOS, ANTES_DE_CLASICOS = "clasicos", 1970
CARPETA = config.CARPETA_APP
MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
POR_TANDA = 20           # recomendaciones que se añaden cada vez que llegas al final
TOPE_LISTA = 1000


AVISO_LEGAL = (
    "Kinora es un proyecto personal y sin ánimo de lucro. No está afiliado a "
    "FilmAffinity ni cuenta con su aval. Usa tu propia cuenta: tus datos se guardan solo en "
    "tu equipo y, si lo activas, en tu Google Drive. No redistribuye datos de FilmAffinity.")
ATRIBUCION_TMDB = ("This product uses the TMDB API but is not endorsed or certified by "
                   "TMDB. Datos de películas, imágenes y palabras clave: The Movie Database "
                   "(TMDB).")
ATRIBUCION_JUSTWATCH = "Dónde verla: datos de JustWatch, a través de TMDB."


def logo_tmdb(alto=12):
    """El logo oficial de TMDB (sin modificar, discreto), para la atribución."""
    try:
        # El logo largo oficial (themoviedb.org/about/logos-attribution), tal cual
        png = (Path(CARPETA) / "tmdb_logo.png").read_bytes()
        return ft.Image(src=png, height=alto, fit=ft.BoxFit.CONTAIN,
                        semantics_label="The Movie Database (TMDB)")
    except OSError:
        return ft.Text("TMDB", size=12, weight=ft.FontWeight.BOLD, color="#0d253f")


def nota_es(valor):
    return f"{valor:.1f}".replace(".", ",")


def miles(n):
    return f"{n:,}".replace(",", ".")


def despertar_al_actualizar(page):
    """Flet 1.1 encola los cambios de pantalla en una cola de asyncio que no es segura
    entre hilos: si se actualiza desde una tarea en segundo plano (la sincronización,
    Drive, Jellyfin...), el cambio se queda esperando hasta el siguiente evento de la
    ventana, como maximizarla. Aquí, tras cada envío hecho fuera del hilo principal,
    se despierta el bucle de Flet para que lo mande en el acto."""
    try:
        conexion = page.session.connection
        bucle = conexion.loop
        enviar = conexion.send_message
    except AttributeError:
        return

    def enviar_y_despertar(mensaje):
        enviar(mensaje)
        if bucle is not None:             # barato; desde el propio bucle no hace nada
            try:
                bucle.call_soon_threadsafe(lambda: None)
            except RuntimeError:
                pass                      # la ventana se está cerrando
    conexion.send_message = enviar_y_despertar


def tema_kinora():
    """Tema de Material con los colores de la marca (para diálogos, menús, interruptores,
    campos de texto...). Se construye con la paleta ya aplicada."""
    oscuro = TEMA == "oscuro"
    esquema = ft.ColorScheme(
        primary=CAJA_TUYA, on_primary=SOBRE_ACENTO,
        primary_container=AVISO_FONDO, on_primary_container=TEXTO,
        secondary=AZUL, on_secondary=SOBRE_ACENTO,
        secondary_container=PANEL_ALTO, on_secondary_container=TEXTO,
        tertiary=VERDE, on_tertiary="#FFFFFF",
        surface=PANEL, on_surface=TEXTO, on_surface_variant=GRIS,
        surface_tint="#00000000",
        surface_container_lowest=FONDO, surface_container_low=PANEL,
        surface_container=PANEL, surface_container_high=PANEL_ALTO,
        surface_container_highest=PANEL_ALTO,
        outline=GRIS if not oscuro else "#4A4A52", outline_variant=LINEA,
        inverse_surface=TEXTO, on_inverse_surface=FONDO, inverse_primary=CAJA_TUYA,
        shadow="#000000", scrim="#000000")
    medio = ft.TextStyle(font_family="Outfit Medium")
    titulo = ft.TextStyle(font_family="Outfit SemiBold")
    return ft.Theme(
        font_family=FUENTE, color_scheme=esquema, use_material3=True,
        scaffold_bgcolor=FONDO, canvas_color=PANEL, card_bgcolor=PANEL,
        divider_color=LINEA, hint_color=GRIS,
        hover_color="#14FFFFFF" if oscuro else "#0F000000",
        splash_color="#1FFFAA1F",
        text_theme=ft.TextTheme(label_large=medio, label_medium=medio,
                                title_large=titulo, title_medium=titulo,
                                headline_small=titulo),
        tooltip_theme=ft.TooltipTheme(
            decoration=ft.BoxDecoration(bgcolor=PANEL_ALTO if oscuro else TEXTO,
                                        border_radius=10),
            text_style=ft.TextStyle(color=TEXTO if oscuro else FONDO, size=12,
                                    font_family=FUENTE)),
        dialog_theme=ft.DialogTheme(bgcolor=PANEL, shape=ft.RoundedRectangleBorder(radius=20)),
        scrollbar_theme=ft.ScrollbarTheme(
            thumb_color="#40FFFFFF" if oscuro else "#33000000", radius=8, thickness=6),
        page_transitions=ft.PageTransitionsTheme(windows=ft.PageTransitionTheme.FADE_FORWARDS),
    )


def main(page: ft.Page):
    despertar_al_actualizar(page)

    def en_hilo(funcion, *args):
        """Trabajo en segundo plano en un hilo propio. page.run_thread usa un grupo fijo de
        hilos: la lectura continua del gestor (que no acaba nunca) y las tareas largas lo
        llenaban, y entonces nada más llegaba a ejecutarse y la ventana se quedaba
        «Preparando...». Además, al ser hilos «daemon», no impiden cerrar el programa."""
        contexto = contextvars.copy_context()
        threading.Thread(target=contexto.run, args=(funcion, *args), daemon=True).start()
    # El árbol y la estética de la ficha se buscan a la vez en dos hilos que comparten la
    # conexión a la base de datos: por turnos
    familias = threading.Lock()
    aplicar_paleta(os.environ.get("KINORA_TEMA") or config.leer("tema", "oscuro"))
    page.title = "Kinora"
    page.fonts = FUENTES
    page.bgcolor = FONDO
    page.theme_mode = ft.ThemeMode.DARK if TEMA == "oscuro" else ft.ThemeMode.LIGHT
    page.theme = page.dark_theme = tema_kinora()
    page.padding = 0
    try:
        page.window.width = 1150
        page.window.height = 900
        page.window.icon = str(CARPETA / "icono.ico")
        page.window.bgcolor = FONDO
    except Exception:
        pass

    estado = {"rec": None, "seccion": "Recomendadas", "pila": [], "actual": None,
              "nota_activa": None, "escribiendo": False,
              "modo": "cargando",          # bienvenida, primera (descarga) o normal
              "oyentes": [],               # quienes quieren ver las líneas del gestor
              "posiciones": []}            # por dónde ibas en cada vista de la pila
    def al_desplazar(e):
        """Cerca del final de la lista, añade la siguiente tanda (scroll infinito)."""
        if e.extent_before is not None:
            estado["desplazamiento"] = e.extent_before
        if getattr(e, "viewport_dimension", None):
            estado["alto_vista"] = e.viewport_dimension
        if e.extent_after is not None and e.extent_after <= 1500:
            mas_estanterias()
        if not estado.get("mas") or e.extent_after is None or e.extent_after > 1500:
            return
        tanda, estado["mas"] = estado["mas"][:POR_TANDA], estado["mas"][POR_TANDA:]
        hacer = estado.get("hacer_tarjeta") or (lambda r: tarjeta(r, " · ".join(r["razones"])))
        lista.controls.extend(hacer(r) for r in tanda)
        lista.update()

    def mas_estanterias():
        """Sugerencias: cerca del final, la siguiente tanda de estanterías (en segundo
        plano: cada una tarda medio segundo)."""
        baraja = estado.get("baraja")
        if (not baraja or not estado.get("mas_estanterias") or estado.get("cargando_mas")
                or estado.get("seccion") != "Sugerencias" or estado.get("actual")):
            return
        estado["cargando_mas"] = True
        aviso = cargando_texto("Buscando más sugerencias...")
        lista.controls.append(aviso)
        lista.update()

        def tarea():
            try:
                with familias:
                    tanda = baraja.tanda(6)
                if estado.get("baraja") is not baraja or aviso not in lista.controls:
                    return
                sitio = lista.controls.index(aviso)
                lista.controls[sitio:sitio + 1] = [estado["de_baraja"](e) for e in tanda]
                if not tanda:
                    estado["mas_estanterias"] = False
                lista.update()
            except Exception:
                pass
            finally:
                estado["cargando_mas"] = False
        en_hilo(tarea)

    lista = ft.ListView(expand=True, spacing=12, padding=ft.Padding(20, 12, 20, 24),
                        on_scroll=al_desplazar, scroll_interval=150)
    subtitulo = ft.Text("", color=GRIS, size=13, italic=True)
    # Aviso mientras las recomendaciones aún se están afinando (fase inicial)
    afinando_texto = ft.Text("", size=13, color=AVISO_TEXTO)
    afinando_barra = ft.ProgressBar(width=160, height=6, color=NARANJA, bgcolor=PISTA,
                                    border_radius=3, value=None)
    afinando = ft.Container(
        visible=False, bgcolor=AVISO_FONDO, padding=ft.Padding(20, 10, 20, 10),
        margin=ft.Margin(20, 6, 20, 0), border_radius=14,
        border=ft.Border.all(1, AVISO_BORDE),
        content=ft.Row([ft.Icon(ft.Icons.AUTO_AWESOME, color=NARANJA, size=18),
                        ft.Container(afinando_texto, expand=True), afinando_barra],
                       spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    # Aviso de versión nueva (actualizar.py)
    version_texto = ft.Text("", size=13, color=TEXTO)
    version_acciones = ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    version_barra = ft.ProgressBar(width=160, height=6, color=AZUL, bgcolor=LINEA,
                                   border_radius=3, visible=False)
    aviso_version = ft.Container(
        visible=False, bgcolor=AVISO_FONDO, padding=ft.Padding(20, 10, 20, 10),
        margin=ft.Margin(20, 6, 20, 0), border_radius=14,
        border=ft.Border.all(1, AVISO_BORDE),
        content=ft.Row([ft.Icon(ft.Icons.SYSTEM_UPDATE_ALT, color=AZUL, size=18),
                        ft.Container(version_texto, expand=True), version_barra,
                        version_acciones],
                       spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    # ---------- navegación ----------

    def ir(funcion, *args):
        estado["nota_activa"] = None
        if estado["actual"]:
            estado["pila"].append(estado["actual"])
            estado["posiciones"].append(estado.get("desplazamiento", 0))
        else:
            # Desde una lista: se guarda tal cual (con lo ya cargado y por dónde ibas)
            estado["lista_guardada"] = {
                "seccion": estado["seccion"], "buscando": estado.get("buscando"),
                "controles": list(lista.controls), "mas": estado.get("mas", []),
                "subtitulo": subtitulo.value, "filtros": barra_filtros.visible,
                "posicion": estado.get("desplazamiento", 0)}
        estado["actual"] = (funcion, args)
        funcion(*args)
        pintar_atras()

    def volver(e=None):
        estado["nota_activa"] = None
        if estado["pila"]:
            estado["actual"] = estado["pila"].pop()
            estado["ir_a_posicion"] = estado["posiciones"].pop() if estado["posiciones"] else 0
            funcion, args = estado["actual"]
            funcion(*args)
        elif estado["modo"] != "normal":
            estado["actual"] = None
            pantalla_inicial()
        else:
            estado["actual"] = None
            guardada = estado.pop("lista_guardada", None)
            if guardada and guardada["seccion"] == estado["seccion"]:
                # Vuelve a la lista exactamente donde estabas
                estado["mas"] = guardada["mas"]
                estado["buscando"] = guardada["buscando"]
                lista.controls[:] = guardada["controles"]
                subtitulo.value = guardada["subtitulo"]
                barra_filtros.visible = guardada["filtros"]
                pintar_botones()
                page.update()
                ir_a_posicion(guardada["posicion"])
            else:
                mostrar(estado["seccion"])
        pintar_atras()

    def ir_a_posicion(posicion):
        try:
            page.run_task(lista.scroll_to, offset=posicion or 0)
        except Exception:
            pass

    def pintar_atras():
        """La flecha de la barra superior: visible siempre que haya adónde volver."""
        atras.visible = bool(estado["actual"])
        try:
            atras.update()
        except Exception:
            pass
        pintar_aurora()

    def boton_volver():
        texto = ("Volver" if estado["pila"] or estado["modo"] != "normal"
                 else f"Volver a {estado['seccion']}")
        return ft.TextButton(texto, icon=ft.Icons.ARROW_BACK,
                             style=ft.ButtonStyle(color=AZUL), on_click=volver)

    def pintar_vista(controles):
        estado["mas"] = []
        barra_filtros.visible = False          # los filtros son de las listas, no de las vistas
        lista.controls.clear()
        lista.controls.append(ft.Column(controles, spacing=12,
                                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH))
        subtitulo.value = ""
        pintar_aurora()
        page.update()
        ir_a_posicion(estado.pop("ir_a_posicion", 0))

    # ---------- piezas ----------

    def poster(url, ancho=90, alto=135, borde=None):
        hueco = ft.Container(width=ancho, height=alto, bgcolor=HUECO, border_radius=10,
                             alignment=ft.Alignment(0, 0),
                             content=ft.Text("sin póster", color=GRIS, size=11)
                             if ancho >= 80 else None)
        imagen = hueco if not url else ft.Image(
            src=url, width=ancho, height=alto, fit=ft.BoxFit.COVER, error_content=hueco,
            border_radius=10 if ancho >= 60 else 6)
        if borde:
            return ft.Container(content=imagen, border=ft.Border.all(3, borde), border_radius=12)
        return imagen

    def nota_con_fecha(nota, fecha):
        """Tu nota; al pasar el ratón, el día en que la votaste."""
        texto = fecha_larga(fecha)
        return ft.Container(caja_nota(nota_corta(nota), "tu nota", CAJA_TUYA),
                            tooltip=f"La votaste el {texto}" if texto else None)

    def caja_nota(valor, pie=None, color=CAJA_MEDIA, grande=False):
        """Recuadro con la nota, al estilo de las fichas clásicas."""
        lado = 86 if grande else 62
        texto = nota_es(valor) if isinstance(valor, float) else (str(valor) if valor else "--")
        contenido = [ft.Container(
            width=lado, height=lado * 0.85, bgcolor=color, border_radius=4,
            alignment=ft.Alignment(0, 0),
            content=ft.Text(texto, color=texto_sobre(color), size=30 if grande else 22,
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
                padding=ft.Padding(20, 16, 20, 0),
                content=ft.Text(titulo, size=16, weight=ft.FontWeight.W_600, color=TEXTO)))
        partes.append(ft.Container(content=contenido,
                                   padding=ft.Padding(20, 10 if titulo else 18, 20, 18)))
        return ft.Container(bgcolor=PANEL, border_radius=20,
                            border=ft.Border.all(1, LINEA),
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
            return {"vista": "Vista, sin nota",
                    "interesa": "En tu lista «Me interesan»"}.get(
                marca, "Marcada como «no me interesa»")

        def pintar(marca):
            ver.controls = []
            if marca:
                fila.controls = [ft.Text(texto_marca(marca), color=VERDE if marca == "interesa"
                                         else GRIS, italic=marca != "interesa", size=12,
                                         weight=ft.FontWeight.BOLD if marca == "interesa"
                                         else None),
                                 enlace("Quitar", lambda e: marcar(None))]
            else:
                fila.controls = [boton_me_interesa(lambda: marcar("interesa")),
                                 enlace("No me interesa", lambda e: marcar("descartar"))]
                ver.controls = [ft.Container(
                    enlace("La vi, pero no la recuerdo", lambda e: marcar("vista")),
                    tooltip="La quita de tus recomendaciones sin ponerle nota")]

        def marcar(marca):
            if marca:
                estado["rec"].marcar(pid, marca)
            else:
                estado["rec"].quitar_marca(pid)
            pintar(marca)
            pintar_botones()
            page.update()

        fila.wrap = True
        ver = ft.Row()
        pintar(marca_actual)
        return ft.Column([fila, ver], spacing=6)

    def casilla_voto(n, al_pulsar, elegida=False, lado=30):
        """Una casilla del 1 al 10: un clic vota."""
        return ft.Container(
            width=lado, height=lado, border_radius=4, ink=True,
            bgcolor=CAJA_TUYA if elegida else None,
            border=ft.Border.all(1, CAJA_TUYA), alignment=ft.Alignment(0, 0),
            tooltip=f"Votar un {n}", on_click=lambda e: al_pulsar(n),
            content=ft.Text(str(n), size=13, weight=ft.FontWeight.BOLD,
                            color=SOBRE_ACENTO if elegida else CAJA_TUYA))

    def boton_me_interesa(al_pulsar):
        """Añade la película a tu lista «Me interesan»."""
        return ft.Container(
            content=ft.Row([ft.Icon(ft.Icons.BOOKMARK_ADD_OUTLINED, color=VERDE, size=16),
                            ft.Text("Me interesa", color=VERDE, size=13,
                                    weight=ft.FontWeight.BOLD)], spacing=4, tight=True),
            border=ft.Border.all(1, VERDE), border_radius=4, padding=ft.Padding(8, 3, 10, 3),
            ink=True, on_click=lambda e: al_pulsar(),
            tooltip="Añadir a tu lista de películas que quieres ver pronto")

    # ---------- tarjetas y filas ----------

    def tarjeta(r, texto_motivo, con_marcas=True, grande=False):
        """con_marcas: True (me interesa, la he visto...), "interesa", "volver" (enlace para
        retirarla de Volver a ver) o False. grande: tarjeta destacada, más grande."""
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
        con_datos = estado.get("rec") and isinstance(r.get("id"), int) and r["id"] > 0
        mias = estado["rec"].en_mis_plataformas(r["id"]) if con_datos else []
        gratis, quizas = estado["rec"].gratis_en(r["id"]) if con_datos else ([], [])
        if gratis and not mias:
            columna.append(ft.Container(
                content=ft.Row([ft.Icon(ft.Icons.PLAY_CIRCLE_OUTLINE, color=VERDE, size=16),
                                ft.Text("Gratis en " + " y ".join(gratis[:2]), color=VERDE,
                                        size=13, weight=ft.FontWeight.BOLD)],
                               spacing=4, tight=True),
                tooltip="Se puede ver sin pagar (a veces con anuncios)"))
        elif mias:
            columna.append(ft.Container(
                content=ft.Row([ft.Icon(ft.Icons.PLAY_CIRCLE_OUTLINE, color=VERDE, size=16),
                                ft.Text("En " + " y ".join(mias[:2]), color=VERDE, size=13,
                                        weight=ft.FontWeight.BOLD)], spacing=4, tight=True),
                tooltip="Está en tus plataformas: la puedes ver hoy"))
            if gratis:
                columna.append(ft.Text("También gratis en " + " y ".join(gratis[:2]),
                                       color=VERDE, size=12))
        elif quizas:
            columna.append(ft.Text(", ".join(quizas[:2]) + " (puede que gratis)",
                                   color=GRIS, size=12))
        elif r.get("plataformas"):
            columna.append(ft.Text("Ver en: " + ", ".join(r["plataformas"][:3]),
                                   color=GRIS, size=12))
        if r.get("jellyfin"):
            columna.append(boton_jellyfin(r["jellyfin"]))

        caja = ft.Container(bgcolor=PANEL, padding=16 if grande else 12,
                            border=ft.Border.all(2, CAJA_TUYA) if grande
                            else ft.Border.all(1, LINEA),
                            ink=True, on_click=lambda e: ir(abrir_ficha, r["id"]))
        if grande:
            columna[0].size = 20
            if texto_motivo:
                texto_motivo_control = ft.Text(texto_motivo, color=TEXTO, size=14)
                columna[[getattr(c, "italic", None) for c in columna].index(True)] = \
                    texto_motivo_control

        def fuera():
            if caja in lista.controls:
                lista.controls.remove(caja)
            elif getattr(caja, "bloque", None) in lista.controls:
                lista.controls.remove(caja.bloque)
            pintar_botones()
            page.update()

        def retirar(e=None):
            estado["rec"].retirar_de_volver(r["id"])
            avisar_barra(f"«{r['titulo']}» retirada de Volver a ver.")
            estado["volver_retiradas"] = estado.get("volver_retiradas", 0) + 1
            if estado.get("pintar_retiradas"):
                estado["pintar_retiradas"]()
            fuera()

        enlace_retirar = ([enlace("Retirar de Volver a ver", retirar)]
                          if con_marcas == "volver" else [])

        def votar_aqui(n):
            estado["rec"].votar(r["id"], n)
            avisar_barra(f"Votada «{r['titulo']}» con un {n}.")
            enviar_votos_a_fa()
            en_hilo(avisar_retos)
            # Se queda a la vista con tu nota, por si te has equivocado; desaparece al
            # volver a pintar la lista
            pintar_votada()

        def pintar_votada():
            v = estado["rec"].estado_voto(r["id"])
            if v["nota"] is None:
                return pintar_acciones()
            acciones.controls = [
                ft.Text(f"Tu nota: {nota_corta(v['nota'])}", size=13, color=AZUL,
                        weight=ft.FontWeight.BOLD),
                enlace("Cambiar", la_he_visto),
                *([] if enlace_retirar else [enlace("Quitar mi nota", lambda e: preguntar_quitar())]),
                *enlace_retirar]
            try:
                acciones.update()
            except Exception:
                pass

        def preguntar_quitar():
            v = estado["rec"].estado_voto(r["id"])
            acciones.controls = confirmar_quitar(r["id"], v, quitada, pintar_votada)
            acciones.update()

        def quitada():
            pintar_acciones()

        def marcar(marca):
            if marca:
                estado["rec"].marcar(r["id"], marca)
            else:
                estado["rec"].quitar_marca(r["id"])
            if marca == "interesa":
                avisar_barra(f"«{r['titulo']}» añadida a «Me interesan».")
            fuera()

        def la_he_visto(e):
            # Despliega las casillas para votarla aquí mismo, sin abrir la ficha
            acciones.controls = [
                ft.Text("¿Qué nota le das?", size=13, color=ETIQUETA,
                        weight=ft.FontWeight.BOLD),
                *[casilla_voto(n, votar_aqui) for n in range(1, 11)],
                enlace("No la recuerdo", lambda e: marcar("vista")),
                enlace("Cancelar", lambda e: pintar_acciones()),
            ]
            if r["id"] > 0 and estado["rec"].estado_voto(r["id"])["nota"] is not None:
                del acciones.controls[-2]          # ya la has votado: solo cambiar la nota
            acciones.update()

        acciones = ft.Row(spacing=12, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def pintar_acciones():
            if r["id"] > 0 and estado["rec"].estado_voto(r["id"])["nota"] is not None:
                return pintar_votada()        # ya tiene tu nota: verla, cambiarla o quitarla
            if con_marcas == "volver":
                acciones.controls = list(enlace_retirar)
            elif not con_marcas:
                acciones.controls = []
            elif con_marcas == "interesa" and r["id"] < 0:     # solo la conocemos por TMDb
                acciones.controls = [ft.Text("Datos de TMDb", size=12, color=GRIS, italic=True),
                                     enlace("Quitar de la lista", lambda e: marcar(None))]
            elif con_marcas == "interesa":       # en la lista «Me interesan»
                acciones.controls = [enlace("La he visto", la_he_visto),
                                     enlace("Quitar de la lista", lambda e: marcar(None))]
            else:
                acciones.controls = [boton_me_interesa(lambda: marcar("interesa")),
                                     enlace("La he visto", la_he_visto),
                                     enlace("No me interesa", lambda e: marcar("descartar"))]
            if con_marcas and con_marcas != "volver" and isinstance(r.get("id"), int):
                acciones.controls.append(enlace("Añadir a lista…", lambda e: a_lista()))
            try:
                acciones.update()
            except Exception:
                pass

        def a_lista():
            acciones.controls = elegir_lista(r["id"], pintar_acciones)
            acciones.update()

        pintar_acciones()
        if acciones.controls or con_marcas:
            columna.append(acciones)

        derecha = []
        if r.get("nota_fa"):
            derecha.append(caja_nota(r["nota_fa"],
                                     f"{miles(r['votos_fa'])} votos" if r.get("votos_fa") else None))
        caja.content = ft.Row([poster(r.get("poster"), 120, 180) if grande
                               else poster(r.get("poster")),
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

    def bloque_ver_vlc(pid, f):
        """«Ver en VLC» por cada Jellyfin conectado (el tuyo, el de un amigo...) en el que
        está la película. Se busca en segundo plano para no frenar la ficha."""
        caja = ft.Column(spacing=6)
        if not jellyfin.puede_reproducir():
            if f.get("jellyfin"):
                caja.controls.append(boton_jellyfin(f["jellyfin"]))
            return caja
        caja.controls.append(ft.Text("Buscando en tus Jellyfin...", size=12, color=GRIS))

        def buscar():
            try:
                sitios = jellyfin.donde_esta(f, f.get("jellyfin"))
            except Exception as error:
                print("jellyfin donde_esta:", repr(error))
                sitios = []
            varios = len(jellyfin.servidores()) > 1
            controles = []
            for sitio in sitios:
                nombre = sitio["servidor"].get("nombre") or "Jellyfin"
                controles.append(ft.FilledButton(
                    "Ver en VLC" + (f" · {nombre}" if varios else ""),
                    icon=ft.Icons.PLAY_ARROW,
                    style=ft.ButtonStyle(bgcolor=JELLYFIN, color="#ffffff"),
                    tooltip=f"En {nombre}: el archivo original si tu conexión da, y si no, "
                            "una calidad que quepa. Sigue por donde lo dejaste.",
                    on_click=lambda e, s=sitio: ver_en_vlc(pid, s)))
            if not sitios and f.get("jellyfin"):
                controles.append(boton_jellyfin(f["jellyfin"]))
            caja.controls = controles
            try:
                caja.update()
            except Exception:
                pass
        en_hilo(buscar)
        return caja

    def ver_en_vlc(pid, sitio):
        """Abre VLC y lo vigila (jellyfin.SesionVLC). Al acabar la película, pide la nota."""
        def al_terminar(vista, posicion, rep):
            if not vista or pid <= 0 or not estado.get("rec"):
                return
            try:
                f = estado["rec"].ficha(pid)
                if f.get("tu_nota") is not None:
                    avisar_barra(f"Has terminado «{rep['titulo']}». Marcada como vista "
                                 "en Jellyfin.")
                    return
                page.show_dialog(ft.AlertDialog(
                    title=ft.Text(f"¿Qué te ha parecido «{f['titulo']}»?"),
                    content=ft.Container(bloque_voto(pid, f), width=420),
                    actions=[ft.TextButton("Luego", on_click=lambda e: page.pop_dialog())]))
            except Exception as error:
                print("votar tras VLC:", repr(error))
        try:
            jellyfin.SesionVLC(sitio["item"], avisar=avisar_barra, al_terminar=al_terminar,
                               servidor=sitio["servidor"]).empezar()
        except jellyfin.ErrorJellyfin as error:
            avisar_barra(str(error))

    def fila(r, derecha=None):
        """Fila compacta: póster pequeño, título y datos; al pulsar abre la ficha."""
        detalle = " · ".join(str(x) for x in (r.get("anio"), r.get("pais"), r.get("directores"))
                             if x)
        if derecha is None and r.get("tu_nota") is not None:
            derecha = nota_con_fecha(r["tu_nota"], r.get("tu_fecha"))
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
            # Con ficha, la abre; si no (un estreno o una película que aún no conocemos),
            # abre la ficha hecha con TMDb. Nunca se sale de la aplicación.
            con_ficha = bool(p.get("id")) and (not p.get("tmdb_id") or p.get("con_ficha")
                                               or p["id"] in estado["rec"].fichas)
            if con_ficha:
                al_pulsar = lambda e, s=p["id"]: ir(abrir_ficha, s)
            elif p.get("tmdb_id"):
                al_pulsar = lambda e, t=p["tmdb_id"]: ir(abrir_ficha_tmdb, t)
            else:
                al_pulsar = None
            piezas.append(ft.Container(
                width=110, ink=bool(al_pulsar), tooltip=p.get("ayuda"),
                on_click=al_pulsar,
                content=ft.Column([
                    poster(p.get("poster"), 110, 165, CAJA_TUYA if p.get("actual") else None),
                    ft.Text(p["titulo"], size=12, color=AZUL, weight=ft.FontWeight.BOLD,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(p.get("pie", ""), size=11, color=GRIS),
                ], spacing=3)))
        return ft.Row(piezas, spacing=12, scroll=ft.ScrollMode.AUTO,
                      vertical_alignment=ft.CrossAxisAlignment.START)

    def pie_de(p, primero=None):
        partes = [x for x in (primero, str(p["anio"]) if p.get("anio") else None) if x]
        if p.get("tu_nota") is not None:
            partes.append(f"tu nota {nota_corta(p['tu_nota'])}")
        elif p.get("vista"):
            partes.append("vista")
        return " · ".join(partes)

    # ---------- votar ----------

    def confirmar_quitar(pid, v, al_quitar, al_cancelar):
        """La pregunta de «Quitar mi nota» (en la ficha y en las tarjetas). Al confirmar,
        la película queda sin tu nota: deja de contar como vista, se apunta para tus otros
        equipos y, si FilmAffinity la tenía y está activado, se quita también allí."""
        en_fa = v.get("en_fa") is not None
        con_fa = en_fa and config.leer("votar_en_fa", "si") != "no"

        def si(e):
            titulo = (estado["rec"].fichas.get(pid) or (None,))[0] or "la película"
            estado["rec"].quitar_voto(pid)
            avisar_barra(f"Quitada tu nota de «{titulo}».")
            if con_fa:
                enviar_votos_a_fa(al_terminar=lambda texto, bien: al_quitar())
            al_quitar()

        pregunta = ("¿Quitar tu nota? También se quitará en FilmAffinity." if con_fa else
                    "¿Quitar tu nota? En FilmAffinity se quedará como está "
                    "(poner los votos allí está desactivado en Ajustes)." if en_fa else
                    "¿Quitar tu nota?")
        return [ft.Text(pregunta, size=13, color=TEXTO),
                ft.Row([ft.Button("Sí, quitarla", on_click=si,
                                  style=ft.ButtonStyle(bgcolor=CAJA_TUYA, color=SOBRE_ACENTO)),
                        enlace("Cancelar", lambda e: al_cancelar())], spacing=14,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER)]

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

            def guardar(n):
                estado["rec"].votar(pid, n)
                # Al acabar, se vuelve a pintar: antes se quedaba «aún no está puesto en
                # FilmAffinity» aunque ya lo estuviera
                enviar_votos_a_fa(al_terminar=lambda texto, bien: pintar())
                pintar()

            def casilla(n):
                # Del 1 al 10 y sin decimales, como en FilmAffinity; un clic vota
                elegida = editando and v["nota"] is not None and round(v["nota"]) == n
                return ft.Container(
                    width=34, height=34, border_radius=4, ink=True,
                    bgcolor=CAJA_TUYA if elegida else None,
                    border=ft.Border.all(1, CAJA_TUYA), alignment=ft.Alignment(0, 0),
                    tooltip=f"Votar un {n}", on_click=lambda e: guardar(n),
                    content=ft.Text(str(n), size=14, weight=ft.FontWeight.BOLD,
                                    color=SOBRE_ACENTO if elegida else CAJA_TUYA))

            def casillas():
                return [ft.Row([casilla(n) for n in range(1, 6)], spacing=6),
                        ft.Row([casilla(n) for n in range(6, 11)], spacing=6)]

            if v["nota"] is None and not editando:
                if v.get("quitar_fa") is not None:
                    controles.append(ft.Text(
                        "Quitando tu nota también en FilmAffinity..."
                        if estado.get("enviando_votos") else
                        f"Le quitaste la nota; en FilmAffinity aún tiene un "
                        f"{nota_corta(v['quitar_fa'])}.", size=12, color=GRIS, italic=True))
                controles += [ft.Text("¿La has visto? Vótala", size=13, color=ETIQUETA,
                                      weight=ft.FontWeight.BOLD)]
                controles += casillas()
                controles.append(botones_marca(pid, f["marca"]))
            elif not editando:
                pie = "tu nota"
                if v["local"] and v["en_fa"] is not None and v["en_fa"] != v["nota"]:
                    pie += f" (en FA: {v['en_fa']})"
                cuando = fecha_larga(estado["rec"].votos.get(pid, (None, None))[1])
                controles.append(ft.Container(
                    caja_nota(nota_corta(v["nota"]), pie, CAJA_TUYA, grande=True),
                    tooltip=f"La votaste el {cuando}" if cuando else None))
                if cuando:
                    controles.append(ft.Text(f"Votada el {cuando}", size=12, color=GRIS))
                if v["pendiente_fa"]:
                    # Votada aquí, pero FilmAffinity aún no lo tiene
                    aviso_fa = ft.Text(
                        f"Enviando tu {v['para_fa']} a FilmAffinity..."
                        if estado.get("enviando_votos") else
                        f"Tu {v['para_fa']} aún no está puesto en FilmAffinity.", size=12,
                        color=AZUL, weight=ft.FontWeight.BOLD,
                        tooltip="Kinora pasa tus votos a FilmAffinity solo, unos segundos "
                                "después de votar. Si no ha podido, lo verás aquí.")
                    rueda = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)

                    def al_terminar(texto, bien):
                        rueda.visible = False
                        if bien:
                            pintar()
                            return
                        aviso_fa.value = texto
                        boton_fa.visible = True
                        refrescar()

                    def enviar_ya(e):
                        boton_fa.visible = False
                        rueda.visible = True
                        aviso_fa.value = ("Enviando a FilmAffinity... Si te pide iniciar sesión, se abrirá "
                                          "su ventanita: entra y seguirá solo.")
                        refrescar()
                        enviar_votos_a_fa(0, al_terminar)
                    boton_fa = enlace("Reintentar ahora", enviar_ya)
                    controles += [aviso_fa, ft.Row([rueda, boton_fa], spacing=8)]
                controles.append(ft.Row([enlace("Cambiar mi nota", lambda e: pintar(True)),
                                         enlace("Quitar mi nota", lambda e: pintar("quitar"))],
                                        spacing=14))
            elif editando == "quitar":
                controles.append(caja_nota(nota_corta(v["nota"]), "tu nota", CAJA_TUYA,
                                           grande=True))
                controles += confirmar_quitar(pid, v, pintar, lambda: pintar())
            else:
                controles += [ft.Text("Tu nueva nota", size=13, color=ETIQUETA,
                                      weight=ft.FontWeight.BOLD)]
                controles += casillas()
                controles.append(enlace("Cancelar", lambda e: pintar()))
            caja.controls = controles
            refrescar()

        pintar()
        return caja

    # ---------- ficha de una película ----------

    def abrir_ficha(pid):
        if pid < 0:              # marcada desde una ficha de TMDb
            estado["actual"] = (abrir_ficha_tmdb, (-pid,))
            abrir_ficha_tmdb(-pid)
            return
        rec = estado["rec"]
        f = rec.ficha(pid)

        # Columna izquierda: póster (al pasar el ratón, la galería), notas y enlaces
        izquierda = [poster_con_galeria(pid, f["poster"])]
        notas = []
        if f["nota_fa"]:
            notas.append(caja_nota(f["nota_fa"],
                                   f"{miles(f['votos_fa'])} votos" if f["votos_fa"] else None,
                                   grande=True))
        if notas:
            izquierda.append(ft.Row(notas, spacing=10))
        izquierda.append(bloque_voto(pid, f))
        izquierda.append(control_listas(pid))
        if f["historial"]:
            antes = ", ".join(str(h[0]) for h in f["historial"])
            izquierda.append(ft.Text(f"Antes le diste: {antes}", size=12, color=GRIS))
        if f["nota_tmdb"]:
            izquierda.append(ft.Text(f"TMDb: {nota_es(f['nota_tmdb'])}", size=12, color=GRIS))
        izquierda.append(bloque_ver_vlc(pid, f))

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
            if not texto_fa:
                return None
            # Solo con el texto de FilmAffinity: cada nombre busca sus películas
            nombres = [{"id": n.strip(), "nombre": n.strip()}
                       for n in str(texto_fa).split(",") if n.strip()]
            return enlaces_lista(nombres, buscar_nombre, maximo)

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
            campo("Diseño de producción", personas("Diseño de producción")),
            campo("Vestuario", personas("Vestuario")),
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

        bloques.append(bloque_te_recordara(pid))
        hueco_amigos = bloque_amigos(pid)
        if hueco_amigos:
            bloques.append(hueco_amigos)
        bloques.append(bloque_donde_ver(fa_id=pid))

        if f["palabras"]:
            piezas = []
            for i, p in enumerate(f["palabras"]):
                if i:
                    piezas.append(ft.Text("·", color=GRIS, size=13))
                piezas.append(enlace(p["nombre"],
                                     lambda e, i=p["id"], n=p["nombre"]: ir(abrir_etiqueta, i, n)))
            bloques.append(panel(ft.Row(piezas, wrap=True, spacing=6, run_spacing=4),
                                 "Palabras clave"))

        relacionadas = rec.relacionadas(pid)
        if relacionadas:
            for r in relacionadas:
                r["ayuda"] = " · ".join(r["razones"]) or None
            bloques.append(panel(ft.Column([
                ft.Text("Pasa el ratón por encima para ver qué las une y por qué te las "
                        "propongo.", size=12, color=GRIS),
                tira(relacionadas)], spacing=8),
                "Relacionadas que probablemente te gusten"))
        elif f["parecidas"]:
            bloques.append(panel(tira([{**p, "pie": "vista" if p["vista"] else ""}
                                       for p in f["parecidas"]]),
                                 "Si te gusta, prueba también"))

        bloques.append(panel_arbol(pid))
        bloques.append(panel_estetica(pid))
        pintar_vista(bloques)
        completar_al_momento(pid)

    def interesa_tmdb(pid):
        """«Me interesa» para una película que solo conocemos por TMDb (id en negativo)."""
        caja = ft.Row(spacing=12, wrap=True)

        def pintar():
            marcada = estado["rec"].marca(pid) == "interesa"
            if marcada:
                caja.controls = [ft.Text("En tu lista «Me interesan»", color=VERDE, size=12,
                                         weight=ft.FontWeight.BOLD),
                                 enlace("Quitar", lambda e: cambiar(False))]
            else:
                caja.controls = [boton_me_interesa(lambda: cambiar(True))]

        def cambiar(si):
            if si:
                estado["rec"].marcar(pid, "interesa")
            else:
                estado["rec"].quitar_marca(pid)
            pintar()
            pintar_botones()
            page.update()
        pintar()
        return caja

    def abrir_ficha_tmdb(tmdb_id):
        """Ficha de una película que aún no está en tu base de datos, con los datos de TMDb.
        Si ya la tenemos emparejada con FilmAffinity, abre su ficha de siempre."""
        rec = estado["rec"]
        cache = estado.setdefault("fichas_tmdb", {})
        d = cache.get(tmdb_id)
        if d is None:
            pintar_vista([ft.Row([boton_volver()]), cargando_texto("Buscando la película en TMDb...")])

            def tarea():
                fa = al_momento.fa_de_tmdb(tmdb_id)
                datos = al_momento.ficha_tmdb(tmdb_id)
                cache[tmdb_id] = datos or {}
                if fa and fa in rec.fichas:
                    cache[tmdb_id]["fa_id"] = fa
                if estado["actual"] == (abrir_ficha_tmdb, (tmdb_id,)):
                    abrir_ficha_tmdb(tmdb_id)
            en_hilo(tarea)
            return
        if d.get("fa_id"):
            estado["actual"] = (abrir_ficha, (d["fa_id"],))
            abrir_ficha(d["fa_id"])
            return
        if not d:
            pintar_vista([ft.Row([boton_volver()]), ft.Text(
                "No he podido traer esta película de TMDb. Comprueba la conexión y vuelve a "
                "intentarlo.", color=GRIS, size=14)])
            return

        def gente(lista, maximo=None):
            piezas = []
            for i, x in enumerate((lista or [])[:maximo]):
                if i:
                    piezas.append(ft.Text(",", color=GRIS, size=13))
                piezas.append(enlace(x["nombre"], lambda e, i=x["id"]: ir(abrir_persona, i)))
            return ft.Row(piezas, wrap=True, spacing=4, run_spacing=4) if piezas else None

        def enlaces_generos_tmdb(generos):
            piezas = []
            for i, g in enumerate(generos or []):
                if i:
                    piezas.append(ft.Text("|", color=GRIS, size=13))
                piezas.append(enlace(g, lambda e, g=g: ir(abrir_etiqueta, f"tmdbgen:{g}", g)))
            return ft.Row(piezas, wrap=True, spacing=6, run_spacing=4) if piezas else None

        equipo = d.get("equipo") or {}
        izquierda = [poster_con_galeria(-tmdb_id, f"{POSTER_GRANDE}{d['poster']}"
                                        if d.get("poster") else None)]
        if d.get("nota") and d.get("votos"):
            izquierda.append(caja_nota(float(d["nota"]), f"TMDb · {miles(d['votos'])} votos",
                                       grande=True))
        if sin_fa.activo():
            izquierda.append(ft.Text("Tu nota", size=13, color=ETIQUETA,
                                     weight=ft.FontWeight.BOLD))
            izquierda.append(votos_rapidos(tmdb_id))
        izquierda.append(interesa_tmdb(-tmdb_id))
        izquierda.append(control_listas(-tmdb_id))
        if not sin_fa.activo():
            izquierda.append(ft.Text("Aún no está en tu base de datos: estos son los datos "
                                     "de TMDb.", size=12, color=GRIS))
        campos = [c for c in (
            campo("Título original", d.get("original") if d.get("original") != d.get("titulo")
                  else None),
            campo("Año", d.get("anio")),
            campo("Duración", f"{d['duracion']} min." if d.get("duracion") else None),
            campo("País", ", ".join(d.get("paises") or []) or None),
            campo("Dirección", gente(equipo.get("Dirección"))),
            campo("Guion", gente(equipo.get("Guion"), 4)),
            campo("Obra original", gente(equipo.get("Obra original"), 3)),
            campo("Música", gente(equipo.get("Música"), 3)),
            campo("Fotografía", gente(equipo.get("Fotografía"), 3)),
            campo("Reparto", gente(d.get("reparto"))),
            campo("Género", enlaces_generos_tmdb(d.get("generos"))),
            campo("Sinopsis", d.get("sinopsis") or None),
        ) if c]
        titulo = d.get("titulo") or ""
        bloques = [ft.Row([boton_volver()]), panel(ft.Column([
            ft.Text(titulo, size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Row([ft.Column(izquierda, spacing=10, width=230),
                    ft.Column(campos, spacing=10, expand=True)],
                   vertical_alignment=ft.CrossAxisAlignment.START, spacing=20),
        ], spacing=14))]
        bloques.append(bloque_donde_ver(tmdb_id=tmdb_id))
        if d.get("recomendadas"):
            bloques.append(panel(tira([
                {**p, "id": None, "pie": str(p["anio"] or ""),
                 "poster": f"{POSTER_GRANDE}{p['poster']}" if p.get("poster") else None}
                for p in d["recomendadas"]]), "Si te gusta, prueba también"))
        pintar_vista(bloques)

    def poster_con_galeria(pid, url):
        """El póster de la ficha: al pasar el ratón invita a abrir la galería de imágenes."""
        aviso = ft.Container(
            width=220, height=330, bgcolor="#99000000", visible=False,
            alignment=ft.Alignment(0, 0),
            content=ft.Column([
                ft.Icon(ft.Icons.PHOTO_LIBRARY_OUTLINED, color="#ffffff", size=40),
                ft.Text("Ver galería", color="#ffffff", size=16, weight=ft.FontWeight.BOLD),
                ft.Text("fotogramas y carteles", color="#e6e6e6", size=12),
            ], spacing=6, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER))

        def al_pasar(e):
            aviso.visible = e.data in (True, "true")
            aviso.update()
        return ft.Container(
            content=ft.Stack([poster(url, 220, 330), aviso], width=220, height=330),
            on_hover=al_pasar, on_click=lambda e: ir(abrir_galeria, pid), ink=False,
            tooltip=None)

    # ---------- galería de imágenes ----------

    IMAGEN_GRANDE = "https://image.tmdb.org/t/p/w1280"
    IMAGEN_ORIGINAL = "https://image.tmdb.org/t/p/original"
    IMAGEN_MINI = "https://image.tmdb.org/t/p/w300"

    def abrir_galeria(pid, tipo="fotogramas"):
        rec = estado["rec"]
        if pid < 0:
            t = estado.setdefault("fichas_tmdb", {}).get(-pid) or {}
            breve = {"titulo": t.get("titulo") or "", "anio": t.get("anio")}
        else:
            breve = rec._fila(pid)
        titulo = breve["titulo"]
        if breve.get("anio") and str(breve["anio"]) not in titulo:
            titulo += f" ({breve['anio']})"
        cabecera = [ft.Row([boton_volver()]),
                    ft.Text(titulo, size=26, weight=ft.FontWeight.BOLD, color=TEXTO)]
        datos = al_momento_cacheado(pid)
        if datos is None:
            pintar_vista(cabecera + [cargando_texto("Buscando sus mejores imágenes...")])

            def tarea():
                d = (al_momento.imagenes(pid, tmdb_id=-pid) if pid < 0
                     else al_momento.imagenes(pid))
                estado.setdefault("galerias", {})[pid] = d or {"fotogramas": [], "carteles": []}
                if estado["actual"] and estado["actual"][0] == abrir_galeria \
                        and estado["actual"][1][0] == pid:
                    abrir_galeria(pid, tipo)
            en_hilo(tarea)
            return
        imagenes = datos.get(tipo) or []
        otro = "carteles" if tipo == "fotogramas" else "fotogramas"
        if not imagenes and datos.get(otro):
            tipo, otro, imagenes = otro, tipo, datos[otro]
        if not imagenes:
            pintar_vista(cabecera + [ft.Text(
                "TMDb no tiene imágenes de esta película (o aún no sé cuál es en TMDb).",
                color=GRIS, size=14)])
            return

        actual = {"i": 0}
        vertical = tipo == "carteles"
        alto = 470
        grande = ft.Image(src=IMAGEN_GRANDE + imagenes[0]["ruta"], height=alto,
                          fit=ft.BoxFit.CONTAIN, gapless_playback=True)
        contador = ft.Text("", size=13, color=GRIS)
        completa = enlace("Ver a tamaño completo", url=IMAGEN_ORIGINAL + imagenes[0]["ruta"])
        miniaturas = ft.Row(spacing=8, scroll=ft.ScrollMode.AUTO)

        def mini(i, img):
            ancho = 60 if vertical else 160
            return ft.Container(
                content=ft.Image(src=IMAGEN_MINI + img["ruta"], width=ancho, height=90,
                                 fit=ft.BoxFit.COVER),
                border=ft.Border.all(3, CAJA_TUYA if i == actual["i"] else "#00000000"),
                border_radius=3, on_click=lambda e: ir_a(i), ink=True)

        def ir_a(i):
            actual["i"] = i % len(imagenes)
            img = imagenes[actual["i"]]
            grande.src = IMAGEN_GRANDE + img["ruta"]
            completa.url = IMAGEN_ORIGINAL + img["ruta"]
            contador.value = f"{actual['i'] + 1} de {len(imagenes)}"
            miniaturas.controls = [mini(j, x) for j, x in enumerate(imagenes)]
            page.update()
            # que la miniatura elegida quede a la vista
            ancho = (60 if vertical else 160) + 8 + 6
            try:
                page.run_task(miniaturas.scroll_to,
                              offset=max(0, actual["i"] * ancho - 3 * ancho), duration=200)
            except Exception:
                pass

        estado["galeria"] = {"mover": lambda paso: ir_a(actual["i"] + paso)}

        def flecha(icono, paso):
            return ft.IconButton(icono, icon_size=36, icon_color="#ffffff",
                                 style=ft.ButtonStyle(bgcolor="#66000000"),
                                 on_click=lambda e: ir_a(actual["i"] + paso))

        arrastre = {"x": 0.0}

        def al_arrastrar(e):
            arrastre["x"] += e.primary_delta or 0

        def al_soltar(e):
            # Arrastrar (o deslizar) hacia la izquierda pasa a la siguiente, como en un móvil
            x, v = arrastre["x"], e.primary_velocity or 0
            arrastre["x"] = 0.0
            if x < -60 or v < -400:
                ir_a(actual["i"] + 1)
            elif x > 60 or v > 400:
                ir_a(actual["i"] - 1)

        deslizable = ft.GestureDetector(
            content=ft.Container(grande, alignment=ft.Alignment(0, 0)),
            on_horizontal_drag_update=al_arrastrar, on_horizontal_drag_end=al_soltar,
            mouse_cursor=ft.MouseCursor.GRAB, expand=True)

        visor = ft.Container(
            bgcolor="#111111", border_radius=16, padding=10, height=alto + 20,
            content=ft.Row([flecha(ft.Icons.CHEVRON_LEFT, -1),
                            deslizable,
                            flecha(ft.Icons.CHEVRON_RIGHT, 1)],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER))
        pestanas_galeria = []
        for clave, nombre in (("fotogramas", "Fotogramas"), ("carteles", "Carteles")):
            n = len(datos.get(clave) or [])
            if not n:
                continue
            if clave == tipo:
                pestanas_galeria.append(ft.Text(f"{nombre} ({n})", size=14, color=TEXTO,
                                                weight=ft.FontWeight.BOLD))
            else:
                pestanas_galeria.append(enlace(
                    f"{nombre} ({n})", lambda e, c=clave: abrir_galeria_tipo(pid, c)))
        pintar_vista(cabecera + [
            ft.Row(pestanas_galeria + [ft.Container(expand=True), contador, completa],
                   spacing=18, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            visor,
            miniaturas,
            ft.Text("Pasa las imágenes arrastrándolas con el ratón o con las flechas izquierda/derecha. "
                    "Esc para volver a la ficha. "
                    "Imágenes de TMDb.", size=11, color=GRIS, italic=True),
        ])
        ir_a(0)

    def abrir_galeria_tipo(pid, tipo):
        # Cambiar de fotogramas a carteles no es una página nueva: Volver sigue yendo a la ficha
        estado["actual"] = (abrir_galeria, (pid, tipo))
        abrir_galeria(pid, tipo)

    def al_momento_cacheado(pid):
        return estado.setdefault("galerias", {}).get(pid)

    def boton_enviar_ahora():
        """Botón de «Por votar en FA»: enseña que está enviando y cómo ha ido, y al acabar
        rehace la lista (las que ya están puestas desaparecen)."""
        rueda = ft.ProgressRing(width=16, height=16, stroke_width=2, color=CAJA_MEDIA,
                                visible=False)
        aviso = ft.Text("", size=12, color=GRIS, width=210, visible=False)
        boton = ft.Button("Enviar ahora",
                          style=ft.ButtonStyle(bgcolor=CAJA_MEDIA, color=SOBRE_OSCURO))

        def al_terminar(texto, bien):
            rueda.visible = False
            boton.disabled = False
            aviso.value = texto or "Hecho."
            aviso.color = VERDE if bien else NARANJA
            try:
                caja.update()
            except Exception:
                pass
            if estado["seccion"] == "Por votar en FA" and not estado["actual"]:
                time.sleep(1.5)
                recargar()

        def pulsar(e):
            boton.disabled = True
            rueda.visible = True
            aviso.visible = True
            aviso.color = GRIS
            aviso.value = ("Enviando a FilmAffinity... Si te pide iniciar sesión, "
                           "se abrirá su ventanita.")
            caja.update()
            enviar_votos_a_fa(0, al_terminar)

        boton.on_click = pulsar
        caja = ft.Column([ft.Row([rueda, boton], spacing=8,
                                 vertical_alignment=ft.CrossAxisAlignment.CENTER), aviso],
                         spacing=4, horizontal_alignment=ft.CrossAxisAlignment.END)
        return caja

    def enviar_votos_a_fa(espera=4, al_terminar=None):
        """Pasa a FilmAffinity los votos pendientes (votar_fa.py), unos segundos después del
        último voto para juntar los que pongas seguidos. al_terminar(texto, bien), si se da,
        recibe el resultado (para enseñarlo en la ficha)."""
        def contar(texto, bien=False):
            avisar_barra(texto)
            if al_terminar:
                try:
                    al_terminar(texto, bien)
                except Exception:
                    pass
        if config.leer("votar_en_fa", "si") == "no":
            contar("Está desactivado en Ajustes («Poner también en FilmAffinity los votos...»).")
            return
        estado["voto_pendiente"] = time.time()
        if estado.get("enviando_votos"):
            estado.setdefault("al_terminar_votos", []).append(contar)
            return
        estado["enviando_votos"] = True
        estado["al_terminar_votos"] = [contar]

        def avisar_a_todos(texto, bien):
            for funcion in estado.pop("al_terminar_votos", []):
                funcion(texto, bien)

        def tarea():
            try:
                while time.time() - estado["voto_pendiente"] < espera:
                    time.sleep(0.5)
                while True:
                    rec = estado["rec"]
                    pendientes = rec.votos_pendientes_fa() if rec else []
                    if not pendientes:
                        avisar_a_todos("No queda ningún voto por pasar a FilmAffinity.", True)
                        return
                    avisar_barra(("Quitando tu nota en FilmAffinity: "
                                  if pendientes[0].get("quitar") else "Votando en FilmAffinity: ")
                                 + pendientes[0]["titulo"]
                                 + (f" y {len(pendientes) - 1} más" if len(pendientes) > 1
                                    else "") + "...")
                    # Nota -1: quitarla (en FilmAffinity, «No vista»)
                    resultado = pedir_votos_fa(
                        [{"id": p["id"], "nota": -1 if p.get("quitar") else p["para_fa"]}
                         for p in pendientes])
                    sin_respuesta = "sin respuesta"
                    if not resultado:
                        # votar_fa no llegó a contestar: su último mensaje dice por qué
                        try:
                            lineas = [x.strip() for x in (CARPETA / "datos" / "votar_fa.log")
                                      .read_text(encoding="utf-8", errors="replace")
                                      .splitlines() if x.strip()]
                            if lineas:
                                sin_respuesta = lineas[-1][:140]
                        except OSError:
                            pass
                    hechos, fallos = 0, []
                    for p in pendientes:
                        r = resultado.get(str(p["id"]))
                        if r == "ok" and p.get("quitar"):
                            estado["rec"].quitado_en_fa(p["id"])
                            hechos += 1
                        elif r == "ok":
                            estado["rec"].voto_en_fa(p["id"], p["para_fa"])
                            hechos += 1
                        else:
                            fallos.append(f"{p['titulo']}: {r or sin_respuesta}")
                    if fallos:
                        texto = (f"No he podido ponerlo en FilmAffinity ({fallos[0].split(': ', 1)[-1]})."
                                 if len(pendientes) == 1 else
                                 f"FilmAffinity: {hechos} votos puestos; no he podido con "
                                 f"{len(fallos)} ({fallos[0]}). Siguen en «Por votar en FA».")
                        avisar_barra(texto)
                        avisar_a_todos(texto, False)
                    else:
                        texto = (("Nota quitada" if all(p.get("quitar") for p in pendientes)
                                  else "Votado") + f" en FilmAffinity a las {datetime.now():%H:%M}"
                                 + (f" ({hechos} votos)." if hechos > 1 else "."))
                        avisar_barra(texto)
                        avisar_a_todos(texto, True)
                        amigos_si_toca(hay_sesion=True, espera=5)
                    pintar_botones()
                    botones.update()
                    # Si mientras tanto has votado otra, otra vuelta; si no, fin
                    if fallos or estado["voto_pendiente"] < time.time() - 60:
                        return
            except Exception as error:          # que nunca se quede «enviando» para siempre
                avisar_a_todos(f"No he podido ponerlo en FilmAffinity ({error}).", False)
            finally:
                estado["enviando_votos"] = False
                if estado.get("al_terminar_votos"):    # quien llegó a última hora
                    avisar_a_todos("", True)
        en_hilo(tarea)

    turno_ayudante = threading.Lock()     # un encargo cada vez (votos o conectar)

    def pedir_votos_fa(votos):
        """Pasa los votos al ayudante de FilmAffinity (votar_fa.py) y espera su respuesta."""
        r = pedir_al_ayudante({"votos": votos}, 900)
        return (r or {}).get("votos") or {}

    def permitir_al_frente(pid):
        """Windows solo deja ponerse delante al programa que está delante: la ventana de
        Kinora le cede ese permiso al ayudante, para que su ventanita de FilmAffinity
        (iniciar sesión) salga en primer plano y no escondida detrás."""
        if os.name != "nt":
            return
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(pid)
            if not config.CONGELADA:     # con Python del .venv, el proceso real es otro
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass

    def amigos_si_toca(hay_sesion=False, espera=0):
        """Lee la lista de amigos de FilmAffinity si nunca se leyó o hace más de 7 días, en
        cuanto hay sesión (al conectar, al empezar, al abrir o tras votar). Sin sesión, no
        insiste hasta mañana; si FilmAffinity ha frenado, espera (amigos.toca_leer_lista).
        Avisa en la barra de las altas y las bajas."""
        if CAPTURAS or sin_fa.activo() or estado.get("leyendo_amigos"):
            return
        estado["leyendo_amigos"] = True

        def tarea():
            try:
                time.sleep(espera)
                if not config.mi_usuario() or not amigos.toca_leer_lista(hay_sesion):
                    return
                r = pedir_al_ayudante({"orden": "amigos"}, 240)
                resultado = amigos.aplicar_lectura((r or {}).get("amigos")
                                                   or {"error": "sin respuesta"})
                texto = amigos.texto_cambios(resultado)
                if texto:
                    avisar_barra(texto)
            except Exception as error:          # nunca debe molestar
                print("amigos:", repr(error))
            finally:
                estado["leyendo_amigos"] = False
        en_hilo(tarea)

    def precalentar_ayudante():
        """Arranca ya el ayudante de FilmAffinity (oculto), para que al pulsar «Conectar»
        la ventanita salga al momento. Solo en la bienvenida, donde se va a necesitar: en
        un equipo modesto no conviene tener el navegador abierto sin motivo."""
        ayudante = estado.get("ayudante_fa")
        if CAPTURAS or (ayudante is not None and ayudante.poll() is None):
            return
        en_hilo(lambda: pedir_al_ayudante({"votos": []}, 60))

    def pedir_al_ayudante(pedido, espera):
        """Encarga algo al ayudante de FilmAffinity (votar_fa.py) y espera su respuesta.
        El ayudante se queda abierto, oculto, mientras lo esté la ventana: así la sesión
        de FilmAffinity (la de conectar y la de votar, que es la misma) se conserva y no
        hay que iniciarla en cada voto. Devuelve su respuesta, o None."""
        with turno_ayudante:
            entrada = CARPETA / "datos" / "votos_para_fa.json"
            salida = CARPETA / "datos" / "votos_en_fa.json"
            turno = time.time_ns()
            entrada.parent.mkdir(parents=True, exist_ok=True)   # en un equipo nuevo no existe
            salida.unlink(missing_ok=True)
            entrada.write_text(json.dumps({"turno": turno, **pedido}), encoding="utf-8")
            ayudante = estado.get("ayudante_fa")
            if ayudante is None or ayudante.poll() is not None:
                extra = ({"creationflags": subprocess.CREATE_NO_WINDOW}
                         if os.name == "nt" else {})
                # Lo que diga votar_fa queda en datos/votar_fa.log, por si hay que mirar
                registro = open(CARPETA / "datos" / "votar_fa.log", "w", encoding="utf-8",
                                errors="replace")
                # En UTF-8: si no, Windows escribe las tildes a su manera y el log no se leía
                entorno = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
                ayudante = estado["ayudante_fa"] = subprocess.Popen(
                    config.comando("votar_fa", str(entrada), str(salida), str(os.getpid())),
                    cwd=CARPETA, stdout=registro, stderr=subprocess.STDOUT, env=entorno,
                    **extra)
            permitir_al_frente(ayudante.pid)
            fin = time.time() + espera
            while time.time() < fin:
                try:
                    r = json.loads(salida.read_text(encoding="utf-8"))
                    if r.get("turno") == turno and r.get("fin"):
                        return r
                except (OSError, ValueError, AttributeError):
                    pass
                if ayudante.poll() is not None:          # se ha cerrado sin contestar
                    time.sleep(0.5)
                    try:
                        r = json.loads(salida.read_text(encoding="utf-8"))
                        return r if r.get("turno") == turno else None
                    except (OSError, ValueError, AttributeError):
                        return None
                time.sleep(1)
            return None

    def buscar_nombre(nombre):
        # Si la persona está en la base de datos, se abre su página (y la flecha atrás
        # sigue funcionando); si no, se buscan sus películas
        clave = sin_acentos(nombre).replace("-", " ").split()
        for p in estado["rec"].buscar_personas(nombre) if estado["rec"] else []:
            if sin_acentos(p["nombre"]).replace("-", " ").split() == clave:
                ir(abrir_persona, p["id"])
                return
        buscador.value = nombre
        buscador.update()
        buscar(nombre)

    def completar_al_momento(pid):
        """Si a la película le faltan reparto, equipo o palabras clave (TMDb aún no ha
        llegado a ella), se piden ahora y se vuelve a pintar la ficha."""
        if pid in estado.setdefault("completadas", set()):
            return
        estado["completadas"].add(pid)

        def tarea():
            if not al_momento.falta_ficha(pid) or not al_momento.completar_ficha(pid):
                return
            rec = estado["rec"]
            if rec:
                rec.refrescar_pelicula(pid)
            if estado["actual"] == (abrir_ficha, (pid,)):
                abrir_ficha(pid)
        en_hilo(tarea)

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

    def abrir_etiqueta(eid, nombre=None):
        rec = estado["rec"]
        g = rec.pagina_etiqueta(eid, nombre)
        linea = f"Conozco {g['total']} películas · has visto {len(g['vistas'])}"
        if g["tu_media"] is not None:
            linea += f" · tu nota media: {nota_es(g['tu_media'])}"
        cabecera = [ft.Text(g["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                    ft.Text(linea, color=GRIS, size=14)]
        # Un tema o grupo de FilmAffinity del que solo conocemos unas pocas películas:
        # se puede pedir al gestor que la traiga entera (a su ritmo tranquilo de siempre)
        if g.get("tipo") in ("tema", "grupo") and g.get("fa_id"):
            if universos.descargando(g["tipo"], g["fa_id"]):
                cabecera.append(ft.Text(
                    "La actualizo entera desde FilmAffinity una vez al mes.", color=GRIS,
                    size=12))
            else:
                aviso = ft.Text("", color=GRIS, size=12)

                def traer(e, t=g["tipo"], i=g["fa_id"], n=g["nombre"]):
                    universos.anadir(t, i, n)
                    aviso.value = ("Apuntada. El gestor la traerá entera en su próxima pasada, "
                                   "a su ritmo tranquilo; puedes quitarla en Ajustes.")
                    traer_enlace.visible = False
                    page.update()
                traer_enlace = enlace("Traer todas sus películas de FilmAffinity", traer)
                cabecera += [traer_enlace, aviso]
        cabecera.append(enlace("Ver en el tiempo", lambda e: ir(
            abrir_cronograma, f"{g['nombre']} en el tiempo",
            "Las que has visto y las que más encajan contigo de las que te faltan, por "
            "décadas.", [v["id"] for v in g["vistas"]] + [r["id"] for r in
                                                           g["recomendadas"][:40]])))
        controles = [ft.Row([boton_volver()]), panel(ft.Column(cabecera, spacing=6))]

        # Maratón: cinco para ver seguidas (su página, con el orden y el progreso), y las
        # cruzadas con sus vecinas
        m = universos.maraton(rec, eid)
        if m:
            abrir_m = lambda e=None: ir(abrir_maraton, eid)
            piezas = [ft.Row([
                ft.Container(poster(f.get("poster"), 56, 84), opacity=0.45 if f["vista"] else 1,
                             tooltip=f["titulo"], ink=True, on_click=abrir_m)
                for f in m["peliculas"]], spacing=6),
                ft.Row([ft.Text(texto_progreso(m) + " " + texto_orden(m), color=GRIS, size=13,
                                expand=True),
                        boton_azul("Ver maratón", ft.Icons.PLAYLIST_PLAY, abrir_m)],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER)]
        else:
            piezas = [ft.Text("Aún no conozco bastantes películas sin ver de esta corriente "
                              "para montarte una maratón.", color=GRIS, size=13)]
        cruzadas = universos.cruces(rec, eid, 3, [v for v in g["vecinas"]
                                                  if not v["id"].startswith("tmdbgen:")])
        if cruzadas:
            fila_cruces = [ft.Text("Cruzada con:", color=GRIS, size=13)]
            for i, c in enumerate(cruzadas):
                if i:
                    fila_cruces.append(ft.Text("·", color=GRIS, size=13))
                fila_cruces.append(enlace(c["nombre"], lambda e, x=c["id"]: ir(abrir_maraton, x)))
            piezas.append(ft.Row(fila_cruces, spacing=6, wrap=True))
        controles.append(panel(ft.Column(piezas, spacing=10), f"Maratón de {g['nombre']}"))

        # Su universo
        if g["vecinas"]:
            piezas = []
            for v in g["vecinas"]:
                piezas.append(ft.Container(
                    border=ft.Border.all(1, LINEA), border_radius=14,
                    padding=ft.Padding(10, 4, 10, 4),
                    tooltip=f"{v['tipo']} · {v['comunes']} películas en común de {v['total']}",
                    content=enlace(v["nombre"],
                                   lambda e, i=v["id"], n=v["nombre"]: ir(abrir_etiqueta, i, n))))
            controles.append(panel(ft.Column([
                ft.Text("Las corrientes que más películas comparten con esta. Pulsa una para "
                        "saltar a su universo.", size=12, color=GRIS),
                ft.Row(piezas, wrap=True, spacing=8, run_spacing=8)], spacing=8),
                "Corrientes vecinas"))
        if g["puentes"]:
            controles.append(panel(ft.Column([
                ft.Text("Películas que unen esta corriente con sus vecinas.", size=12,
                        color=GRIS),
                tira(g["puentes"])], spacing=8), "Puentes"))
        if g["nombres_clave"]:
            piezas = []
            for i, n in enumerate(g["nombres_clave"]):
                if i:
                    piezas.append(ft.Text("·", color=GRIS, size=13))
                texto = f"{n['nombre']} ({n['cuantas']})"
                if n["persona"]:
                    piezas.append(enlace(texto, lambda e, x=n["persona"]: ir(abrir_persona, x)))
                else:
                    piezas.append(enlace(texto, lambda e, x=n["nombre"]: buscar_nombre(x)))
            controles.append(panel(ft.Row(piezas, wrap=True, spacing=6, run_spacing=4),
                                   "Nombres clave"))

        if g["recomendadas"]:
            controles.append(ft.Text("Lo que te falta, ordenado para ti", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [tarjeta(r, " · ".join(r["razones"])) for r in g["recomendadas"]]
        if g["vistas"]:
            controles.append(ft.Text("Las que has visto", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r) for r in g["vistas"]]
        pintar_vista(controles)

    # ---------- mapa de corrientes ----------

    def tarjeta_corriente(c, ancho=180):
        lineas = [f"Te faltan {c['faltan']}"]
        if c["vistas"]:
            lineas.append(f"has visto {c['vistas']}" + (
                f", media {nota_es(c['media'])}" if c["media"] is not None else ""))
        return ft.Container(
            width=ancho, ink=True, on_click=lambda e, i=c["id"], n=c["nombre"]: ir(
                abrir_etiqueta, i, n),
            tooltip=c["tipo"],
            content=ft.Row([
                poster(c.get("poster"), 54, 80),
                ft.Column([
                    ft.Text(c["nombre"], size=13, color=AZUL, weight=ft.FontWeight.BOLD,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(" · ".join(lineas), size=11, color=GRIS),
                    enlace("Montar maratón", lambda e, i=c["id"]: ir(abrir_maraton, i),
                           tamano=11) if c["faltan"] >= universos.MINIMO_MARATON else
                    ft.Container(),
                ], spacing=2, expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.START))

    def abrir_mapa():
        rec = estado["rec"]
        pintar_vista([ft.Row([boton_volver()]), cargando_texto("Dibujando el mapa...")])

        def tarea():
            todas = universos.mapa(rec)
            if estado["actual"] != (abrir_mapa, ()):
                return
            controles = [ft.Row([boton_volver()]), panel(ft.Column([
                ft.Text("Mapa de corrientes", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                ft.Text(f"{len(todas)} temas y grupos de FilmAffinity, de los que más te "
                        "gustan a los que menos, con las corrientes con las que más se "
                        "cruzan.", color=GRIS, size=14)], spacing=6))]
            for c in todas:
                vecinas = []
                for i, v in enumerate(c["vecinas"]):
                    if i:
                        vecinas.append(ft.Text("·", color=GRIS, size=12))
                    vecinas.append(enlace(v["nombre"], lambda e, i=v["id"], n=v["nombre"]: ir(
                        abrir_etiqueta, i, n), tamano=12))
                controles.append(ft.Container(
                    bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=10,
                    content=ft.Row([
                        tarjeta_corriente(c, 260),
                        ft.Column([ft.Text("Se cruza con", size=11, color=GRIS),
                                   ft.Row(vecinas, wrap=True, spacing=5, run_spacing=2)]
                                  if vecinas else [], spacing=2, expand=True),
                    ], spacing=16, vertical_alignment=ft.CrossAxisAlignment.START)))
            pintar_vista(controles)
        en_hilo(tarea)

    # ---------- maratones ----------

    def texto_orden(m):
        return ("De la más conocida, la puerta de entrada, a la más rara."
                if m["orden"] == "entrada" else "Por orden cronológico.")

    def texto_progreso(m):
        n, vistas = len(m["peliculas"]), m["vistas"]
        if vistas == n:
            return f"Completada: has visto las {n}."
        return f"Llevas {vistas} de {n}." if vistas else f"{n} películas sin ver."

    def tarjeta_maraton(m, ancho=340):
        """Tarjeta de una maratón: nombre, por qué, sus pósters y el botón para verla."""
        abrir = lambda e=None, i=m["id"]: ir(abrir_maraton, i)
        posters = ft.Row([
            ft.Container(poster(f.get("poster"), 56, 84),
                         opacity=0.45 if f["vista"] else 1, tooltip=f["titulo"])
            for f in m["peliculas"]], spacing=6)
        return ft.Container(
            width=ancho, bgcolor=PANEL, border=ft.Border.all(1, LINEA), border_radius=16,
            padding=12, ink=True, on_click=abrir,
            content=ft.Column([
                ft.Text(m["nombre"], size=15, color=AZUL, weight=ft.FontWeight.BOLD,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(m["porque"], size=12, color=GRIS, max_lines=2, height=34,
                        overflow=ft.TextOverflow.ELLIPSIS),
                posters,
                ft.Row([ft.Text(texto_progreso(m), size=12, color=GRIS, expand=True),
                        ft.OutlinedButton("Ver maratón", icon=ft.Icons.PLAYLIST_PLAY,
                                          on_click=abrir,
                                          style=ft.ButtonStyle(color=AZUL))],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ], spacing=8))

    def estanteria_maratones(maratones, explicacion, con_mas=True):
        piezas = [titulo_bloque("Maratones para ti"),
                  ft.Text(explicacion, color=GRIS, size=13),
                  ft.Container(ft.Row([tarjeta_maraton(m) for m in maratones], spacing=14,
                                      scroll=ft.ScrollMode.AUTO,
                                      vertical_alignment=ft.CrossAxisAlignment.START),
                               padding=ft.Padding(0, 6, 0, 0))]
        if con_mas:
            piezas.append(enlace("Ver más maratones", lambda e: ir(abrir_maratones)))
        return ft.Column(piezas, spacing=2)

    def abrir_maratones():
        rec = estado["rec"]
        pintar_vista([ft.Row([boton_volver()]), cargando_texto("Montando maratones...")])

        def tarea():
            todas = universos.maratones_para_ti(rec, 16)
            if estado["actual"] != (abrir_maratones, ()):
                return
            controles = [ft.Row([boton_volver()]), panel(ft.Column([
                ft.Text("Maratones para ti", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                ft.Text("Cinco películas sin ver para ir viendo seguidas: de tus corrientes "
                        "favoritas, de las que mejor votas, del cruce de dos corrientes "
                        "vecinas y de algún director que te gusta. Cada corriente tiene "
                        "además su propia maratón en su página.", color=GRIS, size=14)],
                spacing=6))]
            if not todas:
                controles.append(ft.Text(
                    "Aún no sé bastante de tus gustos para montarte maratones. Marca tus "
                    "corrientes favoritas en Ajustes o vota algunas películas más.",
                    color=GRIS, size=14))
            controles.append(ft.Row([tarjeta_maraton(m) for m in todas], wrap=True,
                                    spacing=14, run_spacing=14))
            pintar_vista(controles)
        en_hilo(tarea)

    def abrir_maraton(eid):
        rec = estado["rec"]
        cuerpo = ft.Column(spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        def rehacer(**cambios):
            m = universos.maraton(rec, eid, **cambios)
            pintar(m)
            page.update()

        def votar(f, n):
            rec.votar(f["id"], n)
            avisar_barra(f"Votada «{f['titulo']}» con un {n}.")
            enviar_votos_a_fa()
            rehacer()
            pintar_botones()

        def no_la_recuerdo(f):
            rec.marcar(f["id"], "vista")
            rehacer()

        def ids_en_el_tiempo(m):
            ids = [f["id"] for f in m["peliculas"]]
            for p in list(ids):
                for sentido in (-1, 1):
                    ids += [o for _, o, _ in genealogia.parientes(rec, p, sentido, 2, ids)]
            return ids

        def fila_maraton(f):
            acciones = ft.Row(spacing=12, wrap=True,
                              vertical_alignment=ft.CrossAxisAlignment.CENTER)

            def pintar_acciones(e=None):
                if f["tu_nota"] is not None:
                    acciones.controls = [ft.Text(f"Vista · tu nota {nota_corta(f['tu_nota'])}",
                                                 size=13, color=VERDE,
                                                 weight=ft.FontWeight.BOLD)]
                elif f["vista"]:
                    acciones.controls = [ft.Text("Vista", size=13, color=VERDE,
                                                 weight=ft.FontWeight.BOLD),
                                         enlace("Ponerle nota", casillas)]
                else:
                    acciones.controls = [enlace("La he visto", casillas),
                                         enlace("Cambiar por otra",
                                                lambda e: rehacer(cambiar=f["id"]))]
                if e is not None:
                    acciones.update()

            def casillas(e):
                acciones.controls = [
                    ft.Text("¿Qué nota le das?", size=13, color=ETIQUETA,
                            weight=ft.FontWeight.BOLD),
                    *[casilla_voto(n, lambda n: votar(f, n)) for n in range(1, 11)],
                    enlace("No la recuerdo", lambda e: no_la_recuerdo(f)),
                    enlace("Cancelar", pintar_acciones)]
                if f["vista"]:
                    del acciones.controls[-2]
                acciones.update()

            pintar_acciones()
            datos = " · ".join(str(x) for x in (f.get("anio"), f.get("pais"),
                                                f.get("directores")) if x)
            sinopsis = rec.sinopsis(f["id"])
            numero = ft.Container(
                width=34, height=34, border_radius=17, alignment=ft.Alignment(0, 0),
                bgcolor=VERDE if f["vista"] else AZUL,
                content=ft.Text(str(f["numero"]), color=texto_sobre(VERDE if f["vista"] else AZUL), size=15,
                                weight=ft.FontWeight.BOLD))
            columna = [enlace(f["titulo"], lambda e, p=f["id"]: ir(abrir_ficha, p),
                              tamano=17, negrita=True),
                       ft.Text(datos, color=GRIS, size=13)]
            if sinopsis:
                columna.append(ft.Text(sinopsis, color=TEXTO, size=12, max_lines=3,
                                       overflow=ft.TextOverflow.ELLIPSIS))
            columna.append(acciones)
            derecha = [caja_nota(f["nota_txt"][3:], "FilmAffinity")] if f.get("nota_txt") else []
            return ft.Container(
                bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=12,
                content=ft.Row([
                    numero,
                    ft.Container(poster(f.get("poster"), 80, 120), ink=True,
                                 on_click=lambda e, p=f["id"]: ir(abrir_ficha, p)),
                    ft.Column(columna, spacing=4, expand=True),
                ] + derecha, spacing=14, vertical_alignment=ft.CrossAxisAlignment.START))

        def pintar(m):
            if not m:
                cuerpo.controls = [panel(ft.Text(
                    "Aún no conozco bastantes películas sin ver para montar esta maratón.",
                    color=GRIS, size=14))]
                return
            n = len(m["peliculas"])
            otro_orden = ("Ordenar por año" if m["orden"] == "entrada"
                          else "Ordenar de la más conocida a la más rara")
            nuevo = "cronologico" if m["orden"] == "entrada" else "entrada"
            enlaces = [enlace(otro_orden, lambda e: rehacer(orden=nuevo)),
                       ft.Text("·", color=GRIS),
                       enlace("Montar otra", lambda e: rehacer(nueva=True)),
                       ft.Text("·", color=GRIS),
                       enlace("Ver en el tiempo", lambda e, m=m: ir(
                           abrir_cronograma, f"Maratón: {m['nombre']}, en el tiempo",
                           "Las cinco de la maratón y, alrededor, sus parientes más cercanos "
                           "(lo que vino antes y después). Las de la maratón, en azul.",
                           ids_en_el_tiempo(m), {f["id"] for f in m["peliculas"]}))]
            for c in m["corrientes"]:
                nom = universos.nombre(rec, universos.rasgo_de(c))
                enlaces += [ft.Text("·", color=GRIS),
                            enlace(f"Ir a {nom}", lambda e, i=c, x=nom: ir(abrir_etiqueta, i, x))]
            cuerpo.controls = [
                panel(ft.Column([
                    ft.Text(f"Maratón: {m['nombre']}", size=26, weight=ft.FontWeight.BOLD,
                            color=TEXTO),
                    ft.Text(m["porque"], color=GRIS, size=14),
                    ft.Row([ft.ProgressBar(value=m["vistas"] / n, width=260, height=8,
                                           color=VERDE, bgcolor=PISTA, border_radius=4),
                            ft.Text(texto_progreso(m), size=13, color=TEXTO,
                                    weight=ft.FontWeight.BOLD)],
                           spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.Text(texto_orden(m), color=GRIS, size=13),
                    ft.Row(enlaces, spacing=8, wrap=True),
                ], spacing=8)),
                *[fila_maraton(f) for f in m["peliculas"]],
            ]
            if m["vistas"] == n:
                cuerpo.controls.append(ft.Row([boton_azul(
                    "Montar otra maratón de esta corriente", ft.Icons.REFRESH,
                    lambda: rehacer(nueva=True))]))

        pintar(universos.maraton(rec, eid))
        pintar_vista([ft.Row([boton_volver()]), cuerpo])

    # ---------- árbol genealógico y cronograma ----------

    def ficha_mini(f, ancho=200, con_padre=False):
        """Tarjetita de una película en el árbol o en el cronograma: póster, título, año,
        tu nota y por qué está ahí. Las que no has visto y encajan mucho contigo, con borde."""
        datos = [str(f["anio"]) if f.get("anio") else None]
        if f.get("tu_nota") is not None:
            datos.append(f"tu nota {nota_corta(f['tu_nota'])}")
        elif f.get("vista"):
            datos.append("vista")
        elif f.get("para_ti"):
            datos.append("te puede gustar")
        textos = [ft.Text(f["titulo"], size=12, color=AZUL, weight=ft.FontWeight.BOLD,
                          max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                  ft.Text(" · ".join(d for d in datos if d), size=11,
                          color=AZUL if f.get("para_ti") and not f.get("vista") else GRIS,
                          weight=ft.FontWeight.BOLD if f.get("para_ti") else None)]
        if f.get("porque"):
            textos.append(ft.Text(f["porque"], size=10, color=GRIS, max_lines=2,
                                  overflow=ft.TextOverflow.ELLIPSIS))
        if f.get("paleta"):
            textos.append(franja_paleta(f["paleta"], 120, 6))
        if con_padre and f.get("padre"):
            textos.append(ft.Text(f"de la rama de {f['padre']}", size=10, color=GRIS,
                                  italic=True, max_lines=1,
                                  overflow=ft.TextOverflow.ELLIPSIS))
        return ft.Container(
            width=ancho, bgcolor=PANEL, padding=6, ink=True, tooltip=f.get("porque"),
            border=ft.Border.all(2 if f.get("destacada") or (f.get("para_ti")
                                                              and not f.get("vista")) else 1,
                                 AZUL if f.get("destacada") else
                                 CAJA_TUYA if f.get("para_ti") and not f.get("vista")
                                 else LINEA),
            opacity=0.75 if f.get("vista") else 1,
            on_click=lambda e, p=f["id"]: ir(abrir_ficha, p),
            content=ft.Row([poster(f.get("poster"), 46, 69),
                            ft.Column(textos, spacing=1, expand=True)],
                           spacing=8, vertical_alignment=ft.CrossAxisAlignment.START))

    def tira_arbol(filas):
        piezas = []
        for f in filas:
            datos = [str(f["anio"])]
            if f.get("tu_nota") is not None:
                datos.append(f"tu nota {nota_corta(f['tu_nota'])}")
            elif f.get("vista"):
                datos.append("vista")
            destacada = f.get("para_ti") and not f.get("vista")
            piezas.append(ft.Container(
                width=120, ink=True, tooltip=f["porque"],
                on_click=lambda e, p=f["id"]: ir(abrir_ficha, p),
                content=ft.Column([
                    poster(f.get("poster"), 110, 165, CAJA_TUYA if destacada else None),
                    *([franja_paleta(f["paleta"], 110, 6)] if f.get("paleta") else []),
                    ft.Text(f["titulo"], size=12, color=AZUL, weight=ft.FontWeight.BOLD,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(" · ".join(datos) + (" · te puede gustar" if destacada else ""),
                            size=11, color=AZUL if destacada else GRIS),
                    ft.Text(f["porque"], size=10, color=GRIS, max_lines=3,
                            overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=3)))
        return ft.Row(piezas, spacing=12, scroll=ft.ScrollMode.AUTO,
                      vertical_alignment=ft.CrossAxisAlignment.START)

    def franja_paleta(paleta, ancho=120, alto=8):
        """Los colores dominantes de sus fotogramas, en una franja (cada uno, lo que pesa)."""
        return ft.Row([ft.Container(width=max(2, round(ancho * parte)), height=alto,
                                    bgcolor=color)
                       for color, parte in paleta], spacing=0, tight=True)

    def panel_estetica(pid):
        """«De estética parecida» de la ficha, debajo de «Su árbol»: se rellena en segundo
        plano. Si la película aún no tiene huella visual, la mide en ese momento (una
        petición a TMDb y cuatro fotogramas pequeños) y vuelve a buscar."""
        hueco = ft.Column([ft.Text("Buscando películas de estética parecida...", size=12,
                                   color=GRIS)], spacing=8)
        caja = panel(hueco, "De estética parecida")

        def pintar(su_paleta, como, filas, midiendo):
            controles = []
            if su_paleta:
                controles.append(ft.Row([
                    ft.Text("Su paleta", size=12, color=ETIQUETA, weight=ft.FontWeight.BOLD),
                    franja_paleta(su_paleta, 180, 14),
                    ft.Text(como or "", size=12, color=GRIS)],
                    spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))
            if filas:
                controles += [
                    ft.Text("Se parecen en cómo están hechas: la luz y el color de sus "
                            "fotogramas, el equipo (fotografía, montaje, diseño de "
                            "producción, música) y el estilo, aunque sean de otra corriente. "
                            "Con borde, las que no has visto y más encajan contigo.",
                            size=12, color=GRIS),
                    tira_arbol(filas)]
            else:
                controles.append(ft.Text(
                    "Midiendo la luz y el color de sus fotogramas..." if midiendo else
                    "Aún no le encuentro parecidas en estética.", size=12, color=GRIS))
            hueco.controls = controles
            try:
                hueco.update()
            except Exception:
                pass

        def tarea():
            rec = estado["rec"]
            with familias:
                es_pelicula = estilo.es_pelicula(rec, pid)
                if es_pelicula:
                    medir = not estilo.tiene_huella(rec, pid) and bool(config.token_tmdb())
                    # Las que ya salen en «Su árbol» no se repiten: esto lo completa
                    en_arbol = {f["id"] for lado in genealogia.cercanos(rec, pid, 6).values()
                                for g in lado for f in g}
                    filas = estilo.filas_parecidas(rec, pid, 8, excluir=en_arbol)
                    su = (estilo.paleta(rec, pid), estilo.describir(rec, pid))
            if not es_pelicula:
                caja.visible = False
                try:
                    caja.update()
                except Exception:
                    pass
                return
            if estado["actual"] != (abrir_ficha, (pid,)):
                return
            pintar(*su, filas, medir)
            if medir and completar_estilo.una(pid):
                with familias:
                    estilo.anadir(rec, pid)
                    filas = estilo.filas_parecidas(rec, pid, 8, excluir=en_arbol)
                    su = (estilo.paleta(rec, pid), estilo.describir(rec, pid))
                if estado["actual"] == (abrir_ficha, (pid,)):
                    pintar(*su, filas, False)
        en_hilo(tarea)
        return caja

    def panel_arbol(pid):
        """«Su árbol» de la ficha: se rellena en segundo plano (la primera vez hay que
        preparar los datos de parentesco, medio segundo)."""
        hueco = ft.Column([ft.Text("Buscando su familia...", size=12, color=GRIS)], spacing=8)

        def tarea():
            with familias:
                a = genealogia.cercanos(estado["rec"], pid, 6)
            if estado["actual"] != (abrir_ficha, (pid,)):
                return
            antes, despues = (a["antes"] or [[]])[0], (a["despues"] or [[]])[0]
            if not antes and not despues:
                hueco.controls = [ft.Text(
                    "Aún no le encuentro parientes: comparte poca corriente con lo que conozco.",
                    size=12, color=GRIS)]
            else:
                hueco.controls = [ft.Text(
                    "Sus parientes más cercanos: comparten corriente o género y, a menudo, "
                    "director o director de fotografía. Con borde, las que no has visto y "
                    "más encajan contigo.", size=12, color=GRIS)]
                if antes:
                    hueco.controls += [ft.Text("Vinieron antes", size=14, color=TEXTO,
                                               weight=ft.FontWeight.BOLD),
                                       tira_arbol(sorted(antes, key=lambda f: f["anio"]))]
                if despues:
                    hueco.controls += [ft.Text("Vinieron después", size=14, color=TEXTO,
                                               weight=ft.FontWeight.BOLD),
                                       tira_arbol(sorted(despues, key=lambda f: f["anio"]))]
                hueco.controls.append(ft.Row([boton_azul(
                    "Ver árbol completo", ft.Icons.ACCOUNT_TREE,
                    lambda: ir(abrir_arbol, pid))]))
            try:
                hueco.update()
            except Exception:
                pass
        en_hilo(tarea)
        return panel(hueco, "Su árbol")

    def columna_tiempo(titulo, subtitulo, fichas, ancho=210, fondo=None):
        return ft.Container(
            width=ancho + 16, padding=8, bgcolor=fondo,
            content=ft.Column([
                ft.Text(titulo, size=13, color=TEXTO, weight=ft.FontWeight.BOLD),
                ft.Text(subtitulo, size=11, color=GRIS),
                *fichas], spacing=8))

    def abrir_arbol(pid):
        rec = estado["rec"]
        pintar_vista([ft.Row([boton_volver()]), cargando_texto("Dibujando su árbol...")])

        def tarea():
            inicio = time.time()
            with familias:
                a = genealogia.arbol(rec, pid)
            if estado["actual"] != (abrir_arbol, (pid,)):
                return
            centro = rec._fila(pid)
            centro["anio"] = genealogia.anio_de(rec, pid) or centro["anio"]
            centro["vista"] = pid in rec.votos

            def rango(g):
                anios = [f["anio"] for f in g]
                return f"{min(anios)}–{max(anios)}" if min(anios) != max(anios) else str(anios[0])
            columnas = []
            for nivel, g in reversed(list(enumerate(a["antes"], 1))):
                g = sorted(g, key=lambda f: f["anio"])
                columnas.append(columna_tiempo(
                    "Sus padres" if nivel == 1 else "Abuelos" if nivel == 2 else "Bisabuelos",
                    rango(g), [ficha_mini(f, con_padre=nivel > 1) for f in g]))
            columnas.append(columna_tiempo(
                "La película", str(centro["anio"] or ""),
                [ft.Container(
                    ink=True, on_click=lambda e: ir(abrir_ficha, pid),
                    content=ft.Column([
                        poster(centro.get("poster"), 150, 225, AZUL),
                        ft.Text(centro["titulo"], size=15, color=AZUL,
                                weight=ft.FontWeight.BOLD),
                        ft.Text(" · ".join(str(x) for x in (centro["anio"],
                                                            centro.get("directores")) if x),
                                size=12, color=GRIS)], spacing=4))],
                ancho=170, fondo=TONO_SUAVE))
            for nivel, g in enumerate(a["despues"], 1):
                g = sorted(g, key=lambda f: f["anio"])
                columnas.append(columna_tiempo(
                    "Sus hijos" if nivel == 1 else "Nietos" if nivel == 2 else "Bisnietos",
                    rango(g), [ficha_mini(f, con_padre=nivel > 1) for f in g]))
            linea = ft.Container(height=3, bgcolor=LINEA, margin=ft.Margin(0, 0, 0, 4))
            controles = [
                ft.Row([boton_volver()]),
                panel(ft.Column([
                    ft.Text(f"El árbol de {centro['titulo']}", size=26,
                            weight=ft.FontWeight.BOLD, color=TEXTO),
                    ft.Text("De izquierda a derecha, en el tiempo: lo que vino antes, la "
                            "película y lo que vino después. Cada generación es familia de la "
                            "anterior (misma corriente o género y, a menudo, mismo director o "
                            "director de fotografía) y de la película de partida. Con borde "
                            "naranja, las que no has visto y más encajan contigo.",
                            size=13, color=GRIS),
                ], spacing=6)),
                ft.Text("← antes" + " " * 6 + "en el tiempo" + " " * 6 + "después →",
                        size=12, color=GRIS),
                linea,
                ft.Row(columnas, spacing=6, scroll=ft.ScrollMode.AUTO,
                       vertical_alignment=ft.CrossAxisAlignment.START),
            ]
            if not a["antes"] and not a["despues"]:
                controles.append(ft.Text("Aún no le encuentro parientes.", color=GRIS))
            # Rama lateral: primas de estilo, de otros directores y aunque sean de otra
            # corriente (no entran en el árbol, que sigue fiel a corrientes y géneros)
            en_arbol = {pid} | {f["id"] for lado in a.values() for g in lado for f in g}
            with familias:
                primas = estilo.filas_parecidas(rec, pid, 8, excluir=en_arbol,
                                                distinto_director=True)
            if primas:
                controles += [
                    ft.Container(height=8),
                    panel(ft.Column([
                        ft.Text("Primas de estilo", size=17, weight=ft.FontWeight.BOLD,
                                color=TEXTO),
                        ft.Text("Fuera del árbol: de otros directores y a veces de otra "
                                "corriente, pero emparentadas por cómo están hechas (la luz y "
                                "el color, la fotografía, el montaje, el estilo). Debajo de "
                                "cada una, su paleta.", size=12, color=GRIS),
                        ft.Row([ficha_mini(f) for f in sorted(primas, key=lambda f: f["anio"])],
                               spacing=8, scroll=ft.ScrollMode.AUTO,
                               vertical_alignment=ft.CrossAxisAlignment.START),
                    ], spacing=6))]
            pintar_vista(controles)
            estado["ultimo_arbol"] = round(time.time() - inicio, 2)
        en_hilo(tarea)

    def abrir_cronograma(titulo, explicacion, pids, destacadas=()):
        """Las películas en una línea temporal, por décadas, de izquierda a derecha.
        destacadas: las que van marcadas en azul (las de la maratón)."""
        rec = estado["rec"]
        filas = []
        for p in dict.fromkeys(pids):
            f = rec._fila(p)
            f["anio"] = genealogia.anio_de(rec, p) or f["anio"]
            if not f["anio"]:
                continue
            f["vista"] = p in rec.votos or rec.marca(p) == "vista"
            if p in destacadas:
                f["porque"] = "de la maratón"
                f["destacada"] = True
            filas.append(f)
        filas.sort(key=lambda f: f["anio"])
        decadas = {}
        for f in filas:
            decadas.setdefault(f["anio"] // 10 * 10, []).append(f)
        columnas = [columna_tiempo(f"Años {str(d)[-2:]}" if d < 2000 else f"{d}s",
                                   f"{len(g)} película{'s' if len(g) != 1 else ''}",
                                   [ficha_mini(f) for f in g])
                    for d, g in decadas.items()]
        pintar_vista([
            ft.Row([boton_volver()]),
            panel(ft.Column([ft.Text(titulo, size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                             ft.Text(explicacion, size=13, color=GRIS)], spacing=6)),
            ft.Text("← antes" + " " * 6 + "en el tiempo" + " " * 6 + "después →",
                    size=12, color=GRIS),
            ft.Container(height=3, bgcolor=LINEA),
            ft.Row(columnas, spacing=6, scroll=ft.ScrollMode.AUTO,
                   vertical_alignment=ft.CrossAxisAlignment.START)
            if columnas else ft.Text("No hay películas con año.", color=GRIS),
        ])

    # ---------- páginas de persona y de productora ----------

    def vista_lista(cabecera, pagina, extra=None):
        controles = [ft.Row([boton_volver()]), panel(cabecera)]
        if pagina["recomendadas"]:
            controles.append(ft.Text("Lo que te falta, ordenado para ti", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [tarjeta(r, " · ".join(r["razones"])) for r in pagina["recomendadas"]]
        if pagina["vistas"]:
            controles.append(ft.Text("Las que has visto", size=17,
                                     weight=ft.FontWeight.BOLD, color=TEXTO))
            controles += [fila(r) for r in pagina["vistas"]]
        if extra:
            controles.append(extra)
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
        ], spacing=6, expand=True)
        cabecera = ft.Row([poster(pagina["foto"], 120, 180), datos], spacing=20,
                          vertical_alignment=ft.CrossAxisAlignment.START)
        extra = None
        if pagina.get("fuera"):
            extra = panel(ft.Column([
                ft.Text("Títulos que aún no están en tu base de datos. Al pulsar, se abre "
                        "su ficha con los datos de TMDb.", size=12, color=GRIS),
                tira(pagina["fuera"])], spacing=8), "Más de su filmografía")
        vista_lista(cabecera, pagina, extra)

        # Su filmografía completa, de TMDb (una vez al mes por persona)
        if not estado.setdefault("filmografias", set()) & {persona}:
            estado["filmografias"].add(persona)

            def tarea():
                if al_momento.filmografia(persona) is None:
                    return
                if estado["actual"] == (abrir_persona, (persona,)):
                    abrir_persona(persona)
            en_hilo(tarea)

    def abrir_productora(productora):
        pagina = estado["rec"].pagina_productora(productora)
        lineas = [ft.Text(pagina["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO)]
        if pagina["pais"]:
            lineas.append(ft.Text(f"Productora · {pagina['pais']}", color=TEXTO, size=14))
        lineas.append(ft.Text(resumen(pagina), color=GRIS, size=14))
        vista_lista(ft.Column(lineas, spacing=6), pagina)

    # ---------- Google Drive ----------

    def abrir_navegador(url):
        """Abre el navegador desde la propia ventana (la que está delante): así Windows
        lo trae al frente, en vez de dejarlo parpadeando en la barra de tareas."""
        async def abrir():
            try:
                await ft.UrlLauncher().launch_url(url)
            except Exception:
                nube.abrir_delante(url)
        try:
            page.run_task(abrir)
        except Exception:
            nube.abrir_delante(url)

    def abrir_drive():
        cuerpo = ft.Column(spacing=12)
        aviso = ft.Text("", size=13, color=TEXTO)
        barra_progreso = ft.ProgressBar(width=360, color=AZUL, bgcolor=LINEA, visible=False)
        datos_copia = ft.Text("", size=13, color=GRIS)
        ocupado = {"si": False}

        def boton(texto, icono, al_pulsar, color=CAJA_TUYA):
            return ft.Button(texto, icon=icono, on_click=lambda e: al_pulsar(),
                             style=ft.ButtonStyle(bgcolor=color, color=texto_sobre(color)))

        def progreso(texto, fraccion=None):
            aviso.value = texto
            barra_progreso.visible = True
            barra_progreso.value = fraccion
            try:
                aviso.update()
                barra_progreso.update()
            except Exception:
                pass

        def trabajo(funcion, fin, empezar=None):
            """Ejecuta una tarea de Drive sin bloquear la ventana. Si ya hay otra en
            marcha, lo dice (antes, el botón parecía no hacer nada)."""
            if ocupado["si"]:
                aviso.value = f"Espera: todavía estoy con «{ocupado['que']}»."
                try:
                    aviso.update()
                except Exception:
                    pass
                return
            ocupado["si"] = True
            ocupado["que"] = (empezar or "lo anterior").rstrip(".")
            if empezar:
                progreso(empezar, 0)

            def tarea():
                try:
                    resultado = funcion()
                    texto = fin(resultado)
                except nube.ErrorNube as error:
                    texto = str(error)
                except Exception as error:
                    texto = f"No se pudo: {error.__class__.__name__}. ¿Hay conexión a internet?"
                    nube.apuntar_fallo(error)
                ocupado["si"] = False
                pintar(texto)
            en_hilo(tarea)

        def conectar():
            trabajo(lambda: nube.conectar(avisar=progreso, abrir=abrir_navegador),
                    lambda correo: f"Conectado como {correo or 'tu cuenta'}. "
                                   "Ya puedes hacer la primera copia.",
                    "Abriendo el navegador...")

        def copia():
            trabajo(lambda: (nube.intercambiar_cambios(avisar=progreso),
                             nube.hacer_copia(avisar=progreso))[1],
                    lambda tamano: f"Copia guardada ({megas(tamano)}).",
                    "Preparando la copia...")

        def cambios():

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

        def enlazar_movil():
            """Un QR para conectar Kinora del móvil a este mismo Drive sin iniciar sesión
            allí. Se esconde solo a los dos minutos."""
            import io
            import qrcode
            try:
                enlace_qr = nube.enlace_movil()
            except Exception as error:
                pintar(str(error))
                return
            qr = qrcode.QRCode(border=2, box_size=8,
                               error_correction=qrcode.constants.ERROR_CORRECT_M)
            qr.add_data(enlace_qr)
            qr.make(fit=True)
            imagen = io.BytesIO()
            qr.make_image(fill_color="black", back_color="white").save(imagen, format="PNG")
            marca = object()
            estado["qr_movil"] = marca
            cuerpo.controls = [
                ft.Text("Enlazar el móvil", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                ft.Text("Con Kinora ya instalado en el móvil, apunta la cámara a este código "
                        "y toca el aviso para abrirlo en Kinora. El móvil usará tu Drive sin "
                        "pedirte que inicies sesión en Google.", size=14, color=TEXTO),
                ft.Row([ft.Container(ft.Image(src=imagen.getvalue(), width=300, height=300),
                                     bgcolor="#FFFFFF", padding=10, border_radius=12)],
                       alignment=ft.MainAxisAlignment.CENTER),
                ft.Text("Este código da acceso a la copia de Kinora en tu Drive: no lo "
                        "fotografíes ni lo enseñes. Se esconde solo en dos minutos.",
                        size=13, color=GRIS),
                ft.Row([enlace("Ya está, esconder el código", lambda e: pintar())])]
            cuerpo.update()

            def esconder():
                time.sleep(120)
                if estado.get("qr_movil") is marca:
                    estado["qr_movil"] = None
                    try:
                        pintar()
                    except Exception:
                        pass
            en_hilo(esconder)
        estado["enlazar_movil"] = enlazar_movil

        def recargar_sin_mover():
            anterior = estado["rec"]
            estado["rec"] = Recomendador()
            anterior.cerrar(espera=15)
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
            estado["qr_movil"] = None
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
                    size=14, color=AZUL, weight=ft.FontWeight.BOLD))
            elif not nube.conectada():
                controles += [
                    ft.Text("Al conectar, Google te preguntará si permites a Kinora "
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
                        enlace("Enlazar el móvil (QR)", lambda e: enlazar_movil()),
                        enlace("Restaurar la copia en este equipo", lambda e: restaurar()),
                        enlace("Desconectar la cuenta", lambda e: desconectar())],
                        spacing=24, wrap=True))
                en_hilo(leer_copia)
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
        en_hilo(tarea)

    # ---------- filtros por década y país ----------

    estado_filtros = {"decada": None, "pais": None, "antes_de": None, "joyas": None,
                      "hoy": None, "gratis": None}

    def al_filtrar(clave, valor):
        estado_filtros[clave] = valor or None
        mostrar(estado["seccion"], vaciar_buscador=False)

    def quitar_filtros(e=None):
        estado_filtros.update(decada=None, pais=None, antes_de=None, joyas=None, hoy=None,
                              gratis=None)
        filtro_decada.value = TODAS
        filtro_pais.value = TODOS
        filtro_joyas.value = False
        filtro_hoy.value = False
        filtro_gratis.value = False
        mostrar(estado["seccion"], vaciar_buscador=False)

    TODAS, TODOS = "todas", "todos"
    filtro_decada = ft.Dropdown(
        label="Década", width=245, dense=True, value=TODAS, text_size=13,
        bgcolor=PANEL, border_color=LINEA, border_radius=12,
        options=[ft.DropdownOption(key=TODAS, text="Todas")],
        on_select=lambda e: al_elegir_decada(e.control.value))

    def al_elegir_decada(valor):
        # «Clásicos» es «antes de 1970»; las demás opciones son una década concreta
        estado_filtros["antes_de"] = ANTES_DE_CLASICOS if valor == CLASICOS else None
        al_filtrar("decada", None if valor in (TODAS, CLASICOS) else int(valor))

    filtro_joyas = ft.Checkbox(
        label="Solo joyas poco conocidas", value=False, label_style=ft.TextStyle(size=13),
        tooltip="Películas con menos de 5.000 votos en FilmAffinity: las que casi nadie "
                "te recomendaría",
        on_change=lambda e: al_filtrar("joyas", bool(e.control.value)))
    filtro_pais = ft.Dropdown(
        label="País", width=230, dense=True, value=TODOS, text_size=13,
        bgcolor=PANEL, border_color=LINEA, border_radius=12, editable=True, enable_filter=True,
        menu_height=420, options=[ft.DropdownOption(key=TODOS, text="Todos")],
        on_select=lambda e: al_filtrar(
            "pais", None if e.control.value == TODOS else e.control.value))
    filtro_hoy = ft.Checkbox(
        label="Lo puedo ver hoy", value=False, label_style=ft.TextStyle(size=13),
        tooltip="Lo que está en tus plataformas (Ajustes > Mis plataformas) y lo que se "
                "puede ver gratis",
        on_change=lambda e: al_filtrar("hoy", bool(e.control.value)))
    filtro_gratis = ft.Checkbox(
        label="Gratis", value=False, label_style=ft.TextStyle(size=13),
        tooltip="Solo lo que se puede ver sin pagar: RTVE Play, 3Cat, Plex, Pluto TV, "
                "Rakuten TV con anuncios...",
        on_change=lambda e: al_filtrar("gratis", bool(e.control.value)))
    quitar = enlace("Quitar filtros", quitar_filtros)
    barra_filtros = ft.Container(
        padding=ft.Padding(20, 10, 20, 0), visible=False,
        content=ft.Row([filtro_decada, filtro_pais, filtro_joyas, filtro_hoy, filtro_gratis,
                        quitar],
                       spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def rellenar_filtros(rec):
        """Las opciones salen de las películas que conozco."""
        filtro_decada.options = [ft.DropdownOption(key=TODAS, text="Todas"),
                                 ft.DropdownOption(key=CLASICOS, text="Clásicos (antes de 1970)")] + [
            ft.DropdownOption(key=str(d), text=f"Años {d}")
            for d in reversed(rec.decadas())]
        filtro_pais.options = [ft.DropdownOption(key=TODOS, text="Todos")] + [
            ft.DropdownOption(key=p, text=p) for p in rec.paises()]

    def filtros_activos():
        return {k: v for k, v in estado_filtros.items() if v}

    def texto_filtros():
        partes = []
        if estado_filtros["joyas"]:
            partes.append("joyas poco conocidas")
        if estado_filtros["antes_de"]:
            partes.append(f"clásicos anteriores a {estado_filtros['antes_de']}")
        if estado_filtros["decada"]:
            partes.append(f"años {estado_filtros['decada']}")
        if estado_filtros["pais"]:
            partes.append(f"de {estado_filtros['pais']}")
        if estado_filtros["hoy"]:
            partes.append("lo que puedo ver hoy")
        if estado_filtros["gratis"]:
            partes.append("gratis")
        return " · solo " + " y ".join(partes) if partes else ""
    botones = ft.Row(spacing=8, run_spacing=8, wrap=True)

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
        estado["mas"] = []
        estado["posiciones"] = []
        estado["actual"] = None
        pintar_atras()
        barra_filtros.visible = False
        estado["pila"], estado["actual"] = [], None
        resultados = estado["rec"].buscar(texto)
        personas = estado["rec"].buscar_personas(texto)
        lista.controls.clear()
        total = len(resultados) + len(personas)
        subtitulo.value = (f"{total} resultados para «{texto}»" if total
                           else f"No encuentro nada con «{texto}»")
        for p in personas:
            lista.controls.append(fila_persona(
                p, f"{p['rol'] or 'Persona'} · {p['peliculas']} títulos en tu base de datos"))
        # Las personas que lleguen de TMDb van aquí, arriba, antes que las películas: si
        # buscas a un actor, lo primero que ves es él
        hueco_personas = ft.Column(spacing=8)
        lista.controls.append(hueco_personas)
        if resultados:
            lista.controls.append(ft.Text("Películas", size=17, weight=ft.FontWeight.BOLD,
                                          color=TEXTO, visible=bool(personas)))
            estado["titulo_peliculas"] = lista.controls[-1]
        lista.controls.extend(fila(r) for r in resultados)
        refrescar_lista()
        if len(texto) >= 3:
            buscar_en_tmdb(texto, {p["id"] for p in personas}, {r["id"] for r in resultados},
                           hueco_personas)

    def fila_persona(p, detalle):
        return ft.Container(
            bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=8, ink=True,
            on_click=lambda e, x=p["id"]: ir(abrir_persona, x),
            content=ft.Row([
                poster(p["foto"], 46, 69),
                ft.Column([
                    ft.Text(p["nombre"], size=15, weight=ft.FontWeight.BOLD, color=AZUL),
                    ft.Text(detalle, color=GRIS, size=12),
                ], spacing=2, expand=True),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def buscar_en_tmdb(texto, personas_ya, peliculas_ya, hueco_personas=None):
        """Completa la búsqueda con TMDb: personas y películas que no están en tu base de
        datos. Se pinta debajo cuando llega, sin salir de la aplicación."""
        cache = estado.setdefault("busquedas_tmdb", {})
        aviso = ft.Container(cargando_texto("Buscando también en TMDb..."))
        (hueco_personas.controls if hueco_personas is not None else lista.controls).append(aviso)
        refrescar_lista()

        def pintar(d):
            if not (estado.get("buscando") and (buscador.value or "").strip() == texto):
                return
            for sitio in (lista.controls, hueco_personas.controls if hueco_personas is not None else []):
                if aviso in sitio:
                    sitio.remove(aviso)
            nuevas_personas = [p for p in (d or {}).get("personas", []) if p["id"] not in personas_ya]
            nuevas_pelis = [p for p in (d or {}).get("peliculas", [])
                            if not p.get("id") or p["id"] not in peliculas_ya]
            if nuevas_personas:
                # Primero quien se llama exactamente así; luego, el orden de TMDb (fama)
                buscado = sin_acentos(texto).strip()
                nuevas_personas.sort(key=lambda p: sin_acentos(p.get("nombre") or "").strip() != buscado)
                filas_personas = []
                for p in nuevas_personas[:12]:
                    foto = f"{FOTO_GRANDE}{p['foto']}" if p.get("foto") else None
                    detalle = p.get("rol") or "Persona"
                    if p.get("conocida_por"):
                        detalle += " · " + ", ".join(p["conocida_por"])
                    filas_personas.append(fila_persona({**p, "foto": foto}, detalle))
                if hueco_personas is not None and hueco_personas in lista.controls:
                    hueco_personas.controls = filas_personas
                    if estado.get("titulo_peliculas") is not None:
                        estado["titulo_peliculas"].visible = True
                else:
                    lista.controls.append(ft.Text("Más personas (TMDb)", size=17,
                                                  weight=ft.FontWeight.BOLD, color=TEXTO))
                    lista.controls.extend(filas_personas)
            if nuevas_pelis:
                lista.controls.append(ft.Text("Más películas (TMDb)", size=17,
                                              weight=ft.FontWeight.BOLD, color=TEXTO))
                lista.controls.append(tira([
                    {**p, "pie": str(p["anio"] or ""),
                     "poster": f"{POSTER_GRANDE}{p['poster']}" if p.get("poster") else None}
                    for p in nuevas_pelis]))
            if (nuevas_personas or nuevas_pelis) and subtitulo.value.startswith("No encuentro"):
                subtitulo.value = f"Resultados para «{texto}» (de TMDb)"
            refrescar_lista()

        if texto in cache:
            pintar(cache[texto])
            return

        def tarea():
            time.sleep(0.5)        # si sigues escribiendo, no se pregunta por cada letra
            if (buscador.value or "").strip() != texto:
                return
            d = al_momento.buscar_tmdb(texto)
            if d is not None:
                cache[texto] = d
            pintar(d)
        en_hilo(tarea)

    # ---------- secciones ----------

    def mostrar(nombre, vaciar_buscador=True, completo=False):
        estado["mas"] = []
        estado["hacer_tarjeta"] = None
        estado["pintar_retiradas"] = None
        estado["baraja"] = None
        estado["posiciones"] = []
        estado["actual"] = None
        pintar_atras()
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
        barra_filtros.visible = nombre in FILTRABLES or nombre in CON_HOY
        for control in (filtro_decada, filtro_pais, filtro_joyas):
            control.visible = nombre in FILTRABLES
        filtro_hoy.visible = nombre in CON_HOY
        filtro_gratis.visible = nombre in CON_HOY
        quitar.visible = bool(filtros_activos()) and nombre in FILTRABLES
        if nombre in FILTRABLES:
            op.update(filtros_activos())
        op["gratis"] = nombre in CON_HOY and bool(estado_filtros["gratis"])
        if nombre not in CON_HOY:
            op["hoy"] = False
        elif estado_filtros["hoy"]:
            op["hoy"] = True
            if not donde_ver.mis_plataformas():
                lista.controls.append(panel(ft.Column([
                    parrafo("Ahora salen solo las que se pueden ver gratis. Marca las "
                            "plataformas que tienes para ver también lo que hay en ellas.",
                            TEXTO, 14),
                    selector_plataformas(lambda: None),
                    ft.Row([boton_azul("Listo", ft.Icons.CHECK,
                                       lambda: mostrar(nombre, vaciar_buscador=False))])],
                    spacing=10), "Mis plataformas"))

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
            subtitulo.value = (f"{len(pendientes)} cambios de nota hechos aquí que faltan en FilmAffinity. "
                               f"Desaparecerán de esta lista en la siguiente sincronización."
                               if pendientes else "Todo al día: no tienes votos pendientes en FilmAffinity.")
            for r in pendientes:
                if r.get("quitar"):
                    accion = f"Le quitaste la nota: en FilmAffinity aún tiene un {nota_corta(r['en_fa'])}"
                elif r["en_fa"] is None:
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
                            ft.Text(accion, color=AZUL, size=13, weight=ft.FontWeight.BOLD),
                        ], spacing=2, expand=True),
                        caja_nota(nota_corta(r["tu_nota"]), "tu nota", CAJA_TUYA),
                        boton_enviar_ahora(),
                    ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        elif op.get("jellyfin"):
            pintar_jellyfin(rec)
        elif op.get("sugerencias"):
            pintar_sugerencias(rec)
        elif op.get("interesan"):
            pintar_me_interesan(rec)
        elif op["volver"]:
            pintar_volver(rec)
        elif op.get("diario"):
            pintar_diario(rec)
        else:
            subtitulo.value = f"Tu nota media: {nota_es(rec.media)}{texto_filtros()}"
            # Scroll infinito: se calculan de una vez y se pintan de POR_TANDA en POR_TANDA
            recomendadas = rec.recomendar(op, cuantas=TOPE_LISTA)
            estado["mas"] = recomendadas[POR_TANDA:]
            for r in recomendadas[:POR_TANDA]:
                lista.controls.append(tarjeta(r, " · ".join(r["razones"])))
            if not recomendadas and filtros_activos():
                lista.controls.append(ft.Text(
                    "No encuentro nada que recomendarte con esos filtros. "
                    "Prueba con otra década u otro país.", color=GRIS, size=14))
            elif not recomendadas and estado.get("afinando"):
                lista.controls.append(cargando_texto(
                    "Reuniendo tus primeras recomendaciones... Aparecerán aquí solas en "
                    "cuanto tenga un poco más de tus votos."))
        if completo:
            page.update()
        else:
            refrescar_lista()

    def titulo_bloque(texto):
        return ft.Text(texto, size=17, weight=ft.FontWeight.BOLD, color=TEXTO)

    def pintar_diario(rec):
        """Diario: lo que has visto (votado) cada mes o año, con un resumen y la lista
        día a día (o semana a semana, en un año)."""
        diario = mi_diario.Diario(rec)
        periodo = estado.get("diario_periodo") or diario.este_mes()
        res = diario.resumen(periodo)
        subtitulo.value = "Lo que has visto cada mes y cada año, según la fecha de tus votos"

        def ir_a(nuevo):
            if nuevo:
                estado["diario_periodo"] = nuevo
                mostrar("Diario")

        def titulo_de(pid):
            return rec.fichas.get(pid, ("?",))[0]

        # --- selector de periodo ---
        modos = []
        for tipo, texto in (("mes", "Por meses"), ("anio", "Por años")):
            if tipo == periodo[0]:
                modos.append(ft.Text(texto, size=13, color=TEXTO, weight=ft.FontWeight.BOLD))
            else:
                destino = (diario.este_mes() if tipo == "mes" else
                           ("anio", periodo[1][:4]))
                modos.append(enlace(texto, lambda e, d=destino: ir_a(d)))
        anterior, siguiente = diario.vecino(periodo, -1), diario.vecino(periodo, 1)
        opciones = [ft.DropdownOption(key=f"{p[0]}|{p[1]}",
                                       text=f"{mi_diario.nombre_periodo(p)} ({n})")
                    for p, n in diario.con_votos(periodo[0])]
        saltar = ft.Dropdown(
            label="Ir a", width=230, dense=True, options=opciones, text_size=13,
            menu_height=420, bgcolor=PANEL, border_color=LINEA, border_radius=12,
            on_select=lambda e: ir_a(tuple(e.control.value.split("|", 1)))
            if e.control.value else None)
        nombre = res["nombre"]
        lista.controls.append(ft.Row([
            ft.IconButton(ft.Icons.CHEVRON_LEFT, icon_color=AZUL, disabled=not anterior,
                          tooltip="Anterior", on_click=lambda e: ir_a(anterior)),
            ft.Text(nombre[:1].upper() + nombre[1:], size=22, weight=ft.FontWeight.BOLD,
                    color=TEXTO),
            ft.IconButton(ft.Icons.CHEVRON_RIGHT, icon_color=AZUL, disabled=not siguiente,
                          tooltip="Siguiente", on_click=lambda e: ir_a(siguiente)),
            ft.Container(width=12),
            *modos,
            ft.Container(expand=True),
            saltar,
        ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        if periodo[1][:4] == str(date.today().year):
            lista.controls.append(tarjeta_nivel(rec))
            avisar_retos(rec)
            lista.controls.append(bloque_tus_retos(rec))
        if not res["total"]:
            lista.controls.append(panel(parrafo(
                f"No votaste nada en {nombre}." if periodo[0] == "anio" else
                f"No votaste nada en {nombre}. Usa las flechas o «Ir a» para ver otros "
                f"meses.", GRIS, 14)))
            return

        # --- resumen ---
        def linea(etiqueta, cosas):
            if not cosas:
                return None
            return ft.Row([ft.Text(etiqueta, size=13, color=ETIQUETA, width=150,
                                   weight=ft.FontWeight.BOLD),
                           ft.Text(", ".join(f"{x} ({n})" for x, n in cosas), size=13,
                                   color=TEXTO, expand=True)],
                          vertical_alignment=ft.CrossAxisAlignment.START)

        destacadas = []
        for clave, texto in (("mejor", "La mejor"), ("peor", "La peor")):
            if res.get(clave):
                f, pid, n = res[clave]
                destacadas.append(ft.Column([
                    ft.Text(texto, size=13, color=ETIQUETA, weight=ft.FontWeight.BOLD),
                    fila(rec._fila(pid))], spacing=4, expand=True))
        cabeza = [
            ft.Text(res["frase"], size=16, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Row([
                caja_nota(round(res["media"], 1),
                          "tu media del año" if periodo[0] == "anio" else "tu media del mes",
                          CAJA_TUYA),
                caja_nota(round(res["media_general"], 1), "tu media general"),
            ], spacing=16, vertical_alignment=ft.CrossAxisAlignment.START),
        ]
        if destacadas:
            cabeza.append(ft.Row(destacadas, spacing=12,
                                 vertical_alignment=ft.CrossAxisAlignment.START))
        lista.controls.append(panel(ft.Column(cabeza, spacing=12), "Resumen"))

        if res.get("por_mes") and any(res["por_mes"]):
            tope = max(res["por_mes"])
            barras = []
            for i, n in enumerate(res["por_mes"]):
                mes = ("mes", f"{periodo[1]}-{i + 1:02d}")
                barras.append(ft.Container(
                    ink=bool(n), on_click=(lambda e, m=mes: ir_a(m)) if n else None,
                    tooltip=f"{n} en {mi_diario.nombre_periodo(mes)}" if n else None,
                    content=ft.Column([
                        ft.Text(str(n) if n else "", size=11, color=GRIS),
                        ft.Container(width=30, height=max(2, round(90 * n / tope)),
                                     bgcolor=CAJA_MEDIA if n else LINEA, border_radius=2),
                        ft.Text(MESES_CORTOS[i], size=11, color=TEXTO),
                    ], spacing=3, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        alignment=ft.MainAxisAlignment.END)))
            lista.controls.append(panel(ft.Column([
                ft.Row(barras, spacing=14, height=130,
                       vertical_alignment=ft.CrossAxisAlignment.END),
                ft.Text("Pulsa un mes para verlo.", size=12, color=GRIS)], spacing=6),
                "Por meses"))

        lineas = [linea("Directores", res.get("directores")),
                  linea("Géneros", res.get("generos")),
                  linea("Corrientes y sagas", res.get("corrientes")),
                  linea("Décadas", res.get("decadas")),
                  linea("Países", res.get("paises"))]
        lineas = [x for x in lineas if x]
        if lineas:
            lista.controls.append(panel(ft.Column(lineas, spacing=8), "Lo más visto"))

        def con_pie(pid, nota):
            r = rec._fila(pid)
            r["pie"] = f"tu nota {nota_corta(nota)}"
            return r

        if res.get("descubrimientos"):
            lista.controls.append(panel(ft.Column([
                parrafo("Películas poco conocidas a las que diste un 8 o más.", GRIS, 13),
                tira([con_pie(p, n) for _, p, n in res["descubrimientos"][:20]])],
                spacing=8), "Descubrimientos"))
        if res.get("primeras"):
            primeras = res["primeras"]
            muestra = ", ".join(f"{d} («{titulo_de(p)}»)" for d, p in primeras[:12])
            if len(primeras) > 12:
                muestra += f" y {len(primeras) - 12} más"
            lista.controls.append(panel(ft.Column([
                parrafo(f"Directores de los que viste tu primera película: {len(primeras)}. "
                        f"Primero, los que más te gustaron.", GRIS, 13),
                parrafo(muestra, TEXTO, 13)], spacing=6), "Primeras veces"))
        for clave, texto in (("series", "Series"), ("documentales", "Documentales")):
            if res.get(clave):
                lista.controls.append(panel(
                    tira([con_pie(p, n) for _, p, n in res[clave][:30]]),
                    f"{texto} ({len(res[clave])})"))

        # --- lista cronológica ---
        lista.controls.append(titulo_bloque("Semana a semana" if periodo[0] == "anio"
                                            else "Día a día"))
        elementos, grupo_actual = [], None
        for f, pid, n in res["entradas"]:
            if periodo[0] == "anio":
                dia = date.fromisoformat(f)
                lunes = (dia - timedelta(days=dia.weekday())).isoformat()
                grupo, texto = lunes, f"Semana del {fecha_larga(lunes)}"
            else:
                grupo, texto = f, fecha_larga(f)
            if grupo != grupo_actual:
                grupo_actual = grupo
                elementos.append({"cabecera": texto})
            elementos.append({"pid": pid})

        def hacer(el):
            if "cabecera" in el:
                return ft.Container(ft.Text(el["cabecera"], size=13, color=ETIQUETA,
                                            weight=ft.FontWeight.BOLD),
                                    padding=ft.Padding(2, 8, 0, 0))
            return fila(rec._fila(el["pid"]))
        estado["hacer_tarjeta"] = hacer
        estado["mas"] = elementos[POR_TANDA * 2:]
        lista.controls.extend(hacer(el) for el in elementos[:POR_TANDA * 2])

    # ---------- dónde verla (donde_ver.py) ----------

    def bloque_donde_ver(fa_id=None, tmdb_id=None):
        """Panel «Dónde verla en España»: lo guardado al momento y, si falta o tiene más de
        7 días, lo pide a TMDb en segundo plano y se vuelve a pintar. Sin enlaces fuera."""
        hueco = ft.Container()
        mias = donde_ver.mis_plataformas()

        def pintar(datos, buscando=False):
            filas = []
            gratis, quizas = [], []
            for modalidad, provs in (datos or {}).items():
                for p in provs:
                    g = donde_ver.gratuidad(p["nombre"], modalidad)
                    visible = donde_ver.nombre_visible(p["nombre"])
                    if g == "gratis" and visible not in gratis:
                        gratis.append(visible)
                    elif g == "quizas" and visible not in quizas + gratis:
                        quizas.append(visible)
            quizas = [q for q in quizas if q not in gratis]
            if gratis:
                filas.append(ft.Row([
                    ft.Icon(ft.Icons.PLAY_CIRCLE_OUTLINE, color=VERDE, size=18),
                    ft.Text("Gratis en " + ", ".join(gratis), size=14, color=VERDE,
                            weight=ft.FontWeight.BOLD)], spacing=6))
            if quizas:
                filas.append(ft.Text(", ".join(quizas) + ": tiene una parte gratis y otra de "
                                     "pago; puede que esta sea gratis.", size=12, color=GRIS))
            for modalidad, provs in (datos or {}).items():
                piezas = []
                for p in provs:
                    suya = donde_ver.canonica(p["nombre"]) in mias
                    logo = (ft.Image(src=p["logo"], width=28, height=28, border_radius=6,
                                     fit=ft.BoxFit.COVER, error_content=ft.Container())
                            if p.get("logo") else None)
                    piezas.append(ft.Container(
                        padding=ft.Padding(4, 3, 10, 3), border_radius=8,
                        border=ft.Border.all(2 if suya else 1, VERDE if suya else LINEA),
                        tooltip="Está entre tus plataformas" if suya else None,
                        content=ft.Row([x for x in (logo, ft.Text(
                            p["nombre"].strip(), size=13, color=TEXTO,
                            weight=ft.FontWeight.BOLD if suya else None)) if x],
                            spacing=6, tight=True,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER)))
                filas.append(ft.Row([
                    ft.Text(modalidad, width=150, size=13, weight=ft.FontWeight.BOLD,
                            color=ETIQUETA),
                    ft.Row(piezas, wrap=True, spacing=8, run_spacing=6, expand=True)],
                    vertical_alignment=ft.CrossAxisAlignment.START))
            if not filas:
                filas.append(cargando_texto("Mirando dónde verla...") if buscando else
                             parrafo("Ahora mismo no está en ninguna plataforma en España.",
                                     GRIS, 13))
            filas.append(ft.Text("Datos de JustWatch", size=11, color=GRIS, italic=True))
            hueco.content = panel(ft.Column(filas, spacing=8), "Dónde verla en España")
            try:
                hueco.update()
            except Exception:
                pass

        datos, pedir = donde_ver.para_ficha(fa_id, tmdb_id)
        pintar(datos, buscando=pedir and not datos)
        if pedir:
            def tarea():
                nuevos = donde_ver.al_momento(fa_id, tmdb_id)
                if nuevos is not None:
                    pintar(nuevos)
                    if estado["rec"] and fa_id:
                        estado["rec"].recargar_plataformas()
                elif not datos:
                    pintar({})
            en_hilo(tarea)
        return hueco

    def selector_plataformas(al_cambiar=None):
        """Casillas de «Mis plataformas». Se guarda al momento."""
        elegidas = donde_ver.mis_plataformas()
        aviso = parrafo("", GRIS, 13)

        def contar():
            n = len(elegidas)
            aviso.value = ("Ninguna marcada." if not n else
                           f"{n} marcada{'s' if n != 1 else ''}: el filtro «Lo puedo ver hoy» "
                           "enseña solo lo que está en ellas.")

        def cambiar(nombre, si):
            if si:
                elegidas.add(nombre)
            else:
                elegidas.discard(nombre)
            donde_ver.guardar_mis_plataformas(elegidas)
            if estado["rec"]:
                estado["rec"].recargar_plataformas()
            contar()
            aviso.update()
            if al_cambiar:
                al_cambiar()
        casillas = [ft.Container(width=170, content=ft.Checkbox(
                        label=nombre, value=nombre in elegidas,
                        label_style=ft.TextStyle(size=13, color=TEXTO),
                        on_change=lambda e, n=nombre: cambiar(n, bool(e.control.value))))
                    for nombre, _ in donde_ver.PLATAFORMAS]
        contar()
        return ft.Column([ft.Row(casillas, wrap=True, spacing=4, run_spacing=0), aviso],
                         spacing=6)

    # ---------- modo sin FilmAffinity (sin_fa.py) ----------

    def votos_rapidos(tmdb_id, al_votar=None, tamano=26):
        """Fila de notas 1-10 (y «No la he visto») para el modo sin FilmAffinity."""
        fila = ft.Row(spacing=4, wrap=True, run_spacing=4)

        def pintar():
            actual = sin_fa.nota_de(tmdb_id)
            fila.controls = [ft.Container(
                ft.Text(str(n), size=12, color=SOBRE_ACENTO if actual == n else CAJA_TUYA,
                        weight=ft.FontWeight.BOLD),
                width=tamano, height=tamano, alignment=ft.Alignment.CENTER, border_radius=4,
                bgcolor=CAJA_TUYA if actual == n else PANEL,
                border=ft.Border.all(1, CAJA_TUYA), ink=True,
                on_click=lambda e, n=n: elegir(n)) for n in range(1, 11)]

        def elegir(n):
            sin_fa.votar(tmdb_id, None if sin_fa.nota_de(tmdb_id) == n else n)
            pintar()
            fila.update()
            if al_votar:
                al_votar(n)
        pintar()
        return fila

    def barra_sin_fa(activa):
        piezas = []
        for clave, texto, funcion in (("para_ti", "Para ti", abrir_para_ti),
                                      ("votar", "Votar más películas", abrir_votar_sin_fa),
                                      ("mis_votos", "Tus votos", abrir_mis_votos_sin_fa)):
            if clave == activa:
                piezas.append(ft.Text(texto, size=15, color=TEXTO, weight=ft.FontWeight.BOLD))
            else:
                piezas.append(enlace(texto, lambda e, f=funcion: mostrar_sin_fa(f), tamano=15))
        return ft.Row(piezas, spacing=22)

    def mostrar_sin_fa(funcion, *args):
        estado["pila"].clear()
        estado["posiciones"] = []
        estado["actual"] = (funcion, args)
        pintar_atras()
        funcion(*args)

    def entrar_sin_fa():
        """La aplicación para quien no usa FilmAffinity: sin pestañas ni gestor."""
        estado["modo"] = "sin_fa"
        for control in (pestanas, barra_filtros, buscador, sync_boton):
            control.visible = False
        if estado["rec"] is None:
            estado["rec"] = Recomendador()
        if sin_fa.resumen()["listo"]:
            mostrar_sin_fa(abrir_para_ti)
        elif not config.leer("sf_generos"):
            mostrar_sin_fa(abrir_inicio_sin_fa)
        else:
            mostrar_sin_fa(abrir_votar_sin_fa)

    def abrir_inicio_sin_fa():
        """Primer paso sin FilmAffinity: qué te gusta."""
        elegidos = set(json.loads(config.leer("sf_generos") or "[]"))
        casillas = [ft.Container(width=170, content=ft.Checkbox(
            label=nombre, value=gid in elegidos, label_style=ft.TextStyle(size=13),
            on_change=lambda e, g=gid: (elegidos.add(g) if e.control.value
                                        else elegidos.discard(g))))
            for gid, nombre in sin_fa.GENEROS.items()]

        def seguir():
            config.guardar("sf_generos", json.dumps(sorted(elegidos)))
            mostrar_sin_fa(abrir_votar_sin_fa)
        pintar_vista([
            ft.Text("Empezar sin FilmAffinity", size=26, weight=ft.FontWeight.BOLD,
                    color=TEXTO),
            panel(ft.Column([
                parrafo("Para recomendarte cine necesito conocerte un poco. Primero, marca "
                        "los géneros que más te gustan (los que quieras). Después votarás "
                        "algunas películas conocidas que hayas visto: con unas 20 ya puedo "
                        "recomendarte.", GRIS, 14),
                ft.Row(casillas, wrap=True, spacing=4, run_spacing=0),
                ft.Row([boton_azul("Siguiente", ft.Icons.ARROW_FORWARD, seguir),
                        enlace("Volver a la bienvenida", lambda e: (
                            sin_fa.activar(False), pantalla_inicial()))], spacing=16),
            ], spacing=12), "¿Qué cine te gusta?"),
            parrafo("Tus votos se guardan solo en tu equipo (y en tu Google Drive, si lo "
                    "activas en Ajustes). Si más adelante quieres usar tu cuenta de "
                    "FilmAffinity, se puede activar en Ajustes.", GRIS, 12),
        ])

    def abrir_votar_sin_fa(pagina=0):
        """La cuadrícula: películas conocidas de todas las épocas para votar."""
        contador = ft.Text("", size=14, color=TEXTO)
        ver = boton_azul("Ver mis recomendaciones", ft.Icons.MOVIE,
                         lambda: mostrar_sin_fa(abrir_para_ti))
        rejilla = ft.Row(wrap=True, spacing=14, run_spacing=18)

        def contar(_=None):
            r = sin_fa.resumen()
            contador.value = (f"Llevas {r['votos']} votos." + (
                f" Con {r['faltan']} más ya te recomiendo." if not r["listo"] else
                " Ya puedo recomendarte; cuantas más votes, mejor."))
            ver.disabled = not r["listo"]
            try:
                contador.update()
                ver.update()
            except Exception:
                pass

        def pieza(f):
            caja = ft.Container(width=170)

            def quitar():
                sin_fa.no_vista(f["tmdb_id"])
                caja.visible = False
                caja.update()
            caja.content = ft.Column([
                ft.Container(poster(f["poster"], 170, 255), ink=True,
                             on_click=lambda e: ir(abrir_ficha_tmdb, f["tmdb_id"])),
                ft.Text(f["titulo"], size=13, color=AZUL, weight=ft.FontWeight.BOLD,
                        max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(str(f["anio"] or ""), size=12, color=GRIS),
                votos_rapidos(f["tmdb_id"], contar, tamano=30),
                enlace("No la he visto", lambda e: quitar(), tamano=12)], spacing=4)
            return caja

        cargando = cargando_texto("Buscando películas conocidas...")
        pintar_vista([
            barra_sin_fa("votar"),
            panel(ft.Column([
                parrafo("Vota las que hayas visto, del 1 al 10. Las que no hayas visto, "
                        "sáltalas o pulsa «No la he visto».", GRIS, 14),
                ft.Row([contador, ver], spacing=20, wrap=True)], spacing=8),
                "Cuéntame qué has visto"),
            rejilla, cargando,
            ft.Row([boton_azul("Más películas", ft.Icons.REFRESH,
                               lambda: mostrar_sin_fa(abrir_votar_sin_fa, pagina + 1))]),
        ])
        contar()

        def tarea():
            generos = json.loads(config.leer("sf_generos") or "[]")
            try:
                pelis = sin_fa.para_votar(pagina, generos, cuantas=30)
            except Exception as error:
                pelis = []
                cargando.value = f"No he podido traer películas de TMDb ({error})."
            rejilla.controls = [pieza(f) for f in pelis]
            if pelis:
                cargando.visible = False
            page.update()
        en_hilo(tarea)

    def tarjeta_sin_fa(f, al_quitar=None):
        caja = ft.Container(bgcolor=PANEL, padding=12, border=ft.Border.all(1, LINEA),
                            ink=True, on_click=lambda e: ir(abrir_ficha_tmdb, f["tmdb_id"]))

        def fuera(marca):
            estado["rec"].marcar(-f["tmdb_id"], marca)
            if marca != "interesa":
                caja.visible = False
                caja.update()
            else:
                avisar_barra(f"«{f['titulo']}» está en «Me interesan».")
        caja.content = ft.Row([
            poster(f["poster"], 90, 135),
            ft.Column([
                ft.Text(f["titulo"], size=17, weight=ft.FontWeight.BOLD, color=AZUL),
                ft.Text(" · ".join(str(x) for x in (f["anio"], ", ".join(
                    g for g in f["generos"] if g)) if x), size=13, color=GRIS),
                ft.Text(f.get("motivo") or "", size=12, color=GRIS, italic=True),
                ft.Text(f.get("sinopsis") or "", size=12, color=TEXTO, max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS),
                ft.Row([ft.Text("¿La has visto?", size=12, color=ETIQUETA),
                        votos_rapidos(f["tmdb_id"], lambda n: (
                            setattr(caja, "visible", False), caja.update()))],
                       spacing=8, wrap=True),
                ft.Row([boton_me_interesa(lambda: fuera("interesa")),
                        enlace("No me interesa", lambda e: fuera("descartar"))],
                       spacing=12)], spacing=4, expand=True),
            caja_nota(float(f["nota_tmdb"]) if f.get("nota_tmdb") else None,
                      f"TMDb · {miles(f['votos_tmdb'] or 0)}"),
        ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START)
        return caja

    def abrir_para_ti():
        cabecera = ft.Text("", size=13, color=GRIS, italic=True)
        cuerpo = ft.Column([cargando_texto("Preparando tus recomendaciones...")], spacing=12)
        pintar_vista([barra_sin_fa("para_ti"), cabecera, cuerpo])

        def tarea():
            generos = json.loads(config.leer("sf_generos") or "[]")
            r = sin_fa.resumen()
            try:
                pelis = sin_fa.recomendar(150, generos)
            except Exception as error:
                cuerpo.controls = [parrafo(f"No he podido preparar tus recomendaciones "
                                           f"({error}).", GRIS, 14)]
                page.update()
                return
            cabecera.value = (f"Según tus {r['votos']} votos · vota más para afinarlas"
                              if pelis else "")
            cuerpo.controls = [tarjeta_sin_fa(f) for f in pelis[:40]] or [parrafo(
                "Aún no tengo con qué recomendarte: vota algunas películas que te hayan "
                "gustado.", GRIS, 14)]
            restantes = pelis[40:]

            def mas():
                tanda, restantes[:] = restantes[:20], restantes[20:]
                return [tarjeta_sin_fa(f) for f in tanda]
            estado["mas"] = [mas] if restantes else []
            page.update()
        en_hilo(tarea)

    def abrir_mis_votos_sin_fa():
        votos = sin_fa.mis_votos()
        bd = sin_fa.conectar()
        try:
            fichas = {f["tmdb_id"]: f for f in sin_fa._fichas(bd, list(votos))}
        finally:
            bd.close()
        orden = sorted(votos, key=lambda t: votos[t][1] or "", reverse=True)
        filas = []
        for t in orden:
            f = fichas.get(t)
            if not f:
                continue
            filas.append(ft.Container(bgcolor=PANEL, padding=8, border=ft.Border.all(1, LINEA),
                                      ink=True, on_click=lambda e, t=t: ir(abrir_ficha_tmdb, t),
                                      content=ft.Row([
                poster(f["poster"], 46, 69),
                ft.Column([ft.Text(f["titulo"], size=14, color=AZUL,
                                   weight=ft.FontWeight.BOLD),
                           ft.Text(str(f["anio"] or ""), size=12, color=GRIS)],
                          spacing=2, expand=True),
                votos_rapidos(t, tamano=24)], spacing=12)))
        pintar_vista([barra_sin_fa("mis_votos"),
                      ft.Text(f"{len(votos)} votos", size=13, color=GRIS), *filas])

    # ---------- «Te recordará a…» (recordar.py) ----------

    def bloque_te_recordara(pid):
        """Parecidas en todo: historia, forma de contar, estética y autoría. Se calcula en
        segundo plano (tarda alrededor de un segundo) y aparece cuando está."""
        hueco = ft.Container()

        def tarea():
            rec = estado["rec"]
            try:
                parecidas = recordar.te_recordara(rec, pid, 12)
            except Exception:
                return
            if not parecidas:
                return
            filas = []
            for s_, otra, porque, _ in parecidas:
                f = rec._fila(otra)
                f["pie"] = pie_de(f)
                f["ayuda"] = porque[:1].upper() + porque[1:] if porque else None
                filas.append(f)
            hueco.content = panel(ft.Column([
                ft.Text("Parecidas en la historia, en la forma de contar, en la estética y "
                        "en quién las hizo. Pasa el ratón por encima para ver el porqué.",
                        size=13, color=GRIS),
                tira(filas)], spacing=6), "Te recordará a…")
            try:
                hueco.update()
            except Exception:
                pass
        en_hilo(tarea)
        return hueco

    # ---------- tu nivel de cinéfilo (nivel.py) ----------

    def tarjeta_nivel(rec, con_alias=False):
        """Tu ficha de personaje: nivel, título, atributos y logros."""
        try:
            d = nivel_rpg.calcular(rec)
        except Exception as error:
            return panel(parrafo(f"No he podido calcular tu nivel ({error}).", GRIS, 13),
                         "Tu nivel de cinéfilo")
        caja = ft.Column(spacing=10)
        partes = []
        if con_alias:
            campo = ft.TextField(label="Tu alias", value=d["alias"], dense=True, width=260,
                                 text_size=14, bgcolor=PANEL, border_color=LINEA, border_radius=12,
                                 hint_text="p. ej. Rockosturm")

            def guardar_alias(e=None):
                config.guardar(nivel_rpg.CLAVE_ALIAS, (campo.value or "").strip() or None)
                nuevo = tarjeta_nivel(estado["rec"], con_alias=True)
                caja.controls = nuevo.content.controls if hasattr(nuevo, "content") else []
                avisar_barra("Alias guardado.")
                page.update()
            campo.on_submit = guardar_alias
            campo.on_blur = guardar_alias
            partes.append(campo)
        siguiente = d["siguiente"]
        if siguiente:
            desde = max(x for x, _ in nivel_rpg.RANGOS if x <= d["nivel"])
            fraccion = (d["nivel"] - desde) / (siguiente[0] - desde)
            texto_sig = f"{siguiente[0] - d['nivel']} niveles para «{siguiente[1]}»"
        else:
            fraccion, texto_sig = 1, "Rango máximo"
        partes += [
            ft.Row([
                ft.Container(ft.Column([
                    ft.Text(str(d["nivel"]), size=34, weight=ft.FontWeight.BOLD,
                            color=SOBRE_ACENTO),
                    ft.Text(f"de {d['maximo']}", size=11, color="#5A3B00")],
                    spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    bgcolor=CAJA_TUYA, border_radius=18, width=96, height=86,
                    alignment=ft.Alignment.CENTER),
                ft.Column([
                    ft.Text(d["titulo"], size=19, weight=ft.FontWeight.BOLD, color=TEXTO),
                    ft.Text(f"Rango: {d['rango']}", size=14, color=TEXTO),
                    ft.Text(f"Por {d['guino']}." + (
                        f" Lo has ganado con {', '.join(d['por'][:-1])} y {d['por'][-1]}."
                        if len(d["por"]) > 1 else ""), size=13, color=GRIS, italic=True),
                    ft.Row([ft.ProgressBar(value=fraccion, width=260, height=6,
                                           border_radius=3, color=NARANJA, bgcolor=LINEA),
                            ft.Text(texto_sig, size=12, color=GRIS)], spacing=10)],
                    spacing=4, expand=True)],
                spacing=16, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ]
        filas_attr = []
        for nombre_a, valor_a, detalle_a in d["atributos"]:
            filas_attr.append(ft.Container(width=330, tooltip=detalle_a, content=ft.Row([
                ft.Text(nombre_a, size=13, color=ETIQUETA, width=95,
                        weight=ft.FontWeight.BOLD),
                ft.ProgressBar(value=valor_a / 100, width=160, height=8, border_radius=4,
                               color=AZUL, bgcolor=LINEA),
                ft.Text(str(valor_a), size=13, color=TEXTO)], spacing=8)))
        partes.append(ft.Row(filas_attr, wrap=True, spacing=18, run_spacing=6))
        if d["logros"]:
            partes.append(ft.Row([ft.Container(
                ft.Text(l, size=12, color=TEXTO), padding=ft.Padding(10, 4, 10, 4),
                border_radius=12, border=ft.Border.all(1, NARANJA)) for l in d["logros"]],
                wrap=True, spacing=8, run_spacing=6))
        partes.append(ft.Text(
            f"{miles(d['votos'])} votos ({d['puntos']['cantidad']} puntos) y variedad "
            f"({d['puntos']['variedad']} puntos). Con tus votos superas al "
            f"{d['percentil_almas']} % de tus almas gemelas, que ya son de los que más "
            "votan en FilmAffinity.", size=11, color=GRIS))
        caja.controls = partes
        return panel(caja, "Tu nivel de cinéfilo")

    # ---------- amigos de FilmAffinity (amigos.py) ----------

    def bloque_amigos(pid):
        """«Tus amigos» en la ficha: quién la ha visto y su nota. Nada si no tienes amigos
        leídos; sale de lo guardado, sin pedir nada a FilmAffinity."""
        try:
            todos = amigos.lista()
        except Exception:
            return None
        if not todos:
            return None
        votos = amigos.votos_de(pid)
        bajando = [a for a in todos if not a["completa"]]
        filas = []
        if votos:
            piezas = []
            for v in votos:
                piezas.append(ft.Container(
                    padding=ft.Padding(10, 4, 4, 4), border_radius=8,
                    border=ft.Border.all(1, LINEA), bgcolor=PANEL,
                    tooltip=f"La votó el {fecha_larga(v['fecha'])}" if v.get("fecha") else None,
                    content=ft.Row([
                        ft.Text(v["nombre"], size=13, color=TEXTO),
                        ft.Container(ft.Text(str(v["nota"]), size=13, color=SOBRE_OSCURO,
                                             weight=ft.FontWeight.BOLD),
                                     bgcolor=CAJA_MEDIA, border_radius=6,
                                     padding=ft.Padding(8, 2, 8, 2))],
                        spacing=8, tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER)))
            media = sum(v["nota"] for v in votos) / len(votos)
            filas.append(ft.Text(
                f"La han visto {len(votos)} de tus {len(todos)} amigos"
                + (f" · su media, {nota_es(media)}" if len(votos) > 1 else ""),
                size=13, color=GRIS))
            filas.append(ft.Row(piezas, wrap=True, spacing=8, run_spacing=6))
        else:
            filas.append(ft.Text(f"Ninguno de tus {len(todos)} amigos la ha votado.",
                                 size=13, color=GRIS))
        if bajando:
            filas.append(ft.Text(
                "Aún estoy bajando los votos de " + ", ".join(
                    amigos.nombre_visible(a) for a in bajando[:3])
                + (" y otros" if len(bajando) > 3 else "") + ".",
                size=11, color=GRIS, italic=True))
        return panel(ft.Column(filas, spacing=8), "Tus amigos")

    def panel_amigos():
        """En Ajustes: tus amigos de FilmAffinity y «Volver a leer»."""
        caja = ft.Column(spacing=8)
        aviso = parrafo("", GRIS, 13)

        def pintar():
            todos = amigos.lista()
            filas = []
            leida = config.leer(amigos.CLAVE_LEIDOS)
            if leida:
                filas.append(parrafo(
                    f"Se leen solos cada semana, cuando hay sesión de FilmAffinity. Última "
                    f"vez: {fecha_larga(leida)}. Sus votos se bajan poco a poco, unas pocas "
                    "páginas cada vez.", GRIS, 13))
            try:
                cambios = json.loads(config.leer(amigos.CLAVE_CAMBIOS) or "{}")
            except ValueError:
                cambios = {}
            if cambios.get("altas") or cambios.get("bajas"):
                filas.append(parrafo(
                    f"El {fecha_larga(cambios['fecha'])}: " + amigos.texto_cambios(
                        {"total": 1, **cambios}), GRIS, 13))
            if todos:
                for a in todos:
                    estado_a = (f"{a['votos']:,} votos".replace(",", ".") if a["completa"]
                                else f"bajando sus votos ({a['votos']:,} hasta ahora)"
                                .replace(",", "."))
                    filas.append(ft.Row([
                        ft.Text(amigos.nombre_visible(a), size=14, color=TEXTO, width=260),
                        ft.Text(estado_a, size=13, color=GRIS)], spacing=12))
            elif amigos.leida_alguna_vez():
                filas.append(parrafo(
                    "No tienes amigos en FilmAffinity. Se añaden allí, en «Mis amigos / "
                    "usuarios favoritos», con su nombre de usuario; luego pulsa «Volver a "
                    "leer».", GRIS, 13))
            else:
                filas.append(parrafo(
                    "Tus amigos de FilmAffinity se leen solos en cuanto hay sesión, y en cada "
                    "ficha verás cuáles la han visto y su nota. Sus votos se bajan poco a "
                    "poco, sin prisa.", GRIS, 13))
            filas.append(ft.Row([boton_azul("Volver a leer ahora" if amigos.leida_alguna_vez()
                                            else "Leer mis amigos", ft.Icons.GROUP,
                                            leer), aviso], spacing=14, wrap=True))
            caja.controls = filas
            try:
                caja.update()
            except Exception:
                pass

        def leer():
            aviso.value = "Leyendo tus amigos en FilmAffinity..."
            aviso.update()

            def tarea():
                r = pedir_al_ayudante({"orden": "amigos"}, 240)
                datos = (r or {}).get("amigos") or {}
                if datos.get("sin_sesion"):
                    aviso.value = ("Tu sesión de FilmAffinity no está iniciada: pulsa "
                                   "«Conectar con FilmAffinity» (arriba) y vuelve a probar.")
                elif "lista" in datos:
                    resultado = amigos.aplicar_lectura(datos, automatica=False)
                    n = resultado.get("total", 0)
                    aviso.value = (amigos.texto_cambios(resultado) if resultado.get("altas")
                                   or resultado.get("bajas") or resultado.get("primera")
                                   else f"{n} amigo{'s' if n != 1 else ''}, sin cambios."
                                   if n else "")
                    pintar()
                else:
                    aviso.value = ("No he podido leer tus amigos" +
                                   (f" ({datos['error']})." if datos.get("error") else "."))
                try:
                    aviso.update()
                except Exception:
                    pass
            en_hilo(tarea)
        pintar()
        return caja

    # ---------- Letterboxd (letterboxd.py) ----------

    def panel_letterboxd():
        """En Ajustes: el puente con Letterboxd. Hacia allí, un archivo para su importador
        (Letterboxd no tiene API abierta); desde allí, su RSS público y el zip de «Export
        your data», que se convierten en propuestas para poner en FilmAffinity."""
        caja = ft.Column(spacing=10)
        aviso = parrafo("", GRIS, 13)
        campo_lb = ft.TextField(label="Tu usuario de Letterboxd (o el enlace a tu perfil)",
                                value=config.leer(letterboxd.AJUSTE_USUARIO, "") or "",
                                dense=True, width=360, text_size=14)
        propuestas_caja = ft.Column(spacing=6)

        def refrescar(*controles):
            for c in controles:
                try:
                    c.update()
                except Exception:
                    pass

        def guardar_usuario(e=None):
            usuario = letterboxd.usuario_de_texto(campo_lb.value)
            if not usuario:
                aviso.value = "Ese no parece un usuario de Letterboxd."
                return refrescar(aviso)
            config.guardar(letterboxd.AJUSTE_USUARIO, usuario)
            campo_lb.value = usuario
            refrescar(campo_lb)
            leer_rss()

        def leer_rss():
            aviso.value = "Mirando tu actividad reciente en Letterboxd..."
            refrescar(aviso)

            def tarea():
                try:
                    n = letterboxd.actualizar_desde_rss(forzar=True)
                    aviso.value = ("Leído. " + (f"{n} nota{'s' if n != 1 else ''} nueva"
                                                f"{'s' if n != 1 else ''} para FilmAffinity."
                                                if n else "Nada nuevo que poner en FilmAffinity."))
                except Exception as error:
                    aviso.value = f"No he podido leer tu Letterboxd ({error})."
                refrescar(aviso)
                pintar_propuestas()
            en_hilo(tarea)

        async def importar_zip(e):
            archivos = await selector.pick_files(
                dialog_title="Elige el zip que te ha dado Letterboxd (Export your data)",
                allowed_extensions=["zip"])
            if not archivos or not archivos[0].path:
                return
            aviso.value = "Leyendo el zip de Letterboxd..."
            refrescar(aviso)

            def tarea():
                try:
                    datos = letterboxd.leer_zip(archivos[0].path)
                    dif = letterboxd.diferencias(datos["notas"])
                    n = letterboxd.guardar_propuestas(dif)
                    sin = len(dif["sin_casar"])
                    aviso.value = (f"{len(datos['notas'])} notas leídas: {n} para poner en "
                                   "FilmAffinity" + (f"; {sin} películas aún no están en Kinora"
                                                     if sin else "") + ".")
                except Exception as error:
                    aviso.value = f"No he podido leer ese zip ({error})."
                refrescar(aviso)
                pintar_propuestas()
            en_hilo(tarea)

        def exportar(todo=False):
            aviso.value = "Preparando el archivo para Letterboxd..."
            refrescar(aviso)

            def tarea():
                try:
                    archivos, r = letterboxd.exportar(todo=todo)
                except Exception as error:
                    aviso.value = f"No he podido preparar el archivo ({error})."
                    return refrescar(aviso)
                if not archivos:
                    aviso.value = "No hay notas nuevas ni cambiadas desde la última vez."
                    return refrescar(aviso)
                partes = f" en {len(archivos)} archivos" if len(archivos) > 1 else ""
                aviso.value = (f"{r['exportadas']} notas listas{partes}. En Letterboxd, pulsa "
                               "«Select a file», elige el archivo de la carpeta que se abre y "
                               "confirma. Las series no pasan: Letterboxd solo lleva películas.")
                refrescar(aviso)
                if os.name == "nt":
                    try:
                        os.startfile(str((CARPETA / letterboxd.CARPETA).resolve()))
                    except OSError:
                        pass
                abrir_navegador(letterboxd.URL_IMPORTAR)
                pintar()
            en_hilo(tarea)

        def subida():
            letterboxd.confirmar_subida()
            aviso.value = "Apuntado. La próxima vez solo saldrá lo nuevo o cambiado."
            refrescar(aviso)
            pintar()

        def poner(filas):
            votos = letterboxd.resolver([f[0] for f in filas], True)
            for pid, nota in votos.items():
                estado["rec"].votar(pid, nota)
            if votos:
                avisar_barra(f"{len(votos)} nota{'s' if len(votos) != 1 else ''} de "
                             "Letterboxd en Kinora; pasándolas a FilmAffinity...")
                enviar_votos_a_fa()
            pintar_propuestas()

        def descartar(filas):
            letterboxd.resolver([f[0] for f in filas], False)
            pintar_propuestas()

        def pintar_propuestas():
            try:
                filas = letterboxd.propuestas()
            except Exception:
                filas = []
            controles = []
            if filas:
                controles.append(ft.Row([
                    parrafo(f"De Letterboxd, para FilmAffinity ({len(filas)}):", TEXTO, 14, True),
                    enlace("Poner todas", lambda e: poner(filas)),
                    enlace("Descartar todas", lambda e: descartar(filas))], spacing=14, wrap=True))
                for f in filas[:40]:
                    pid, titulo, nota_lb, nota_fa, visto = f
                    en_fa = f"en FA tiene un {nota_fa}" if nota_fa else "no está en FA"
                    controles.append(ft.Row([
                        enlace(titulo or str(pid), lambda e, p=pid: abrir_ficha(p), tamano=14),
                        ft.Text(f"{nota_lb} ({letterboxd.estrellas_texto(nota_lb)}) · {en_fa}",
                                size=13, color=GRIS),
                        enlace("Poner en FA", lambda e, x=f: poner([x])),
                        enlace("Descartar", lambda e, x=f: descartar([x]))],
                        spacing=12, wrap=True))
                if len(filas) > 40:
                    controles.append(parrafo(f"Y {len(filas) - 40} más.", GRIS, 13))
            propuestas_caja.controls = controles
            refrescar(propuestas_caja)

        def pintar():
            usuario = config.leer(letterboxd.AJUSTE_USUARIO)
            leido = config.leer(letterboxd.AJUSTE_RSS)
            filas = [parrafo(
                "Kinora hace de puente: tus notas de FilmAffinity y de Kinora pasan a "
                "Letterboxd con su importador, y lo que veas en Letterboxd te lo propone aquí "
                "(y en «Hoy en Kinora») para ponerlo en FilmAffinity. Las notas pasan "
                "exactas: un 7 son 3,5 estrellas.", GRIS, 13),
                ft.Row([campo_lb, boton_azul("Guardar", ft.Icons.CHECK, guardar_usuario)],
                       spacing=12, wrap=True)]
            if usuario:
                filas.append(parrafo(
                    "Tu actividad reciente se mira sola cada 3 horas" +
                    (f" (última vez: {fecha_larga(leido[:10])})." if leido else "."), GRIS, 13))
            pendiente = config.leer(letterboxd.AJUSTE_POR_CONFIRMAR)
            filas.append(ft.Row([
                boton_azul("Pasar mis notas a Letterboxd", ft.Icons.UPLOAD,
                           lambda: exportar(False)),
                *([enlace("Ya lo he importado", lambda e: subida())] if pendiente else []),
                enlace("Volver a pasarlas todas", lambda e: exportar(True)),
            ], spacing=14, wrap=True))
            filas.append(ft.Row([
                *([enlace("Mirar ahora mi Letterboxd", lambda e: leer_rss())] if usuario else []),
                enlace("Traer todo mi Letterboxd (zip de «Export your data»)", importar_zip),
            ], spacing=14, wrap=True))
            filas += [aviso, propuestas_caja]
            caja.controls = filas
            refrescar(caja)
            pintar_propuestas()

        pintar()
        return caja

    # ---------- listas propias (listas.py) ----------

    def elegir_lista(pid, al_terminar):
        """Controles para meter una película en una lista (o en una nueva)."""
        ya = listas.listas_de(pid)
        opciones = [ft.DropdownOption(key=str(l["id"]), text=l["nombre"])
                    for l in listas.todas() if l["id"] not in ya]
        nueva = ft.TextField(hint_text="Nueva lista", dense=True, width=190, text_size=13,
                             bgcolor=PANEL, border_color=LINEA)

        def anadir_a(lid, nombre):
            listas.anadir(lid, pid)
            avisar_barra(f"Añadida a «{nombre}».")
            al_terminar()

        def elegir(e):
            lid = int(e.control.value)
            anadir_a(lid, next(o.text for o in opciones if o.key == e.control.value))

        def crear(e=None):
            nombre = (nueva.value or "").strip()
            if nombre:
                anadir_a(listas.crear(nombre), nombre)
        nueva.on_submit = crear
        controles = []
        if opciones:
            controles.append(ft.Dropdown(label="Añadir a", width=220, dense=True,
                                         text_size=13, options=opciones, on_select=elegir))
        controles += [nueva, enlace("Crear y añadir", crear),
                      enlace("Cancelar", lambda e: al_terminar())]
        return controles

    def control_listas(pid):
        """En la ficha: en qué listas está y «Añadir a lista…»."""
        caja = ft.Row(spacing=10, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def pintar():
            ya = listas.listas_de(pid)
            nombres = [l["nombre"] for l in listas.todas() if l["id"] in ya]
            caja.controls = []
            if nombres:
                caja.controls.append(ft.Text("En tus listas: " + ", ".join(nombres), size=12,
                                             color=VERDE, weight=ft.FontWeight.BOLD))
            caja.controls.append(enlace("Añadir a lista…", lambda e: abrir_selector()))
            try:
                caja.update()
            except Exception:
                pass

        def abrir_selector():
            caja.controls = elegir_lista(pid, pintar)
            caja.update()
        pintar()
        return caja

    def vista_interesan_cabecera(activa):
        """Arriba de «Me interesan»: tu lista de siempre o tus listas propias."""
        n = len(listas.todas())
        piezas = []
        for clave, texto in (("interesan", "Me interesan"),
                             ("listas", f"Mis listas ({n})" if n else "Mis listas")):
            if clave == activa:
                piezas.append(ft.Text(texto, size=14, color=TEXTO, weight=ft.FontWeight.BOLD))
            else:
                piezas.append(enlace(texto, lambda e, c=clave: (
                    estado.__setitem__("vista_interesan", c), mostrar("Me interesan")),
                    tamano=14))
        return ft.Row(piezas, spacing=18)

    def pintar_mis_listas(rec):
        todas = listas.todas()
        subtitulo.value = (f"{len(todas)} listas tuyas" if len(todas) != 1 else "1 lista tuya") \
            if todas else "Tus listas propias: ciclos, pendientes, temas..."
        lista.controls.append(vista_interesan_cabecera("listas"))
        nombre = ft.TextField(label="Nombre de la lista nueva", dense=True, width=300,
                              text_size=13, bgcolor=PANEL, border_color=LINEA)
        descripcion = ft.TextField(label="Descripción (opcional)", dense=True, width=360,
                                   text_size=13, bgcolor=PANEL, border_color=LINEA)

        def crear(e=None):
            if (nombre.value or "").strip():
                lid = listas.crear(nombre.value, descripcion.value)
                ir(abrir_lista, lid)
        nombre.on_submit = crear
        lista.controls.append(ft.Row([nombre, descripcion,
                                      boton_azul("Crear lista", ft.Icons.ADD, crear)],
                                     spacing=10, wrap=True))
        if not todas:
            lista.controls.append(parrafo(
                "Aún no tienes ninguna. Crea una aquí y añade películas desde su ficha o "
                "desde cualquier tarjeta con «Añadir a lista…».", GRIS, 14))
        for l in todas:
            vistas, total, media = listas.progreso(l, rec.votos)
            pie = f"vistas {vistas} de {total}" + (f" · tu media {nota_es(media)}"
                                                   if media else "")
            tira_l = tira([{**rec._fila(p), "pie": pie_de(rec._fila(p))}
                           for p in l["ids"][:12]]) if l["ids"] else parrafo(
                "Vacía por ahora.", GRIS, 13)
            lista.controls.append(ft.Container(
                bgcolor=PANEL, border=ft.Border.all(1, LINEA), padding=12, ink=True,
                on_click=lambda e, i=l["id"]: ir(abrir_lista, i),
                content=ft.Column([
                    ft.Row([ft.Text(l["nombre"], size=17, weight=ft.FontWeight.BOLD,
                                    color=AZUL, expand=True),
                            ft.Text(pie, size=13, color=GRIS)]),
                    *([ft.Text(l["descripcion"], size=13, color=TEXTO)]
                      if l["descripcion"] else []),
                    ft.ProgressBar(value=vistas / total if total else 0, height=6,
                                   color=VERDE, bgcolor=LINEA, border_radius=3),
                    tira_l], spacing=6)))

    def abrir_lista(lid):
        rec = estado["rec"]
        l = listas.una(lid)
        if not l:
            pintar_vista([ft.Row([boton_volver()]), parrafo("Esta lista ya no existe.", GRIS)])
            return
        vistas, total, media = listas.progreso(l, rec.votos)
        cabecera = ft.Column(spacing=6)

        def pintar_cabecera():
            cabecera.controls = [
                ft.Row([ft.Text(l["nombre"], size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                        enlace("Renombrar", lambda e: editar()),
                        enlace("Borrar la lista", lambda e: preguntar_borrar())],
                       spacing=16, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                *([parrafo(l["descripcion"], TEXTO, 14)] if l["descripcion"] else []),
                ft.Text(f"Vistas {vistas} de {total}" +
                        (f" · tu media {nota_es(media)}" if media else ""), size=14,
                        color=GRIS),
                ft.ProgressBar(value=vistas / total if total else 0, height=8, width=420,
                               color=VERDE, bgcolor=LINEA, border_radius=4),
            ]
            try:
                cabecera.update()
            except Exception:
                pass

        def editar():
            campo_n = ft.TextField(value=l["nombre"], dense=True, width=300, text_size=14,
                                   bgcolor=PANEL, border_color=LINEA)
            campo_d = ft.TextField(value=l["descripcion"] or "", dense=True, width=420,
                                   text_size=13, label="Descripción", bgcolor=PANEL,
                                   border_color=LINEA)

            def guardar(e=None):
                listas.renombrar(lid, campo_n.value, campo_d.value or "")
                abrir_lista(lid)
            campo_n.on_submit = guardar
            cabecera.controls = [ft.Row([campo_n, campo_d, boton_azul("Guardar", ft.Icons.CHECK,
                                                                      guardar),
                                         enlace("Cancelar", lambda e: pintar_cabecera())],
                                        spacing=10, wrap=True)]
            cabecera.update()

        def preguntar_borrar():
            cabecera.controls = [ft.Row([
                ft.Text(f"¿Borrar «{l['nombre']}»? Las películas no se tocan, solo la lista.",
                        size=14, color=TEXTO),
                ft.Button("Sí, borrarla", on_click=lambda e: borrar(),
                          style=ft.ButtonStyle(bgcolor=CAJA_TUYA, color=SOBRE_ACENTO)),
                enlace("Cancelar", lambda e: pintar_cabecera())], spacing=14, wrap=True)]
            cabecera.update()

        def borrar():
            listas.borrar(lid)
            avisar_barra(f"Lista «{l['nombre']}» borrada.")
            estado["vista_interesan"] = "listas"
            estado["pila"].clear()
            estado["actual"] = None
            estado.pop("lista_guardada", None)
            pintar_atras()
            mostrar("Me interesan")

        def mover(pid, paso):
            listas.mover(lid, pid, paso)
            abrir_lista(lid)

        def quitar(pid):
            listas.quitar(lid, pid)
            abrir_lista(lid)

        filas = []
        for i, pid in enumerate(l["ids"]):
            r = rec._fila(pid)
            botones_orden = ft.Row([
                ft.IconButton(ft.Icons.ARROW_UPWARD, icon_size=16, icon_color=AZUL,
                              tooltip="Subir", disabled=i == 0,
                              on_click=lambda e, p=pid: mover(p, -1)),
                ft.IconButton(ft.Icons.ARROW_DOWNWARD, icon_size=16, icon_color=AZUL,
                              tooltip="Bajar", disabled=i == len(l["ids"]) - 1,
                              on_click=lambda e, p=pid: mover(p, 1)),
                enlace("Quitar", lambda e, p=pid: quitar(p), tamano=12)], spacing=0,
                tight=True)
            derecha = (nota_con_fecha(r["tu_nota"], r.get("tu_fecha"))
                       if r.get("tu_nota") is not None else ft.Text("sin ver", size=12,
                                                                    color=GRIS))
            filas.append(ft.Row([ft.Text(f"{i + 1}.", size=13, color=GRIS, width=28),
                                 ft.Container(fila(r, derecha), expand=True), botones_orden],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER))
        pintar_cabecera()
        pintar_vista([ft.Row([boton_volver()]), panel(cabecera),
                      *(filas or [parrafo("Vacía por ahora. Añade películas desde su ficha o "
                                          "desde cualquier tarjeta con «Añadir a lista…».",
                                          GRIS, 14)])])

    # ---------- retos (retos.py) ----------

    def avisar_retos(rec=None):
        """Si algún reto se acaba de completar, lo dice abajo, sin más."""
        try:
            hechos = retos.comprobar(rec or estado["rec"])
        except Exception:
            return
        if hechos:
            avisar_barra("Reto completado: " + ", ".join(hechos) + ".")

    def barra_reto(r, ancho=320):
        return ft.Row([
            ft.ProgressBar(value=r["cuenta"] / r["objetivo"] if r["objetivo"] else 0,
                           width=ancho, height=8, border_radius=4, bgcolor=LINEA,
                           color=VERDE if r["completado"] else AZUL),
            ft.Text("Completado" if r["completado"] else f"{r['cuenta']} de {r['objetivo']}",
                    size=13, color=VERDE if r["completado"] else GRIS,
                    weight=ft.FontWeight.BOLD if r["completado"] else None)],
            spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    def bloque_tus_retos(rec, solo=None):
        """Panel pequeño para Sugerencias y el Diario."""
        mios = retos.mis_retos(rec)
        if solo:
            mios = [r for r in mios if solo(r)]
        filas = [ft.Row([ft.Text(r["titulo"], size=14, color=TEXTO, width=300),
                         barra_reto(r, 220)], spacing=12) for r in mios[:4]]
        if not filas:
            filas = [parrafo("Aún no has aceptado ningún reto: una película de cada década, "
                             "un clásico al mes, la filmografía de un director...", GRIS, 13)]
        filas.append(enlace("Ver los retos", lambda e: ir(abrir_retos)))
        return panel(ft.Column(filas, spacing=8), "Tus retos")

    def abrir_retos():
        rec = estado["rec"]
        avisar_retos(rec)
        bloques = [ft.Row([boton_volver()]),
                   ft.Text("Retos", size=26, weight=ft.FontWeight.BOLD, color=TEXTO)]
        guardados_ = retos.guardados()
        for r in retos.mis_retos(rec):
            st = guardados_[r["id"]]
            props = [] if r["completado"] else retos.propuestas(rec, r["id"], st, 12)
            contenido = [barra_reto(r, 420)]
            if r["detalle"]:
                contenido.append(parrafo(r["detalle"], GRIS, 13))
            if r["hechas"]:
                contenido.append(ft.Text("Ya cuentan", size=13, color=ETIQUETA,
                                         weight=ft.FontWeight.BOLD))
                contenido.append(tira([{**rec._fila(p), "pie": pie_de(rec._fila(p))}
                                       for p in r["hechas"][:20]]))
            if props:
                contenido.append(ft.Text("Para avanzar", size=13, color=ETIQUETA,
                                         weight=ft.FontWeight.BOLD))
                contenido.append(tira([{**rec._fila(p), "pie": pie_de(rec._fila(p))}
                                       for p in props]))
            aceptado = fecha_larga(r["aceptado"]) if r.get("aceptado") else None
            pie = [ft.Text(f"Aceptado el {aceptado}", size=12, color=GRIS)] if aceptado else []
            pie.append(enlace("Abandonar el reto",
                              lambda e, i=r["id"]: (retos.abandonar(i), abrir_retos()),
                              tamano=12))
            contenido.append(ft.Row(pie, spacing=16))
            bloques.append(panel(ft.Column(contenido, spacing=8), r["titulo"]))

        disponibles = retos.disponibles(rec)
        if disponibles:
            filas = []
            for rid, nombre, texto, params in disponibles:
                extra = []
                if rid == "anual":
                    eleccion = ft.Dropdown(
                        width=120, dense=True, text_size=13, value=str(params["objetivo"]),
                        options=[ft.DropdownOption(key=str(o), text=str(o))
                                 for o in retos.OBJETIVOS_ANUALES])
                    extra.append(eleccion)

                    def aceptar_anual(e=None, c=eleccion, p=params):
                        retos.aceptar(rec, "anual", {**p, "objetivo": int(c.value)})
                        abrir_retos()
                    accion = boton_azul("Aceptar", ft.Icons.FLAG, aceptar_anual)
                    nombre = f"Reto anual {params['anio']}: películas"
                else:
                    accion = boton_azul(
                        "Aceptar", ft.Icons.FLAG,
                        lambda i=rid, p=params: (retos.aceptar(rec, i, p), abrir_retos()))
                filas.append(ft.Row([
                    ft.Column([ft.Text(nombre, size=15, weight=ft.FontWeight.BOLD,
                                       color=TEXTO),
                               ft.Text(texto, size=13, color=GRIS)], spacing=2, expand=True),
                    *extra, accion], spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER))
            bloques.append(panel(ft.Column(filas, spacing=14), "Retos que puedes aceptar"))
        pintar_vista(bloques)

    def pintar_volver(rec):
        """Volver a ver: arriba una segunda oportunidad destacada; debajo, reencuentros con
        segundas oportunidades intercaladas, sin fin y distintos en cada visita."""
        volver = rec.volver_a_ver()
        if estado_filtros["hoy"] or estado_filtros["gratis"]:
            vale = rec.es_gratis if estado_filtros["gratis"] else rec.puedo_ver
            volver["lista"] = [v for v in volver["lista"] if vale(v["id"])]
            if volver["destacada"] and not vale(volver["destacada"]["id"]):
                volver["destacada"] = None
            volver["reencuentros"] = sum(v["clase"] == "reencuentro" for v in volver["lista"])
            volver["segundas"] = (sum(v["clase"] == "segunda" for v in volver["lista"])
                                  + (1 if volver["destacada"] else 0))
        n_re, n_se = volver["reencuentros"], volver["segundas"]
        partes = []
        if n_re:
            partes.append(f"{n_re} reencuentros" if n_re != 1 else "1 reencuentro")
        if n_se:
            partes.append(f"{n_se} segundas oportunidades" if n_se != 1
                          else "1 segunda oportunidad")
        subtitulo.value = (" y ".join(partes) + " · cambian cada vez que entras" if partes
                           else "Aún no hay nada que proponerte volver a ver")
        estado["volver_retiradas"] = volver["retiradas"]

        def hacer(v):
            return tarjeta(v, v["motivo"], con_marcas="volver")
        estado["hacer_tarjeta"] = hacer

        enlaces = ft.Row([], alignment=ft.MainAxisAlignment.END, spacing=16)

        def pintar_enlaces():
            n = estado.get("volver_retiradas", 0)
            enlaces.controls = [enlace("Otras propuestas", lambda e: mostrar("Volver a ver"))]
            if n:
                enlaces.controls.insert(0, enlace(f"Ver las que retiraste ({n})",
                                                  lambda e: ir(abrir_volver_retiradas),
                                                  tamano=12))
            try:
                enlaces.update()
            except Exception:
                pass
        estado["pintar_retiradas"] = pintar_enlaces
        pintar_enlaces()
        lista.controls.append(enlaces)

        d = volver["destacada"]
        if d:
            caja = tarjeta(d, d["motivo"], con_marcas="volver", grande=True)
            bloque = ft.Column([titulo_bloque("Esta no la disfrutaste demasiado..."), caja],
                               spacing=6)
            caja.bloque = bloque
            lista.controls.append(bloque)
            lista.controls.append(titulo_bloque("Más para volver a ver"))
        estado["mas"] = volver["lista"][POR_TANDA:]
        for v in volver["lista"][:POR_TANDA]:
            lista.controls.append(hacer(v))

    def abrir_volver_retiradas():
        rec = estado["rec"]
        filas = ft.Column(spacing=8)

        def pintar():
            retiradas = rec.volver_retiradas()
            if not retiradas:
                filas.controls = [parrafo("No has retirado ninguna.", GRIS, 13)]
            else:
                filas.controls = [fila(r, enlace("Devolver", lambda e, pid=r["id"]: devolver(pid)))
                                  for r in retiradas]
            try:
                filas.update()
            except Exception:
                pass

        def devolver(pid):
            rec.devolver_a_volver(pid)
            avisar_barra("Devuelta a Volver a ver.")
            pintar()

        pintar()
        pintar_vista([ft.Row([boton_volver()]), panel(ft.Column([
            parrafo("Estas no saldrán en Volver a ver. Pulsa «Devolver» para que vuelvan "
                    "a proponerse.", GRIS, 13), filas], spacing=10),
            "Retiradas de Volver a ver")])

    def pintar_me_interesan(rec):
        if estado.get("vista_interesan") == "listas":
            barra_filtros.visible = False
            return pintar_mis_listas(rec)
        lista.controls.append(vista_interesan_cabecera("interesan"))
        orden = estado.get("orden_interesan", "fecha")
        pelis = rec.me_interesan(orden)
        if estado_filtros["hoy"] or estado_filtros["gratis"]:
            vale = rec.es_gratis if estado_filtros["gratis"] else rec.puedo_ver
            todas = len(pelis)
            pelis = [r for r in pelis if isinstance(r.get("id"), int) and vale(r["id"])]
            if todas and not pelis:
                subtitulo.value = ("Ninguna de tu lista se puede ver gratis ahora"
                                   if estado_filtros["gratis"] else
                                   "Ninguna de tu lista se puede ver hoy")
                return
        if not pelis:
            subtitulo.value = "Tu lista de películas que quieres ver pronto"
            lista.controls.append(ft.Text(
                "Aún está vacía. Pulsa «Me interesa» en cualquier recomendación o ficha y "
                "la película vendrá aquí. Al votarla, sale de la lista sola.",
                color=GRIS, size=14))
            return
        subtitulo.value = (f"{len(pelis)} películas que quieres ver pronto" if len(pelis) != 1
                           else "1 película que quieres ver pronto")

        def cambiar(nuevo):
            estado["orden_interesan"] = nuevo
            mostrar("Me interesan")
        opciones = []
        for clave, texto in (("fecha", "las últimas que añadí"),
                             ("gustos", "las que más me van a gustar")):
            opciones.append(ft.Text(texto, size=13, color=TEXTO, weight=ft.FontWeight.BOLD)
                            if clave == orden else
                            enlace(texto, lambda e, c=clave: cambiar(c)))
        lista.controls.append(ft.Row([ft.Text("Primero:", size=13, color=GRIS)] + opciones,
                                     spacing=12))
        for r in pelis:
            partes = [f"Añadida el {fecha_larga(r['añadida'])}" if r.get("añadida") else None]
            partes += r.get("razones") or []
            lista.controls.append(tarjeta(r, " · ".join(p for p in partes if p),
                                          con_marcas="interesa"))

    # ---------- «Hoy en Kinora» (hoy.py) ----------

    ICONOS_HOY = {"amigos": ft.Icons.GROUP_OUTLINED, "sube": ft.Icons.TRENDING_UP,
                  "llega": ft.Icons.LIVE_TV_OUTLINED, "reencuentro": ft.Icons.REPLAY,
                  "reto": ft.Icons.FLAG_OUTLINED, "propuesta": ft.Icons.AUTO_AWESOME_OUTLINED,
                  "letterboxd": ft.Icons.STAR_OUTLINE, "racha": ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                  "desacuerdo": ft.Icons.THUMBS_UP_DOWN_OUTLINED,
                  "coincide": ft.Icons.HANDSHAKE_OUTLINED}
    DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

    def fila_hoy(l):
        """Una línea de «Hoy en Kinora»: icono, texto con el título resaltado y, al pulsar,
        su ficha (o los retos, si no lleva película)."""
        spans = [ft.TextSpan(l["antes"])] if l.get("antes") else []
        if l.get("titulo"):
            spans.append(ft.TextSpan(l["titulo"], style=ft.TextStyle(
                color=AZUL, weight=ft.FontWeight.W_600)))
        if l.get("despues"):
            spans.append(ft.TextSpan(l["despues"]))
        pid = l.get("pid")
        al_pulsar = ((lambda e, p=pid: ir(abrir_ficha, p)) if pid else
                     (lambda e: ir(abrir_retos)) if l.get("tipo") == "reto" else
                     (lambda e: ir(abrir_muro)) if l.get("tipo") == "racha" else None)
        caja = ft.Container(
            padding=ft.Padding(12, 10, 12, 10), border_radius=14, ink=False,
            on_click=al_pulsar,
            content=ft.Row([
                ft.Container(ft.Icon(ICONOS_HOY.get(l.get("tipo"), ft.Icons.CIRCLE_OUTLINED),
                                     color=AZUL, size=18),
                             width=34, height=34, border_radius=17, bgcolor=TONO_SUAVE,
                             alignment=ft.Alignment(0, 0)),
                ft.Text(spans=spans, size=14, color=TEXTO, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=GRIS, size=18,
                        visible=bool(al_pulsar)),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        def al_pasar(e):
            caja.bgcolor = PANEL_ALTO if e.data in (True, "true") else None
            caja.update()
        if al_pulsar:
            caja.on_hover = al_pasar
        return caja

    # ---------- el muro de tus amigos (muro.py) ----------

    def hay_muro():
        try:
            bd = amigos.conectar()
            try:
                return bool(bd.execute("SELECT 1 FROM votos_amigos LIMIT 1").fetchone())
            finally:
                bd.close()
        except Exception:
            return False

    def fila_muro(m, e):
        """Una entrada del muro: cabecera de día, racha o voto (póster, quién, nota y el
        comentario); el voto abre la ficha."""
        if e["tipo"] == "dia":
            return ft.Container(titulo_bloque(e["texto"]), padding=ft.Padding(4, 14, 0, 0))
        if e["tipo"] == "racha":
            return ft.Container(
                padding=ft.Padding(14, 10, 14, 10), border_radius=14, bgcolor=TONO_SUAVE,
                content=ft.Row([ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED, color=AZUL,
                                        size=20),
                                ft.Text(e["texto"], size=14, color=TEXTO, expand=True)],
                               spacing=12))
        titulo, anio = m.titulo(e["pid"])
        nota_caja = ft.Container(
            ft.Text(str(e["nota"]), size=15, weight=ft.FontWeight.BOLD,
                    color=SOBRE_ACENTO if e["nota"] >= 8 else SOBRE_OSCURO),
            width=40, height=34, border_radius=8, alignment=ft.Alignment(0, 0),
            bgcolor=CAJA_TUYA if e["nota"] >= 8 else CAJA_MEDIA)
        textos = [ft.Text(spans=[
            ft.TextSpan(e["nombre"], style=ft.TextStyle(weight=ft.FontWeight.W_600)),
            ft.TextSpan(" votó "),
            ft.TextSpan(titulo, style=ft.TextStyle(color=AZUL, weight=ft.FontWeight.W_600)),
            ft.TextSpan(f" ({anio})" if anio else "")], size=14, color=TEXTO)]
        if e.get("comentario"):
            textos.append(ft.Text(e["comentario"], size=12, color=GRIS,
                                  italic=e.get("clase") not in ("desacuerdo", "coincide")))
        caja = ft.Container(
            padding=ft.Padding(10, 8, 14, 8), border_radius=14, bgcolor=PANEL,
            border=ft.Border.all(1, LINEA),
            on_click=lambda ev, p=e["pid"]: ir(abrir_ficha, p),
            content=ft.Row([poster(estado["rec"].poster(e["pid"]), 46, 69),
                            ft.Column(textos, spacing=3, expand=True,
                                      alignment=ft.MainAxisAlignment.CENTER),
                            nota_caja],
                           spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        def al_pasar(ev):
            caja.bgcolor = PANEL_ALTO if ev.data in (True, "true") else PANEL
            caja.update()
        caja.on_hover = al_pasar
        return caja

    def abrir_muro():
        """Lo que han votado tus amigos, del más nuevo al más antiguo, agrupado por días y
        con algo de cotilleo. Se va cargando al bajar (scroll infinito)."""
        rec = estado["rec"]
        m = muro_amigos.Muro(rec)
        todo = m.con_cabeceras()
        cabeza = [ft.Row([boton_volver()]),
                  ft.Text("Actividad de tus amigos", size=26, weight=ft.FontWeight.BOLD,
                          color=TEXTO),
                  parrafo("Lo que han ido votando tus amigos de FilmAffinity, con lo que tú "
                          "opinas de cada una. Sus votos se miran una vez al día.", GRIS, 13)]
        if not todo:
            cabeza.append(parrafo("Aún no tengo votos de tus amigos: van llegando poco a "
                                  "poco, unas páginas cada vez.", GRIS, 14))
        primeras = 40
        pintar_vista(cabeza + [fila_muro(m, e) for e in todo[:primeras]])
        estado["mas"] = todo[primeras:]
        estado["hacer_tarjeta"] = lambda e: fila_muro(m, e)

    def bloque_hoy(rec, baraja):
        """Arriba en Sugerencias: unas pocas líneas que cambian cada día (hoy.py). Se
        calculan aquí mismo (son unas décimas de segundo; en otro hilo chocarían con el
        recomendador, que no admite dos consultas a la vez) y se guardan media hora."""
        hoy_d = date.today()
        guardado = estado.get("hoy_kinora")
        if guardado and guardado[0] == hoy_d and time.time() - guardado[1] < 1800:
            lineas_hoy = guardado[2]
        else:
            try:
                lineas_hoy = hoy_kinora.lineas(rec)
            except Exception as error:          # nunca debe romper las Sugerencias
                print("Hoy en Kinora:", repr(error))
                lineas_hoy = []
            estado["hoy_kinora"] = (hoy_d, time.time(), lineas_hoy)
        if not lineas_hoy:
            if hay_muro():
                return ft.Row([enlace("Actividad de tus amigos", lambda e: ir(abrir_muro))])
            return ft.Container(visible=False)
        baraja.apartar(l["pid"] for l in lineas_hoy if l.get("pid"))
        cabecera = ft.Row([
            ft.Text("Hoy en Kinora", size=17, weight=ft.FontWeight.BOLD, color=TEXTO),
            ft.Text(f"{DIAS_SEMANA[hoy_d.weekday()]}, {fecha_larga(hoy_d.isoformat())[:-8]}",
                    size=13, color=GRIS, expand=True)]
            + ([enlace("Actividad de tus amigos", lambda e: ir(abrir_muro))]
               if hay_muro() else []),
            spacing=12, vertical_alignment=ft.CrossAxisAlignment.END)
        return panel(ft.Column(
            [ft.Container(cabecera, padding=ft.Padding(12, 0, 0, 6))]
            + [fila_hoy(l) for l in lineas_hoy], spacing=2))

    def pintar_sugerencias(rec):
        """Sugerencias: arriba las maratones; debajo, estanterías sin fin y distintas en cada
        visita (sugerencias.py), que se van calculando en segundo plano según bajas."""
        subtitulo.value = "Ideas para ver, sacadas de lo que sé de ti · cambian cada vez que entras"
        baraja = sugerencias.Baraja(rec)
        estado["baraja"] = baraja
        estado["mas_estanterias"] = True
        estado["cargando_mas"] = False

        def ayuda(r):
            texto = " · ".join(r.get("razones") or [])
            if r.get("sinopsis"):
                texto += ("\n\n" if texto else "") + r["sinopsis"][:300]
            return texto or None

        def estanteria(titulo, explicacion, pelis, extra=None):
            for r in pelis:
                r.setdefault("ayuda", ayuda(r))
            return ft.Column([
                titulo_bloque(titulo),
                ft.Text(explicacion, color=GRIS, size=13),
                ft.Container(tira(pelis), padding=ft.Padding(0, 6, 0, 0)),
                *([extra] if extra else []),
            ], spacing=2)

        def de_baraja(e):
            extra = None
            if e.get("arbol"):
                extra = enlace("Ver árbol completo",
                               lambda ev, p=e["arbol"]: ir(abrir_arbol, p))
            return estanteria(e["titulo"], e["explicacion"], e["peliculas"], extra)
        estado["de_baraja"] = de_baraja

        lista.controls.append(ft.Row([enlace("Otras sugerencias",
                                             lambda e: mostrar("Sugerencias"))],
                                     alignment=ft.MainAxisAlignment.END))
        lista.controls.append(bloque_hoy(rec, baraja))

        if not universos.preguntadas():
            hueco = ft.Container()

            def listo(e=None):
                if not universos.preguntadas():
                    universos.guardar_preferidas(set(), rec)
                hueco.visible = False
                mostrar("Sugerencias")
            hueco.content = panel(ft.Column([
                parrafo("Marca los géneros y corrientes que más te gustan: pesarán a favor en "
                        "lo que te propongo. Se cambian en Ajustes.", GRIS, 13),
                selector_preferidas(),
                ft.Row([boton_azul("Listo", ft.Icons.CHECK, listo)])], spacing=10),
                "¿Qué cine te gusta?")
            lista.controls.append(hueco)
        elif not donde_ver.configuradas():
            hueco_plat = ft.Container()

            def listo_plat(e=None):
                if not donde_ver.configuradas():
                    donde_ver.guardar_mis_plataformas(set())   # no volver a preguntar
                hueco_plat.visible = False
                hueco_plat.update()
            hueco_plat.content = panel(ft.Column([
                parrafo("Si me dices qué plataformas tienes, te diré qué puedes ver hoy sin "
                        "pagar aparte. Es opcional y se cambia en Ajustes.", GRIS, 13),
                selector_plataformas(),
                ft.Row([boton_azul("Listo", ft.Icons.CHECK, listo_plat),
                        enlace("Ahora no", listo_plat)], spacing=16)], spacing=10),
                "¿Qué plataformas tienes?")
            lista.controls.append(hueco_plat)
        avisar_retos(rec)
        lista.controls.append(bloque_tus_retos(rec))

        op_gratis = opciones_vacias()
        op_gratis["gratis"] = True
        gratis_para_ti = rec.recomendar(op_gratis, cuantas=40)
        nuevas_g = [r for r in gratis_para_ti if r["id"] not in baraja.recientes]
        gratis_para_ti = (nuevas_g if len(nuevas_g) >= 8 else gratis_para_ti)[:14]
        if gratis_para_ti:
            for r in gratis_para_ti:
                g, _ = rec.gratis_en(r["id"])
                r["pie"] = pie_de(r, " y ".join(g[:2]))
            lista.controls.append(estanteria(
                "Gratis y para ti", "Lo que mejor encaja contigo de lo que ahora se puede ver "
                "sin pagar: RTVE Play, 3Cat, Plex, Rakuten TV con anuncios...",
                gratis_para_ti))
            baraja.apartar(r["id"] for r in gratis_para_ti)

        try:
            por_look = estilo.estanteria_look(rec)
        except Exception:
            por_look = None
        if por_look:
            look, pids_look = por_look
            filas_l = []
            for pid_l in pids_look:
                r = rec._fila(pid_l)
                r["pie"] = pie_de(r)
                filas_l.append(r)
            lista.controls.append(estanteria(
                f"Por su look: {look}", "Un etalonaje que te suele gustar, según tus notas, "
                "y películas sin ver que lo tienen.", filas_l))
            baraja.apartar(pids_look)

        try:
            de_amigos = amigos.les_gusta(rec, 14)
        except Exception:
            de_amigos = []
        if de_amigos:
            filas_a = []
            for pid_a, media_a, quienes in de_amigos:
                r = rec._fila(pid_a)
                r["pie"] = pie_de(r, " · ".join(quienes[:2]) + (" y más" if len(quienes) > 2
                                                                else ""))
                filas_a.append(r)
            lista.controls.append(estanteria(
                "Lo que más gusta a tus amigos", "Películas que tus amigos de FilmAffinity "
                "han votado con un 8 o más y tú aún no has visto.", filas_a))
            baraja.apartar(pid_a for pid_a, _, _ in de_amigos)

        maratones = universos.maratones_para_ti(rec, 6)
        if maratones:
            lista.controls.append(estanteria_maratones(
                maratones, "Cinco películas sin ver de una corriente que te gusta, o del cruce "
                "de dos, para ir viendo seguidas y en orden."))
            baraja.apartar(f["id"] for m in maratones for f in m.get("peliculas", ()))

        cargando = cargando_texto("Preparando sugerencias...")
        lista.controls.append(cargando)

        def fijas(s):
            """Estrenos, corrientes y almas: una vez por visita, entre las primeras tandas."""
            piezas = []
            if s["estrenos"]:
                for r in s["estrenos"]:
                    r["con_ficha"] = bool(r.get("id")) and r["id"] in rec.fichas
                piezas.append(estanteria(
                    "Estrenos para ti", "De los últimos meses, en cines y plataformas, los "
                    "que encajan con tus gustos.", s["estrenos"]))
            corrientes = universos.corrientes_para_ti(rec)
            if corrientes:
                piezas.append(ft.Column([
                    titulo_bloque("Corrientes para ti"),
                    ft.Text("Temas y corrientes que encajan con tus gustos y en los que aún "
                            "te queda mucho por descubrir. Dentro tienes su universo.",
                            color=GRIS, size=13),
                    ft.Container(ft.Row([tarjeta_corriente(c) for c in corrientes],
                                        spacing=14, scroll=ft.ScrollMode.AUTO),
                                 padding=ft.Padding(0, 6, 0, 0)),
                    enlace("Ver el mapa de todas las corrientes", lambda e: ir(abrir_mapa)),
                ], spacing=2))
            if s["almas"]:
                piezas.append(ft.Column([
                    estanteria("Lo que adoran tus almas gemelas",
                               "Sus 8, 9 y 10 que aún no has visto, de las almas más afines "
                               "a ti.", s["almas"]),
                    enlace("Ver tus almas gemelas, de más a menos afín",
                           lambda e: mostrar("Almas gemelas"))], spacing=4))
            return piezas

        def primera():
            with familias:
                s = rec.sugerencias(cuantos_porque=0)
                baraja.apartar(r["id"] for r in s["almas"])
                baraja.apartar(r.get("id") for r in s["estrenos"] if r.get("id"))
                tanda = baraja.tanda(6)
            if estado.get("baraja") is not baraja:
                return                       # ya estás en otra parte
            piezas = [de_baraja(e) for e in tanda]
            extra = fijas(s)
            # Una «porque» o dos arriba, luego estrenos y corrientes; las almas, más abajo
            controles = piezas[:2] + extra[:-1 if s["almas"] else None] + piezas[2:4]
            controles += extra[-1:] if s["almas"] else []
            controles += piezas[4:]
            if not controles:
                controles = [ft.Text("Cuando tenga más de tus votos y de tus almas gemelas, "
                                     "aquí verás ideas agrupadas por las películas que te "
                                     "gustaron.", color=GRIS, size=14)]
                estado["mas_estanterias"] = False
            sitio = lista.controls.index(cargando) if cargando in lista.controls else None
            if sitio is None:
                return
            lista.controls[sitio:sitio + 1] = controles
            try:
                lista.update()
            except Exception:
                pass
        en_hilo(primera)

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
            if nombre in SIN_PESTANA and not activo:
                continue
            if nombre == "Mi Jellyfin" and not (jellyfin.configurado() or
                                                 (estado["rec"] and estado["rec"].jellyfin)):
                continue
            if nombre == "Por votar en FA":
                if not pendientes:
                    continue
                texto = f"{nombre} ({pendientes})"
            if nombre == "Me interesan" and estado["rec"]:
                n = estado["rec"].cuantas_interesan()
                texto = f"{nombre} ({n})" if n else nombre
            botones.controls.append(ft.Container(
                padding=ft.Padding(16, 9, 16, 9), border_radius=20,
                bgcolor=TEXTO if activo else PANEL_ALTO,
                on_click=lambda e, n=nombre: mostrar(n), ink=True,
                animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
                content=ft.Text(texto, size=14,
                                color=FONDO if activo else (CAJA_TUYA if nombre == "Por votar en FA"
                                                            else TEXTO),
                                weight=ft.FontWeight.W_500)))

    # ---------- sincronizar ----------

    # Estado de la sincronización en la barra superior: rueda girando, qué está haciendo
    # («Sincronizando tus 2.050 votos»), barra con el porcentaje y el detalle
    # («650 de 2.050 · quedan unos 12 min»). Lo calcula progreso.Progreso.
    sync_rueda = ft.ProgressRing(width=22, height=22, stroke_width=3, color=NARANJA,
                                 bgcolor=PISTA, visible=False)
    sync_titulo = ft.Text("", color=TEXTO, size=13, weight=ft.FontWeight.BOLD,
                          max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    sync_pct = ft.Text("", color=AZUL, size=13, weight=ft.FontWeight.BOLD)
    sync_texto = ft.Text("", color=GRIS, size=12, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS, width=260)
    sync_barra = ft.ProgressBar(width=260, height=7, color=NARANJA, bgcolor=PISTA,
                                border_radius=4, visible=False)
    sync_cabeza = ft.Row([ft.Container(sync_titulo, expand=True), sync_pct], width=260,
                         spacing=8, visible=False)
    sync_estado = ft.Row([
        sync_rueda,
        ft.Column([sync_cabeza, sync_barra, sync_texto], spacing=3, tight=True,
                  alignment=ft.MainAxisAlignment.CENTER),
    ], spacing=10, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    def pintar_progreso(prog):
        """Lleva a la barra superior lo que dice el Progreso."""
        sync_titulo.value = prog.titulo
        sync_texto.value = prog.detalle
        quieto = prog.paso in ("al_dia", "parado")    # esperando a la próxima revisión
        sync_pct.value = "" if quieto else prog.porcentaje()
        sync_barra.value = prog.fraccion
        sync_rueda.value = 1 if prog.paso in ("listo", "pausa", "al_dia", "parado") else None
        sync_rueda.color = (GRIS if prog.paso in ("pausa", "parado") else
                            VERDE if prog.paso == "al_dia" else NARANJA)
        sync_estado.tooltip = prog.completo or None   # al pasar el ratón, el texto entero
        sync_cabeza.visible = sync_rueda.visible = True
        sync_barra.visible = not quieto

    sync_boton = ft.Button("Sincronizar", icon=ft.Icons.SYNC,
                           style=ft.ButtonStyle(bgcolor=PANEL_ALTO, color=TEXTO, icon_color=AZUL,
                                                shape=ft.RoundedRectangleBorder(radius=20),
                                                side=ft.BorderSide(1, LINEA), elevation=0),
                           on_click=lambda e: sincronizar())
    drive_boton = ft.IconButton(ft.Icons.CLOUD_OUTLINED, icon_color=TEXTO,
                                tooltip="Copia en Google Drive",
                                on_click=lambda e: ir(abrir_drive))
    atras = ft.IconButton(ft.Icons.ARROW_BACK_ROUNDED, icon_color=TEXTO, visible=False,
                          tooltip="Atrás (Alt + flecha izquierda)", on_click=volver)
    ajustes_boton = ft.IconButton(ft.Icons.SETTINGS_OUTLINED, icon_color=TEXTO,
                                  tooltip="Ajustes", on_click=lambda e: ir(abrir_ajustes))

    def avisar_barra(texto, fraccion=None):
        sync_texto.value = texto
        # Si no cabe, se lee entero al pasar el ratón
        sync_texto.tooltip = texto if texto and len(texto) > 45 else None
        try:
            sync_texto.update()
        except Exception:
            pass

    def recargar():
        """Vuelve a leer la base de datos; si estás en una lista, la redibuja."""
        anterior = estado["rec"]
        estado["rec"] = Recomendador()
        en_hilo(preparar_familias, estado["rec"])
        if anterior:
            anterior.cerrar(espera=15)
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
        en_hilo(tarea)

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

    def afinar(linea, prog):
        """Mientras la primera descarga sigue, las recomendaciones ya se ven: aviso arriba
        y recarga cada poco para que se vayan afinando solas."""
        if linea.startswith("Primeras recomendaciones posibles"):
            estado["afinando"] = True
            estado["recargada"] = time.time()
        elif linea.startswith("Primeras recomendaciones listas"):
            estado["afinando"] = False
            afinando.visible = False
            afinando.update()
            if estado["modo"] == "normal":
                recargar()
            return
        if estado["modo"] != "normal":
            return
        if linea.startswith("1. Todos tus votos"):
            estado["leyendo_todos"] = True       # tu lista entera, no solo lo nuevo
        if not estado.get("afinando"):
            # Fuera de la primera descarga: mientras lee tu lista entera de votos, aviso de
            # que puede colarse alguna vista; y al acabar, las listas se rehacen sin ellas
            acaban_votos = estado.get("paso_previo") == "votos" and prog.paso != "votos"
            estado["paso_previo"] = prog.paso
            if prog.paso == "votos" and estado.get("leyendo_todos"):
                afinando_texto.value = (
                    "Aún estoy leyendo tus votos"
                    + (f" ({prog.porcentaje()})" if prog.fraccion is not None else "")
                    + ". Hasta que acabe puede colarse alguna que ya has visto.")
                afinando_barra.value = prog.fraccion
                afinando.visible = True
                afinando.update()
                if (re.match(r"P[áa]gina \d+/\d+", linea)
                        and time.time() - estado.get("recargada", 0) > 120):
                    estado["recargada"] = time.time()
                    recargar()
            elif acaban_votos:
                estado["leyendo_todos"] = False
                if afinando.visible:
                    afinando.visible = False
                    afinando.update()
                recargar()
            return
        if prog.paso == "votos" and prog.fraccion is not None:
            afinando_texto.value = (
                f"Afinando tus recomendaciones: aún estoy leyendo tus votos "
                f"({prog.porcentaje()}). Puede colarse alguna que ya has visto; se irá "
                "corrigiendo sola.")
            afinando_barra.value = prog.fraccion
        else:
            afinando_texto.value = ("Afinando tus recomendaciones: añadiendo pósters y "
                                    "géneros...")
            afinando_barra.value = None
        afinando.visible = True
        afinando.update()
        # Recarga: al terminar de leer tus votos (para quitar las que ya has visto), al
        # llegar los pósters y, mientras tanto, como mucho cada 45 s
        acaban_votos = estado.get("paso_previo") == "votos" and prog.paso != "votos"
        estado["paso_previo"] = prog.paso
        if (acaban_votos or linea.startswith("[TMDb]")
                or (re.match(r"P[áa]gina \d+/\d+", linea)
                    and time.time() - estado.get("recargada", 0) > 45)):
            estado["recargada"] = time.time()
            recargar()

    def contar_almas():
        try:
            bd = config.conectar()
            try:
                return bd.execute("SELECT COUNT(*) FROM almas").fetchone()[0]
            finally:
                bd.close()
        except Exception:
            return 0

    def sincronizar():
        """Botón de la barra: arranca el gestor, lo detiene o, si está esperando a la
        siguiente revisión, le pide que la haga ya."""
        if estado.get("proceso"):
            prog = estado.get("progreso")
            if prog and prog.paso == "al_dia":
                segundo_plano.orden("ahora")
                sync_texto.value = "Revisando ahora..."
            else:
                estado["detenido_a_mano"] = True     # no relanzarlo solo hasta que lo pidas
                sync_texto.value = "Deteniendo..."
                sync_boton.disabled = True
                en_hilo(detener_gestor)
            page.update()
            return
        estado["detenido_a_mano"] = False
        lanzar_gestor()

    def detener_gestor():
        """Pide al gestor que pare. Si a los 30 s sigue vivo (atascado esperando a
        FilmAffinity, por ejemplo), se cierra a la fuerza: lo descargado ya está guardado."""
        segundo_plano.orden("parar")
        fin = time.time() + 30
        while time.time() < fin:
            time.sleep(1)
            if not segundo_plano.en_marcha():
                return
        avisar_barra("El gestor no respondía; lo he cerrado a la fuerza.")
        segundo_plano.forzar_cierre()

    def lanzar_gestor():
        estado["proceso"] = True             # ocupado desde ya (evita dobles pulsaciones)
        sync_boton.disabled = True
        page.update()

        def tarea():
            if segundo_plano.en_marcha():      # p. ej., lo arrancó Windows hace un momento
                segundo_plano.orden("con_ventana")
                seguir_gestor()
                return
            try:
                proceso = segundo_plano.lanzar(continuo=segundo_plano.automatico())
            except OSError as error:
                estado["proceso"] = None
                sync_boton.disabled = False
                sync_texto.value = f"No he podido arrancar la sincronización ({error})."
                page.update()
                return
            seguir_gestor(proceso)
        en_hilo(tarea)

    def pintar_boton(prog=None):
        """El botón de la barra según lo que hace el gestor."""
        if not estado.get("proceso"):
            sync_boton.content, sync_boton.icon = "Sincronizar", ft.Icons.SYNC
            sync_boton.tooltip = None
        elif prog and prog.paso == "al_dia":
            sync_boton.content, sync_boton.icon = "Revisar ahora", ft.Icons.SYNC
            sync_boton.tooltip = ("Kinora se mantiene al día solo; con esto no esperas "
                                  "a la próxima revisión.")
        else:
            sync_boton.content, sync_boton.icon = "Detener", ft.Icons.STOP
            sync_boton.tooltip = None

    def seguir_gestor(proceso=None):
        """Lee lo que el gestor va escribiendo y lo lleva a la barra, a la pantalla de
        preparación y a las listas. Vale para uno recién lanzado (proceso) y para uno que
        ya estaba en marcha, quizá desde que se encendió el equipo: entonces lo ya escrito
        se lee de golpe para saber por dónde va, sin avisar a nadie."""
        estado["proceso"] = True
        salida = segundo_plano.SALIDA
        # Solo una lectura a la vez: si se vuelve a llamar, la anterior se retira
        estado["lector"] = mi_lector = estado.get("lector", 0) + 1

        def vivo():
            if proceso is not None:
                return proceso.poll() is None
            return segundo_plano.en_marcha()

        def lineas():
            """(línea, en_vivo) según llegan; (None, True) si el gestor vacía la salida
            porque empieza otra revisión."""
            while not salida.exists() and vivo():
                time.sleep(0.5)
            if not salida.exists():
                return
            with open(salida, encoding="utf-8", errors="replace") as archivo:
                ya_escrito = 0 if proceso is not None else salida.stat().st_size
                comprobado = time.time()
                while True:
                    linea = archivo.readline()
                    if linea:
                        yield linea, archivo.tell() > ya_escrito
                        continue
                    if ya_escrito:                 # leído lo que había: desde aquí, en vivo
                        ya_escrito = 0
                        yield "", True
                    try:
                        if salida.stat().st_size < archivo.tell():
                            archivo.seek(0)
                            ya_escrito = 0
                            yield None, True
                            continue
                    except OSError:
                        pass
                    if estado.get("lector") != mi_lector or estado.get("cerrada"):
                        return
                    if time.time() - comprobado > (1 if proceso is not None else 3):
                        comprobado = time.time()
                        if not vivo():
                            for resto in archivo.readlines():
                                yield resto, True
                            return
                    time.sleep(0.3)

        def tarea():
            prog = estado["progreso"] = Progreso(n_almas=contar_almas())
            en_vivo_antes = proceso is not None
            sync_boton.disabled = False
            pintar_boton(prog)
            pintar_progreso(prog)
            page.update()
            for linea, en_vivo in lineas():
                if linea is None:                  # otra revisión: la salida empieza de cero
                    prog = estado["progreso"] = Progreso(n_almas=contar_almas())
                    continue
                if en_vivo and not en_vivo_antes:  # ya leído lo que había: ahora, en vivo
                    en_vivo_antes = True
                    prog.olvidar_ritmo()
                    pintar_progreso(prog)
                    pintar_boton(prog)
                    if prog.paso not in (None, "al_dia", "parado"):
                        estado["afinando"] = estado["modo"] == "normal" and \
                            config.leer("primera_descarga") == "en_curso"
                    page.update()
                linea = linea.strip()
                if not linea:
                    continue
                cambia = prog.linea(linea)
                if not en_vivo:
                    continue
                if cambia:
                    pintar_progreso(prog)
                    pintar_boton(prog)
                    try:
                        sync_estado.update()
                        sync_boton.update()
                    except Exception:
                        pass
                for oyente in list(estado["oyentes"]):
                    oyente(linea)
                afinar(linea, prog)
                if linea.startswith("Pasada terminada"):
                    revision_terminada()
            if estado.get("lector") != mi_lector or estado.get("cerrada"):
                return                             # la ha relevado otra lectura
            if not en_vivo_antes:                  # el gestor acabó mientras leía
                pintar_progreso(prog)
            gestor_terminado(prog)

        en_hilo(tarea)

    def revision_terminada():
        """El gestor ha terminado una revisión (y en modo continuo espera a la siguiente)."""
        for oyente in list(estado["oyentes"]):
            oyente(None)
        if estado.get("afinando"):
            estado["afinando"] = False
            afinando.visible = False
        if estado["modo"] != "normal":
            if estado["modo"] == "primera":
                entrar_normal()
            return
        recargar()                        # si estás en una lista, la redibuja con lo nuevo
        drive_en_segundo_plano(con_copia=True)

    def gestor_terminado(prog):
        estado["proceso"] = None
        sync_boton.disabled = False
        if estado.get("afinando"):
            estado["afinando"] = False
            afinando.visible = False
        sync_barra.visible = sync_cabeza.visible = sync_rueda.visible = False
        pintar_boton()
        hora = f"{datetime.now():%H:%M}"
        if prog.paso == "al_dia":
            sync_texto.value = f"Sincronizado a las {hora}."
        elif prog.paso == "pausa":
            sync_texto.value = prog.detalle
            sync_estado.tooltip = prog.completo or None
        else:
            sync_texto.value = f"Sincronización detenida a las {hora}."
        page.update()
        for oyente in list(estado["oyentes"]):
            oyente(None)                  # aviso de que el gestor ha terminado

    def seguir_o_lanzar():
        """Al abrir: si el gestor ya está en marcha (se quedó trabajando al cerrar la
        ventana, o lo arrancó Windows), lo sigue; si no y está activado «al día solo»,
        lo lanza."""
        if estado.get("proceso") or CAPTURAS:
            return
        if segundo_plano.en_marcha():
            segundo_plano.orden("con_ventana")      # con la ventana abierta sobra el icono
            seguir_gestor()
        elif (segundo_plano.automatico() and not estado.get("detenido_a_mano")
              and estado["modo"] in ("normal", "primera", "novedades")):
            lanzar_gestor()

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
        if sin_fa.activo():
            entrar_sin_fa()
            return
        if not config.mi_usuario():
            estado["modo"] = "bienvenida"
            novedades.marcar_vistas()        # primera vez: no hay nada «nuevo» que contar
            modo_reducido()
            abrir_bienvenida()
        elif config.leer("primera_descarga") == "en_curso" or not mis_votos_guardados():
            estado["modo"] = "primera"
            novedades.marcar_vistas()
            modo_reducido()
            abrir_primera_descarga()
        elif novedades.pendientes():
            estado["modo"] = "novedades"
            modo_reducido()
            abrir_novedades(al_empezar=True)
        else:
            entrar_normal()
        if estado["modo"] != "bienvenida":
            seguir_o_lanzar()

    def abrir_novedades(al_empezar=False):
        """Lo nuevo de cada versión. Al abrir tras actualizar (al_empezar), es la primera
        pantalla y «Empezar» lleva a la app; desde Ajustes, todas las versiones."""
        lista_versiones = novedades.pendientes() if al_empezar else novedades.todas()
        bloques = []
        for version, cosas in lista_versiones:
            bloques.append(panel(ft.Column(
                [ft.Row([ft.Text("•", size=14, color=GRIS),
                         ft.Text(c, size=14, color=TEXTO, expand=True)],
                        spacing=8, vertical_alignment=ft.CrossAxisAlignment.START)
                 for c in cosas], spacing=8), f"Kinora {version}"))
        if al_empezar:
            def empezar():
                novedades.marcar_vistas()
                entrar_normal()
            titulo = (f"Novedades de la versión {config.VERSION}" if len(lista_versiones) <= 1
                      else f"Novedades hasta la versión {config.VERSION}")
            pintar_vista([
                ft.Text(titulo, size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                *bloques,
                ft.Row([boton_azul("Empezar", ft.Icons.ARROW_FORWARD, empezar)]),
            ])
        else:
            pintar_vista([ft.Row([boton_volver()]),
                          ft.Text("Novedades", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
                          *bloques])

    def modo_reducido():
        """Mientras no hay datos: sin pestañas, filtros ni buscador."""
        for control in (pestanas, barra_filtros, buscador):
            control.visible = False
        sync_boton.visible = estado["modo"] != "bienvenida"   # sin usuario no hay qué sincronizar
        subtitulo.value = ""
        page.update()

    def preparar_familias(rec):
        with familias:
            genealogia.preparar(rec)
            estilo.preparar(rec)
            # Recomendador: un empujón a las de estética parecida a tus favoritas y según
            # tus gustos visuales (medido con el 25 % de tus votos: no empeora)
            try:
                rec.estetica = estilo.estetica_de_favoritas(rec)
            except Exception:
                pass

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
        en_hilo(preparar_familias, estado["rec"])       # el árbol y la estética, al momento
        pestanas.visible = buscador.visible = sync_boton.visible = True
        mostrar("Recomendadas", completo=True)
        if CAPTURAS:
            return
        drive_en_segundo_plano(con_copia=False)   # trae los votos hechos en el móvil
        jellyfin_en_segundo_plano()               # por si has añadido películas
        enviar_votos_a_fa(espera=0)               # los que quedaran sin pasar a FilmAffinity
        amigos_si_toca(espera=90)                 # tus amigos, si hace una semana (con sesión)
        comprobar_version()                       # ¿hay una versión nueva publicada?

    # ---------- actualizaciones ----------

    def comprobar_version(forzar=False, al_terminar=None):
        """Pregunta a GitHub por la última versión (como mucho una vez al día)."""
        def tarea():
            try:
                info = actualizar.comprobar(forzar)
            except actualizar.ErrorActualizacion as error:
                if al_terminar:
                    al_terminar(str(error))
                return
            if info:
                ofrecer_version(info)
            if al_terminar:
                al_terminar(f"Hay una versión nueva: la {info['version']}." if info else
                            f"Tienes la última versión ({config.VERSION}).")
        en_hilo(tarea)

    def ofrecer_version(info):
        version_barra.visible = False
        version_texto.value = (f"Hay una versión nueva de Kinora: la {info['version']} "
                               f"(tienes la {config.VERSION}).")
        acciones = []
        if info.get("notas"):
            acciones.append(enlace("Novedades", lambda e: ver_novedades(info)))
        if actualizar.puede_instalar():
            acciones.append(boton_azul("Actualizar ahora", ft.Icons.SYSTEM_UPDATE_ALT,
                                       lambda: actualizar_ya(info)))
        else:
            version_texto.value += " Con Python se actualiza con «git pull»."
        acciones.append(enlace("Ahora no", lambda e: ocultar_version()))
        version_acciones.controls = acciones
        aviso_version.visible = True
        page.update()

    def ocultar_version():
        aviso_version.visible = False
        page.update()

    def ver_novedades(info):
        page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"Novedades de la versión {info['version']}", size=18,
                          weight=ft.FontWeight.BOLD),
            content=ft.Container(ft.Column([ft.Markdown(info["notas"])], scroll=ft.ScrollMode.AUTO,
                                           tight=True), width=520, height=360),
            actions=[ft.TextButton("Cerrar", on_click=lambda e: page.pop_dialog())]))

    def actualizar_ya(info):
        version_acciones.controls = []
        version_barra.visible = True
        version_barra.value = 0
        page.update()

        def avisar(texto, fraccion=None):
            version_texto.value = texto
            version_barra.value = fraccion
            try:
                aviso_version.update()
            except Exception:
                pass

        def tarea():
            try:
                carpeta = actualizar.descargar(info, avisar)
                # El gestor usa los mismos archivos: hay que pararlo antes de copiar encima
                if segundo_plano.en_marcha():
                    avisar("Deteniendo la actualización en segundo plano...", None)
                    segundo_plano.orden("parar")
                    for _ in range(40):
                        if not segundo_plano.en_marcha():
                            break
                        time.sleep(1)
                if estado.get("ayudante_fa") and estado["ayudante_fa"].poll() is None:
                    estado["ayudante_fa"].terminate()     # también usa los archivos del programa
                actualizar.instalar(carpeta)
            except (actualizar.ErrorActualizacion, OSError) as error:
                version_barra.visible = False
                avisar(f"No he podido actualizar: {error}")
                version_acciones.controls = [enlace("Reintentar", lambda e: actualizar_ya(info)),
                                             enlace("Ahora no", lambda e: ocultar_version())]
                page.update()
                return
            avisar(f"Instalando la versión {info['version']}: Kinora se cerrará y "
                   "volverá a abrirse en unos segundos.", None)
            time.sleep(2)
            salir(False)
        en_hilo(tarea)

    def cargando_texto(texto):
        return ft.Container(padding=40, alignment=ft.Alignment(0, 0), content=ft.Column(
            [ft.ProgressRing(color=AZUL), ft.Text(texto, color=GRIS)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER))

    def parrafo(texto, color=TEXTO, tamano=14, negrita=False):
        return ft.Text(texto, size=tamano, color=color,
                       weight=ft.FontWeight.BOLD if negrita else None)

    def boton_azul(texto, icono, al_pulsar, color=CAJA_TUYA, url=None, desactivado=False):
        return ft.Button(texto, icon=icono, url=url, disabled=desactivado,
                         on_click=(lambda e: al_pulsar()) if al_pulsar else None,
                         style=ft.ButtonStyle(
                             bgcolor={ft.ControlState.DISABLED: DESACTIVADO,
                                      ft.ControlState.DEFAULT: color},
                             color={ft.ControlState.DISABLED: DESACTIVADO_TEXTO,
                                    ft.ControlState.DEFAULT: texto_sobre(color)},
                             icon_color={ft.ControlState.DISABLED: DESACTIVADO_TEXTO,
                                         ft.ControlState.DEFAULT: texto_sobre(color)},
                             shape=ft.RoundedRectangleBorder(radius=24), elevation=0,
                             padding=ft.Padding(20, 14, 22, 14),
                             text_style=ft.TextStyle(size=14, font_family="Outfit SemiBold"),
                             animation_duration=200))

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

    def conectar_filmaffinity(al_terminar):
        """Abre la ventanita de FilmAffinity (la del ayudante, votar_fa.py). Cuando
        termina, llama a al_terminar con (usuario, nombre, almas), con un texto de error o
        con None si la persona la ha cerrado sin entrar."""
        if estado.get("conectando"):
            return
        estado["conectando"] = True

        def tarea():
            # En la misma ventanita que vota: la sesión que inicies aquí sirve luego para
            # votar (antes eran dos ventanitas y había que entrar dos veces)
            leido = None
            try:
                r = pedir_al_ayudante({"orden": "conectar"}, 1300)
                if r is None:
                    leido = ("No he podido abrir la ventanita de FilmAffinity en este equipo. "
                             "Usa «Otras formas de empezar».")
                elif r.get("conexion"):
                    d = r["conexion"]
                    leido = d.get("error") or (d["usuario"], d.get("nombre"),
                                               d.get("almas", []))
                    if isinstance(leido, tuple):
                        # Con la sesión recién iniciada: tus amigos (en la bienvenida,
                        # cuando ya se sabe quién eres, al pulsar «Empezar»)
                        amigos_si_toca(hay_sesion=True, espera=3)
            except (OSError, ValueError, KeyError) as error:
                leido = f"No he podido conectar con FilmAffinity ({error})."
            finally:
                estado["conectando"] = False
            al_terminar(leido)
        en_hilo(tarea)

    # ----- bienvenida -----

    def abrir_bienvenida():
        precalentar_ayudante()
        elegido = {"usuario": None, "nombre": None, "almas": []}
        aviso_almas = parrafo("", GRIS, 13)
        campo_usuario = ft.TextField(
            label="O tu número de usuario (o el enlace de tus votaciones)",
            dense=True, width=560, text_size=13, bgcolor=PANEL, border_color=LINEA, border_radius=12,
            on_change=lambda e: usuario_escrito(e.control.value))
        campo_tmdb = ft.TextField(
            label="Clave de TMDb (API Read Access Token)", dense=True, width=520,
            text_size=13, password=True, can_reveal_password=True, bgcolor=PANEL,
            border_color=LINEA, value=config.leer_env().get("TMDB_TOKEN", ""))
        empezar = boton_azul("Empezar", ft.Icons.PLAY_ARROW, lambda: comenzar(),
                             color=CAJA_TUYA, desactivado=True)
        aviso_final = parrafo("", CAJA_TUYA, 13)
        # Con la clave de TMDb incluida en el ejecutable no hace falta pedirla
        pedir_tmdb = not config.token_tmdb()
        aviso_conectar = parrafo("", GRIS, 13)
        boton_conectar = boton_azul("Conectar con FilmAffinity", ft.Icons.LOGIN,
                                    lambda: conectar(), color=CAJA_TUYA)
        otras = ft.Column(visible=False, spacing=10)

        def conectar():
            boton_conectar.disabled = True
            aviso_conectar.value = ("Inicia sesión en la ventanita de FilmAffinity. Cuando "
                                    "entres, leo tus almas gemelas y se cierra sola.")
            aviso_conectar.color = GRIS
            page.update()
            conectar_filmaffinity(conectado)

        def conectado(leido):
            boton_conectar.disabled = False
            if isinstance(leido, tuple):
                elegido["usuario"], elegido["nombre"], elegido["almas"] = leido
                aviso_conectar.value = (f"Hola, {elegido['nombre'] or elegido['usuario']}: "
                                        f"{len(elegido['almas'])} almas gemelas encontradas.")
                aviso_conectar.color = AZUL
                actualizar()
                boton_conectar.visible = False
                preguntar_gustos()                 # paso 2: ¿qué cine te gusta?
                page.update()
                return
            elif leido:
                aviso_conectar.value, aviso_conectar.color = leido, CAJA_TUYA
            else:
                aviso_conectar.value = ("Se ha cerrado la ventanita sin entrar. Puedes "
                                        "volver a intentarlo cuando quieras.")
                aviso_conectar.color = GRIS
            page.update()

        gustos = set()                         # se guardan al empezar (aún no hay base de datos)
        paso_gustos = ft.Column(spacing=10, visible=False)

        def preguntar_gustos():
            paso_gustos.visible = True
            paso_gustos.controls = [
                parrafo("2. ¿Qué cine te gusta?", negrita=True),
                parrafo("Marca los géneros y corrientes que más te gustan. Así acierto desde "
                        "el primer día y tus maratones salen de ellos; luego tus votos afinan "
                        "el resto. Se cambian cuando quieras en Ajustes.", GRIS, 13),
                selector_preferidas(gustos),
                ft.Row([boton_azul("Seguir", ft.Icons.ARROW_FORWARD, lambda: gustos_listos()),
                        enlace("Saltar este paso", lambda e: gustos_listos(saltado=True))],
                       spacing=16, vertical_alignment=ft.CrossAxisAlignment.CENTER)]

        def gustos_listos(saltado=False):
            elegido["gustos_saltado"] = saltado and not gustos
            paso_gustos.visible = False
            n = len(gustos)
            aviso_gustos.value = ("" if not n else
                                  f"{n} favorito{'s' if n != 1 else ''} apuntado"
                                  f"{'s' if n != 1 else ''}.")
            aviso_gustos.visible = bool(n)
            if nube.configurada():
                preguntar_copia()                  # paso 3: ¿hay copia en Google Drive?
                page.update()
                return
            if not pedir_tmdb or campo_tmdb.value.strip():
                comenzar()
                return
            aviso_conectar.value += " Pon tu clave de TMDb y pulsa «Empezar»."
            otras.visible = True
            page.update()

        aviso_gustos = parrafo("", AZUL, 13)
        aviso_gustos.visible = False
        paso2 = ft.Column(spacing=10, visible=False)
        aviso_copia = parrafo("", GRIS, 13)
        barra_copia = ft.ProgressBar(width=420, color=AZUL, bgcolor=LINEA, visible=False)

        def preguntar_copia():
            paso2.visible = True
            paso2.controls = [
                parrafo("3. ¿Tienes una copia en Google Drive?", negrita=True),
                parrafo("Si ya usabas Kinora (en este u otro equipo), recupera tu copia: "
                        "en un minuto tendrás aquí tus recomendaciones, sin volver a descargar "
                        "todos tus votos de FilmAffinity.", GRIS, 13),
                ft.Row([boton_azul("Sí, recuperar mi copia", ft.Icons.RESTORE,
                                   lambda: recuperar_copia()),
                        boton_azul("No, empezar desde cero", ft.Icons.PLAY_ARROW,
                                   lambda: desde_cero(), color=CAJA_TUYA)],
                       spacing=12, wrap=True),
                aviso_copia, barra_copia]

        def desde_cero():
            if pedir_tmdb and not campo_tmdb.value.strip():
                aviso_copia.value = "Pon tu clave de TMDb (arriba) y vuelve a pulsar."
                aviso_copia.color = CAJA_TUYA
                aviso_copia.update()
                return
            comenzar()

        def recuperar_copia():
            for control in paso2.controls:
                if isinstance(control, ft.Row):
                    control.disabled = True
            barra_copia.visible = True
            barra_copia.value = None
            aviso_copia.color = GRIS

            def avisar(texto, fraccion=None):
                aviso_copia.value = texto
                barra_copia.value = fraccion
                try:
                    paso2.update()
                except Exception:
                    pass

            def tarea():
                try:
                    if not nube.conectada():
                        avisar("Se abre el navegador: elige tu cuenta de Google y acepta.")
                        nube.conectar(avisar=avisar, abrir=abrir_navegador)
                    avisar("Buscando tu copia en Google Drive...")
                    if not nube.info_copia():
                        avisar("No hay ninguna copia en esa cuenta de Google. Empiezo desde "
                               "cero.", 1)
                        time.sleep(2)
                        comenzar()
                        return
                    nube.restaurar_copia(avisar=avisar)
                except nube.ErrorNube as error:
                    return fallo(str(error))
                except Exception as error:
                    return fallo(f"No se pudo ({error.__class__.__name__}). ¿Hay conexión?")
                # La copia trae sus ajustes; lo de la ventanita (tú y tus almas) va encima.
                # Si la copia ya tenía tus favoritos, mandan los suyos
                guardar_lo_elegido(gustos_si_faltan=True)
                avisar("Copia recuperada.", 1)
                pantalla_inicial()

            def fallo(texto):
                for control in paso2.controls:
                    if isinstance(control, ft.Row):
                        control.disabled = False
                barra_copia.visible = False
                avisar(texto + " Puedes volver a intentarlo o empezar desde cero.")
                aviso_copia.color = CAJA_TUYA
                paso2.update()
            en_hilo(tarea)

        def ver_otras(e):
            otras.visible = not otras.visible
            otras.update()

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

        def guardar_lo_elegido(gustos_si_faltan=False):
            config.preparar_tablas()
            if gustos and not (gustos_si_faltan and universos.preguntadas()):
                universos.guardar_preferidas(gustos)
            elif elegido.get("gustos_saltado") and not universos.preguntadas():
                universos.guardar_preferidas(set())     # lo saltó: no volver a preguntar
            config.guardar("usuario_fa", elegido["usuario"])
            if elegido["nombre"]:
                config.guardar("nombre_fa", elegido["nombre"])
            if elegido["almas"]:
                config.guardar_almas(elegido["almas"])
            if campo_tmdb.value.strip():
                config.guardar_env(TMDB_TOKEN=campo_tmdb.value.strip())

        def comenzar():
            if not elegido["usuario"]:
                return
            guardar_lo_elegido()
            config.guardar("primera_descarga", "en_curso")
            amigos_si_toca(hay_sesion=True, espera=20)
            estado["modo"] = "primera"
            sync_boton.visible = True
            sync_boton.update()
            abrir_primera_descarga()
            if not estado.get("proceso"):
                sincronizar()

        otras.controls = [
            parrafo("Si la ventanita no funciona en tu equipo: abre tu página de almas gemelas "
                    "en el navegador, con tu sesión iniciada, guárdala con Ctrl+S y elígela "
                    "aquí. O escribe solo tu número de usuario.", GRIS, 13),
            ft.Row([boton_azul("Abrir mis almas gemelas", ft.Icons.OPEN_IN_NEW, None,
                               url=config.URL_ALMAS),
                    ft.Button("Elegir la página guardada", icon=ft.Icons.UPLOAD_FILE,
                              on_click=cargar_almas)], spacing=12, wrap=True),
            aviso_almas,
            campo_usuario,
            ft.Row([empezar, aviso_final], spacing=12),
        ]

        pintar_vista([
            ft.Container(logotipo(52), padding=ft.Padding(0, 24, 0, 8),
                         alignment=ft.Alignment(-1, 0)),
            ft.Text("Bienvenido a Kinora", size=28, weight=ft.FontWeight.BOLD, color=TEXTO),
            parrafo("Kinora te recomienda películas a partir de tus votos de FilmAffinity y "
                    "de los de tus almas gemelas: joyas poco conocidas, clásicos, corrientes "
                    "de culto y películas que merece la pena volver a ver. Todo se guarda en "
                    "este equipo. FilmAffinity se consulta despacio, como lo haría una persona, "
                    "y lo demás se completa con TMDb y Wikidata."),
            panel(ft.Column([
                parrafo("1. Entra con tu cuenta de FilmAffinity", negrita=True),
                parrafo("Se abrirá una ventanita con FilmAffinity. Inicia sesión como siempre: "
                        "Kinora no ve tu contraseña. Al entrar, leo quién eres y quiénes "
                        "son tus almas gemelas, y esa misma sesión sirve después para pasar "
                        "tus votos a FilmAffinity.", GRIS, 13),
                ft.Row([boton_conectar], spacing=12),
                aviso_conectar,
                paso_gustos,
                aviso_gustos,
                paso2,
                ft.Column([
                    parrafo("Tu clave de TMDb", negrita=True),
                    parrafo("TMDb aporta géneros, palabras clave, repartos y recomendaciones. "
                            "La clave es gratuita: crea una cuenta, entra en Ajustes > API y "
                            "copia el «API Read Access Token».", GRIS, 13),
                    ft.Row([campo_tmdb, enlace("Conseguir una clave",
                                               url=config.URL_CLAVE_TMDB)],
                           spacing=12, wrap=True),
                ], spacing=8, visible=pedir_tmdb),
                ft.Divider(color=LINEA),
                ft.Row([enlace("Otras formas de empezar", ver_otras, tamano=13)]),
                otras,
            ], spacing=10), "Empezar"),
            panel(ft.Column([
                parrafo("¿No tienes FilmAffinity, o prefieres no usarlo? Kinora también "
                        "funciona sin cuenta: me dices qué te gusta, votas algunas películas "
                        "conocidas y te recomiendo a partir de ahí.", GRIS, 13),
                ft.Row([boton_azul("Empezar sin FilmAffinity", ft.Icons.MOVIE_FILTER,
                                   lambda: (sin_fa.activar(True), entrar_sin_fa()))])],
                spacing=8), "Sin FilmAffinity"),
            ft.Row([enlace("Ajustes (Jellyfin, Google Drive, claves)",
                           lambda e: ir(abrir_ajustes))]),
            parrafo(AVISO_LEGAL, GRIS, 11),
            ft.Row([logo_tmdb(10), parrafo(ATRIBUCION_TMDB, GRIS, 11)], spacing=10,
                   wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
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
        # Círculo grande con el porcentaje del paso actual
        anillo = ft.ProgressRing(width=132, height=132, stroke_width=11, color=NARANJA,
                                 bgcolor=PISTA, value=None)
        pct = ft.Text("", size=28, weight=ft.FontWeight.BOLD, color=TEXTO)
        titulo = ft.Text("Conectando con FilmAffinity...", size=22,
                         weight=ft.FontWeight.BOLD, color=TEXTO)
        detalle = ft.Text("", size=15, color=GRIS)
        barra = ft.ProgressBar(height=10, color=NARANJA, bgcolor=PISTA, border_radius=5,
                               value=None)
        pasos = ft.Column(spacing=10)

        def fila_paso(numero, texto, situacion):
            if situacion == "hecho":
                icono = ft.Icon(ft.Icons.CHECK_CIRCLE, color=VERDE, size=26)
            elif situacion == "ahora":
                icono = ft.ProgressRing(width=22, height=22, stroke_width=3, color=NARANJA)
            else:
                icono = ft.Icon(ft.Icons.RADIO_BUTTON_UNCHECKED, color=GRIS, size=26)
            return ft.Row([
                ft.Container(icono, width=26, height=26, alignment=ft.Alignment(0, 0)),
                ft.Text(f"{numero}. {texto}", size=15,
                        color=TEXTO if situacion != "pendiente" else GRIS,
                        weight=ft.FontWeight.BOLD if situacion == "ahora" else None),
            ], spacing=12)

        def pintar_progreso_grande():
            prog = estado.get("progreso")
            if not estado.get("proceso"):
                titulo.value = "En pausa"
                detalle.value = "Pulsa «Sincronizar» para seguir por donde lo dejó."
                anillo.value = barra.value = (prog.fraccion or 0) if prog else 0
                pct.value = prog.porcentaje() if prog else ""
            elif prog:
                titulo.value, detalle.value = prog.titulo, prog.detalle
                anillo.value = barra.value = prog.fraccion
                pct.value = prog.porcentaje()
            actual = prog.paso if prog else None
            hechos = prog.hechos if prog else set()
            pasos.controls = [
                fila_paso(i, texto, "hecho" if clave in hechos else
                          "ahora" if clave == actual else "pendiente")
                for i, (clave, texto) in enumerate(PASOS, 1)]
            try:
                for control in (titulo, detalle, anillo, barra, pct, pasos):
                    control.update()
            except Exception:
                pass

        def pintar_cifras():
            votos, almas, vuelta1, completas, peliculas = progreso_primera()
            filas = [("Tus votos descargados", miles(votos)),
                     ("Almas gemelas con sus 9 y 10", f"{min(vuelta1, almas)} de {almas}"),
                     ("Almas gemelas completas", f"{completas} de {almas}"),
                     ("Películas conocidas", miles(peliculas))]
            cifras.controls = [ft.Row([ft.Text(n, size=14, color=GRIS, width=230),
                                       ft.Text(v, size=14, color=TEXTO,
                                               weight=ft.FontWeight.BOLD)])
                               for n, v in filas]
            ver.disabled = not votos
            try:
                cifras.update()
                ver.update()
            except Exception:
                pass

        def oir(linea):
            if linea is None:
                pintar_cifras()
                pintar_progreso_grande()
                return
            if (linea.startswith(("Primeras recomendaciones posibles",
                                  "Primeras recomendaciones listas"))
                    and estado["modo"] == "primera"):
                estado["afinando"] = linea.startswith("Primeras recomendaciones posibles")
                entrar_normal()             # ya hay con qué recomendar: no hace falta esperar
                return
            lineas.append(linea)
            del lineas[:-8]
            registro.controls = [ft.Text(x, size=12, color=GRIS, font_family="Consolas")
                                 for x in lineas]
            try:
                registro.update()
            except Exception:
                pass
            pintar_progreso_grande()
            if "Página" in linea or "votos" in linea or linea.startswith(("2.", "3.", "4.")):
                pintar_cifras()

        estado["oyentes"][:] = [oir]
        nombre = config.mi_nombre() or config.mi_usuario()
        principal = ft.Container(
            bgcolor=PANEL, border=ft.Border.all(1, LINEA), border_radius=10,
            padding=ft.Padding(28, 24, 28, 24),
            content=ft.Column([
                ft.Row([
                    ft.Stack([anillo, ft.Container(pct, width=132, height=132,
                                                   alignment=ft.Alignment(0, 0))],
                             width=132, height=132),
                    ft.Column([titulo, detalle, ft.Container(barra, width=520)],
                              spacing=10, expand=True),
                ], spacing=32, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Divider(color=LINEA, height=30),
                pasos,
            ], spacing=6))
        pintar_vista([
            ft.Text(f"Preparando Kinora para {nombre}", size=26,
                    weight=ft.FontWeight.BOLD, color=TEXTO),
            parrafo("Primero bajo tus votos y lo que más adoran tus almas gemelas; en cuanto "
                    "lo tenga, paso yo solo a tus recomendaciones. El resto sigue en segundo "
                    "plano, a un ritmo prudente para que FilmAffinity no nos frene. Puedes "
                    "cerrar la ventana: continuará por donde lo dejó al pulsar «Sincronizar».",
                    GRIS, 14),
            principal,
            ft.Row([ver]),
            # Si no los eligió en la bienvenida (entró por «Otras formas de empezar»)
            panel(ft.Column([
                parrafo("Mientras tanto, marca los géneros y corrientes que más te gustan. Así "
                        "acierto desde el principio; luego tus votos afinan el resto. Se "
                        "cambian en Ajustes.", GRIS, 13),
                selector_preferidas()], spacing=10), "¿Qué cine te gusta?")
            if not universos.preguntadas() else ft.Container(),
            ft.Row([ft.Container(panel(cifras, "Cómo va"), expand=True),
                    ft.Container(panel(registro, "Lo último que ha hecho"), expand=True)],
                   spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
        ])
        pintar_cifras()
        pintar_progreso_grande()

    # ----- ajustes -----

    def selector_preferidas(en_memoria=None):
        """Géneros y corrientes para marcar los que te gustan. Se guarda al momento; con
        en_memoria (un set), solo se apunta ahí (en la bienvenida aún no hay base de datos)."""
        elegidas = universos.preferidas() if en_memoria is None else en_memoria
        aviso = ft.Text("", size=12, color=GRIS)

        def contar():
            n = len(elegidas)
            aviso.value = ("Ninguno marcado todavía." if not n else
                           f"{n} marcado{'s' if n != 1 else ''}. Tus votos irán afinando el "
                           "resto.")

        def ficha_opcion(rasgo, nombre):
            caja = ft.Container(padding=ft.Padding(12, 6, 12, 6), border_radius=16, ink=True,
                                content=ft.Text(nombre, size=13))

            def pintar():
                si = rasgo in elegidas
                caja.bgcolor = AZUL if si else PANEL
                caja.border = ft.Border.all(1, AZUL if si else LINEA)
                caja.content.color = texto_sobre(AZUL) if si else TEXTO

            def pulsar(e):
                elegidas.symmetric_difference_update({rasgo})
                if en_memoria is None:
                    universos.guardar_preferidas(elegidas, estado.get("rec"))
                pintar()
                contar()
                caja.update()
                aviso.update()
            caja.on_click = pulsar
            pintar()
            return caja

        bloques = []
        for grupo, opciones in universos.opciones_preferidas():
            bloques += [ft.Text(grupo, size=13, color=GRIS, weight=ft.FontWeight.BOLD),
                        ft.Row([ficha_opcion(r, n) for r, n in opciones], wrap=True,
                               spacing=8, run_spacing=8)]
        contar()
        return ft.Column(bloques + [aviso], spacing=8)

    def panel_corrientes():
        """Las corrientes que añadiste tú (además de las de serie) y un campo para añadir más."""
        caja = ft.Column(spacing=6)
        aviso = parrafo("", GRIS, 13)
        enlace_fa = ft.TextField(label="Enlace de un tema o grupo de FilmAffinity", dense=True,
                                 width=420, text_size=13, bgcolor=PANEL, border_color=LINEA)
        nombre_nuevo = ft.TextField(label="Nombre", dense=True, width=220, text_size=13,
                                    bgcolor=PANEL, border_color=LINEA)

        def pintar():
            caja.controls.clear()
            for tipo, fa_id, nombre in universos.extra():
                caja.controls.append(ft.Row([
                    enlace(nombre, lambda e, i=f"{tipo}:{fa_id}", n=nombre: ir(
                        abrir_etiqueta, i, n)),
                    ft.Text(f"({tipo})", size=12, color=GRIS),
                    enlace("Quitar", lambda e, t=tipo, i=fa_id: quitar(t, i), tamano=12),
                ], spacing=8))
            if not caja.controls:
                caja.controls.append(parrafo("Aún no has añadido ninguna.", GRIS, 13))

        def quitar(tipo, fa_id):
            universos.quitar(tipo, fa_id)
            pintar()
            page.update()

        def anadir(e):
            leido = universos.leer_enlace(enlace_fa.value)
            if not leido:
                aviso.value = ("No reconozco ese enlace. Copia el de un tema "
                               "(movietopic.php?topic=...) o un grupo "
                               "(movie-group.php?group-id=...).")
            else:
                nombre = (nombre_nuevo.value or "").strip()
                if not nombre:
                    fila = estado["rec"].bd.execute(
                        "SELECT nombre FROM etiquetas WHERE id = ?",
                        (f"{leido[0]}:{leido[1]}",)).fetchone() if estado["rec"] else None
                    nombre = fila[0] if fila else ""
                if not nombre:
                    aviso.value = "Ponle un nombre (por ejemplo, «Eurospy»)."
                    page.update()
                    return
                if universos.anadir(leido[0], leido[1], nombre):
                    aviso.value = (f"Añadida «{nombre}». El gestor la traerá en su próxima "
                                   "pasada, a su ritmo tranquilo.")
                else:
                    aviso.value = "Esa ya está en la lista."
                enlace_fa.value = nombre_nuevo.value = ""
                pintar()
            page.update()
        pintar()
        return ft.Column([
            parrafo(f"Kinora trae de serie {universos.cuantas_de_serie()} "
                    "corrientes (giallo, poliziesco, folk horror, "
                    "nouvelle vague...) y las actualiza una vez al mes. Puedes añadir cualquier "
                    "otro tema o grupo de FilmAffinity; también desde su página, con «Traer "
                    "todas sus películas».", GRIS, 13),
            caja,
            ft.Row([enlace_fa, nombre_nuevo, ft.Button("Añadir", on_click=anadir)],
                   spacing=10, wrap=True),
            aviso,
        ], spacing=8)

    def panel_servidores_jellyfin():
        """Los Jellyfin donde puedes ver películas con «Ver en VLC»: el tuyo y los de tus
        amigos (con la dirección, el usuario y la contraseña que te den)."""
        lista = ft.Column(spacing=4)
        aviso_jf = parrafo("", AZUL, 13)
        url = ft.TextField(label="Dirección (p. ej. http://jellyfin.de-un-amigo.es:8096)",
                           dense=True, width=420, text_size=13, bgcolor=PANEL,
                           border_color=LINEA, border_radius=12)
        usuario = ft.TextField(label="Usuario", dense=True, width=200, text_size=13,
                               bgcolor=PANEL, border_color=LINEA, border_radius=12)
        clave = ft.TextField(label="Contraseña", dense=True, width=200, text_size=13,
                             password=True, can_reveal_password=True, bgcolor=PANEL,
                             border_color=LINEA, border_radius=12)

        def pintar_lista():
            filas = []
            for s in jellyfin.servidores():
                quien = f" · como {s['usuario']}" if s.get("usuario") else ""
                filas.append(ft.Row([
                    ft.Icon(ft.Icons.DNS_OUTLINED, size=16, color=JELLYFIN),
                    ft.Text(f"{s.get('nombre') or s['url']}{quien}", size=13, color=TEXTO),
                    ft.Text(s["url"], size=12, color=GRIS),
                    ft.Text("(del apartado Jellyfin de abajo)", size=12, color=GRIS)
                    if s.get("env") else
                    enlace("Quitar", lambda e, i=s.get("id"): quitar(i))],
                    spacing=8, wrap=True))
            lista.controls = filas or [parrafo("Aún no hay ninguno.", GRIS, 13)]

        def quitar(servidor_id):
            jellyfin.quitar_servidor(servidor_id)
            pintar_lista()
            lista.update()

        def conectar_jf(e=None):
            aviso_jf.value = "Conectando..."
            aviso_jf.color = AZUL
            aviso_jf.update()

            def tarea():
                try:
                    s = jellyfin.iniciar_sesion(url.value, usuario.value, clave.value)
                    aviso_jf.value = f"Conectado a «{s['nombre']}» como {s['usuario']}."
                    aviso_jf.color = AZUL
                    url.value = usuario.value = clave.value = ""
                    pintar_lista()
                except jellyfin.ErrorJellyfin as error:
                    aviso_jf.value = str(error)
                    aviso_jf.color = CAJA_TUYA
                try:
                    page.update()
                except Exception:
                    pass
            en_hilo(tarea)

        pintar_lista()
        return ft.Column([
            parrafo("Con un Jellyfin conectado, la ficha de cada película que esté en él "
                    "tiene «Ver en VLC»: abre el archivo original (o una calidad que quepa en "
                    "tu conexión), con subtítulos, sigue por donde lo dejaste y le cuenta a "
                    "Jellyfin hasta dónde llegaste. Sirve el tuyo y el de cualquier amigo que "
                    "te dé usuario: Kinora busca la película en todos. Hace falta VLC "
                    "(videolan.org).", GRIS, 13),
            lista, url, ft.Row([usuario, clave, ft.Button("Conectar", on_click=conectar_jf)],
                               spacing=10, wrap=True),
            aviso_jf], spacing=8)

    def abrir_ajustes():
        env = config.leer_env()
        aviso = parrafo("", AZUL, 13)
        aviso_version_ajustes = parrafo("", GRIS, 13)

        def buscar_version(e):
            aviso_version_ajustes.value = "Preguntando a GitHub..."
            page.update()

            def contar(texto):
                aviso_version_ajustes.value = texto
                page.update()
            comprobar_version(forzar=True, al_terminar=contar)

        def campo(etiqueta, clave, secreto=False, ancho=420):
            return ft.TextField(label=etiqueta, value=env.get(clave, ""), dense=True,
                                width=ancho, text_size=13, password=secreto,
                                can_reveal_password=secreto, bgcolor=PANEL, border_color=LINEA, border_radius=12,
                                data=clave)

        tmdb = campo("TMDb: API Read Access Token" + (" (opcional)" if
                     config.clave_tmdb_incluida() else ""), "TMDB_TOKEN", True)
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
            en_hilo(tarea)

        usuario = config.mi_usuario()
        bd = config.conectar()
        try:
            n_almas = bd.execute("SELECT COUNT(*) FROM almas").fetchone()[0]
            nombres = [n or str(u) for u, n in bd.execute(
                "SELECT usuario_id, nombre FROM almas ORDER BY afinidad IS NULL, afinidad DESC")]
        finally:
            bd.close()
        aviso_almas = parrafo("", AZUL, 13)

        def actualizar_almas(e=None):
            aviso_almas.value = ("Inicia sesión en la ventanita de FilmAffinity si te lo pide; "
                                 "se cierra sola al leer tus almas gemelas.")
            aviso_almas.color = GRIS
            aviso_almas.update()
            conectar_filmaffinity(lambda leido: almas_leidas(leido, "Se ha cerrado la "
                                                             "ventanita sin entrar."))

        async def importar_almas(e):
            almas_leidas(await elegir_pagina_almas())

        def almas_leidas(leido, si_nada=None):
            if leido is None:
                if si_nada:
                    aviso_almas.value, aviso_almas.color = si_nada, GRIS
                    aviso_almas.update()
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
        aviso_auto = parrafo("", GRIS, 13)

        def cambiar_auto(e):
            activo = e.control.value
            config.guardar("actualizar_solo", "si" if activo else "no")
            inicio.disabled = not activo
            if not activo and inicio.value:
                cambiar_inicio(None, False)
            if activo:
                aviso_auto.value = ("Hecho. Si ahora no está sincronizando, empezará en la "
                                    "próxima sincronización.")
                estado["detenido_a_mano"] = False
                if not estado.get("proceso") and estado["modo"] == "normal":
                    lanzar_gestor()
                    aviso_auto.value = "Hecho. Ya está en marcha."
            else:
                aviso_auto.value = ("Hecho. Solo se sincronizará cuando pulses «Sincronizar», "
                                    "y lo hará una vez.")
                if estado.get("proceso"):
                    segundo_plano.orden("parar")
                    estado["detenido_a_mano"] = True
            page.update()

        def cambiar_inicio(e, valor=None):
            activo = e.control.value if e else valor
            try:
                segundo_plano.poner_con_windows(activo)
                inicio.value = activo
                if e:
                    aviso_auto.value = ("Hecho. Al encender el equipo se pondrá al día sin "
                                        "abrir la ventana." if activo else
                                        "Hecho. Ya no arranca al encender el equipo.")
            except OSError as error:
                inicio.value = segundo_plano.con_windows()
                aviso_auto.value = f"No he podido cambiarlo ({error})."
            page.update()

        auto = ft.Switch(label="Mantener Kinora al día automáticamente",
                         value=segundo_plano.automatico(), on_change=cambiar_auto,
                         active_color=AZUL, label_text_style=ft.TextStyle(size=14, color=TEXTO))
        inicio = ft.Switch(label="Empezar al encender el equipo, sin abrir la ventana",
                           value=segundo_plano.con_windows(), on_change=cambiar_inicio,
                           disabled=(not segundo_plano.automatico()
                                     or segundo_plano.carpeta_inicio() is None),
                           active_color=AZUL, label_text_style=ft.TextStyle(size=14, color=TEXTO))
        aviso_tema = ft.Row(spacing=14, visible=False,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def reiniciar():
            orden = ([sys.executable] if config.CONGELADA else
                     [sys.executable, str(CARPETA / "cine_joyas.py")])
            subprocess.Popen(orden, cwd=CARPETA, close_fds=True)
            salir(segundo_plano.en_marcha())

        def elegir_tema(valor):
            config.guardar("tema", valor)
            nuevo = tema_del_sistema() if valor == "sistema" else valor
            aviso_tema.visible = nuevo != TEMA
            aviso_tema.controls = [
                parrafo("Se verá así la próxima vez que abras Kinora.", GRIS, 13),
                boton_azul("Reiniciar ahora", ft.Icons.RESTART_ALT, reiniciar)]
            aviso_tema.update()

        pintar_vista([
            ft.Row([boton_volver()]),
            ft.Text("Ajustes", size=26, weight=ft.FontWeight.BOLD, color=TEXTO),
            panel(ft.Column([
                ft.Dropdown(
                    label="Tema", width=320, dense=True, text_size=13,
                    bgcolor=PANEL, border_color=LINEA, border_radius=12,
                    value=config.leer("tema", "oscuro"),
                    options=[ft.DropdownOption(key="oscuro", text="Oscuro"),
                             ft.DropdownOption(key="claro", text="Claro"),
                             ft.DropdownOption(key="sistema", text="El mismo que Windows")],
                    on_select=lambda e: elegir_tema(e.control.value)),
                aviso_tema,
            ], spacing=8), "Aspecto"),
            panel(ft.Column([
                ft.Row([parrafo(f"Kinora {config.VERSION}"),
                        enlace("Novedades", lambda e: ir(abrir_novedades)),
                        enlace("Buscar actualizaciones", buscar_version)], spacing=16),
                aviso_version_ajustes,
                parrafo("Al abrirse, Kinora mira una vez al día si hay una versión nueva "
                        "y te avisa arriba. Tus datos no se tocan al actualizar.", GRIS, 13),
            ], spacing=8), "Versión"),
            panel(ft.Column([
                parrafo(AVISO_LEGAL, TEXTO, 13),
                logo_tmdb(14),
                parrafo(ATRIBUCION_TMDB, GRIS, 12),
                parrafo(ATRIBUCION_JUSTWATCH, GRIS, 12),
            ], spacing=8), "Acerca de Kinora"),
            panel(ft.Column([
                parrafo("Estás usando Kinora sin FilmAffinity: tus votos y "
                        "recomendaciones salen de TMDb y de lo que votas aquí. Si quieres "
                        "usar tu cuenta de FilmAffinity, pásate cuando quieras; tus votos de "
                        "aquí se quedan guardados.", GRIS, 13),
                ft.Row([boton_azul("Usar mi cuenta de FilmAffinity", ft.Icons.LOGIN,
                                   lambda: (sin_fa.activar(False),
                                            estado["pila"].clear(), pantalla_inicial()))])],
                spacing=8), "Modo sin FilmAffinity") if sin_fa.activo() else ft.Container(),
            panel(ft.Column([
                auto,
                parrafo("Mira tus votos nuevos cada 3 horas y lo demás a su ritmo (novedades "
                        "de tus almas gemelas, corrientes, fichas), siempre a paso tranquilo. "
                        "Sigue aunque cierres la ventana, mientras el equipo esté encendido; "
                        "las listas se actualizan solas.", GRIS, 13),
                inicio,
                ft.Dropdown(
                    label="Al cerrar la ventana", width=320, dense=True, text_size=13,
                    bgcolor=PANEL, border_color=LINEA, border_radius=12, value=config.leer("al_cerrar", "preguntar"),
                    options=[ft.DropdownOption(key="preguntar", text="Preguntar"),
                             ft.DropdownOption(key="seguir", text="Seguir en segundo plano"),
                             ft.DropdownOption(key="cerrar", text="Cerrar del todo")],
                    on_select=lambda e: config.guardar("al_cerrar", e.control.value)),
                aviso_auto,
            ], spacing=8), "Actualización"),
            panel(ft.Column([
                parrafo(f"Usuario: {nombre + ' · ' if nombre else ''}{usuario or 'sin configurar'}"),
                parrafo(f"Almas gemelas: {n_almas}" + (f" ({', '.join(nombres[:8])}"
                        f"{'...' if len(nombres) > 8 else ''})" if nombres else ""), GRIS, 13),
                parrafo("Las almas gemelas cambian con el tiempo. Para añadir las nuevas y "
                        "actualizar su afinidad, vuelve a leerlas de FilmAffinity.", GRIS, 13),
                ft.Row([boton_azul("Actualizar desde FilmAffinity", ft.Icons.LOGIN,
                                   actualizar_almas),
                        ft.Button("Importar una página guardada", icon=ft.Icons.UPLOAD_FILE,
                                  on_click=importar_almas)], spacing=12, wrap=True),
                aviso_almas,
                ft.Switch(label="Poner también en FilmAffinity los votos que hagas aquí",
                          value=config.leer("votar_en_fa", "si") != "no",
                          on_change=lambda e: config.guardar(
                              "votar_en_fa", "si" if e.control.value else "no"),
                          active_color=AZUL,
                          label_text_style=ft.TextStyle(size=14, color=TEXTO)),
            ], spacing=8), "FilmAffinity"),
            panel(ft.Column([
                parrafo("Lo que marques pesa a favor en tus recomendaciones y en «Corrientes "
                        "para ti». Puedes cambiarlo cuando quieras.", GRIS, 13),
                selector_preferidas()], spacing=10), "Tus géneros y corrientes favoritos"),
            panel(ft.Column([
                parrafo("Las plataformas que tienes contratadas o usas. Con ellas, la casilla "
                        "«Lo puedo ver hoy» enseña solo lo que puedes ver sin pagar aparte, y "
                        "las tarjetas te dicen «En Filmin» cuando está en una de las tuyas.",
                        GRIS, 13),
                selector_plataformas()], spacing=10), "Mis plataformas"),
            panel(panel_amigos(), "Tus amigos de FilmAffinity"),
            panel(panel_letterboxd(), "Letterboxd"),
            tarjeta_nivel(estado["rec"], con_alias=True) if estado.get("rec") else ft.Container(),
            panel(panel_corrientes(), "Corrientes"),
            panel(ft.Column(([
                parrafo("Kinora ya trae su propia clave de TMDb. Pon aquí otra solo si "
                        "quieres usar la tuya.", GRIS, 13)] if config.clave_tmdb_incluida()
                else []) + [
                ft.Row([tmdb, enlace("Conseguir una clave gratis", url=config.URL_CLAVE_TMDB)],
                       spacing=12, wrap=True),
            ], spacing=8), "TMDb"),
            panel(ft.Column([
                parrafo("Para recomendarte qué ver de tu biblioteca. La clave se crea en "
                        "Jellyfin: Panel de control > Claves de API > +.", GRIS, 13),
                jf_url, ft.Row([jf_clave, jf_usuario], spacing=12, wrap=True),
                ft.Row([enlace("Guardar y probar la conexión", lambda e: probar_jellyfin())]),
            ], spacing=8), "Jellyfin"),
            panel(panel_servidores_jellyfin(), "Ver en VLC: tus servidores de Jellyfin"),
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
        width=300, dense=True, text_size=14, border_radius=22, bgcolor=PANEL_ALTO,
        border_color="#00000000", focused_border_color=FOCO, cursor_color=AZUL, color=TEXTO,
        content_padding=ft.Padding(14, 10, 14, 10),
        on_change=lambda e: al_escribir(e.control.value),
        on_submit=lambda e: buscar(e.control.value),
        on_focus=lambda e: estado.update(escribiendo=True),
        on_blur=lambda e: estado.update(escribiendo=False))

    def al_pulsar_tecla(e: ft.KeyboardEvent):
        # Alt + flecha izquierda: atrás, como en un navegador
        if e.alt and e.key == "Arrow Left" and estado["actual"]:
            volver()
            return
        # En la galería: flechas para pasar las imágenes, Esc para volver
        if (estado["actual"] and estado["actual"][0] == abrir_galeria
                and estado.get("galeria") and not estado["escribiendo"]):
            if e.key == "Arrow Left":
                estado["galeria"]["mover"](-1)
            elif e.key == "Arrow Right":
                estado["galeria"]["mover"](1)
            elif e.key == "Escape":
                volver()
            return
        # Desplazamiento vertical con el teclado (listas y fichas). No toca el buscador.
        if estado["escribiendo"] or e.alt or e.ctrl:
            return
        pagina = max(200, (estado.get("alto_vista") or 600) - 80)
        pasos = {"Arrow Down": 90, "Arrow Up": -90,
                 "Page Down": pagina, "Page Up": -pagina, " ": pagina}
        if e.key in pasos:
            desplazar(delta=pasos[e.key] * (-1 if e.key == " " and e.shift else 1))
        elif e.key == "Home":
            desplazar(offset=0)
        elif e.key == "End":
            desplazar(offset=-1)

    def desplazar(delta=None, offset=None):
        """Mueve la lista; al acercarse al final, al_desplazar añade la siguiente tanda,
        así que el scroll infinito también funciona con el teclado."""
        try:
            if offset is not None:
                page.run_task(lista.scroll_to, offset=offset, duration=250)
            else:
                page.run_task(lista.scroll_to, delta=delta, duration=120)
        except Exception:
            pass

    page.on_keyboard_event = al_pulsar_tecla

    # ---------- al cerrar la ventana ----------

    def salir(seguir):
        """Cierra la ventana. Con seguir, el gestor sigue trabajando y pone su icono junto
        al reloj; si no, se detiene. En los dos casos este proceso termina del todo."""
        try:
            segundo_plano.orden("sin_ventana" if seguir else "parar")
        except Exception:
            pass
        # Los hilos que quedasen (lecturas de la salida del gestor, TMDb...) no deben
        # dejar el proceso vivo sin ventana; esto es solo por si la ventana no contesta
        threading.Timer(6, lambda: os._exit(0)).start()

        async def cerrar():
            # destroy() es asíncrono en Flet 1.x: hay que esperarlo, o la ventana se queda
            # en blanco cuando este proceso termina
            try:
                page.window.prevent_close = False
                page.update()
                await page.window.destroy()
            finally:
                os._exit(0)
        page.run_task(cerrar)

    def al_cerrar_ventana(e):
        if e.type != ft.WindowEventType.CLOSE:
            return
        if not segundo_plano.en_marcha():
            salir(False)
            return
        preferencia = config.leer("al_cerrar", "preguntar")
        if preferencia in ("seguir", "cerrar"):
            salir(preferencia == "seguir")
            return
        recordar = ft.Checkbox(label="Recordar mi elección (se cambia en Ajustes)",
                               value=False, label_style=ft.TextStyle(size=13))

        def elegir(seguir):
            if recordar.value:
                config.guardar("al_cerrar", "seguir" if seguir else "cerrar")
            page.pop_dialog()
            salir(seguir)

        page.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text("¿Seguir actualizando en segundo plano?", size=18,
                          weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Kinora puede seguir recopilando información con la ventana "
                        "cerrada. Verás su icono junto a la fecha y la hora; desde él puedes "
                        "volver a abrirla o detenerlo del todo.", size=14, color=TEXTO),
                recordar], tight=True, spacing=14, width=420),
            actions=[ft.TextButton("Cerrar del todo", on_click=lambda e: elegir(False)),
                     ft.FilledButton("Seguir en segundo plano", on_click=lambda e: elegir(True)),
                     ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END))

    page.window.prevent_close = True
    page.on_close = lambda e: estado.update(cerrada=True)
    page.window.on_event = al_cerrar_ventana

    def logotipo(alto=30):
        nombre = "logotipo-oscuro.png" if TEMA == "oscuro" else "logotipo-claro.png"
        return ft.Image(src=f"marca/{nombre}", height=alto, fit=ft.BoxFit.CONTAIN,
                        semantics_label="Kinora")

    barra = ft.Container(
        bgcolor=BARRA, padding=ft.Padding(20, 14, 20, 10),
        content=ft.Row([
            ft.Row([atras, ft.Container(logotipo(28), tooltip=f"Kinora {config.VERSION}"),
                    ft.Container(ft.Text(config.VERSION, size=11, color=GRIS),
                                 padding=ft.Padding(2, 10, 0, 0))],
                   spacing=6, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([sync_boton, drive_boton, ajustes_boton, sync_estado], spacing=6,
                   expand=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            buscador,
        ], spacing=24, alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER))
    pestanas = ft.Container(padding=ft.Padding(20, 4, 20, 8), content=botones)
    cabecera = ft.Column([
        barra, pestanas, afinando, aviso_version, barra_filtros,
        ft.Container(content=subtitulo, padding=ft.Padding(20, 8, 20, 0)),
    ], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    cargando = ft.Container(
        expand=True, alignment=ft.Alignment(0, 0),
        content=ft.Column([logotipo(44), ft.Container(height=18),
                           ft.ProgressRing(color=CAJA_TUYA, width=28, height=28,
                                           stroke_width=3),
                           ft.Text("Preparando tus recomendaciones...", color=GRIS)],
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                          alignment=ft.MainAxisAlignment.CENTER, spacing=10))

    # ---------- aurora de fondo ----------
    # Una imagen de aurora (con los colores de la marca) detrás de todo: se ve sobre todo
    # arriba, porque las imágenes ya funden a negro (o a crema) hacia abajo. Es estática:
    # solo cambia, con un fundido, al pasar de una sección a otra; así no gasta nada en
    # equipos modestos.
    auroras = AURORAS[TEMA]
    def imagen_aurora(clave):
        return ft.DecorationImage(src=auroras[clave], fit=ft.BoxFit.COVER,
                                  alignment=ft.Alignment(0, -1),
                                  filter_quality=ft.FilterQuality.MEDIUM)
    aurora = ft.Container(image=imagen_aurora(0), opacity=0.9, expand=True,
                          animate_opacity=ft.Animation(450, ft.AnimationCurve.EASE_IN_OUT))
    aurora_actual = {"clave": None}

    def pintar_aurora():
        """Elige la aurora según dónde estés: intensa en la bienvenida, la carga,
        Recomendadas, Sugerencias y Ajustes; muy tenue en el resto (fichas, listas...)."""
        actual = estado.get("actual")
        funcion = actual[0] if actual else None
        intensa = 0.9 if TEMA == "oscuro" else 1.0
        if funcion is not None and getattr(funcion, "__name__", "") in (
                "abrir_ajustes", "abrir_drive", "abrir_novedades"):
            clave, opacidad = 2, intensa
        elif funcion is not None:
            clave, opacidad = aurora_actual["clave"] or 0, 0.35
        elif estado["modo"] != "normal":
            clave, opacidad = 0, intensa
        elif estado["seccion"] == "Recomendadas":
            clave, opacidad = 0, intensa
        elif estado["seccion"] == "Sugerencias":
            clave, opacidad = 1, intensa
        else:
            clave = sum(map(ord, estado["seccion"])) % len(auroras)
            opacidad = 0.45
        clave %= len(auroras)
        cambia = clave != aurora_actual["clave"]
        if not cambia and aurora.opacity == opacidad:
            return
        aurora_actual["clave"] = clave
        if cambia:
            aurora.image = imagen_aurora(clave)
        aurora.opacity = opacidad
        try:
            aurora.update()
        except Exception:
            pass

    pintar_botones()
    contenido = ft.Column([cabecera, cargando], expand=True, spacing=0)
    fondo = ft.Container(bgcolor=FONDO, expand=True)
    # Todo lo que hay en la ventana se puede seleccionar con el ratón y copiar (Ctrl+C)
    raiz = ft.SelectionArea(
        content=ft.Stack([fondo, aurora, contenido], expand=True, fit=ft.StackFit.EXPAND),
        expand=True)
    if CAPTURAS:
        raiz = ft.Screenshot(content=raiz, expand=True)
    page.add(raiz)

    def cargar():
        if CAPTURAS and os.environ.get("KINORA_CAPTURAS_TODO"):
            recorrer_todo_para_capturas()
            return
        if CAPTURAS:
            recorrer_para_capturas()
            return
        contenido.controls[1] = lista
        pantalla_inicial()

    def recorrer_para_capturas():
        """Modo KINORA_CAPTURAS: pasa por las pantallas principales y guarda una captura
        de cada una en esa carpeta."""
        carpeta = Path(CAPTURAS)
        carpeta.mkdir(parents=True, exist_ok=True)

        def foto(nombre, espera=4):
            time.sleep(espera)
            try:
                datos = page.run_task(raiz.capture, pixel_ratio=1.0).result(30)
                (carpeta / f"{nombre}-{TEMA}.png").write_bytes(datos)
            except Exception as error:
                print("captura", nombre, error)

        try:
            page.window.width, page.window.height = 1280, 860
            page.update()
            foto("1-preparando", 3)
            contenido.controls[1] = lista
            entrar_normal()
            foto("2-recomendadas", 8)
            r = estado["rec"].recomendar(opciones_vacias(), cuantas=1)
            if r:
                ir(abrir_ficha, r[0]["id"])
                foto("3-ficha", 7)
            mostrar("Sugerencias")
            foto("4-sugerencias", 12)
            ir(abrir_ajustes)
            foto("5-ajustes", 4)
            if hay_muro():
                ir(abrir_muro)
                foto("6-muro", 5)
            if nube.conectada():
                ir(abrir_drive)
                time.sleep(2)
                estado["enlazar_movil"]()
                foto("7-enlazar-movil", 3)
            estado["modo"] = "bienvenida"
            estado["actual"] = None
            estado["pila"].clear()
            modo_reducido()
            abrir_bienvenida()
            pintar_atras()
            foto("0-bienvenida", 4)
        finally:
            # Cerrar también la ventana (flet.exe): con solo os._exit se quedaba abierta y
            # huérfana tras cada tanda de capturas
            async def cerrar():
                try:
                    page.window.prevent_close = False
                    page.update()
                    await page.window.destroy()
                finally:
                    os._exit(0)
            threading.Timer(8, lambda: os._exit(0)).start()
            try:
                page.run_task(cerrar)
            except Exception:
                os._exit(0)

    def probar_cambio_de_tema(foto):
        """Prueba de Ajustes > Aspecto: elige «El mismo que Windows» y luego «Claro» en el
        desplegable y pulsa «Reiniciar ahora» (sin tocar el gestor de verdad). La ventana
        nueva hereda KINORA_CAPTURAS y hace su recorrido con el tema nuevo."""
        def todos(control):
            yield control
            for hijo in (getattr(control, "controls", None) or []):
                yield from todos(hijo)
            hijo = getattr(control, "content", None)
            if isinstance(hijo, ft.Control):
                yield from todos(hijo)

        def buscar_control(condicion):
            for c in lista.controls:
                for d in todos(c):
                    if condicion(d):
                        return d
        desplazar(offset=0)
        tema = buscar_control(lambda d: isinstance(d, ft.Dropdown) and d.label == "Tema")
        evento = lambda v: type("E", (), {"control": type("C", (), {"value": v})()})()
        tema.on_select(evento("sistema"))
        boton = buscar_control(lambda d: isinstance(d, ft.Button)
                               and d.content == "Reiniciar ahora")
        print("sistema ->", tema_del_sistema(), "· botón Reiniciar:", boton is not None,
              flush=True)
        foto("tema-sistema", 2)
        tema.on_select(evento("claro"))
        foto("tema-claro-aviso", 2)
        boton = buscar_control(lambda d: isinstance(d, ft.Button)
                               and d.content == "Reiniciar ahora")
        print("reiniciar:", boton is not None, flush=True)
        os.environ.pop("KINORA_TEMA", None)
        os.environ["KINORA_CAPTURAS"] = str(Path(CAPTURAS).parent / "claro")
        segundo_plano.orden = lambda *a, **k: True
        boton.on_click(None)
        time.sleep(30)

    def recorrer_todo_para_capturas():
        """Con KINORA_CAPTURAS y además KINORA_CAPTURAS_TODO: recorrido de pruebas por todas
        las secciones y pantallas (sin votar, sin gestor y sin FilmAffinity). Escribe en la
        salida cada paso y cualquier error, y guarda una captura de cada pantalla."""
        import traceback
        carpeta = Path(CAPTURAS)
        carpeta.mkdir(parents=True, exist_ok=True)
        n = [0]

        def foto(nombre, espera=4, pagina=False):
            time.sleep(espera)
            n[0] += 1
            try:
                if pagina:          # la página entera, con los diálogos encima
                    datos = page.run_task(page.take_screenshot, pixel_ratio=1.0).result(30)
                else:
                    datos = page.run_task(raiz.capture, pixel_ratio=1.0).result(30)
                (carpeta / f"{n[0]:02d}-{nombre}-{TEMA}.png").write_bytes(datos)
                print("ok", nombre, flush=True)
            except Exception as error:
                print("captura", nombre, error, flush=True)

        def paso(nombre, accion, espera=5):
            try:
                accion()
            except Exception:
                print("ERROR en", nombre, flush=True)
                traceback.print_exc()
            foto(nombre, espera)

        try:
            page.window.width, page.window.height = 1280, 860
            page.enable_screenshots = True      # para page.take_screenshot (diálogos)
            page.update()
            contenido.controls[1] = lista
            entrar_normal()
            foto("recomendadas", 8)
            rec = estado["rec"]
            antes = len(lista.controls)
            desplazar(offset=-1)
            time.sleep(3)
            desplazar(offset=-1)
            foto("recomendadas-final", 4)
            print("scroll infinito:", antes, "->", len(lista.controls), flush=True)
            desplazar(offset=0)
            for nombre, _ in SECCIONES:
                if nombre in SIN_PESTANA:
                    continue
                paso(f"seccion-{nombre}", lambda nombre=nombre: mostrar(nombre), 9)
            mostrar("Sugerencias")
            time.sleep(8)
            desplazar(offset=-1)
            foto("sugerencias-abajo", 6)
            paso("mapa", lambda: ir(abrir_mapa), 8)
            paso("maratones", lambda: ir(abrir_maratones), 10)
            maratones = universos.maratones_para_ti(rec, 2)
            if maratones:
                m = maratones[0]
                paso("maraton", lambda: ir(abrir_maraton, m["id"]), 8)
                pids = [f["id"] for f in m["peliculas"] if "id" in f]
                if pids:
                    paso("cronograma", lambda: ir(abrir_cronograma, f"Maratón: {m['nombre']}",
                                                  "Prueba", pids), 6)
            paso("retos", lambda: ir(abrir_retos), 6)
            paso("volver-retiradas", lambda: ir(abrir_volver_retiradas), 5)
            todas_listas = listas.todas()
            if todas_listas:
                paso("lista", lambda: ir(abrir_lista, todas_listas[0]["id"]), 6)
            r = rec.recomendar(opciones_vacias(), cuantas=1)
            if r:
                pid = r[0]["id"]
                paso("ficha", lambda: ir(abrir_ficha, pid), 8)
                desplazar(offset=-1)
                foto("ficha-abajo", 4)
                paso("galeria", lambda: ir(abrir_galeria, pid), 8)
                paso("arbol", lambda: ir(abrir_arbol, pid), 10)
                persona = rec.bd.execute("SELECT persona_id FROM creditos WHERE fa_id = ? "
                                         "LIMIT 1", (pid,)).fetchone()
                if persona:
                    paso("persona", lambda: ir(abrir_persona, persona[0]), 8)
            paso("buscador", lambda: (setattr(buscador, "value", "Kurosawa"),
                                      buscador.update(), buscar("Kurosawa")), 8)
            mostrar("Recomendadas")
            time.sleep(3)
            paso("ajustes", lambda: ir(abrir_ajustes), 5)
            desplazar(offset=-1)
            foto("ajustes-abajo", 4)
            if os.environ.pop("KINORA_PRUEBA_REINICIO", None):
                probar_cambio_de_tema(foto)
            paso("drive", lambda: ir(abrir_drive), 5)
            paso("novedades", lambda: ir(abrir_novedades), 4)
            paso("atras", lambda: volver(), 5)
            # Diálogo al cerrar, sin cerrar nada ni tocar el gestor de verdad
            segundo_plano.en_marcha = lambda: True
            leer = config.leer
            config.leer = lambda clave, defecto=None: (
                "preguntar" if clave == "al_cerrar" else leer(clave, defecto))
            evento = type("E", (), {"type": ft.WindowEventType.CLOSE})()
            al_cerrar_ventana(evento)
            foto("dialogo-cerrar", 3, pagina=True)
            page.pop_dialog()
            estado["modo"] = "bienvenida"
            estado["actual"] = None
            estado["pila"].clear()
            modo_reducido()
            paso("bienvenida", lambda: (abrir_bienvenida(), pintar_atras()), 5)
        except Exception:
            traceback.print_exc()
        finally:
            sys.stdout.flush()

            async def cerrar():
                try:
                    page.window.prevent_close = False
                    page.update()
                    await page.window.destroy()
                finally:
                    os._exit(0)
            threading.Timer(8, lambda: os._exit(0)).start()
            try:
                page.run_task(cerrar)
            except Exception:
                os._exit(0)

    en_hilo(cargar)


if __name__ == "__main__":
    os.chdir(CARPETA)
    ft.run(main, assets_dir=str(ASSETS))
