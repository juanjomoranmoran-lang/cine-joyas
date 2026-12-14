"""
Kinora para el móvil (Android): la misma marca y las mismas recomendaciones que en el
ordenador, hechas para el pulgar.

  - Abajo, cinco secciones: Para ti (películas, documentales, series y Volver a ver, con
    filtros), Sugerencias, Buscar, Mi cine (Me interesan, listas, diario y retos) y Yo.
  - Tarjetas grandes; la ficha ocupa toda la pantalla, con los votos del 1 al 10 en una
    fila para el pulgar, «Me interesa», listas, tus amigos, dónde verla, reparto y equipo,
    corrientes, «Te recordará a…», relacionadas, su árbol y la saga.
  - Páginas de persona, corriente, maratón y alma gemela, como en el ordenador.
  - Sugerencias: «Hoy en Kinora» arriba, maratones, corrientes, la actividad de tus amigos
    y filas deslizables.

Los datos vienen del ordenador: el PC sube a tu Google Drive una copia de la base de datos
(nube.py) y el móvil la baja; lo que votas o marcas aquí se apunta en el diario y se sube
como registro de cambios, que el PC mezcla (y pasa a FilmAffinity). El móvil no habla
nunca con FilmAffinity, ni tiene gestor, icono de bandeja ni ventanita de votar.

Para probarlo en el ordenador (ventana de tamaño móvil):
    set KINORA_MOVIL_DATOS=C:\\ruta\\a\\una\\copia      (carpeta que contiene datos\\cine.db)
    python movil.py
Con KINORA_CAPTURAS=<carpeta> recorre las pantallas, guarda una captura de cada una y se
cierra. KINORA_TEMA=claro fuerza el tema claro.
"""
import json
import os
import random
import threading
import time
from datetime import date
from pathlib import Path

import flet as ft

CARPETA_APP = Path(__file__).resolve().parent
CAPTURAS = os.environ.get("KINORA_CAPTURAS")


def preparar_carpeta():
    """El móvil guarda sus datos en la carpeta de la app (FLET_APP_STORAGE_DATA en
    Android); en el ordenador, para probar, en KINORA_MOVIL_DATOS. Todo lo demás
    (config.RUTA_BD = datos/cine.db...) va relativo a esa carpeta."""
    carpeta = os.environ.get("KINORA_MOVIL_DATOS") or os.environ.get("FLET_APP_STORAGE_DATA")
    if carpeta:
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        os.chdir(carpeta)
    Path("datos").mkdir(exist_ok=True)
    try:
        import movil_nube
        if hasattr(movil_nube, "cargar_claves"):
            movil_nube.cargar_claves(CARPETA_APP)
        if hasattr(movil_nube, "preparar_carpeta"):
            movil_nube.preparar_carpeta(Path.cwd())
    except Exception as error:          # sin sincronización, la app sigue funcionando
        print("movil_nube:", repr(error))


preparar_carpeta()

import config                                   # noqa: E402  (después de preparar la carpeta)
from recomendador import Recomendador, opciones_vacias, nota_corta, fecha_larga  # noqa: E402

# ---------- marca Kinora (las mismas paletas que ventana.py) ----------

PALETAS = {
    "oscuro": dict(FONDO="#0B0B0C", PANEL="#16161A", PANEL_ALTO="#1E1E23", TEXTO="#F4F1EA",
                   GRIS="#A29D94", ACENTO="#FFAA1F", ACENTO_TEXTO="#FFAA1F", LINEA="#26262C",
                   CAJA="#2C2C33", SOBRE_ACENTO="#0B0B0C", SOBRE_CAJA="#F4F1EA",
                   VERDE="#5CC48C", TONO="#211B11", HUECO="#1E1E23"),
    "claro": dict(FONDO="#F4F1EA", PANEL="#FFFDF8", PANEL_ALTO="#EEE9DF", TEXTO="#0B0B0C",
                  GRIS="#6E6960", ACENTO="#E59400", ACENTO_TEXTO="#A86800", LINEA="#E4DED2",
                  CAJA="#26262B", SOBRE_ACENTO="#0B0B0C", SOBRE_CAJA="#F4F1EA",
                  VERDE="#2E8B57", TONO="#FBF0DA", HUECO="#E6E0D4"),
}
TEMA = "oscuro"
C = dict(PALETAS[TEMA])
FUENTES = {"Outfit": "fonts/Outfit-Regular.ttf",
           "Outfit Medium": "fonts/Outfit-Medium.ttf",
           "Outfit SemiBold": "fonts/Outfit-SemiBold.ttf",
           "Outfit Bold": "fonts/Outfit-Bold.ttf"}
POSTER = "https://image.tmdb.org/t/p/w500"
# Sin FilmAffinity ni ordenador (sin_fa.py): todo sale de TMDb y de lo que votes aquí
SECCIONES_SIN_FA = [("Para ti", ft.Icons.AUTO_AWESOME_OUTLINED, ft.Icons.AUTO_AWESOME),
                    ("Votar", ft.Icons.STAR_OUTLINE, ft.Icons.STAR),
                    ("Buscar", ft.Icons.SEARCH, ft.Icons.SEARCH),
                    ("Mis votos", ft.Icons.BOOKMARKS_OUTLINED, ft.Icons.BOOKMARKS),
                    ("Yo", ft.Icons.PERSON_OUTLINE, ft.Icons.PERSON)]
SECCIONES = [("Para ti", ft.Icons.AUTO_AWESOME_OUTLINED, ft.Icons.AUTO_AWESOME),
             ("Sugerencias", ft.Icons.EXPLORE_OUTLINED, ft.Icons.EXPLORE),
             ("Buscar", ft.Icons.SEARCH, ft.Icons.SEARCH),
             ("Mi cine", ft.Icons.BOOKMARKS_OUTLINED, ft.Icons.BOOKMARKS),
             ("Yo", ft.Icons.PERSON_OUTLINE, ft.Icons.PERSON)]
TIPOS = [("peliculas", "Películas"), ("documentales", "Documentales"), ("series", "Series"),
         ("volver", "Volver a ver")]
VISTAS_MI_CINE = [("interesan", "Me interesan"), ("listas", "Mis listas"), ("diario", "Diario"),
                  ("retos", "Retos")]
CLASICOS = "clasicos"
DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
POR_TANDA = 12


def aplicar_tema(preferencia):
    global TEMA
    TEMA = preferencia if preferencia in PALETAS else "oscuro"
    C.clear()
    C.update(PALETAS[TEMA])


def poster_grande(url):
    """Las URL de TMDb llevan el tamaño dentro (/w185/): para las tarjetas, más grande."""
    if url and "/t/p/" in url:
        partes = url.split("/t/p/", 1)
        return partes[0] + "/t/p/w500/" + partes[1].split("/", 1)[-1]
    return url


def tema_material():
    oscuro = TEMA == "oscuro"
    esquema = ft.ColorScheme(
        primary=C["ACENTO"], on_primary=C["SOBRE_ACENTO"], secondary=C["ACENTO_TEXTO"],
        surface=C["FONDO"], on_surface=C["TEXTO"], on_surface_variant=C["GRIS"],
        surface_container=C["PANEL"], surface_container_high=C["PANEL_ALTO"],
        surface_container_highest=C["PANEL_ALTO"], outline_variant=C["LINEA"],
        secondary_container=C["TONO"], on_secondary_container=C["ACENTO_TEXTO"])
    return ft.Theme(
        font_family="Outfit", color_scheme=esquema, use_material3=True,
        scaffold_bgcolor=C["FONDO"], canvas_color=C["PANEL"], divider_color=C["LINEA"],
        splash_color="#1FFFAA1F", hint_color=C["GRIS"],
        text_theme=ft.TextTheme(title_large=ft.TextStyle(font_family="Outfit SemiBold"),
                                title_medium=ft.TextStyle(font_family="Outfit SemiBold"),
                                label_medium=ft.TextStyle(font_family="Outfit Medium")),
        navigation_bar_theme=ft.NavigationBarTheme(
            bgcolor=C["PANEL"], indicator_color=C["TONO"],
            label_text_style=ft.TextStyle(size=11, font_family="Outfit Medium",
                                          color=C["GRIS"])),
        scrollbar_theme=ft.ScrollbarTheme(thickness=0),
    )


def texto(valor, tamano=14, color=None, peso=None, **kw):
    familia = {"medio": "Outfit Medium", "semi": "Outfit SemiBold",
               "negrita": "Outfit Bold"}.get(peso)
    return ft.Text(valor, size=tamano, color=color or C["TEXTO"], font_family=familia, **kw)


def main(page: ft.Page):
    aplicar_tema(os.environ.get("KINORA_TEMA") or config.leer("tema_movil", "oscuro"))
    page.title = "Kinora"
    page.fonts = FUENTES
    page.bgcolor = C["FONDO"]
    page.theme_mode = ft.ThemeMode.DARK if TEMA == "oscuro" else ft.ThemeMode.LIGHT
    page.theme = page.dark_theme = tema_material()
    page.padding = 0
    # Los servicios de Flet (como abrir el navegador) se registran en la página al crearlos,
    # y eso solo pasa aquí, en el hilo de la página: creado luego en otro hilo no funciona
    lanzador = ft.UrlLauncher()
    if not os.environ.get("FLET_APP_STORAGE_DATA"):     # en el ordenador: tamaño de móvil
        try:
            page.window.width, page.window.height = 400, 860
        except Exception:
            pass

    estado = {"rec": None, "seccion": 0, "mas": [], "baraja": None, "tipo": "peliculas",
              "mi_cine": "interesan", "orden_interesan": "fecha", "cache": {}, "turno": 0,
              "filtros": {"gratis": False, "hoy": False, "joyas": False, "decada": None}}
    candado = threading.RLock()          # el recomendador no admite dos consultas a la vez

    def ajuste_del_movil(clave):
        """Cambiado aquí: que no lo pise la próxima copia del ordenador (movil_nube)."""
        try:
            import movil_nube
            movil_nube.apuntar_ajuste(clave)
        except Exception as error:
            print("ajuste del móvil:", repr(error))

    def en_hilo(funcion, *args):
        threading.Thread(target=funcion, args=args, daemon=True).start()

    def aviso(mensaje):
        page.show_dialog(ft.SnackBar(texto(mensaje, 14, C["FONDO"]),
                                     bgcolor=C["TEXTO"], duration=3500))

    # ---------- piezas ----------

    def poster(url, ancho, alto, radio=14):
        hueco = ft.Container(width=ancho, height=alto, bgcolor=C["HUECO"], border_radius=radio,
                             alignment=ft.Alignment(0, 0),
                             content=ft.Icon(ft.Icons.MOVIE_OUTLINED, color=C["GRIS"]))
        if not url:
            return hueco
        return ft.Image(src=url, width=ancho, height=alto, fit=ft.BoxFit.COVER,
                        border_radius=radio, error_content=hueco)

    def caja_nota(valor, propia=False, tamano=15):
        if valor is None:
            return ft.Container()
        fondo = C["ACENTO"] if propia or valor >= 8 else C["CAJA"]
        return ft.Container(
            texto(nota_corta(valor) if isinstance(valor, float) else str(valor), tamano,
                  C["SOBRE_ACENTO"] if fondo == C["ACENTO"] else C["SOBRE_CAJA"], "semi"),
            padding=ft.Padding(9, 3, 9, 3), border_radius=8, bgcolor=fondo)

    def titulo_seccion(valor, pie=None):
        filas = [texto(valor, 20, peso="semi")]
        if pie:
            filas.append(texto(pie, 13, C["GRIS"]))
        return ft.Container(ft.Column(filas, spacing=2), padding=ft.Padding(4, 14, 4, 4))

    def panel(contenido, relleno=16):
        return ft.Container(contenido, bgcolor=C["PANEL"], border_radius=20,
                            border=ft.Border.all(1, C["LINEA"]), padding=relleno)

    def tarjeta_grande(r, motivo=None, volver=False):
        """Para ti: póster grande a la izquierda, título, por qué y dónde verla.
        volver: en «Volver a ver», con tu nota y el botón «Retirar»."""
        rec = estado["rec"]
        razones = [motivo] if motivo else (r.get("razones") or [])
        donde = []
        try:
            donde = rec.en_mis_plataformas(r["id"]) or rec.gratis_en(r["id"])[0]
        except Exception:
            pass
        directores = r.get("directores") or []
        if isinstance(directores, str):
            directores = [directores]
        filas = [texto(r["titulo"], 18, peso="semi", max_lines=2,
                       overflow=ft.TextOverflow.ELLIPSIS),
                 texto(" · ".join(str(x) for x in (r.get("anio"),
                       ", ".join(directores)[:40] or None) if x), 13, C["GRIS"])]
        if razones:
            filas.append(texto(razones[0], 13, C["TEXTO"], max_lines=5 if volver else 3,
                               overflow=ft.TextOverflow.ELLIPSIS))
        pie = []
        if volver and r.get("tu_nota") is not None:
            pie.append(caja_nota(r["tu_nota"], propia=True, tamano=13))
        elif r.get("nota_fa"):
            pie.append(caja_nota(round(r["nota_fa"], 1), tamano=13))
        if donde:
            pie.append(ft.Container(texto("En " + donde[0], 12, C["ACENTO_TEXTO"], "medio"),
                                    padding=ft.Padding(8, 3, 8, 3), border_radius=8,
                                    bgcolor=C["TONO"]))
        caja = ft.Container(
            bgcolor=C["PANEL"], border_radius=22, border=ft.Border.all(1, C["LINEA"]),
            padding=10, on_click=lambda e, r=r: abrir_pelicula(r))
        if volver:
            def retirar(e, p=r["id"]):
                with candado:
                    rec.retirar_de_volver(p)
                ajuste_del_movil("volver_retiradas")
                if caja in lista.controls:
                    lista.controls.remove(caja)
                aviso("Retirada: no volverá a salir en «Volver a ver». La puedes devolver "
                      "desde abajo del todo.")
                page.update()
            pie.append(ft.Container(expand=True))
            pie.append(ft.TextButton("Retirar", icon=ft.Icons.CLOSE, on_click=retirar,
                                     style=ft.ButtonStyle(color=C["GRIS"])))
        if pie:
            filas.append(ft.Row(pie, spacing=8, wrap=not volver,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER))
        caja.content = ft.Row([poster(poster_grande(r.get("poster")), 120, 180, 16),
                               ft.Column(filas, spacing=6, expand=True,
                                         alignment=ft.MainAxisAlignment.CENTER)],
                              spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        return caja

    def mini(r, pie=None):
        """Póster con título debajo, para las filas deslizables."""
        return ft.Container(
            width=124, on_click=lambda e, r=r: abrir_pelicula(r),
            content=ft.Column([
                poster(poster_grande(r.get("poster")), 124, 186),
                texto(r.get("titulo") or "", 13, peso="medio", max_lines=2,
                      overflow=ft.TextOverflow.ELLIPSIS),
                texto(pie or str(r.get("anio") or ""), 11, C["GRIS"], max_lines=1,
                      overflow=ft.TextOverflow.ELLIPSIS)], spacing=4))

    def fila_deslizable(titulo, explicacion, pelis):
        if not pelis:
            return None
        return ft.Column([
            titulo_seccion(titulo, explicacion),
            ft.Row([mini(r, r.get("pie")) for r in pelis], spacing=12,
                   scroll=ft.ScrollMode.HIDDEN)], spacing=6)

    def chips(opciones, actual, al_elegir):
        """Fila deslizable de opciones, con la elegida en ámbar."""
        piezas = []
        for clave, nombre in opciones:
            elegida = clave == actual
            piezas.append(ft.Container(
                texto(nombre, 13, C["SOBRE_ACENTO"] if elegida else C["TEXTO"], "medio"),
                padding=ft.Padding(14, 8, 14, 8), border_radius=18,
                bgcolor=C["ACENTO"] if elegida else C["PANEL_ALTO"],
                on_click=None if elegida else (lambda e, c=clave: al_elegir(c))))
        return ft.Row(piezas, spacing=8, scroll=ft.ScrollMode.HIDDEN)

    def casilla(nombre, activa, al_pulsar, icono=None):
        """Un filtro que se enciende y se apaga (Gratis, Lo puedo ver hoy...)."""
        icono = ft.Icons.CHECK if activa else icono
        return ft.Container(
            ft.Row(([ft.Icon(icono, size=15, color=C["ACENTO_TEXTO"] if activa else C["GRIS"])]
                    if icono else []) + [texto(nombre, 13, C["ACENTO_TEXTO"] if activa
                                               else C["TEXTO"], "medio")],
                   spacing=5, tight=True),
            padding=ft.Padding(12, 6, 12, 6), border_radius=16,
            bgcolor=C["TONO"] if activa else None,
            border=ft.Border.all(1, C["ACENTO"] if activa else C["LINEA"]),
            on_click=al_pulsar)

    def etiqueta(nombre, al_pulsar, pie=None):
        """Un nombre que se puede tocar: persona, género, corriente, alma gemela..."""
        filas = [texto(nombre, 13, peso="medio", max_lines=1)]
        if pie:
            filas.append(texto(pie, 11, C["GRIS"], max_lines=1))
        return ft.Container(ft.Column(filas, spacing=0, tight=True),
                            padding=ft.Padding(12, 6, 12, 6), border_radius=14,
                            bgcolor=C["PANEL_ALTO"], on_click=al_pulsar)

    def nube_etiquetas(piezas):
        return ft.Row(piezas, wrap=True, spacing=8, run_spacing=8)

    def fila(r, derecha=None, pie=None):
        """Película en una línea: póster pequeño, título, año y director, y tu nota."""
        directores = r.get("directores") or ""
        if isinstance(directores, list):
            directores = ", ".join(directores)
        pie = pie or r.get("pie") or " · ".join(str(x) for x in (r.get("anio"), directores)
                                                if x)
        return ft.Container(
            padding=8, border_radius=16, bgcolor=C["PANEL"],
            on_click=(lambda e, r=r: abrir_pelicula(r)) if r.get("id") or r.get("tmdb_id")
            else None,
            content=ft.Row([poster(r.get("poster"), 52, 78, 10),
                            ft.Column([texto(r.get("titulo") or "", 15, peso="medio",
                                             max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                                       texto(pie, 12, C["GRIS"], max_lines=2,
                                             overflow=ft.TextOverflow.ELLIPSIS)],
                                      spacing=3, expand=True),
                            derecha if derecha is not None else
                            caja_nota(r.get("tu_nota"), propia=True)],
                           spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def explicacion(valor):
        return texto(valor, 14, C["GRIS"])

    def abrir_pelicula(r):
        """Su ficha: la de siempre si está en tu base de datos; si no, la de TMDb."""
        if r.get("id"):
            abrir_ficha(r["id"])
        elif r.get("tmdb_id"):
            abrir_ficha_tmdb(r["tmdb_id"])

    # ---------- la estructura: arriba la marca, en medio la lista, abajo las secciones ----------

    lista = ft.ListView(expand=True, spacing=12, padding=ft.Padding(16, 6, 16, 24))

    def al_desplazar(e):
        if estado["mas"] and e.extent_after is not None and e.extent_after < 1200:
            tanda, estado["mas"] = estado["mas"][:POR_TANDA], estado["mas"][POR_TANDA:]
            lista.controls.extend(estado["hacer"](x) for x in tanda)
            lista.update()
    lista.on_scroll = al_desplazar
    lista.scroll_interval = 150

    logotipo = ft.Image(src=f"marca/logotipo-{'oscuro' if TEMA == 'oscuro' else 'claro'}.png",
                        height=26, fit=ft.BoxFit.CONTAIN)
    sincronizando = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False,
                                    color=C["ACENTO"])
    cabecera = ft.Container(
        ft.Row([logotipo, ft.Container(expand=True), sincronizando], spacing=10),
        padding=ft.Padding(18, 14, 18, 6))

    # Aviso de versión nueva (arriba, bajo el logotipo)
    # Cómo va la sincronización con el ordenador (sobre todo al bajar la copia completa)
    texto_sync = texto("", 13, C["TEXTO"])
    barra_sync = ft.ProgressBar(value=None, color=C["ACENTO"], bgcolor=C["PANEL_ALTO"],
                                height=4, border_radius=2)
    progreso_sync = ft.Container(ft.Column([texto_sync, barra_sync], spacing=6),
                                 visible=False, bgcolor=C["PANEL"], border_radius=14,
                                 margin=ft.Margin(16, 0, 16, 6), padding=ft.Padding(14, 10, 14, 10))
    ultimo_sync = {"t": 0.0}

    def avisar_sync(mensaje, fraccion=None):
        """Lo que va diciendo movil_nube: «Bajando 45 de 120 MB...», con su barra."""
        import time as _t
        ahora = _t.monotonic()
        if fraccion is not None and 0 < fraccion < 1 and ahora - ultimo_sync["t"] < 0.4:
            return                       # sin saturar la pantalla de actualizaciones
        ultimo_sync["t"] = ahora
        texto_sync.value = mensaje
        barra_sync.value = fraccion if fraccion is not None and fraccion > 0 else None
        progreso_sync.visible = True
        try:
            page.update()
        except Exception:
            pass

    aviso_version = ft.Container(visible=False, bgcolor=C["PANEL"], border_radius=14,
                                 margin=ft.Margin(16, 0, 16, 6), padding=ft.Padding(14, 8, 8, 8))

    def mirar_actualizacion(forzar=False):
        """Una vez al día (o al pedirlo en Yo): si hay una Kinora más nueva en GitHub con
        su APK, un aviso con «Descargar». Android pide confirmar y, como va firmada con la
        misma clave, se instala encima sin perder nada."""
        def tarea():
            import actualizar
            try:
                info = actualizar.comprobar(forzar=forzar, sufijo=actualizar.SUFIJO_APK,
                                            clave="actualizacion_mirada_movil")
            except Exception as error:
                if forzar:
                    aviso(str(error))
                return
            if not info:
                if forzar:
                    aviso(f"Tienes la última versión (Kinora {config.VERSION}).")
                return
            megas = f" ({info['tamano'] / 1e6:.0f} MB)" if info.get("tamano") else ""
            aviso_version.content = ft.Row([
                ft.Icon(ft.Icons.SYSTEM_UPDATE, color=C["ACENTO"], size=20),
                texto(f"Kinora {info['version']} ya está disponible{megas}", 13, peso="semi",
                      expand=True),
                ft.FilledButton("Descargar", on_click=lambda e: page.run_task(
                    lanzador.launch_url, info["url"]))], spacing=10)
            aviso_version.visible = True
            page.update()
            if forzar:
                aviso("Toca «Descargar» arriba; al terminar, abre el archivo para instalarla.")
        en_hilo(tarea)

    hilo_seccion = threading.local()     # qué visita a una sección pinta este hilo

    def pintar(controles, mas=None, hacer=None):
        turno = getattr(hilo_seccion, "turno", None)
        if turno is not None and turno != estado["turno"]:
            return                       # te has ido a otra sección mientras se preparaba
        lista.controls = [c for c in controles if c is not None]
        estado["mas"], estado["hacer"] = list(mas or []), hacer
        page.update()

    def cargando(mensaje="Un momento..."):
        return ft.Container(ft.Row([ft.ProgressRing(width=18, height=18, stroke_width=2,
                                                    color=C["ACENTO"]),
                                    texto(mensaje, 14, C["GRIS"])], spacing=12),
                            padding=ft.Padding(4, 30, 4, 30), data="cargando")

    def cambiar_seccion(e):
        # Se guarda tal como está (con lo que hayas bajado): al volver, sale al momento
        if not modo_sin_fa() and estado["rec"] is not None and not any(
                getattr(c, "data", None) == "cargando" for c in lista.controls):
            estado["cache"][estado["seccion"]] = (list(lista.controls), list(estado["mas"]),
                                                  estado.get("hacer"))
        estado["seccion"] = e.control.selected_index
        mostrar()

    barra = ft.NavigationBar(
        selected_index=0, on_change=cambiar_seccion, bgcolor=C["PANEL"],
        indicator_color=C["TONO"],
        destinations=[ft.NavigationBarDestination(
            icon=i, selected_icon=s, label=n) for n, i, s in SECCIONES])

    def mostrar():
        if modo_sin_fa():
            [para_ti_sf, votar_sf, buscar, mis_votos_sf, yo_sf][estado["seccion"]]()
            return
        if estado["rec"] is None:
            if motor_autonomo():
                pantalla_espera()
            else:
                pantalla_sin_datos()
            return
        i = estado["seccion"]
        estado["turno"] += 1
        guardado = estado["cache"].pop(i, None)
        if guardado:
            lista.controls, estado["mas"], estado["hacer"] = guardado
            page.update()
            return
        # La sección se prepara en segundo plano: la barra responde al momento
        lista.controls = [cargando()]
        estado["mas"] = []
        page.update()
        turno = estado["turno"]

        def tarea():
            hilo_seccion.turno = turno
            try:
                [para_ti, sugerencias_, buscar, mi_cine, yo][i]()
            except Exception as error:
                print("sección", i, repr(error))
        en_hilo(tarea)

    # ---------- Para ti ----------

    def opciones_actuales():
        op = opciones_vacias()
        if estado["tipo"] in ("documentales", "series"):
            op[estado["tipo"]] = True
        f = estado["filtros"]
        op["joyas"], op["gratis"], op["hoy"] = f["joyas"], f["gratis"], f["hoy"]
        if f["decada"] == CLASICOS:
            op["antes_de"] = 1970
        elif f["decada"]:
            op["decada"] = f["decada"]
        return op

    def elegir_tipo(tipo):
        estado["tipo"] = tipo
        para_ti()

    def cambiar_filtro(clave, valor=None):
        f = estado["filtros"]
        f[clave] = (not f[clave]) if valor is None else valor
        if clave == "gratis" and f["gratis"]:
            f["hoy"] = False
        if clave == "hoy" and f["hoy"]:
            f["gratis"] = False
        para_ti()

    def elegir_decada():
        rec = estado["rec"]
        with candado:
            decadas = [d for d in rec.decadas() if d]
        actual = estado["filtros"]["decada"]

        def elegir(valor):
            page.pop_dialog()
            cambiar_filtro("decada", valor)
        opciones = [(None, "Todas"), (CLASICOS, "Clásicos (antes de 1970)")] + [
            (d, f"Años {d}") for d in reversed(decadas)]
        page.show_dialog(ft.AlertDialog(
            title=texto("Década", 17, peso="semi"),
            content=ft.Column([ft.ListTile(
                title=texto(n, 15, C["ACENTO_TEXTO"] if v == actual else None),
                on_click=lambda e, v=v: elegir(v)) for v, n in opciones],
                tight=True, scroll=ft.ScrollMode.AUTO, height=420)))

    def barra_filtros():
        f = estado["filtros"]
        decada = f["decada"]
        nombre_decada = ("Clásicos" if decada == CLASICOS else
                         f"Años {decada}" if decada else "Década")
        piezas = [casilla("Gratis", f["gratis"], lambda e: cambiar_filtro("gratis"))]
        try:
            import donde_ver
            if donde_ver.configuradas():
                piezas.append(casilla("Lo puedo ver hoy", f["hoy"],
                                      lambda e: cambiar_filtro("hoy")))
        except Exception:
            pass
        if estado["tipo"] != "volver":
            piezas.append(casilla("Joyas poco conocidas", f["joyas"],
                                  lambda e: cambiar_filtro("joyas")))
            piezas.append(casilla(nombre_decada, bool(decada), lambda e: elegir_decada(),
                                  ft.Icons.EXPAND_MORE))
        return ft.Row(piezas, spacing=8, scroll=ft.ScrollMode.HIDDEN)

    def para_ti():
        rec = estado["rec"]
        cabeza = [titulo_seccion("Para ti", "Lo que mejor encaja contigo, con el porqué"),
                  chips(TIPOS, estado["tipo"], elegir_tipo), barra_filtros()]
        if estado["tipo"] == "volver":
            return volver_(cabeza)
        pintar(cabeza + [cargando()])
        with candado:
            recos = rec.recomendar(opciones_actuales(), cuantas=300)
        if not recos and motor_autonomo() and not any(
                estado["filtros"][k] for k in ("joyas", "gratis", "hoy", "decada")):
            # Recién empezado sin ordenador: aún llegan películas candidatas
            import motor_movil
            cabeza.append(explicacion(
                "Ya tengo tus votos y estoy reuniendo películas para proponerte (de TMDb, "
                "de las corrientes de cine y de las fichas de lo que has visto). Vuelve en "
                "un rato. Ahora mismo: " + texto_motor(motor_movil.situacion())))
        elif not recos:
            cabeza.append(explicacion("Con estos filtros no me queda nada que proponerte. "
                                      "Prueba a quitar alguno."))
        pintar(cabeza + [tarjeta_grande(r) for r in recos[:POR_TANDA]],
               recos[POR_TANDA:], tarjeta_grande)

    def volver_(cabeza):
        """Volver a ver: arriba una segunda oportunidad destacada; debajo, reencuentros con
        segundas oportunidades intercaladas, distintos en cada visita."""
        rec = estado["rec"]
        pintar(cabeza + [cargando()])
        with candado:
            v = rec.volver_a_ver()
        f = estado["filtros"]
        if f["gratis"] or f["hoy"]:
            vale = rec.es_gratis if f["gratis"] else rec.puedo_ver
            v["lista"] = [x for x in v["lista"] if vale(x["id"])]
            if v["destacada"] and not vale(v["destacada"]["id"]):
                v["destacada"] = None
        hacer = lambda x: tarjeta_grande(x, x.get("motivo"), volver=True)
        piezas = list(cabeza)
        d = v["destacada"]
        if d:
            piezas += [titulo_seccion("Esta no la disfrutaste demasiado...",
                                      "Una segunda oportunidad"),
                       hacer(d), titulo_seccion("Más para volver a ver",
                                                "Cambian cada vez que entras")]
        if not d and not v["lista"]:
            piezas.append(explicacion("Aún no hay nada que proponerte volver a ver."))
        resto = list(v["lista"])
        if v.get("retiradas"):
            # El enlace a las retiradas va al final de todo (tras la última tanda)
            resto.append({"_retiradas": v["retiradas"]})
        pintar(piezas + [hacer(x) for x in resto[:POR_TANDA] if "_retiradas" not in x] +
               [boton_retiradas(x["_retiradas"]) for x in resto[:POR_TANDA]
                if "_retiradas" in x], resto[POR_TANDA:],
               lambda x: boton_retiradas(x["_retiradas"]) if "_retiradas" in x else hacer(x))

    def boton_retiradas(n):
        return ft.TextButton(f"Ver las que retiraste ({n})", icon=ft.Icons.RESTORE,
                             style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                             on_click=lambda e: abrir_retiradas())

    def abrir_retiradas():
        rec = estado["rec"]
        cuerpo = ft.ListView(expand=True, spacing=10, padding=ft.Padding(16, 6, 16, 30))

        def pintar_retiradas():
            with candado:
                retiradas = rec.volver_retiradas()
            cuerpo.controls = [explicacion("Estas no saldrán en «Volver a ver». Toca "
                                           "«Devolver» para que vuelvan a proponerse.")] + [
                fila(r, ft.TextButton("Devolver", style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                                      on_click=lambda e, p=r["id"]: devolver(p)))
                for r in retiradas] + ([] if retiradas else
                                       [explicacion("No has retirado ninguna.")])
            page.update()

        def devolver(pid):
            with candado:
                rec.devolver_a_volver(pid)
            ajuste_del_movil("volver_retiradas")
            aviso("Devuelta a «Volver a ver».")
            pintar_retiradas()
        vista_detalle("/retiradas", "Retiradas de Volver a ver", cuerpo)
        pintar_retiradas()

    # ---------- Sugerencias ----------

    def fila_hoy(l):
        spans = [ft.TextSpan(l["antes"])] if l.get("antes") else []
        if l.get("titulo"):
            spans.append(ft.TextSpan(l["titulo"], style=ft.TextStyle(
                color=C["ACENTO_TEXTO"], font_family="Outfit SemiBold")))
        if l.get("despues"):
            spans.append(ft.TextSpan(l["despues"]))
        iconos = {"amigos": ft.Icons.GROUP_OUTLINED, "sube": ft.Icons.TRENDING_UP,
                  "llega": ft.Icons.LIVE_TV_OUTLINED, "reencuentro": ft.Icons.REPLAY,
                  "reto": ft.Icons.FLAG_OUTLINED, "propuesta": ft.Icons.AUTO_AWESOME_OUTLINED,
                  "racha": ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                  "desacuerdo": ft.Icons.THUMBS_UP_DOWN_OUTLINED,
                  "coincide": ft.Icons.HANDSHAKE_OUTLINED}
        pid = l.get("pid")
        return ft.Container(
            padding=ft.Padding(4, 8, 4, 8),
            on_click=(lambda e, p=pid: abrir_ficha(p)) if pid else
                     (lambda e: abrir_muro()) if l.get("tipo") == "racha" else None,
            content=ft.Row([
                ft.Container(ft.Icon(iconos.get(l.get("tipo"), ft.Icons.STAR_OUTLINE),
                                     color=C["ACENTO_TEXTO"], size=18),
                             width=34, height=34, border_radius=17, bgcolor=C["TONO"],
                             alignment=ft.Alignment(0, 0)),
                ft.Text(spans=spans, size=14, color=C["TEXTO"], expand=True)],
                spacing=12, vertical_alignment=ft.CrossAxisAlignment.START))

    def bloque_hoy(rec):
        import hoy
        try:
            with candado:
                lineas = hoy.lineas(rec)
        except Exception as error:
            print("hoy:", repr(error))
            lineas = []
        hay_amigos = hay_muro()
        if not lineas and not hay_amigos:
            return None
        d = date.today()
        filas = [ft.Row([texto("Hoy en Kinora", 17, peso="semi"),
                         texto(f"{DIAS_SEMANA[d.weekday()]}, "
                               f"{fecha_larga(d.isoformat())[:-8]}", 12, C["GRIS"])],
                        spacing=10, vertical_alignment=ft.CrossAxisAlignment.END)]
        filas += [fila_hoy(l) for l in lineas]
        if hay_amigos:
            filas.append(ft.TextButton(
                "Actividad de tus amigos", icon=ft.Icons.GROUP_OUTLINED,
                style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]), on_click=lambda e: abrir_muro()))
        return panel(ft.Column(filas, spacing=2), 16)

    def sugerencias_():
        rec = estado["rec"]
        pintar([titulo_seccion("Sugerencias", "Cambian cada día"), cargando()])
        import sugerencias
        piezas = [titulo_seccion("Sugerencias", "Cambian cada día"), bloque_hoy(rec)]
        with candado:
            baraja = sugerencias.Baraja(rec)
            op = opciones_vacias()
            op["gratis"] = True
            try:
                gratis = rec.recomendar(op, cuantas=14)
            except Exception:
                gratis = []
            try:
                import amigos
                de_amigos = [dict(rec._fila(p), pie=" · ".join(q[:2]))
                             for p, _, q in amigos.les_gusta(rec, 14)]
            except Exception:
                de_amigos = []
            piezas.append(bloque_maratones())
            piezas.append(bloque_corrientes())
            piezas.append(fila_deslizable("Gratis y para ti", "Sin pagar: RTVE Play, "
                                          "3Cat, Plex...", gratis))
            piezas.append(fila_deslizable("Lo que más gusta a tus amigos",
                                          "Sus 8, 9 y 10 que no has visto", de_amigos))
            baraja.apartar(r["id"] for r in gratis + de_amigos)
            tanda = baraja.tanda(8)
        for e in tanda:
            piezas.append(fila_deslizable(e["titulo"], e.get("explicacion"), e["peliculas"]))
        piezas.append(ft.Row([
            ft.OutlinedButton("Tus almas gemelas", icon=ft.Icons.FAVORITE_BORDER,
                              on_click=lambda e: abrir_almas()),
            ft.OutlinedButton("Otras sugerencias", icon=ft.Icons.REFRESH,
                              on_click=lambda e: sugerencias_())], wrap=True, spacing=10))
        if estado["seccion"] == 1:
            pintar(piezas)

    def tarjeta_maraton(m):
        vistas, n = m["vistas"], len(m["peliculas"])
        progreso = ("Completada" if vistas == n else f"Llevas {vistas} de {n}" if vistas
                    else f"{n} películas sin ver")
        return ft.Container(
            width=286, bgcolor=C["PANEL"], border_radius=20, border=ft.Border.all(1, C["LINEA"]),
            padding=12, on_click=lambda e, i=m["id"]: abrir_maraton(i),
            content=ft.Column([
                texto(m["nombre"], 15, C["ACENTO_TEXTO"], "semi", max_lines=1,
                      overflow=ft.TextOverflow.ELLIPSIS),
                texto(m.get("porque") or "", 12, C["GRIS"], max_lines=2, height=32,
                      overflow=ft.TextOverflow.ELLIPSIS),
                ft.Row([ft.Container(poster(f.get("poster"), 48, 72, 8),
                                     opacity=0.4 if f["vista"] else 1)
                        for f in m["peliculas"]], spacing=6),
                texto(progreso, 12, C["GRIS"])], spacing=8))

    def bloque_maratones():
        import universos
        try:
            maratones = universos.maratones_para_ti(estado["rec"], 6)
        except Exception as error:
            print("maratones:", repr(error))
            return None
        if not maratones:
            return None
        return ft.Column([titulo_seccion("Maratones para ti",
                                         "Cinco películas sin ver para ir viendo seguidas"),
                          ft.Row([tarjeta_maraton(m) for m in maratones], spacing=12,
                                 scroll=ft.ScrollMode.HIDDEN)], spacing=6)

    def bloque_corrientes():
        import universos
        try:
            corrientes = universos.corrientes_para_ti(estado["rec"], 12)
        except Exception as error:
            print("corrientes:", repr(error))
            return None
        if not corrientes:
            return None
        return ft.Column([
            titulo_seccion("Corrientes para ti", "Géneros, temas y movimientos que te van"),
            ft.Row([etiqueta(c["nombre"], lambda e, i=c["id"], n=c["nombre"]:
                             abrir_etiqueta(i, n), f"Te faltan {c['faltan']}"
                             if c.get("faltan") else None) for c in corrientes],
                   spacing=8, scroll=ft.ScrollMode.HIDDEN)], spacing=6)

    # ---------- Buscar ----------

    campo = ft.TextField(hint_text="Título, director o actor", prefix_icon=ft.Icons.SEARCH,
                         filled=True, bgcolor=C["PANEL"], text_size=15,
                         border=ft.OutlineInputBorder(border_radius=16,
                                                      side=ft.BorderSide(1, C["LINEA"])))
    resultados = ft.Column(spacing=10)

    def fila_resultado(r):
        return ft.Container(
            padding=8, border_radius=16, bgcolor=C["PANEL"],
            on_click=lambda e, p=r["id"]: abrir_ficha(p),
            content=ft.Row([poster(r.get("poster"), 52, 78, 10),
                            ft.Column([texto(r["titulo"], 15, peso="medio", max_lines=2),
                                       texto(" · ".join(str(x) for x in (
                                           r.get("anio"), r.get("directores")) if x), 12,
                                           C["GRIS"], max_lines=1)], spacing=3, expand=True),
                            caja_nota(r.get("tu_nota"), propia=True)],
                           spacing=12))

    def al_buscar(e=None):
        valor = (campo.value or "").strip()
        if len(valor) < 2:
            resultados.controls = []
        elif modo_sin_fa():
            if e is not None and getattr(e, "name", "") == "submit" or e == "tmdb":
                buscar_tmdb(valor, [])
                return
            resultados.controls = [texto("Pulsa Intro para buscar en TMDb.", 14, C["GRIS"])]
        elif not estado["rec"]:
            resultados.controls = [texto("Primero conecta tu Google Drive (en Yo) para traer "
                                         "tus datos del ordenador.", 14, C["GRIS"])]
        else:
            with candado:
                encontradas = estado["rec"].buscar(valor, 40)
                filas = [estado["rec"]._fila(x["id"] if isinstance(x, dict) else x)
                         for x in encontradas]
                try:
                    personas = estado["rec"].buscar_personas(valor, 8)
                except Exception:
                    personas = []
            controles = []
            if personas:
                controles.append(nube_etiquetas([
                    etiqueta(x["nombre"], lambda e, i=x["id"]: abrir_persona(i),
                             f"{x['rol']} · {x['peliculas']} películas") for x in personas]))
            controles += [fila_resultado(r) for r in filas]
            if not controles:
                controles.append(texto("No la encuentro en tu base de datos.", 14, C["GRIS"]))
            controles.append(ft.Row([ft.OutlinedButton(
                "Buscar también en TMDb", icon=ft.Icons.TRAVEL_EXPLORE,
                on_click=lambda e, v=valor, c=list(controles): buscar_tmdb(v, c))]))
            resultados.controls = controles
        page.update()

    def buscar_tmdb(valor, antes):
        """Personas y películas de TMDb (también las que aún no están en tu base de datos)."""
        import al_momento
        resultados.controls = [c for c in antes if not isinstance(c, ft.Row) or
                               not any(isinstance(x, ft.OutlinedButton) for x in c.controls)]
        resultados.controls.append(cargando("Buscando en TMDb..."))
        page.update()
        try:
            r = al_momento.buscar_tmdb(valor)
        except Exception as error:
            print("buscar en TMDb:", repr(error))
            r = None
        resultados.controls.pop()
        if r is None:
            resultados.controls.append(explicacion("No he podido buscar en TMDb. Comprueba "
                                                   "la conexión."))
        else:
            resultados.controls.append(titulo_seccion("En TMDb"))
            if r["personas"] and estado["rec"]:
                resultados.controls.append(nube_etiquetas([
                    etiqueta(x["nombre"], lambda e, i=x["id"]: abrir_persona(i),
                             ", ".join(x.get("conocida_por") or [])[:40] or x.get("rol"))
                    for x in r["personas"][:10]]))
            for x in r["peliculas"]:
                fila_t = dict(x, id=x.get("id") if estado["rec"] else None,
                              poster=f"https://image.tmdb.org/t/p/w185{x['poster']}"
                              if x.get("poster") else None,
                              pie=" · ".join(str(y) for y in (x.get("anio"), f"{x['votos']} votos en TMDb") if y))
                resultados.controls.append(fila(fila_t, ft.Container()))
            if not r["personas"] and not r["peliculas"]:
                resultados.controls.append(explicacion("TMDb tampoco encuentra nada con eso."))
        page.update()
    campo.on_submit = al_buscar
    campo.on_change = lambda e: al_buscar() if len(e.control.value or "") >= 3 else None

    def buscar():
        pintar([titulo_seccion("Buscar"), campo, resultados])

    # ---------- Mi cine: Me interesan, listas, diario y retos ----------

    def mi_cine():
        cabeza = [titulo_seccion("Mi cine"),
                  chips(VISTAS_MI_CINE, estado["mi_cine"], elegir_mi_cine)]
        {"interesan": me_interesan_, "listas": mis_listas, "diario": diario_,
         "retos": retos_}[estado["mi_cine"]](cabeza)

    def elegir_mi_cine(vista):
        estado["mi_cine"] = vista
        mi_cine()

    def me_interesan_(cabeza):
        rec = estado["rec"]
        orden = estado["orden_interesan"]
        with candado:
            pelis = rec.me_interesan(orden)
        if not pelis:
            pintar(cabeza + [explicacion(
                "Aún está vacía. Toca «Me interesa» en cualquier ficha y la película vendrá "
                "aquí. Al votarla, sale de la lista sola.")])
            return

        def cambiar(nuevo):
            estado["orden_interesan"] = nuevo
            mi_cine()
        cabeza.append(texto(f"{len(pelis)} películas que quieres ver pronto"
                            if len(pelis) != 1 else "1 película que quieres ver pronto",
                            13, C["GRIS"]))
        cabeza.append(chips([("fecha", "Las últimas que añadí"),
                             ("gustos", "Las que más me van a gustar")], orden, cambiar))

        def hacer(r):
            partes = [f"Añadida el {fecha_larga(r['añadida'])}" if r.get("añadida") else None]
            partes += (r.get("razones") or [])[:1]
            return tarjeta_grande(r, " · ".join(x for x in partes if x))
        pintar(cabeza + [hacer(r) for r in pelis[:POR_TANDA]], pelis[POR_TANDA:], hacer)

    def mis_listas(cabeza):
        import listas
        rec = estado["rec"]
        todas = listas.todas()
        piezas = list(cabeza)
        piezas.append(explicacion("Tus listas: «Para ver con mis padres», «Lo mejor del "
                                  "giallo»..."))
        piezas.append(ft.Row([ft.FilledButton("Nueva lista", icon=ft.Icons.ADD,
                                              on_click=lambda e: nueva_lista())]))
        for l in todas:
            vistas, total, media = listas.progreso(l, rec.votos)
            pie = (f"{total} películas" if total != 1 else "1 película")
            if vistas:
                pie += f" · has visto {vistas}"
            portada = next((rec.poster(p) for p in l["ids"] if rec.poster(p)), None)
            piezas.append(ft.Container(
                padding=8, border_radius=16, bgcolor=C["PANEL"],
                on_click=lambda e, i=l["id"]: abrir_lista(i),
                content=ft.Row([poster(portada, 52, 78, 10),
                                ft.Column([texto(l["nombre"], 15, peso="medio"),
                                           texto(pie, 12, C["GRIS"])], spacing=3,
                                          expand=True),
                                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=C["GRIS"])],
                               spacing=12)))
        pintar(piezas)

    def nueva_lista(al_crear=None):
        import listas
        nombre = ft.TextField(hint_text="Nombre de la lista", autofocus=True, text_size=15)

        def crear(e=None):
            if not (nombre.value or "").strip():
                return
            lid = listas.crear(nombre.value.strip())
            page.pop_dialog()
            if al_crear:
                al_crear(lid)
            else:
                mi_cine()
        nombre.on_submit = crear
        page.show_dialog(ft.AlertDialog(
            title=texto("Nueva lista", 17, peso="semi"), content=nombre,
            actions=[ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                     ft.FilledButton("Crear", on_click=crear)]))

    def abrir_lista(lid):
        import listas
        rec = estado["rec"]
        cuerpo = ft.ListView(expand=True, spacing=10, padding=ft.Padding(16, 6, 16, 30))

        def pintar_lista():
            l = listas.una(lid)
            if not l:
                cerrar_vista()
                return
            with candado:
                filas = [rec._fila(p) for p in l["ids"]]
            vistas, total, media = listas.progreso(l, rec.votos)
            resumen = f"{total} películas" if total != 1 else "1 película"
            if vistas:
                resumen += f" · has visto {vistas}"
                if media:
                    resumen += f" · tu media {nota_corta(round(media, 1))}"
            cuerpo.controls = [texto(resumen, 13, C["GRIS"])]
            if l.get("descripcion"):
                cuerpo.controls.append(explicacion(l["descripcion"]))
            if not filas:
                cuerpo.controls.append(explicacion("Vacía. En la ficha de una película, "
                                                   "«Añadir a una lista»."))
            for r in filas:
                derecha = ft.Row([caja_nota(r.get("tu_nota"), propia=True),
                                  ft.IconButton(ft.Icons.CLOSE, icon_color=C["GRIS"],
                                                icon_size=18, tooltip="Quitar de la lista",
                                                on_click=lambda e, p=r["id"]: quitar(p))],
                                 spacing=0, tight=True)
                cuerpo.controls.append(fila(r, derecha))
            cuerpo.controls.append(ft.TextButton(
                "Borrar la lista", icon=ft.Icons.DELETE_OUTLINE,
                style=ft.ButtonStyle(color=C["GRIS"]), on_click=lambda e: borrar()))
            page.update()

        def quitar(pid):
            listas.quitar(lid, pid)
            pintar_lista()

        def borrar():
            def si(e):
                page.pop_dialog()
                listas.borrar(lid)
                cerrar_vista()
                mi_cine()
            page.show_dialog(ft.AlertDialog(
                title=texto("¿Borrar la lista?", 17, peso="semi"),
                content=texto("Las películas no se tocan: solo desaparece la lista.", 14,
                              C["GRIS"]),
                actions=[ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                         ft.FilledButton("Borrar", on_click=si)]))
        l = listas.una(lid)
        vista_detalle(f"/lista/{lid}", l["nombre"] if l else "Lista", cuerpo)
        pintar_lista()

    def elegir_listas(pid):
        """Desde la ficha: casillas con tus listas (y crear una nueva)."""
        import listas
        ya = set(listas.listas_de(pid))
        todas = listas.todas()

        def cambiar(lid, si):
            (listas.anadir if si else listas.quitar)(lid, pid)
            estado["cache"].clear()

        def creada(lid):
            listas.anadir(lid, pid)
            aviso("Lista creada, con esta película dentro.")
        casillas = [ft.Checkbox(label=l["nombre"], value=l["id"] in ya,
                                on_change=lambda e, i=l["id"]: cambiar(i, bool(e.control.value)))
                    for l in todas]
        page.show_dialog(ft.AlertDialog(
            title=texto("Añadir a una lista", 17, peso="semi"),
            content=ft.Column(casillas or [texto("Aún no tienes listas.", 14, C["GRIS"])],
                              tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Nueva lista", icon=ft.Icons.ADD,
                                   on_click=lambda e: (page.pop_dialog(),
                                                       nueva_lista(creada))),
                     ft.FilledButton("Hecho", on_click=lambda e: page.pop_dialog())]))

    def retos_(cabeza):
        import retos
        rec = estado["rec"]
        piezas = list(cabeza)
        with candado:
            try:
                retos.comprobar(rec)
            except Exception:
                pass
            mios = retos.mis_retos(rec)
            guardados = retos.guardados()
            disponibles = retos.disponibles(rec)
            propuestas = {r["id"]: ([] if r["completado"] else
                                    [rec._fila(p) for p in
                                     retos.propuestas(rec, r["id"], guardados[r["id"]], 10)])
                          for r in mios}
        for r in mios:
            hecho = r["completado"]
            contenido = [texto(r["titulo"], 16, peso="semi"),
                         ft.ProgressBar(value=min(1, r["cuenta"] / max(1, r["objetivo"])),
                                        color=C["VERDE"] if hecho else C["ACENTO"],
                                        bgcolor=C["PANEL_ALTO"], height=6, border_radius=3),
                         texto("Completado" if hecho else f"{r['cuenta']} de {r['objetivo']}",
                               13, C["VERDE"] if hecho else C["GRIS"])]
            if r.get("detalle"):
                contenido.append(texto(r["detalle"], 13, C["GRIS"]))
            caja = panel(ft.Column(contenido, spacing=8))
            piezas.append(caja)
            if propuestas.get(r["id"]):
                piezas.append(fila_deslizable("Para avanzar", None, propuestas[r["id"]]))
            piezas.append(ft.TextButton("Abandonar el reto", style=ft.ButtonStyle(
                color=C["GRIS"]), on_click=lambda e, i=r["id"]: (
                    retos.abandonar(i), ajuste_del_movil(retos.CLAVE), mi_cine())))
        if not mios:
            piezas.append(explicacion("Aún no has aceptado ningún reto."))
        if disponibles:
            piezas.append(titulo_seccion("Retos que puedes aceptar"))

            def aceptar(rid, params):
                with candado:
                    retos.aceptar(rec, rid, params)
                ajuste_del_movil(retos.CLAVE)
                aviso("Reto aceptado. ¡A por él!")
                mi_cine()
            for rid, nombre, explica, params in disponibles:
                piezas.append(panel(ft.Column([
                    texto(nombre, 15, peso="semi"), texto(explica, 13, C["GRIS"]),
                    ft.FilledButton("Aceptar", icon=ft.Icons.FLAG,
                                    on_click=lambda e, i=rid, p=params: aceptar(i, p))],
                    spacing=6)))
        pintar(piezas)

    def diario_(cabeza_mi_cine):
        """Todo tu historial de votos (con el mes de cabecera, sin fin) o el resumen de un
        mes o un año, como en el Diario del ordenador."""
        import mi_diario
        rec = estado["rec"]
        modo = estado.setdefault("diario_modo", "todo")
        with candado:
            d = mi_diario.Diario(rec)
        cabeza = list(cabeza_mi_cine)

        def cambiar_modo(nuevo):
            estado["diario_modo"] = nuevo
            estado.pop("diario_periodo", None)
            mi_cine()
        cabeza.append(chips([("todo", "Todo"), ("mes", "Por meses"), ("anio", "Por años")],
                            modo, cambiar_modo))

        def hacer(e):
            if e[0] == "cabecera":
                return ft.Container(ft.Row([texto(e[1], 16, peso="semi"),
                                            texto(e[2], 12, C["GRIS"])], spacing=8,
                                           vertical_alignment=ft.CrossAxisAlignment.END),
                                    padding=ft.Padding(4, 12, 4, 0))
            fecha, pid, nota = e
            r = rec._fila(pid)
            return ft.Container(
                padding=8, border_radius=16, bgcolor=C["PANEL"],
                on_click=lambda ev, p=pid: abrir_ficha(p),
                content=ft.Row([poster(r.get("poster"), 46, 69, 10),
                                ft.Column([texto(r["titulo"], 15, peso="medio", max_lines=2),
                                           texto(" · ".join(x for x in (
                                               fecha_larga(fecha) if fecha else None,
                                               str(r.get("anio") or "") or None) if x), 12,
                                               C["GRIS"])], spacing=3, expand=True),
                                caja_nota(nota, propia=True)], spacing=12))

        if modo == "todo":
            entradas = list(d.entradas)
            sin_fecha = [(None, pid, n) for pid, (n, f) in rec.votos.items() if not f]
            total = len(entradas) + len(sin_fecha)
            if not total:
                pintar(cabeza + [explicacion("Aún no has votado ninguna película.")])
                return
            notas = [n for _, _, n in entradas + sin_fecha]
            datos = [("Votos", f"{total:,}".replace(",", ".")),
                     ("Tu media", nota_corta(round(sum(notas) / len(notas), 1)))]
            if entradas:
                datos.append(("Desde", entradas[-1][0][:4]))
            cabeza.append(panel(ft.Row([ft.Column([texto(str(v), 24, C["ACENTO_TEXTO"], "semi"),
                                                   texto(n, 12, C["GRIS"])], spacing=0)
                                        for n, v in datos], spacing=30)))
            # Con el mes de cabecera cada vez que cambia
            filas, mes = [], None
            for e in entradas:
                if e[0][:7] != mes:
                    mes = e[0][:7]
                    n = d.meses_con_votos.get(mes, 0)
                    filas.append(("cabecera",
                                  mi_diario.nombre_periodo(("mes", mes)).capitalize(),
                                  f"{n} voto{'s' if n != 1 else ''}"))
                filas.append(e)
            if sin_fecha:
                filas.append(("cabecera", "Sin fecha", f"{len(sin_fecha)} votos"))
                filas += sorted(sin_fecha, key=lambda e: -e[2])
            pintar(cabeza + [hacer(e) for e in filas[:30]], filas[30:], hacer)
            return

        # Por meses o por años: el resumen de uno, con todos los periodos para elegir
        periodos = d.con_votos(modo)
        if not periodos:
            pintar(cabeza + [explicacion("Aún no has votado ninguna película.")])
            return
        periodo = estado.get("diario_periodo") or periodos[0][0]
        if periodo[0] != modo:
            periodo = periodos[0][0]

        def elegir(valor):
            estado["diario_periodo"] = (modo, valor)
            mi_cine()
        cabeza.append(chips([(p[1], (mi_diario.nombre_periodo(p) if modo == "anio" else
                                     mi_diario.nombre_periodo(p).replace(" de ", " ")) +
                              f" · {n}") for p, n in periodos], periodo[1], elegir))
        with candado:
            res = d.resumen(periodo)
        if res.get("total"):
            datos = [("Películas", res.get("peliculas", 0)),
                     ("Tu media", nota_corta(round(res["media"], 1)))]
            if res.get("series"):
                datos.append(("Series", len(res["series"])))
            if res.get("documentales"):
                datos.append(("Documentales", len(res["documentales"])))
            filas_res = [texto(res["nombre"].capitalize(), 17, peso="semi")]
            if res.get("frase"):
                filas_res.append(texto(res["frase"], 13, C["GRIS"]))
            filas_res.append(ft.Row([ft.Column([texto(str(v), 24, C["ACENTO_TEXTO"], "semi"),
                                                texto(n, 12, C["GRIS"])], spacing=0)
                                     for n, v in datos], spacing=24, wrap=True))
            for clave, nombre in (("directores", "Directores"), ("generos", "Géneros"),
                                  ("corrientes", "Corrientes"), ("decadas", "Décadas"),
                                  ("paises", "Países")):
                if res.get(clave):
                    filas_res.append(texto(f"{nombre}: " + ", ".join(
                        f"{x} ({n})" for x, n in res[clave]), 13))
            cabeza.append(panel(ft.Column(filas_res, spacing=8)))
            if res.get("descubrimientos"):
                cabeza.append(fila_deslizable("Tus descubrimientos", "Joyas poco conocidas "
                                              "a las que diste 8 o más", [
                                                  dict(rec._fila(pid), pie=f"Le diste un {n}")
                                                  for _, pid, n in res["descubrimientos"][:15]]))
        entradas = sorted(res.get("entradas") or [], reverse=True)
        pintar(cabeza + [hacer(e) for e in entradas[:30]], entradas[30:], hacer)

    # ---------- Yo: nivel, título, sincronización, tema ----------

    def yo():
        rec = estado["rec"]
        controles = [titulo_seccion("Yo")]
        try:
            import nivel
            with candado:
                n = nivel.calcular(rec)
            controles.append(panel(ft.Column([
                texto(f"Nivel {n['nivel']} de {n['maximo']}", 13, C["GRIS"]),
                texto(n["titulo"], 20, C["ACENTO_TEXTO"], "semi"),
                texto(n["rango"] if isinstance(n["rango"], str) else str(n["rango"]), 14),
                ft.ProgressBar(value=n["nivel"] / n["maximo"], color=C["ACENTO"],
                               bgcolor=C["PANEL_ALTO"], height=6, border_radius=3),
                texto(f"{n['votos']:,} votos".replace(",", "."), 12, C["GRIS"])],
                spacing=6)))
        except Exception as error:
            print("nivel:", repr(error))
        try:
            controles.append(panel_motor())
        except Exception as error:
            print("panel motor:", repr(error))
        controles.append(panel_nube())
        try:
            controles.append(panel_jellyfin())
        except Exception as error:
            print("panel jellyfin:", repr(error))
        controles.append(panel_plataformas())
        controles.append(panel(ft.Column([
            texto("Aspecto", 16, peso="semi"),
            ft.SegmentedButton(
                selected=[TEMA], segments=[
                    ft.Segment(value="oscuro", label=ft.Text("Oscuro")),
                    ft.Segment(value="claro", label=ft.Text("Claro"))],
                on_change=cambiar_tema)], spacing=10)))
        controles.append(ft.TextButton("Buscar actualizaciones", icon=ft.Icons.SYSTEM_UPDATE,
                                       on_click=lambda e: mirar_actualizacion(True)))
        controles.append(texto("Kinora " + config.VERSION + " · Datos de películas: TMDB. "
                               "Dónde verla: JustWatch, a través de TMDB. No afiliado a "
                               "FilmAffinity.", 11, C["GRIS"]))
        pintar(controles)

    def panel_plataformas():
        import donde_ver
        elegidas = donde_ver.mis_plataformas()
        nota = texto("", 13, C["GRIS"])

        def contar():
            n = len(elegidas)
            nota.value = ("Marca las que tienes: el filtro «Lo puedo ver hoy» enseña solo lo "
                          "que está en ellas." if not n else
                          f"{n} marcada{'s' if n != 1 else ''}. En Para ti, «Lo puedo ver hoy» "
                          "enseña solo lo que está en ellas.")

        def cambiar(nombre, si):
            (elegidas.add if si else elegidas.discard)(nombre)
            donde_ver.guardar_mis_plataformas(elegidas)
            ajuste_del_movil(donde_ver.CLAVE_MIS)
            estado["cache"].clear()
            if estado["rec"]:
                with candado:
                    estado["rec"].recargar_plataformas()
            contar()
            page.update()
        contar()
        casillas = [ft.Container(width=150, content=ft.Checkbox(
            label=nombre, value=nombre in elegidas, label_style=ft.TextStyle(size=13),
            on_change=lambda e, n=nombre: cambiar(n, bool(e.control.value))))
            for nombre, _ in donde_ver.PLATAFORMAS]
        return panel(ft.Column([texto("Mis plataformas", 16, peso="semi"), nota,
                                ft.Row(casillas, wrap=True, spacing=0, run_spacing=0)],
                               spacing=8))

    def cambiar_tema(e):
        valor = list(e.control.selected)[0] if e.control.selected else "oscuro"
        config.guardar("tema_movil", valor)
        aviso("El tema nuevo se verá al volver a abrir Kinora.")

    # ---------- sincronización con el PC (Google Drive) ----------

    def panel_nube(dentro=False):
        estado_txt = texto("", 13, C["GRIS"])
        botones = ft.Row(spacing=10, wrap=True)
        try:
            import movil_nube
        except Exception as error:
            return panel(texto(f"Sincronización no disponible ({error}).", 13, C["GRIS"]))

        def pintar_nube():
            try:
                conectado = movil_nube.conectado()
            except Exception:
                conectado = False
            if conectado:
                try:
                    cuenta = movil_nube.cuenta()
                except Exception:
                    cuenta = None
                estado_txt.value = (f"Conectado a Google Drive{f' como {cuenta}' if cuenta else ''}"
                                    ". Tus votos y marcas viajan al ordenador, y él los pasa "
                                    "a FilmAffinity.")
                if motor_autonomo():
                    estado_txt.value = (
                        f"Conectado a Google Drive{f' como {cuenta}' if cuenta else ''}. "
                        "Este móvil no depende del ordenador: Drive guarda una copia de "
                        "seguridad de todo una vez al día y, si usas Kinora en otro equipo, "
                        "le pasa tus votos y marcas.")
                botones.controls = [ft.FilledButton("Sincronizar ahora", icon=ft.Icons.SYNC,
                                                    on_click=lambda e: sincronizar())]
            else:
                estado_txt.value = ("Conecta tu Google Drive para traer la copia que hace "
                                    "Kinora en tu ordenador.")
                botones.controls = [
                    ft.FilledButton("Conectar con Google", icon=ft.Icons.LOGIN,
                                    on_click=lambda e: conectar()),
                    ft.TextButton("Tengo un QR del ordenador", icon=ft.Icons.QR_CODE_2,
                                  on_click=lambda e: pedir_codigo())]
                estado_txt.value += (" O, en Kinora del ordenador, Copia en Google Drive > "
                                     "«Enlazar el móvil (QR)», y apunta la cámara al código.")
                if motor_autonomo():
                    estado_txt.value = ("Conecta tu Google Drive y guardo ahí una copia de "
                                        "seguridad de todo una vez al día: si cambias de móvil, "
                                        "la recuperas.")
                    botones.controls = botones.controls[:1]
                if dentro:
                    estado_txt.value = ("Otra forma: en Kinora del ordenador, Copia en Google "
                                        "Drive > «Enlazar el móvil (QR)», y apunta la cámara "
                                        "al código.")

        pintar_nube()
        estado["pintar_nube"] = pintar_nube
        if dentro:
            return ft.Column([estado_txt, botones], spacing=10)
        return panel(ft.Column([texto("Copia de seguridad en Google Drive" if motor_autonomo()
                                      else "Tu ordenador y el móvil", 16, peso="semi"),
                                estado_txt, botones], spacing=10))

    def enlazar(codigo):
        """Conecta con el permiso del QR del ordenador (plan B si Google no deja iniciar
        sesión en el móvil)."""
        import movil_nube
        aviso("Enlazando con tu ordenador...")

        def tarea():
            try:
                cuenta = movil_nube.enlazar(codigo)
                aviso(f"Enlazado{f' con {cuenta}' if cuenta else ''}. Traigo tus datos...")
                sincronizar()
            except Exception as error:
                aviso(str(error) or "No se ha podido enlazar.")
                mostrar()
        en_hilo(tarea)

    def pedir_codigo():
        """Si la cámara no abre Kinora sola: pegar aquí el enlace que da el QR."""
        caja = ft.TextField(hint_text="kinora://enlazar?c=...", multiline=True, max_lines=3,
                            text_size=13)

        def aceptar(e):
            page.pop_dialog()
            if (caja.value or "").strip():
                enlazar(caja.value)
        page.show_dialog(ft.AlertDialog(
            title=texto("Enlazar con el ordenador", 17, peso="semi"),
            content=ft.Column([texto("Lo normal es apuntar la cámara al QR y tocar el aviso: "
                                     "Kinora se abre y se enlaza solo. Si no, copia aquí el "
                                     "texto que lee la cámara.", 13, C["GRIS"]), caja],
                              tight=True, spacing=10),
            actions=[ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                     ft.FilledButton("Enlazar", on_click=aceptar)]))

    def ruta_enlace(ruta):
        """Kinora abierto desde el QR (kinora://enlazar?c=...): Flet lo entrega como ruta."""
        if ruta and "c=" in ruta:          # «/enlazar?c=...» o «/?c=...», según Flet
            enlazar(ruta)
            return True
        return False

    def conectar():
        import movil_nube
        aviso("Se abre el navegador: elige tu cuenta de Google y acepta.")

        def tarea():
            try:
                # En Flet 1.1, abrir el navegador es asíncrono: se encarga al bucle de la app
                movil_nube.conectar(
                    lambda url: page.run_task(lanzador.launch_url, url))
                aviso("Conectado. Traigo tus datos...")
                sincronizar()
            except Exception as error:
                aviso(str(error) or "No se ha podido conectar.")
        en_hilo(tarea)

    def sincronizar(al_terminar=None):
        import movil_nube
        if estado.get("sincronizando"):
            return
        estado["sincronizando"] = True
        sincronizando.visible = True
        page.update()

        def tarea():
            try:
                nueva = not config.RUTA_BD.exists() or movil_nube.hay_copia_nueva()
                if nueva:
                    # Baja la copia completa: mientras, sin recomendador (se reemplaza la base)
                    aviso("Bajando los datos de tu ordenador...")
                    with candado:
                        if estado["rec"]:
                            estado["rec"].cerrar()
                            estado["rec"] = None
                        resultado = movil_nube.sincronizar(avisar_sync)
                        avisar_sync("Preparando tus recomendaciones...")
                        cargar_recomendador()
                else:
                    # Solo intercambia votos y marcas: la app sigue usable, y el recomendador
                    # se recarga aparte solo si han llegado cambios de otros equipos
                    with candado:
                        resultado = movil_nube.sincronizar(avisar_sync)
                    if (resultado or {}).get("cambios"):
                        nuevo = Recomendador()
                        with candado:
                            viejo, estado["rec"] = estado["rec"], nuevo
                        if viejo:
                            viejo.cerrar()
                        precalentar(nuevo, 1)
                aviso((resultado or {}).get("texto") or "Sincronizado.")
            except Exception as error:
                aviso(str(error) or "No se ha podido sincronizar.")
                with candado:
                    if estado["rec"] is None and config.RUTA_BD.exists():
                        cargar_recomendador()
            finally:
                estado["sincronizando"] = False
                sincronizando.visible = False
                progreso_sync.visible = False
                estado["cache"].clear()
                mostrar()
        en_hilo(tarea)

    def pantalla_sin_datos():
        lista.controls = [
            ft.Container(height=30),
            ft.Image(src="marca/simbolo.png", height=72, fit=ft.BoxFit.CONTAIN),
            texto("Bienvenido a Kinora", 24, peso="semi", text_align=ft.TextAlign.CENTER),
            texto("Kinora aprende de tus votos de FilmAffinity y te recomienda qué ver, "
                  "con el porqué.", 14, C["GRIS"], text_align=ft.TextAlign.CENTER),
            panel_empezar_fa(),
            panel(ft.Column([
                texto("¿Ya usas Kinora en el ordenador?", 16, peso="semi"),
                texto("Trae aquí todo lo que tiene (votos, almas gemelas, amigos) con el "
                      "mismo Google Drive que en Kinora del ordenador (Ajustes > Copia en "
                      "Google Drive). Después el móvil sigue solo.", 13, C["GRIS"]),
                panel_nube(dentro=True)], spacing=10)),
            panel(ft.Column([
                texto("¿No usas Kinora en el ordenador?", 16, peso="semi"),
                texto("Empieza aquí, sin FilmAffinity: vota unas cuantas películas que hayas "
                      "visto y te recomiendo con los datos de TMDb.", 13, C["GRIS"]),
                ft.OutlinedButton("Empezar sin ordenador", icon=ft.Icons.ARROW_FORWARD,
                                  on_click=lambda e: entrar_sin_fa())], spacing=10))]
        page.update()

    # ---------- el móvil lee FilmAffinity por su cuenta (motor_movil.py) ----------

    def motor_autonomo():
        try:
            import motor_movil
            return motor_movil.autonomo()
        except Exception:
            return False

    def arrancar_motor():
        import motor_movil
        try:
            motor_movil.arrancar(datos_nuevos)
        except Exception as error:
            print("motor:", repr(error))
            aviso(str(error) or "No he podido empezar a leer FilmAffinity.")
            return
        vigilar_fondo()

    def vigilar_fondo():
        """Con la app cerrada, una notificación fija mantiene vivo el motor
        (fondo_movil.py); se pone al día cada 15 s con lo que está haciendo."""
        fondo = estado.get("fondo")
        if fondo is None or not fondo.disponible() or estado.get("vigilando_fondo"):
            return
        estado["vigilando_fondo"] = True

        def vigilar():
            import motor_movil
            while motor_autonomo():
                try:
                    fondo.situacion(motor_movil.situacion())
                except Exception as error:
                    print("fondo:", repr(error))
                time.sleep(15)
            fondo.apagar()
            estado["vigilando_fondo"] = False
        en_hilo(vigilar)

    def datos_nuevos():
        """El motor ha traído datos: la primera vez se carga el recomendador; después se
        recarga como mucho cada 10 minutos (y siempre al terminar una pasada), sin
        cortar lo que estés viendo. Si hay Drive, sube tus cambios y la copia del día."""
        ahora = time.time()
        if estado["rec"] is not None and ahora - estado.get("recargado", 0) < 600:
            return
        estado["recargado"] = ahora

        def tarea():
            try:
                if estado["rec"] is None:
                    with candado:
                        if hay_datos_del_ordenador():
                            cargar_recomendador()
                    if estado["rec"] is not None:
                        estado["cache"].clear()
                        aviso("Ya tengo tus primeras recomendaciones.")
                        mostrar()
                    return
                nuevo = Recomendador()
                with candado:
                    viejo, estado["rec"] = estado["rec"], nuevo
                if viejo:
                    viejo.cerrar()
                estado["cache"].clear()
                precalentar(nuevo, 1)
                import movil_nube
                if movil_nube.conectado():
                    with candado:
                        movil_nube.sincronizar()
            except Exception as error:
                print("datos nuevos:", repr(error))
        en_hilo(tarea)

    def texto_motor(s):
        """Una frase con lo que está haciendo el motor."""
        fase = s.get("fase")
        if fase == "freno":
            return (f"FilmAffinity ha pedido una pausa: sigo a las {s.get('libre') or 'pocas horas'}"
                    ". Es normal; así nunca nos bloquea.")
        if fase == "al_dia":
            siguiente = (s.get("siguiente") or "")[11:16]
            return "Todo al día." + (f" Próxima revisión a las {siguiente}." if siguiente else "")
        if fase == "fallo":
            return "Algo ha fallado; lo reintento en un rato."
        if fase == "parado" and not s.get("en_marcha"):
            return "En pausa. Sigo en cuanto abras Kinora."
        return s.get("paso") or "Empezando..."

    def cuentas_motor(s):
        def n(x):
            return f"{x:,}".replace(",", ".")
        partes = [f"{n(s.get('votos', 0))} votos tuyos"]
        if s.get("peliculas"):
            partes.append(f"{n(s['peliculas'])} películas")
        if s.get("fichas"):
            partes.append(f"{n(s['fichas'])} fichas")
        return " · ".join(partes)

    def panel_empezar_fa():
        caja = ft.TextField(hint_text="Enlace de tu perfil o tu número de usuario",
                            text_size=14, dense=True, keyboard_type=ft.KeyboardType.URL)

        def empezar(e=None):
            import motor_movil
            try:
                motor_movil.activar(caja.value or "")
            except ValueError as error:
                aviso(str(error))
                return
            arrancar_motor()
            mostrar()
        caja.on_submit = empezar
        return panel(ft.Column([
            texto("Con tu cuenta de FilmAffinity", 16, peso="semi"),
            texto("Pega el enlace de tu perfil (en FilmAffinity: tu nombre > Mis votaciones, "
                  "y copia la dirección) o tu número de usuario. Tus votos son públicos: no "
                  "hace falta contraseña. El móvil los lee por su cuenta, sin ordenador.",
                  13, C["GRIS"]),
            caja,
            ft.FilledButton("Empezar", icon=ft.Icons.ARROW_FORWARD, on_click=empezar)],
            spacing=10))

    def pantalla_espera():
        """Modo autónomo sin recomendaciones aún: lo que va leyendo el móvil."""
        import motor_movil
        paso = texto("", 14)
        cuentas = texto("", 13, C["GRIS"])
        marca = object()
        estado["espera"] = marca
        lista.controls = [
            ft.Container(height=30),
            ft.Image(src="marca/simbolo.png", height=64, fit=ft.BoxFit.CONTAIN),
            texto("Preparando tu Kinora", 22, peso="semi", text_align=ft.TextAlign.CENTER),
            panel(ft.Column([
                ft.ProgressBar(color=C["ACENTO"], bgcolor=C["PANEL_ALTO"], height=4,
                               border_radius=2),
                paso, cuentas], spacing=10)),
            explicacion("Leo tus votos de FilmAffinity a ritmo de persona, para que nunca nos "
                        "frene: los primeros llegan en unos minutos y con ellos salen tus "
                        "primeras recomendaciones. Lo demás (corrientes, fichas, pósters) "
                        "sigue poco a poco mientras usas Kinora."),
            ft.TextButton("Empezar de otra forma", icon=ft.Icons.ARROW_BACK,
                          on_click=lambda e: cancelar_autonomo())]
        if fa_disponible():
            lista.controls[4:4] = [panel(ft.Column([
                texto("Mejor aún: entra en FilmAffinity", 15, peso="semi"),
                texto("Así traigo también tus almas gemelas (las recomendaciones mejoran "
                      "mucho) y tus amigos, y tus votos del móvil llegan a FilmAffinity. La "
                      "contraseña la escribes tú en su página; Kinora no la ve.", 13,
                      C["GRIS"]),
                ft.FilledButton("Entrar en FilmAffinity", icon=ft.Icons.LOGIN,
                                on_click=lambda e: entrar_fa())], spacing=8))]

        def refrescar():
            while estado.get("espera") is marca and estado["rec"] is None:
                try:
                    s = motor_movil.situacion()
                    paso.value = texto_motor(s)
                    cuentas.value = cuentas_motor(s)
                    page.update()
                except Exception as error:
                    print("espera:", repr(error))
                time.sleep(3)
        page.update()
        en_hilo(refrescar)

    def fondo_activo():
        import fondo_movil
        fondo = estado.get("fondo")
        return bool(fondo and fondo.disponible() and fondo_movil.activado())

    def parte_fondo():
        """En Yo: seguir actualizando con la app cerrada (sí por defecto)."""
        import fondo_movil
        fondo = estado.get("fondo")
        if not fondo or not fondo.disponible():
            return []

        def cambiar(e):
            fondo_movil.activar(bool(e.control.value))
            ajuste_del_movil(fondo_movil.CLAVE)
            if e.control.value:
                vigilar_fondo()
                aviso("Kinora seguirá con la app cerrada: verás su notificación.")
            else:
                en_hilo(fondo.apagar)
                aviso("Ahora solo leeré FilmAffinity con Kinora abierto.")
        return [ft.Switch(label="Seguir actualizando con Kinora cerrado",
                          value=fondo_movil.activado(), on_change=cambiar,
                          active_color=C["ACENTO"], label_text_style=ft.TextStyle(size=13)),
                texto("Android lo exige con una notificación fija mientras trabaja. Cuando "
                      "todo está al día, el móvil duerme y casi no gasta batería.", 12,
                      C["GRIS"])]

    # ---------- tu sesión de FilmAffinity en el móvil (fa_movil.py) ----------

    def fa_disponible():
        if page.platform != ft.PagePlatform.ANDROID and not os.environ.get("KINORA_FA_WEB"):
            return False
        try:
            import fa_movil
            return fa_movil.disponible()
        except Exception:
            return False

    def pagina_oculta():
        """El WebView invisible con el que se leen almas y amigos y se vota (se crea la
        primera vez, al pie de la pantalla principal, de un píxel de alto)."""
        import fa_movil
        if estado.get("fa") is None:
            webview = fa_movil.crear_webview(expand=True)
            estado["columna_raiz"].controls.append(
                ft.Container(webview, height=1, opacity=0.01))
            page.update()
            time.sleep(2)                # que Android lo monte antes de usarlo
            estado["fa"] = fa_movil.Pagina(page, webview)
        return estado["fa"]

    def tarea_fa(funcion):
        """Las tareas con tu sesión van de una en una (un solo WebView)."""
        cerrojo = estado.setdefault("fa_cerrojo", threading.Lock())

        def tarea():
            with cerrojo:
                try:
                    funcion()
                except Exception as error:
                    print("FilmAffinity en el móvil:", repr(error))
        en_hilo(tarea)

    def mirar_sesion_fa():
        """Al abrir: si sigue tu sesión de FilmAffinity (Android la guarda), al día."""
        if not fa_disponible() or CAPTURAS:
            return

        def mirar():
            import fa_movil
            time.sleep(10)               # primero, que la app arranque tranquila
            if fa_movil.hay_sesion(pagina_oculta()):
                estado["fa_sesion"] = True
                con_sesion()
        tarea_fa(mirar)

    def entrar_fa():
        """La página de entrar de FilmAffinity, a pantalla completa: tú escribes tu
        usuario y contraseña (y pasas la verificación); en cuanto hay sesión, se cierra."""
        import fa_movil
        webview = fa_movil.crear_webview(expand=True)
        vista = vista_detalle("/fa-entrar", "Entrar en FilmAffinity", ft.Column([
            ft.Container(texto("Escribe tu usuario y contraseña de FilmAffinity. Kinora no "
                               "los ve: solo usa la sesión para leer tus almas gemelas y "
                               "tus amigos y poner tus votos.", 12, C["GRIS"]),
                         padding=ft.Padding(16, 4, 16, 8)),
            ft.Container(webview, expand=True)], spacing=0, expand=True))
        page.update()

        def esperar():
            time.sleep(1.5)
            pagina = fa_movil.Pagina(page, webview)
            try:
                pagina.cargar(fa_movil.URL_ENTRAR, 40)
            except Exception as error:
                print("entrar en FA:", repr(error))
            fin = time.time() + 15 * 60
            while time.time() < fin and vista in page.views:
                time.sleep(1.5)
                try:
                    if fa_movil.entrando(pagina):
                        break
                except Exception:
                    continue
            else:
                return                   # cerrada sin entrar
            estado["fa_sesion"] = True
            if vista in page.views:
                while page.views[-1] is not vista:
                    cerrar_vista()
                cerrar_vista()
            aviso("Has entrado en FilmAffinity. Traigo tus almas gemelas y tus amigos...")
            tarea_fa(con_sesion)
        en_hilo(esperar)

    def con_sesion():
        """Con tu sesión: almas gemelas (una vez a la semana), amigos (si toca) y los votos
        que tengas pendientes. Va en el hilo de tarea_fa."""
        import fa_movil
        pagina = pagina_oculta()
        estado["cache"].clear()
        if fa_movil.toca_leer_almas():
            nuevas = fa_movil.leer_almas(pagina)
            if nuevas is None:
                estado["fa_sesion"] = fa_movil.hay_sesion(pagina)
                if not estado["fa_sesion"]:
                    return
            elif nuevas:
                aviso(f"{nuevas} almas gemelas nuevas: traigo lo que más les gusta.")
                try:
                    import motor_movil
                    motor_movil.revisar_ahora()
                except Exception:
                    pass
        try:
            import amigos
            if amigos.toca_leer_lista(hay_sesion=True):
                time.sleep(fa_movil.PAUSA_ENTRE_VOTOS)
                r = fa_movil.leer_amigos(pagina)
                if r.get("sin_sesion"):
                    estado["fa_sesion"] = False
                    return
        except Exception as error:
            print("amigos en el móvil:", repr(error))
        pasar_votos_fa()

    def pasar_votos_fa():
        import fa_movil
        rec = estado["rec"]
        if rec is None:
            return
        hechos, fallos = fa_movil.pasar_votos(pagina_oculta(), rec, candado,
                                              avisar=lambda t: aviso(t))
        if fallos and fallos[0][1] == "sin sesión":
            estado["fa_sesion"] = False
            aviso("Tu sesión de FilmAffinity ha caducado: entra otra vez (Yo) para pasar "
                  "tus votos.")
        elif fallos:
            aviso(f"No he podido poner en FilmAffinity «{fallos[0][0]}» ({fallos[0][1]}).")
        elif hechos:
            aviso(f"Puesto en FilmAffinity ({hechos} voto{'s' if hechos != 1 else ''}).")
        if hechos:
            estado["cache"].clear()

    def enviar_votos_fa(espera=0):
        """Tras votar en el móvil: en unos segundos (por si cambias la nota), a FilmAffinity."""
        estado["voto_fa"] = marca = object()

        def tarea():
            time.sleep(espera)
            if estado.get("voto_fa") is marca:
                tarea_fa(pasar_votos_fa)
        en_hilo(tarea)

    def parte_sesion_fa():
        """En el panel de Yo: entrar en FilmAffinity o el estado de tu sesión."""
        if not fa_disponible():
            return []
        pendientes = 0
        if estado["rec"] is not None:
            try:
                with candado:
                    pendientes = len(estado["rec"].votos_pendientes_fa())
            except Exception:
                pass
        if estado.get("fa_sesion"):
            piezas = [ft.Divider(height=8, color=C["PANEL_ALTO"]),
                      texto("Has entrado en FilmAffinity", 14, peso="semi"),
                      texto("Tus votos del móvil se ponen allí solos, y tus almas gemelas y "
                            "amigos se leen de vez en cuando.", 12, C["GRIS"])]
            if pendientes:
                piezas.append(ft.OutlinedButton(
                    f"Pasar ahora {pendientes} voto{'s' if pendientes != 1 else ''}",
                    icon=ft.Icons.UPLOAD, on_click=lambda e: tarea_fa(pasar_votos_fa)))
            return piezas
        explicacion_ = ("Entra para encontrar almas gemelas nuevas, ver a tus amigos y que "
                        "tus votos del móvil lleguen a FilmAffinity. La contraseña la escribes "
                        "tú en su página; Kinora no la ve.")
        if pendientes:
            explicacion_ = (f"Tienes {pendientes} voto{'s' if pendientes != 1 else ''} del "
                            "móvil por poner en FilmAffinity. " + explicacion_)
        return [ft.Divider(height=8, color=C["PANEL_ALTO"]),
                texto("Tu cuenta de FilmAffinity", 14, peso="semi"),
                texto(explicacion_, 12, C["GRIS"]),
                ft.FilledButton("Entrar en FilmAffinity", icon=ft.Icons.LOGIN,
                                on_click=lambda e: entrar_fa())]

    def cancelar_autonomo():
        import motor_movil
        motor_movil.parar()
        config.guardar("modo", None)
        estado["espera"] = None
        mostrar()

    def panel_motor():
        """Yo: el móvil lee FilmAffinity por su cuenta (o la opción de que lo haga)."""
        import motor_movil
        if not motor_autonomo():
            if not config.mi_usuario():
                return ft.Container()

            def activar(e):
                motor_movil.activar(config.mi_usuario())
                arrancar_motor()
                aviso("Hecho: desde ahora este móvil se actualiza solo, sin el ordenador.")
                estado["cache"].clear()
                mostrar()
            return panel(ft.Column([
                texto("Sin depender del ordenador", 16, peso="semi"),
                texto("Que este móvil lea FilmAffinity por su cuenta: tus votos nuevos, lo "
                      "nuevo de tus almas gemelas, las corrientes y las fichas, al mismo ritmo "
                      "prudente que el ordenador. Google Drive pasa a ser solo la copia de "
                      "seguridad.", 13, C["GRIS"]),
                ft.FilledButton("Actualizar desde el móvil", icon=ft.Icons.PHONE_ANDROID,
                                on_click=activar)], spacing=10))
        s = motor_movil.situacion()
        linea = texto(texto_motor(s), 14)
        cuentas = texto(cuentas_motor(s), 13, C["GRIS"])

        def revisar(e):
            motor_movil.revisar_ahora()
            aviso("Reviso ahora tus votos.")
        caja = panel(ft.Column([
            texto("Este móvil se actualiza solo", 16, peso="semi"),
            linea, cuentas,
            texto(("Lee FilmAffinity a ritmo de persona, también con Kinora cerrado."
                   if fondo_activo() else
                   "Lee FilmAffinity mientras Kinora está abierto, a ritmo de persona."), 12,
                  C["GRIS"]),
            ft.Row([ft.OutlinedButton("Revisar ahora", icon=ft.Icons.REFRESH,
                                      on_click=revisar)], wrap=True)]
            + parte_fondo() + parte_sesion_fa(), spacing=8))
        estado["panel_motor"] = caja

        def refrescar():
            # Al día mientras se ve; termina cuando Yo se vuelve a construir
            while estado.get("panel_motor") is caja:
                time.sleep(3)
                if estado["seccion"] != len(SECCIONES) - 1 or caja not in lista.controls:
                    continue
                try:
                    s = motor_movil.situacion()
                    linea.value, cuentas.value = texto_motor(s), cuentas_motor(s)
                    page.update()
                except Exception as error:
                    print("panel motor:", repr(error))
        en_hilo(refrescar)
        return caja

    # ---------- sin FilmAffinity ni ordenador (sin_fa.py) ----------

    def modo_sin_fa():
        if estado["rec"] is not None or not config.RUTA_BD.exists():
            return False
        try:
            import sin_fa
            return sin_fa.activo()
        except Exception:
            return False

    def poner_secciones(secciones):
        barra.destinations = [ft.NavigationBarDestination(icon=i, selected_icon=sel, label=n)
                              for n, i, sel in secciones]

    def entrar_sin_fa():
        import sin_fa
        config.preparar_tablas()
        sin_fa.activar(True)
        poner_secciones(SECCIONES_SIN_FA)
        r = sin_fa.resumen()
        estado["seccion"] = barra.selected_index = 0 if r["listo"] else 1
        mostrar()

    def salir_sin_fa():
        import sin_fa
        sin_fa.activar(False)
        poner_secciones(SECCIONES)
        estado["seccion"] = barra.selected_index = 0
        mostrar()

    def votos_sin_fa(tmdb_id, al_votar=None, tamano=40):
        """Los votos del 1 al 10 (en dos filas) de una película, sin FilmAffinity."""
        import sin_fa
        actual = sin_fa.nota_de(tmdb_id)

        def votar(n):
            sin_fa.votar(tmdb_id, None if n == actual else n)
            if al_votar:
                al_votar()
        botones = []
        for n in range(1, 11):
            marcada = actual == n
            botones.append(ft.Container(
                texto(str(n), 15, C["SOBRE_ACENTO"] if marcada else C["TEXTO"], "semi"),
                width=tamano, height=tamano, border_radius=tamano / 2,
                alignment=ft.Alignment(0, 0),
                bgcolor=C["ACENTO"] if marcada else C["PANEL_ALTO"],
                on_click=lambda e, n=n: votar(n)))
        return ft.Column([ft.Row(botones[:5], spacing=6), ft.Row(botones[5:], spacing=6)],
                         spacing=6)

    def contador_sf():
        import sin_fa
        r = sin_fa.resumen()
        return (f"Llevas {r['votos']} votos." + (
            f" Con {r['faltan']} más ya te recomiendo." if not r["listo"] else
            " Ya puedo recomendarte; cuantas más votes, mejor."))

    def votar_sf(pagina=0):
        import sin_fa
        cuenta = texto(contador_sf(), 14, peso="medio")
        cabeza = [titulo_seccion("Cuéntame qué has visto",
                                 "Vota del 1 al 10 las que hayas visto; las demás, sáltalas"),
                  cuenta]
        pintar(cabeza + [cargando("Buscando películas conocidas...")])
        try:
            pelis = sin_fa.para_votar(pagina, json.loads(config.leer("sf_generos") or "[]"))
        except Exception as error:
            print("para votar:", repr(error))
            pelis = []

        def pieza(f):
            caja = ft.Container(padding=10, border_radius=20, bgcolor=C["PANEL"])

            def al_votar():
                cuenta.value = contador_sf()
                caja.content = contenido()
                page.update()

            def no_vista(e):
                sin_fa.no_vista(f["tmdb_id"])
                if caja in lista.controls:
                    lista.controls.remove(caja)
                page.update()

            def contenido():
                return ft.Row([
                    ft.Container(poster(f.get("poster"), 84, 126, 12),
                                 on_click=lambda e: abrir_ficha_tmdb(f["tmdb_id"])),
                    ft.Column([texto(f["titulo"], 15, peso="semi", max_lines=2,
                                     overflow=ft.TextOverflow.ELLIPSIS),
                               texto(str(f.get("anio") or ""), 12, C["GRIS"]),
                               votos_sin_fa(f["tmdb_id"], al_votar, 34),
                               ft.TextButton("No la he visto", on_click=no_vista,
                                             style=ft.ButtonStyle(color=C["GRIS"]))],
                              spacing=4, expand=True)], spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.START)
            caja.content = contenido()
            return caja
        piezas = cabeza + [pieza(f) for f in pelis]
        if not pelis:
            piezas.append(explicacion("No he podido traer películas de TMDb. Comprueba la "
                                      "conexión."))
        piezas.append(ft.Row([ft.FilledButton("Más películas", icon=ft.Icons.REFRESH,
                                              on_click=lambda e: votar_sf(pagina + 1)),
                              ft.OutlinedButton("Ver mis recomendaciones", icon=ft.Icons.MOVIE,
                                                on_click=lambda e: ir_a_seccion(0))],
                             wrap=True, spacing=10))
        pintar(piezas)

    def ir_a_seccion(i):
        estado["seccion"] = barra.selected_index = i
        mostrar()

    def tarjeta_sf(f):
        return tarjeta_grande(dict(f, id=None, nota_fa=f.get("nota_tmdb")), f.get("motivo"))

    def para_ti_sf():
        import sin_fa
        cabeza = [titulo_seccion("Para ti", "Según lo que has votado")]
        r = sin_fa.resumen()
        if not r["listo"]:
            pintar(cabeza + [explicacion(contador_sf()),
                             ft.Row([ft.FilledButton("Votar películas", icon=ft.Icons.STAR,
                                                     on_click=lambda e: ir_a_seccion(1))])])
            return
        pintar(cabeza + [cargando("Preparando tus recomendaciones...")])
        try:
            pelis = sin_fa.recomendar(150, json.loads(config.leer("sf_generos") or "[]"))
        except Exception as error:
            pintar(cabeza + [explicacion(f"No he podido preparar tus recomendaciones ({error}).")])
            return
        cabeza.append(texto(f"Según tus {r['votos']} votos · vota más para afinarlas", 13,
                            C["GRIS"]))
        pintar(cabeza + [tarjeta_sf(f) for f in pelis[:POR_TANDA]], pelis[POR_TANDA:],
               tarjeta_sf)

    def mis_votos_sf():
        import sin_fa
        votos = sin_fa.mis_votos()
        bd = sin_fa.conectar()
        try:
            fichas = {f["tmdb_id"]: f for f in sin_fa._fichas(bd, list(votos))}
        finally:
            bd.close()
        orden = sorted(votos, key=lambda t: votos[t][1] or "", reverse=True)
        filas = [fila(dict(fichas[t], id=None), caja_nota(votos[t][0], propia=True))
                 for t in orden if t in fichas]
        pintar([titulo_seccion("Mis votos", f"{len(filas)} películas")] +
               (filas or [explicacion("Aún no has votado ninguna.")]))

    def yo_sf():
        pintar([titulo_seccion("Yo"),
                panel(ft.Column([
                    texto("Kinora sin FilmAffinity", 16, peso="semi"),
                    texto("Tus recomendaciones salen de lo que votas aquí y de TMDb. Si un día "
                          "usas Kinora en el ordenador con FilmAffinity, conecta aquí el mismo "
                          "Google Drive para traer todo.", 13, C["GRIS"]),
                    ft.TextButton("Usar los datos de mi ordenador", icon=ft.Icons.SYNC,
                                  style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                                  on_click=lambda e: salir_sin_fa())], spacing=10)),
                panel(ft.Column([
                    texto("Aspecto", 16, peso="semi"),
                    ft.SegmentedButton(selected=[TEMA], segments=[
                        ft.Segment(value="oscuro", label=ft.Text("Oscuro")),
                        ft.Segment(value="claro", label=ft.Text("Claro"))],
                        on_change=cambiar_tema)], spacing=10)),
                ft.TextButton("Buscar actualizaciones", icon=ft.Icons.SYSTEM_UPDATE,
                              on_click=lambda e: mirar_actualizacion(True)),
                texto("Kinora " + config.VERSION + " · Datos de películas: TMDB. No afiliado "
                      "a FilmAffinity.", 11, C["GRIS"])])

    # ---------- ficha a pantalla completa ----------

    def abrir_ficha(pid):
        if pid < 0:                      # película que solo conocemos por TMDb
            abrir_ficha_tmdb(-pid)
            return
        rec = estado["rec"]
        with candado:
            f = rec.ficha(pid)
        cuerpo = ft.ListView(expand=True, spacing=14, padding=ft.Padding(16, 6, 16, 30))

        caja_tu_nota = panel(ft.Column())

        def pintar_tu_nota():
            """Solo el panel de tu nota y las marcas: votar no redibuja la ficha entera."""
            with candado:
                f.update(rec.ficha(pid))
            caja_tu_nota.content = ft.Column([texto("Tu nota", 15, peso="semi"),
                                              selector_nota(), fila_marcas()], spacing=12)
            estado["cache"].clear()          # las listas de las secciones han cambiado
            page.update()

        def pintar_ficha():
            """Primero lo rápido (cabecera, tu nota, sinopsis...), al momento; luego, en
            segundo plano, lo que cuesta calcular, bloque a bloque."""
            datos = " · ".join(str(x) for x in (f.get("anio"), f.get("pais"),
                               f"{f['duracion']} min" if f.get("duracion") else None) if x)
            piezas = [ft.Row([poster_galeria(pid, poster_grande(f.get("poster")), 150, 225),
                              ft.Column([texto(f["titulo"] or "", 22, peso="semi"),
                                         texto(datos, 13, C["GRIS"]),
                                         texto(f.get("directores") or "", 14),
                                         ft.Row([caja_nota(round(f["nota_fa"], 1))
                                                 if f.get("nota_fa") else ft.Container(),
                                                 texto("FilmAffinity", 12, C["GRIS"])],
                                                spacing=8)],
                                        spacing=6, expand=True)],
                             spacing=14, vertical_alignment=ft.CrossAxisAlignment.START)]
            piezas.append(bloque_vlc)
            caja_tu_nota.content = ft.Column([texto("Tu nota", 15, peso="semi"),
                                              selector_nota(), fila_marcas()], spacing=12)
            piezas.append(caja_tu_nota)
            if f.get("sinopsis"):
                piezas.append(texto(f["sinopsis"], 14, max_lines=12,
                                    overflow=ft.TextOverflow.ELLIPSIS))
            piezas += [x for x in (bloque_amigos(), bloque_personas(), bloque_etiquetas())
                       if x]
            espera = cargando("Buscando más...")
            cuerpo.controls = piezas + [espera]
            page.update()

            def resto():
                for hacer in (bloque_donde, bloque_recuerda, bloque_relacionadas, bloque_arbol,
                              bloque_estetica, bloque_saga, bloque_almas):
                    if not any(v.route == f"/ficha/{pid}" for v in page.views):
                        return               # ya has salido de esta ficha
                    try:
                        bloque = hacer()
                    except Exception as error:
                        print("ficha:", hacer.__name__, repr(error))
                        bloque = None
                    if bloque is not None:
                        cuerpo.controls.insert(len(cuerpo.controls) - 1, bloque)
                        page.update()
                if espera in cuerpo.controls:
                    cuerpo.controls.remove(espera)
                    page.update()
            en_hilo(resto)

        def selector_nota():
            actual = f.get("tu_nota")
            botones = []
            for n in range(1, 11):
                marcada = actual is not None and round(actual) == n
                botones.append(ft.Container(
                    texto(str(n), 16, C["SOBRE_ACENTO"] if marcada else C["TEXTO"], "semi"),
                    width=44, height=44, border_radius=22, alignment=ft.Alignment(0, 0),
                    bgcolor=C["ACENTO"] if marcada else C["PANEL_ALTO"],
                    on_click=lambda e, n=n: votar(n)))
            filas = [ft.Row(botones[:5], spacing=8, alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                     ft.Row(botones[5:], spacing=8, alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
            if actual is not None:
                filas.append(ft.Row([texto(f"Le diste un {nota_corta(actual)}"
                                           + (f" el {fecha_larga(f['tu_fecha'])}"
                                              if f.get("tu_fecha") else ""), 12, C["GRIS"],
                                           expand=True),
                                     ft.TextButton("Quitar", on_click=lambda e: quitar(),
                                                   style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]))]))
            return ft.Column(filas, spacing=8)

        def votar(n):
            with candado:
                rec.votar(pid, float(n))
            pintar_tu_nota()
            aviso(f"Votada con un {n}. Al sincronizar irá a tu ordenador, y él la pasa a "
                  "FilmAffinity.")
            sincronizar_en_silencio()

        def quitar():
            with candado:
                rec.quitar_voto(pid)
            pintar_tu_nota()
            sincronizar_en_silencio()
        estado["_ficha_votar"] = (votar, quitar)     # para el recorrido de capturas

        def fila_marcas():
            marca = f.get("marca")
            interesa = marca == "interesa"
            return ft.Row([
                ft.FilledButton("En «Me interesan»" if interesa else "Me interesa",
                                icon=ft.Icons.BOOKMARK if interesa else ft.Icons.BOOKMARK_BORDER,
                                style=ft.ButtonStyle(
                                    bgcolor=C["ACENTO"] if interesa else C["PANEL_ALTO"],
                                    color=C["SOBRE_ACENTO"] if interesa else C["TEXTO"]),
                                on_click=lambda e: marcar(None if interesa else "interesa")),
                ft.TextButton("Vista, sin nota" if marca != "vista" else "Quitar «vista»",
                              style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                              on_click=lambda e: marcar(None if marca == "vista" else "vista")),
                ft.TextButton("Añadir a una lista", icon=ft.Icons.PLAYLIST_ADD,
                              style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                              on_click=lambda e: elegir_listas(pid))],
                spacing=8, wrap=True)

        def marcar(marca):
            with candado:
                if marca:
                    rec.marcar(pid, marca)
                else:
                    rec.quitar_marca(pid)
            pintar_tu_nota()
            sincronizar_en_silencio()

        def bloque_donde():
            import donde_ver
            try:
                datos, _ = donde_ver.para_ficha(pid)
            except Exception:
                datos = {}
            if not datos:
                return None
            filas = [texto("Dónde verla", 15, peso="semi")]
            for modalidad, provs in datos.items():
                if modalidad not in ("Suscripción", "Gratis", "Gratis con anuncios"):
                    continue
                filas.append(ft.Row([texto(modalidad, 12, C["GRIS"], width=90)] + [
                    ft.Image(src=p["logo"], width=34, height=34, border_radius=8,
                             tooltip=p["nombre"]) if p.get("logo") else
                    texto(p["nombre"], 12) for p in provs[:6]], spacing=8, wrap=True))
            return panel(ft.Column(filas, spacing=8)) if len(filas) > 1 else None

        def bloque_amigos():
            import amigos
            try:
                votos = amigos.votos_de(pid)
            except Exception:
                return None
            if not votos:
                return None
            chips = [ft.Container(ft.Row([texto(v["nombre"], 13), caja_nota(v["nota"], tamano=12)],
                                         spacing=6, tight=True),
                                  padding=ft.Padding(10, 4, 4, 4), border_radius=10,
                                  bgcolor=C["PANEL_ALTO"]) for v in votos]
            return panel(ft.Column([texto(f"Tus amigos ({len(votos)})", 15, peso="semi"),
                                    ft.Row(chips, wrap=True, spacing=8, run_spacing=8)],
                                   spacing=10))

        def bloque_recuerda():
            import recordar
            try:
                with candado:
                    parecidas = recordar.te_recordara(rec, pid, 10)
                    filas = [dict(rec._fila(otra), pie=porque) for _, otra, porque, _ in parecidas]
            except Exception as error:
                print("recordar:", repr(error))
                return None
            return fila_deslizable("Te recordará a…", "Por la historia, la forma de contar, "
                                   "la estética o quién la hizo", filas)

        # «Ver en VLC» en cada Jellyfin conectado donde esté (se busca en segundo plano)
        bloque_vlc = ft.Column(spacing=8)

        def buscar_en_jellyfin():
            import jellyfin
            if not jellyfin.puede_reproducir():
                return
            try:
                sitios = jellyfin.donde_esta(f, f.get("jellyfin"))
            except Exception as error:
                print("jellyfin donde_esta:", repr(error))
                return
            varios = len(jellyfin.servidores()) > 1
            bloque_vlc.controls = [ft.FilledButton(
                "Ver en VLC" + (f" · {s['servidor'].get('nombre') or 'Jellyfin'}" if varios
                                else ""),
                icon=ft.Icons.PLAY_ARROW, height=48,
                style=ft.ButtonStyle(bgcolor=C["ACENTO"], color=C["SOBRE_ACENTO"]),
                on_click=lambda e, s=s: ver_en_vlc(pid, s)) for s in sitios]
            try:
                page.update()
            except Exception:
                pass
        def bloque_personas():
            personas = f.get("personas") or {}
            if not personas:
                return None
            filas = [texto("Reparto y equipo", 15, peso="semi")]
            for rol, gente in personas.items():
                filas.append(texto(rol, 12, C["GRIS"]))
                filas.append(ft.Row([etiqueta(x["nombre"], lambda e, i=x["id"]: abrir_persona(i),
                                              x.get("personaje"))
                                     for x in gente[:12]], spacing=8,
                                    scroll=ft.ScrollMode.HIDDEN))
            return panel(ft.Column(filas, spacing=6))

        def bloque_etiquetas():
            todas = [(x, "Género") for x in f.get("generos") or []] + \
                    [(x, "Corriente") for x in (f.get("temas") or []) + (f.get("grupos") or [])] + \
                    [(x, "Palabra clave") for x in f.get("palabras") or []]
            if not todas:
                return None
            return panel(ft.Column([
                texto("Géneros, corrientes y temas", 15, peso="semi"),
                nube_etiquetas([etiqueta(x["nombre"], lambda e, i=x["id"], n=x["nombre"]:
                                         abrir_etiqueta(i, n)) for x, _ in todas])],
                spacing=10))

        def bloque_relacionadas():
            try:
                with candado:
                    filas = rec.relacionadas(pid, 12)
            except Exception as error:
                print("relacionadas:", repr(error))
                return None
            return fila_deslizable("Relacionadas que probablemente te gusten", None,
                                   [dict(r, pie=r.get("motivo") or r.get("pie")) for r in filas])

        def bloque_arbol():
            import genealogia
            try:
                with candado:
                    cerca = genealogia.cercanos(rec, pid, 6)
            except Exception as error:
                print("árbol:", repr(error))
                return None
            planas = []
            for lado in ("antes", "despues"):
                for generacion in cerca.get(lado) or []:
                    for x in (generacion if isinstance(generacion, list) else [generacion]):
                        planas.append(dict(x, pie=("Antes · " if lado == "antes" else
                                                   "Después · ") + (x.get("porque") or "")))
            fila_a = fila_deslizable("Su árbol", "Las que la inspiraron y las que vinieron "
                                     "después", planas[:16])
            if not fila_a:
                return None
            return ft.Column([fila_a, ft.TextButton(
                "Ver árbol completo", icon=ft.Icons.ACCOUNT_TREE_OUTLINED,
                style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                on_click=lambda e: abrir_arbol(pid))], spacing=0)

        def bloque_estetica():
            import estilo
            try:
                with candado:
                    if not estilo.es_pelicula(rec, pid) or not estilo.tiene_huella(rec, pid):
                        return None
                    su_paleta = estilo.paleta(rec, pid)
                    como = estilo.describir(rec, pid)
                    filas = estilo.filas_parecidas(rec, pid, 10)
            except Exception as error:
                print("estética:", repr(error))
                return None
            piezas = []
            if su_paleta:
                piezas.append(panel(ft.Column([
                    texto("Su estética", 15, peso="semi"),
                    ft.Container(franja_paleta(su_paleta, 300, 18), border_radius=6,
                                 clip_behavior=ft.ClipBehavior.HARD_EDGE),
                    texto(como or "", 13, C["GRIS"])], spacing=8)))
            fila_est = fila_deslizable("De estética parecida", "Por la luz y el color de sus "
                                       "fotogramas, el equipo y el estilo",
                                       [dict(x, pie=x.get("porque")) for x in filas])
            if fila_est:
                piezas.append(fila_est)
            return ft.Column(piezas, spacing=14) if piezas else None

        def bloque_saga():
            saga = f.get("saga")
            if not saga:
                return None
            partes = [dict(x, pie=str(x.get("anio") or "")) for x in saga["partes"]
                      if x.get("id") and not x.get("actual")]
            return fila_deslizable(saga["nombre"], "La saga entera, en orden", partes)

        def bloque_almas():
            almas = f.get("almas") or []
            if not almas:
                return None
            return panel(ft.Column([
                texto(f"Tus almas gemelas que la han visto ({len(almas)})", 15, peso="semi"),
                nube_etiquetas([etiqueta(a["nombre"], lambda e, u=a["id"]: abrir_alma(u),
                                         f"Le dio un {a['nota']}") for a in almas[:16]])],
                spacing=10))

        vista_detalle(f"/ficha/{pid}", f["titulo"] or "", cuerpo)
        estado["ficha_abierta"] = pid
        en_hilo(buscar_en_jellyfin)
        pintar_ficha()

    # ---------- ver en VLC (Jellyfin) ----------

    def ver_en_vlc(pid, sitio):
        import jellyfin
        import vlc_android
        if not vlc_android.disponible():
            aviso("«Ver en VLC» funciona en el móvil (Android).")
            return

        if not vlc_android.listo():
            aviso("No se ha podido preparar la conexión con VLC en este móvil.")
            return

        def tarea():
            try:
                rep = vlc_android.ver(sitio, aviso)
                estado["vlc"] = {"pid": pid, "rep": rep, "hora": time.time(),
                                 "servidor": sitio["servidor"]}
            except vlc_android.SinVLC:
                aviso("Necesitas VLC: te abro Google Play para instalarlo.")
                vlc_android.abrir_tienda_vlc(
                    lambda url: page.run_task(lanzador.launch_url, url))
            except jellyfin.ErrorJellyfin as error:
                aviso(str(error))
            except Exception as error:
                print("ver en vlc:", repr(error))
                aviso(f"No se ha podido abrir VLC ({error.__class__.__name__}).")
        en_hilo(tarea)

    def pedir_nota(pid, rep):
        """Al terminar una película en VLC: ya está vista en Jellyfin; ¿qué nota le das?"""
        if pid is None or not estado.get("rec"):
            return
        try:
            with candado:
                tiene = estado["rec"].ficha(pid).get("tu_nota") is not None
        except Exception:
            return
        if tiene:
            aviso(f"Has terminado «{rep['titulo']}»: marcada como vista en Jellyfin.")
        else:
            aviso(f"Has terminado «{rep['titulo']}». ¿Qué nota le das?")
            abrir_ficha(pid)

    def al_cambiar_ciclo(e):
        """Al volver a Kinora desde VLC: si ha pasado casi lo que quedaba de película,
        pregunta si la terminaste (VLC no le cuenta a Kinora hasta dónde llegaste)."""
        if e.state != ft.AppLifecycleState.RESUME or not estado.get("vlc"):
            return
        vlc = estado["vlc"]

        def mirar():
            time.sleep(1)
            if estado.get("vlc") is not vlc:
                return
            rep = vlc["rep"]
            quedaba = (rep["duracion_ms"] - (rep.get("posicion_lanzada") or 0)) / 1000
            if not rep["duracion_ms"] or time.time() - vlc["hora"] < quedaba * 0.8:
                return                          # aún a medias: VLC recuerda el punto
            estado["vlc"] = None

            def si(ev):
                page.pop_dialog()

                def marcar_vista():
                    import jellyfin
                    try:
                        jellyfin.Conexion(vlc["servidor"]).terminado(
                            rep, rep["duracion_ms"], rep["duracion_ms"])
                    except Exception as error:
                        print("marcar vista:", repr(error))
                    pedir_nota(vlc["pid"], rep)
                en_hilo(marcar_vista)
            page.show_dialog(ft.AlertDialog(
                title=texto(f"¿Has terminado «{rep['titulo']}»?", 17, peso="semi"),
                content=texto("La marco como vista en Jellyfin y le pones nota.", 14,
                              C["GRIS"]),
                actions=[ft.TextButton("Aún no", on_click=lambda ev: page.pop_dialog()),
                         ft.FilledButton("Sí, la terminé", on_click=si)]))
        en_hilo(mirar)
    page.on_app_lifecycle_state_change = al_cambiar_ciclo

    def panel_jellyfin():
        """En «Yo»: los Jellyfin donde ver películas en VLC (el tuyo o el de un amigo)."""
        import jellyfin
        lista = ft.Column(spacing=6)
        aviso_jf = texto("", 13, C["GRIS"])
        url = ft.TextField(label="Dirección", hint_text="http://servidor:8096", dense=True,
                           text_size=14, keyboard_type=ft.KeyboardType.URL)
        usuario = ft.TextField(label="Usuario", dense=True, text_size=14)
        clave = ft.TextField(label="Contraseña", dense=True, text_size=14, password=True,
                             can_reveal_password=True)

        def pintar_lista():
            filas = []
            for s in jellyfin.servidores():
                quien = f" · {s['usuario']}" if s.get("usuario") else ""
                filas.append(ft.Row([
                    ft.Icon(ft.Icons.DNS_OUTLINED, size=18, color=C["ACENTO_TEXTO"]),
                    texto(f"{s.get('nombre') or s['url']}{quien}", 14, expand=True,
                          max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.TextButton("Quitar", style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                                  on_click=lambda e, i=s.get("id"): quitar(i))]))
            lista.controls = filas

        def quitar(servidor_id):
            jellyfin.quitar_servidor(servidor_id)
            pintar_lista()
            page.update()

        def conectar_jf(e=None):
            aviso_jf.value = "Conectando..."
            page.update()

            def tarea():
                try:
                    s = jellyfin.iniciar_sesion(url.value, usuario.value, clave.value)
                    aviso_jf.value = f"Conectado a «{s['nombre']}» como {s['usuario']}."
                    url.value = usuario.value = clave.value = ""
                    pintar_lista()
                except jellyfin.ErrorJellyfin as error:
                    aviso_jf.value = str(error)
                page.update()
            en_hilo(tarea)

        pintar_lista()
        return panel(ft.Column([
            texto("Ver en VLC (Jellyfin)", 16, peso="semi"),
            texto("Conecta tu Jellyfin o el de un amigo que te dé usuario: las películas que "
                  "estén en él tendrán «Ver en VLC» en su ficha, con subtítulos y siguiendo "
                  "por donde lo dejaste.", 13, C["GRIS"]),
            lista, url, usuario, clave,
            ft.FilledButton("Conectar", icon=ft.Icons.LINK, on_click=conectar_jf),
            aviso_jf], spacing=10))
    # ---------- árbol completo ----------

    def abrir_arbol(pid):
        """Su familia en tres generaciones hacia atrás y hacia delante (genealogia.py)."""
        rec = estado["rec"]

        def construir():
            import genealogia
            a = genealogia.arbol(rec, pid)
            centro = rec._fila(pid)
            piezas = [explicacion("Las películas de las que desciende y las que descienden "
                                  "de ella: comparten corriente, género, director o director "
                                  "de fotografía, y vinieron antes o después.")]
            nombres_antes = ("Sus padres", "Sus abuelos", "Sus bisabuelos")
            nombres_despues = ("Sus hijas", "Sus nietas", "Sus bisnietas")
            for nivel, g in reversed(list(enumerate(a["antes"]))):
                piezas.append(fila_generacion(nombres_antes[min(nivel, 2)], g))
            piezas.append(ft.Container(ft.Row([
                poster(poster_grande(centro.get("poster")), 70, 105, 10),
                ft.Column([texto("La película", 12, C["GRIS"]),
                           texto(centro["titulo"], 17, C["ACENTO_TEXTO"], "semi"),
                           texto(str(centro.get("anio") or ""), 13, C["GRIS"])], spacing=2,
                          expand=True)], spacing=12), padding=12, border_radius=18,
                bgcolor=C["TONO"], on_click=lambda e: cerrar_vista()))
            for nivel, g in enumerate(a["despues"]):
                piezas.append(fila_generacion(nombres_despues[min(nivel, 2)], g))
            if not a["antes"] and not a["despues"]:
                piezas.append(explicacion("Aún no le encuentro familia."))
            return piezas
        pagina(f"/arbol/{pid}", "Su árbol", construir)

    def fila_generacion(nombre, g):
        g = sorted(g, key=lambda x: x.get("anio") or 0)
        anios = [x["anio"] for x in g if x.get("anio")]
        rango = (f"{min(anios)}–{max(anios)}" if anios and min(anios) != max(anios)
                 else str(anios[0]) if anios else None)
        return fila_deslizable(nombre, rango, [
            dict(x, pie=(f"De «{x['padre']}» · " if x.get("padre") else "") +
                 (x.get("porque") or "")) for x in g])

    # ---------- galería de imágenes (TMDb) ----------

    def franja_paleta(paleta, ancho=200, alto=10):
        """Los colores dominantes de sus fotogramas (cada uno, lo que pesa)."""
        return ft.Row([ft.Container(width=max(2, round(ancho * parte)), height=alto,
                                    bgcolor=color) for color, parte in paleta],
                      spacing=0, tight=True)

    def poster_galeria(pid, url, ancho, alto):
        """El póster de la ficha: al tocarlo, la galería de fotogramas y carteles."""
        return ft.Container(
            ft.Stack([poster(url, ancho, alto, 18),
                      ft.Container(ft.Icon(ft.Icons.PHOTO_LIBRARY_OUTLINED, size=16,
                                           color="#FFFFFF"),
                                   right=8, bottom=8, padding=6, border_radius=10,
                                   bgcolor="#99000000")], width=ancho, height=alto),
            on_click=lambda e: abrir_galeria(pid))

    def abrir_galeria(pid, tipo="fotogramas"):
        """Fotogramas y carteles de TMDb, uno debajo de otro y a todo el ancho.
        pid negativo: película que solo conocemos por TMDb (-pid es su número allí)."""
        import al_momento
        cuerpo = ft.ListView(expand=True, spacing=10, padding=ft.Padding(0, 6, 0, 30))
        vista_detalle(f"/galeria/{pid}", "Galería", cuerpo)
        cuerpo.controls = [ft.Container(cargando("Buscando sus mejores imágenes..."),
                                        padding=ft.Padding(16, 0, 16, 0))]
        page.update()
        cache = estado.setdefault("galerias", {})
        if pid not in cache:
            try:
                cache[pid] = ((al_momento.imagenes(pid, tmdb_id=-pid) if pid < 0
                               else al_momento.imagenes(pid))
                              or {"fotogramas": [], "carteles": []})
            except Exception as error:
                print("galería:", repr(error))
                cache[pid] = {"fotogramas": [], "carteles": []}
        datos = cache[pid]

        def pintar_tipo(t):
            imagenes = datos.get(t) or []
            cabeza = ft.Container(chips([("fotogramas", f"Fotogramas ({len(datos.get('fotogramas') or [])})"),
                                         ("carteles", f"Carteles ({len(datos.get('carteles') or [])})")],
                                        t, pintar_tipo), padding=ft.Padding(16, 0, 16, 4))
            if not imagenes:
                cuerpo.controls = [cabeza, ft.Container(explicacion(
                    "TMDb no tiene imágenes de esta película (o aún no sé cuál es en TMDb)."),
                    padding=ft.Padding(16, 0, 16, 0))]
            else:
                ancho = 780 if t == "fotogramas" else 500
                cuerpo.controls = [cabeza] + [
                    ft.Image(src=f"https://image.tmdb.org/t/p/w{ancho}{im['ruta']}",
                             fit=ft.BoxFit.FIT_WIDTH, border_radius=4 if t == "fotogramas" else 12)
                    for im in imagenes[:40]]
            page.update()
        if not datos.get(tipo) and datos.get("carteles"):
            tipo = "carteles"
        pintar_tipo(tipo)

    # ---------- ficha de una película que no está en tu base de datos (TMDb) ----------

    def abrir_ficha_tmdb(tmdb_id):
        import al_momento
        rec = estado["rec"]
        cuerpo = ft.ListView(expand=True, spacing=14, padding=ft.Padding(16, 6, 16, 30))
        vista_detalle(f"/tmdb/{tmdb_id}", "", cuerpo)
        cuerpo.controls = [cargando("Buscando la película en TMDb...")]
        page.update()
        try:
            fa = al_momento.fa_de_tmdb(tmdb_id) if rec else None
        except Exception:
            fa = None
        if fa and rec and fa in rec.fichas:
            cerrar_vista()
            abrir_ficha(fa)
            return
        try:
            d = al_momento.ficha_tmdb(tmdb_id) or {}
        except Exception as error:
            print("ficha TMDb:", repr(error))
            d = {}
        if not d:
            cuerpo.controls = [explicacion("No he podido traer esta película de TMDb. "
                                           "Comprueba la conexión y vuelve a intentarlo.")]
            page.update()
            return
        estado["titulo_vista"].value = d.get("titulo") or ""

        def pintar_tmdb():
            datos = " · ".join(str(x) for x in (d.get("anio"), ", ".join(d.get("paises") or [])
                               or None, f"{d['duracion']} min" if d.get("duracion") else None)
                               if x)
            equipo = d.get("equipo") or {}
            direccion = ", ".join(x["nombre"] for x in equipo.get("Dirección") or [])
            cabeza = [texto(d.get("titulo") or "", 22, peso="semi"), texto(datos, 13, C["GRIS"]),
                      texto(direccion, 14)]
            if d.get("nota") and d.get("votos"):
                cabeza.append(ft.Row([caja_nota(round(float(d["nota"]), 1)),
                                      texto(f"TMDb · {d['votos']:,} votos".replace(",", "."),
                                            12, C["GRIS"])], spacing=8))
            url = f"https://image.tmdb.org/t/p/w500{d['poster']}" if d.get("poster") else None
            piezas = [ft.Row([poster_galeria(-tmdb_id, url, 150, 225),
                              ft.Column(cabeza, spacing=6, expand=True)], spacing=14,
                             vertical_alignment=ft.CrossAxisAlignment.START)]
            if modo_sin_fa():
                piezas.append(panel(ft.Column([texto("Tu nota", 15, peso="semi"),
                                               votos_sin_fa(tmdb_id, pintar_tmdb)], spacing=12)))
            elif rec:
                marcada = rec.marca(-tmdb_id) == "interesa"
                piezas.append(panel(ft.Column([
                    texto("Aún no está en tu base de datos: estos son los datos de TMDb. "
                          "Cuando el ordenador la empareje con FilmAffinity, ya podrás "
                          "votarla.", 13, C["GRIS"]),
                    ft.Row([ft.FilledButton(
                        "En «Me interesan»" if marcada else "Me interesa",
                        icon=ft.Icons.BOOKMARK if marcada else ft.Icons.BOOKMARK_BORDER,
                        style=ft.ButtonStyle(bgcolor=C["ACENTO"] if marcada else C["PANEL_ALTO"],
                                             color=C["SOBRE_ACENTO"] if marcada else C["TEXTO"]),
                        on_click=lambda e: interesa(not marcada)),
                        ft.TextButton("Añadir a una lista", icon=ft.Icons.PLAYLIST_ADD,
                                      style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                                      on_click=lambda e: elegir_listas(-tmdb_id))],
                        wrap=True, spacing=8)], spacing=10)))
            if d.get("sinopsis"):
                piezas.append(texto(d["sinopsis"], 14))
            piezas.append(bloque_donde_tmdb())
            gente = [(rol, equipo.get(rol)) for rol in ("Dirección", "Guion", "Obra original",
                                                        "Música", "Fotografía") if equipo.get(rol)]
            if d.get("reparto"):
                gente.append(("Reparto", d["reparto"]))
            if gente and rec:
                filas = [texto("Reparto y equipo", 15, peso="semi")]
                for rol, lista_g in gente:
                    filas.append(texto(rol, 12, C["GRIS"]))
                    filas.append(ft.Row([etiqueta(x["nombre"], lambda e, i=x["id"]:
                                                  abrir_persona(i), x.get("personaje"))
                                         for x in lista_g[:12]], spacing=8,
                                        scroll=ft.ScrollMode.HIDDEN))
                piezas.append(panel(ft.Column(filas, spacing=6)))
            if d.get("generos") and rec:
                piezas.append(panel(ft.Column([
                    texto("Géneros", 15, peso="semi"),
                    nube_etiquetas([etiqueta(g, lambda e, g=g: abrir_etiqueta(f"tmdbgen:{g}", g))
                                    for g in d["generos"]])], spacing=10)))
            if d.get("recomendadas"):
                piezas.append(fila_deslizable("Si te gusta, prueba también", None, [
                    dict(x, id=None, pie=str(x.get("anio") or ""),
                         poster=f"https://image.tmdb.org/t/p/w342{x['poster']}"
                         if x.get("poster") else None) for x in d["recomendadas"]]))
            cuerpo.controls = [x for x in piezas if x is not None]
            page.update()

        def interesa(si):
            with candado:
                if si:
                    rec.marcar(-tmdb_id, "interesa")
                else:
                    rec.quitar_marca(-tmdb_id)
            sincronizar_en_silencio()
            pintar_tmdb()

        def bloque_donde_tmdb():
            import donde_ver
            try:
                datos, _ = donde_ver.para_ficha(tmdb_id=tmdb_id)
            except Exception:
                return None
            return panel_donde(datos)
        pintar_tmdb()

    def panel_donde(datos):
        """Dónde verla: logos de las plataformas por modalidad."""
        if not datos:
            return None
        filas = [texto("Dónde verla", 15, peso="semi")]
        for modalidad, provs in datos.items():
            if modalidad not in ("Suscripción", "Gratis", "Gratis con anuncios"):
                continue
            filas.append(ft.Row([texto(modalidad, 12, C["GRIS"], width=90)] + [
                ft.Image(src=x["logo"], width=34, height=34, border_radius=8,
                         tooltip=x["nombre"]) if x.get("logo") else
                texto(x["nombre"], 12) for x in provs[:6]], spacing=8, wrap=True))
        return panel(ft.Column(filas, spacing=8)) if len(filas) > 1 else None

    # ---------- páginas: persona, corriente, maratón, almas gemelas ----------

    def pagina(ruta, titulo, construir, previo=None):
        """Abre una pantalla con «Un momento...» y la rellena con lo que dé construir()."""
        cuerpo = ft.ListView(expand=True, spacing=14, padding=ft.Padding(16, 6, 16, 30))
        vista_detalle(ruta, titulo, cuerpo)
        cuerpo.controls = [cargando()]
        page.update()
        try:
            if previo:                   # lo que va por la red, sin bloquear lo demás
                try:
                    previo()
                except Exception as error:
                    print("página", ruta, "previo:", repr(error))
            with candado:
                cuerpo.controls = [c for c in construir() if c is not None]
        except Exception as error:
            print("página", ruta, repr(error))
            cuerpo.controls = [explicacion("No he podido abrir esta página.")]
        page.update()
        return cuerpo

    def resumen_vistas(g):
        partes = [f"{g['total']} películas" if g.get("total") else None]
        if g.get("vistas"):
            partes.append(f"has visto {len(g['vistas'])}")
        if g.get("tu_media"):
            partes.append(f"tu media {nota_corta(round(g['tu_media'], 1))}")
        return " · ".join(x for x in partes if x)

    def lista_y_vistas(g, titulo_rec="Te faltan, de más a menos para ti"):
        piezas = []
        if g.get("recomendadas"):
            piezas.append(titulo_seccion(titulo_rec))
            piezas += [fila(r, caja_nota(round(r["nota_fa"], 1)) if r.get("nota_fa") else None,
                            (r.get("razones") or [None])[0])
                       for r in g["recomendadas"][:25]]
        if g.get("vistas"):
            piezas.append(fila_deslizable("Las que has visto", "De tu mejor nota a la peor",
                                          [dict(v, pie=f"Le diste un {nota_corta(v['tu_nota'])}"
                                                if v.get("tu_nota") is not None else None)
                                           for v in g["vistas"][:30]]))
        return piezas

    def abrir_persona(persona):
        rec = estado["rec"]
        with candado:
            fila_p = rec.bd.execute("SELECT nombre FROM personas WHERE id = ?",
                                    (persona,)).fetchone()

        def filmografia():           # su filmografía según TMDb (guardada un mes)
            import al_momento
            al_momento.filmografia(persona)

        def construir():
            g = rec.pagina_persona(persona)
            roles = " · ".join(f"{rol} ({n})" for rol, n in g["roles"])
            cabeza = ft.Row([
                ft.Container(ft.Image(src=g["foto"], width=86, height=86, fit=ft.BoxFit.COVER,
                                      error_content=ft.Icon(ft.Icons.PERSON, color=C["GRIS"]))
                             if g.get("foto") else ft.Icon(ft.Icons.PERSON, size=40,
                                                           color=C["GRIS"]),
                             width=86, height=86, border_radius=43, bgcolor=C["HUECO"],
                             clip_behavior=ft.ClipBehavior.HARD_EDGE,
                             alignment=ft.Alignment(0, 0)),
                ft.Column([texto(g["nombre"], 20, peso="semi"), texto(roles, 13, C["GRIS"]),
                           texto(resumen_vistas(g), 13, C["GRIS"])], spacing=4, expand=True)],
                spacing=14)
            fuera = fila_deslizable("Más de su filmografía", "Aún no están en tu base de "
                                    "datos: se abren con los datos de TMDb", g.get("fuera"))
            return [cabeza] + lista_y_vistas(g) + [fuera]
        pagina(f"/persona/{persona}", fila_p[0] if fila_p else "Persona", construir,
               filmografia)

    def abrir_etiqueta(eid, nombre=None):
        rec = estado["rec"]

        def construir():
            import universos
            g = rec.pagina_etiqueta(eid, nombre)
            piezas = [texto(g["nombre"], 22, peso="semi"),
                      texto(" · ".join(x for x in (g.get("tipo"), resumen_vistas(g)) if x), 13,
                            C["GRIS"])]
            try:
                m = universos.maraton(rec, eid)
            except Exception:
                m = None
            if m:
                piezas.append(titulo_seccion(f"Maratón de {g['nombre']}"))
                piezas.append(tarjeta_maraton(m))
            if g.get("vecinas"):
                piezas.append(titulo_seccion("Corrientes vecinas",
                                             "Las que más películas comparten con esta"))
                piezas.append(nube_etiquetas([
                    etiqueta(v["nombre"], lambda e, i=v["id"], n=v["nombre"]:
                             abrir_etiqueta(i, n)) for v in g["vecinas"]]))
            if g.get("puentes"):
                piezas.append(fila_deslizable("Puentes", "Películas que unen esta corriente "
                                              "con sus vecinas", g["puentes"]))
            if g.get("nombres_clave"):
                claves = [x for x in g["nombres_clave"] if isinstance(x, dict) and x.get("id")]
                if claves:
                    piezas.append(titulo_seccion("Nombres clave"))
                    piezas.append(nube_etiquetas([
                        etiqueta(x["nombre"], lambda e, i=x["id"]: abrir_persona(i),
                                 x.get("pie")) for x in claves]))
            return piezas + lista_y_vistas(g)
        pagina(f"/etiqueta/{eid}", nombre or "Corriente", construir)

    def abrir_maraton(eid):
        rec = estado["rec"]
        cuerpo = None

        def construir(**cambios):
            import universos
            m = universos.maraton(rec, eid, **cambios)
            if not m:
                return [explicacion("Aún no conozco bastantes películas sin ver de aquí para "
                                    "montarte una maratón.")]
            vistas, n = m["vistas"], len(m["peliculas"])
            piezas = [texto(m["nombre"], 22, peso="semi"),
                      texto(m.get("porque") or "", 14, C["GRIS"]),
                      texto(("Completada: has visto las cinco." if vistas == n else
                             f"Llevas {vistas} de {n}." if vistas else f"{n} películas sin ver.")
                            + " " + ("De la más conocida, la puerta de entrada, a la más rara."
                                     if m.get("orden") == "entrada" else
                                     "Por orden cronológico."), 13, C["GRIS"])]
            for f in m["peliculas"]:
                numero = ft.Container(texto(str(f.get("numero") or ""), 15,
                                            C["SOBRE_ACENTO"] if f["vista"] else C["TEXTO"],
                                            "semi"),
                                      width=30, height=30, border_radius=15,
                                      alignment=ft.Alignment(0, 0),
                                      bgcolor=C["ACENTO"] if f["vista"] else C["PANEL_ALTO"])
                piezas.append(fila(dict(f, pie=None), caja_nota(f.get("tu_nota"), propia=True)
                                   if f.get("tu_nota") is not None else numero))
            otro = "cronologico" if m.get("orden") == "entrada" else "entrada"
            piezas.append(ft.Row([
                ft.OutlinedButton("Otra maratón", icon=ft.Icons.REFRESH,
                                  on_click=lambda e: rehacer(nueva=True)),
                ft.TextButton("Por orden cronológico" if otro == "cronologico" else
                              "De la más conocida a la más rara",
                              style=ft.ButtonStyle(color=C["ACENTO_TEXTO"]),
                              on_click=lambda e: rehacer(orden=otro))], wrap=True, spacing=8))
            return piezas

        def rehacer(**cambios):
            with candado:
                cuerpo.controls = construir(**cambios)
            page.update()
        cuerpo = pagina(f"/maraton/{eid}", "Maratón", construir)

    def abrir_almas():
        rec = estado["rec"]

        def construir():
            almas = rec.lista_almas()
            piezas = [explicacion("Usuarios de FilmAffinity que votan como tú: de sus "
                                  "favoritas salen muchas de tus recomendaciones.")]
            for a in almas[:60]:
                afinidad = a.get("afinidad")
                pie = f"{a['comunes']} películas en común"
                if a.get("tu_media"):
                    pie += f" · tu media en ellas {nota_corta(round(a['tu_media'], 1))}"
                piezas.append(ft.Container(
                    padding=12, border_radius=16, bgcolor=C["PANEL"],
                    on_click=lambda e, u=a["id"]: abrir_alma(u),
                    content=ft.Row([
                        ft.Icon(ft.Icons.FAVORITE_BORDER, color=C["ACENTO_TEXTO"]),
                        ft.Column([texto(a["nombre"], 15, peso="medio"),
                                   texto(pie, 12, C["GRIS"])], spacing=2, expand=True),
                        texto(f"{round(afinidad * 100)} %" if afinidad is not None else "", 13,
                              C["ACENTO_TEXTO"], "semi")], spacing=12)))
            return piezas
        pagina("/almas", "Tus almas gemelas", construir)

    def abrir_alma(uid):
        rec = estado["rec"]

        def construir():
            g = rec.pagina_alma(uid)
            pie = f"{g['comunes']} películas en común · {g['favoritas']} favoritas suyas"
            piezas = [texto(g["nombre"], 22, peso="semi"), texto(pie, 13, C["GRIS"])]
            if g.get("recomendadas"):
                piezas.append(titulo_seccion("Sus favoritas que no has visto",
                                             "De más a menos para ti"))
                piezas += [fila(r, caja_nota(round(r["nota_fa"], 1)) if r.get("nota_fa")
                                else None, (r.get("razones") or [None])[0])
                           for r in g["recomendadas"][:25]]
            for clave, titulo in (("coincidencias", "En lo que coincidís"),
                                  ("discrepancias", "En lo que no")):
                if g.get(clave):
                    piezas.append(fila_deslizable(titulo, None, [
                        dict(r, pie=f"Tú {nota_corta(r['tu_nota'])} · él o ella {r['su_nota']}"
                             if r.get("tu_nota") is not None else None) for r in g[clave]]))
            return piezas
        pagina(f"/alma/{uid}", "Alma gemela", construir)

    def sincronizar_en_silencio():
        """Tras votar o marcar, sube los cambios (si hay Drive conectado) sin molestar."""
        estado["cache"].clear()          # lo guardado de las secciones ya no vale
        if estado.get("fa_sesion"):
            enviar_votos_fa(espera=5)    # y, con tu sesión en el móvil, a FilmAffinity
        try:
            import movil_nube
            if not movil_nube.conectado():
                return
        except Exception:
            return

        def tarea():
            import nube
            try:
                with candado:            # solo sube y mezcla el diario: nunca baja la copia
                    nube.intercambiar_cambios()
            except Exception as error:
                print("subir cambios:", repr(error))
        en_hilo(tarea)

    # ---------- actividad de tus amigos (muro.py) ----------

    def hay_muro():
        try:
            import amigos
            bd = amigos.conectar()
            try:
                return bool(bd.execute("SELECT 1 FROM votos_amigos LIMIT 1").fetchone())
            finally:
                bd.close()
        except Exception:
            return False

    def abrir_muro():
        import muro
        rec = estado["rec"]
        with candado:
            m = muro.Muro(rec)
            todo = m.con_cabeceras()
        cuerpo = ft.ListView(expand=True, spacing=10, padding=ft.Padding(16, 6, 16, 30))

        def hacer(e):
            if e["tipo"] == "dia":
                return ft.Container(texto(e["texto"], 17, peso="semi"),
                                    padding=ft.Padding(2, 12, 0, 0))
            if e["tipo"] == "racha":
                return ft.Container(
                    ft.Row([ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                                    color=C["ACENTO_TEXTO"], size=20),
                            texto(e["texto"], 14, expand=True)], spacing=10),
                    padding=12, border_radius=14, bgcolor=C["TONO"])
            titulo, anio = m.titulo(e["pid"])
            textos = [ft.Text(spans=[
                ft.TextSpan(e["nombre"], style=ft.TextStyle(font_family="Outfit SemiBold")),
                ft.TextSpan(" votó "),
                ft.TextSpan(titulo, style=ft.TextStyle(color=C["ACENTO_TEXTO"],
                                                       font_family="Outfit SemiBold"))],
                size=14, color=C["TEXTO"])]
            if e.get("comentario"):
                textos.append(texto(e["comentario"], 12, C["GRIS"]))
            return ft.Container(
                padding=8, border_radius=16, bgcolor=C["PANEL"],
                on_click=lambda ev, p=e["pid"]: abrir_ficha(p),
                content=ft.Row([poster(rec.poster(e["pid"]), 46, 69, 10),
                                ft.Column(textos, spacing=3, expand=True),
                                caja_nota(e["nota"])], spacing=12,
                               vertical_alignment=ft.CrossAxisAlignment.CENTER))

        resto = list(todo[30:])

        def mas(e):
            if resto and e.extent_after is not None and e.extent_after < 1200:
                tanda = resto[:30]
                del resto[:30]
                cuerpo.controls.extend(hacer(x) for x in tanda)
                cuerpo.update()
        cuerpo.on_scroll = mas
        cuerpo.scroll_interval = 150
        cuerpo.controls = [hacer(x) for x in todo[:30]] or [
            texto("Aún no tengo votos de tus amigos.", 14, C["GRIS"])]
        vista_detalle("/muro", "Actividad de tus amigos", cuerpo)
        page.update()

    def cerrar_vista():
        if len(page.views) > 1:
            page.views.pop()
            estado["foto"].pop()
            ruta = page.views[-1].route or ""
            estado["ficha_abierta"] = int(ruta.rsplit("/", 1)[1]) \
                if ruta.startswith("/ficha/") else None
            page.update()

    def vista_detalle(ruta, titulo, cuerpo):
        """Una pantalla a pantalla completa (ficha, muro), con flecha para volver."""
        estado["titulo_vista"] = texto(titulo, 17, peso="semi", max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS, expand=True)
        arriba = ft.Container(ft.Row([
            ft.IconButton(ft.Icons.ARROW_BACK, icon_color=C["TEXTO"],
                          on_click=lambda e: cerrar_vista()),
            estado["titulo_vista"]], spacing=4), padding=ft.Padding(6, 8, 12, 0))
        foto = ft.Screenshot(ft.Container(ft.Column([arriba, cuerpo], spacing=0, expand=True),
                                          bgcolor=C["FONDO"], expand=True), expand=True)
        estado["foto"].append(foto)
        vista = ft.View(route=ruta, bgcolor=C["FONDO"], padding=0,
                        controls=[ft.SafeArea(foto, expand=True)])
        page.views.append(vista)
        return vista

    def al_volver(e):                    # el botón «atrás» de Android
        cerrar_vista()
    page.on_view_pop = al_volver

    def al_cambiar_ruta(e):              # enlace kinora:// con la app ya abierta
        if ruta_enlace(getattr(e, "route", "") or page.route):
            page.route = "/"
    page.on_route_change = al_cambiar_ruta

    # ---------- arranque ----------

    def hay_datos_del_ordenador():
        """La base de datos trae películas (la copia del PC), no solo tablas vacías (el
        modo sin FilmAffinity las crea)."""
        if not config.RUTA_BD.exists():
            return False
        import sqlite3
        bd = sqlite3.connect(config.RUTA_BD, timeout=30)
        try:
            return bool(bd.execute("SELECT 1 FROM peliculas LIMIT 1").fetchone())
        except sqlite3.Error:
            return False
        finally:
            bd.close()

    def cargar_recomendador():
        if hay_datos_del_ordenador() and not config.leer("modo") == "sin_fa":
            estado["rec"] = Recomendador()
            precalentar(estado["rec"])

    def precalentar(rec, espera=4):
        """Lo que la ficha necesita la primera vez (familias, «Te recordará a…», estética)
        se prepara en segundo plano al poco de abrir: así ninguna ficha espera segundos."""
        def tarea():
            time.sleep(espera)
            import genealogia
            import estilo
            import recordar
            for preparar in (lambda: recordar._cargar(rec), lambda: genealogia.preparar(rec),
                             lambda: estilo.preparar(rec)):
                if estado["rec"] is not rec:
                    return               # se ha cambiado la base de datos entretanto
                try:
                    with candado:        # uno a uno: entre medias, la app sigue respondiendo
                        preparar()
                except Exception as error:
                    print("precalentar:", repr(error))
        en_hilo(tarea)

    page.views.clear()
    # En las capturas, la barra de abajo va dentro de la pantalla (para que salga en la foto)
    columna_raiz = ft.Column([cabecera, progreso_sync, aviso_version, lista] +
                             ([barra] if CAPTURAS else []), spacing=0, expand=True)
    estado["columna_raiz"] = columna_raiz
    foto_raiz = ft.Screenshot(ft.Container(columna_raiz, bgcolor=C["FONDO"], expand=True),
                              expand=True)
    estado["foto"] = [foto_raiz]
    raiz = ft.View(route="/", bgcolor=C["FONDO"], padding=0,
                   navigation_bar=None if CAPTURAS else barra,
                   controls=[ft.SafeArea(foto_raiz, expand=True)])
    page.views.append(raiz)
    lista.controls = [cargando("Preparando tus recomendaciones...")]
    page.update()
    with candado:
        try:
            cargar_recomendador()
        except Exception as error:
            print("recomendador:", repr(error))
    if modo_sin_fa():
        poner_secciones(SECCIONES_SIN_FA)
    try:
        import fondo_movil
        estado["fondo"] = fondo_movil.Fondo(page)    # en el hilo principal (pyjnius)
    except Exception as error:
        print("fondo_movil:", repr(error))
    if motor_autonomo() and (not CAPTURAS or os.environ.get("KINORA_MOTOR")):
        arrancar_motor()                 # el móvil lee FilmAffinity por su cuenta
        mirar_sesion_fa()                # y, si sigue tu sesión, tus almas, amigos y votos
    mostrar()
    if ruta_enlace(page.route):          # abierta desde el QR del ordenador
        pass
    elif estado["rec"] and not CAPTURAS:
        try:
            import movil_nube
            if movil_nube.conectado():
                sincronizar()                  # al abrir, trae lo último del ordenador
        except Exception:
            pass
    try:
        import vlc_android
        vlc_android.inicializar()        # aquí, en el hilo principal (ver vlc_android.py)
    except Exception as error:
        print("vlc_android:", repr(error))
    if not CAPTURAS:
        mirar_actualizacion()
    estado["_prueba"] = dict(elegir_tipo=elegir_tipo, elegir_mi_cine=elegir_mi_cine,
                             abrir_persona=abrir_persona, abrir_etiqueta=abrir_etiqueta,
                             abrir_maraton=abrir_maraton, abrir_alma=abrir_alma,
                             elegir_listas=elegir_listas, abrir_retiradas=abrir_retiradas,
                             abrir_arbol=abrir_arbol,
                             abrir_galeria=abrir_galeria, abrir_ficha_tmdb=abrir_ficha_tmdb,
                             buscar_tmdb=buscar_tmdb, entrar_sin_fa=entrar_sin_fa,
                             modo_sin_fa=modo_sin_fa)
    if CAPTURAS:
        en_hilo(recorrido_capturas, page, estado, barra, mostrar, abrir_ficha, abrir_muro,
                cerrar_vista, campo, al_buscar)


def recorrido_capturas(page, estado, barra, mostrar, abrir_ficha, abrir_muro, cerrar_vista,
                       campo, al_buscar):
    """KINORA_CAPTURAS: una captura de cada pantalla (en el ordenador, para revisar)."""
    carpeta = Path(CAPTURAS)
    carpeta.mkdir(parents=True, exist_ok=True)

    def foto(nombre, espera=4):
        time.sleep(espera)
        try:
            datos = page.run_task(estado["foto"][-1].capture, pixel_ratio=1.0).result(30)
            (carpeta / f"{nombre}-{TEMA}.png").write_bytes(datos)
            print("ok", nombre, flush=True)
        except Exception as error:
            print("captura", nombre, repr(error), flush=True)

    try:
        if estado["rec"] is None and os.environ.get("KINORA_CAPTURAS_TODO"):
            foto("s0-bienvenida", 6)
            recorrido_sin_fa(page, estado, barra, mostrar, abrir_ficha, cerrar_vista, foto)
            return
        foto("1-para-ti", 6)
        for i, nombre in ((1, "2-sugerencias"), (2, "3-buscar"), (3, "4-mi-cine"), (4, "5-yo")):
            barra.selected_index = estado["seccion"] = i
            mostrar()
            if nombre == "3-buscar":
                campo.value = "kubrick"
                al_buscar()
            foto(nombre, 6)
        rec = estado["rec"]
        pid = rec.recomendar(opciones_vacias(), cuantas=1)[0]["id"]
        abrir_ficha(pid)
        foto("6-ficha", 7)
        cerrar_vista()
        abrir_muro()
        foto("7-muro", 25)
        cerrar_vista()
        if os.environ.get("KINORA_CAPTURAS_TODO"):
            recorrido_completo(page, estado, barra, mostrar, abrir_ficha, cerrar_vista, foto)
    finally:
        threading.Timer(3, lambda: os._exit(0)).start()


def recorrido_completo(page, estado, barra, mostrar, abrir_ficha, cerrar_vista, foto):
    """Con KINORA_CAPTURAS_TODO, además: Volver a ver, las pestañas de Mi cine, persona,
    corriente, maratón, alma gemela y «Añadir a una lista» (en una copia de los datos)."""
    import universos
    t, rec = estado["_prueba"], estado["rec"]
    barra.selected_index = estado["seccion"] = 0
    mostrar()
    time.sleep(3)
    t["elegir_tipo"]("volver")
    foto("8-volver-a-ver", 8)
    t["elegir_tipo"]("peliculas")
    barra.selected_index = estado["seccion"] = 3
    for vista in ("interesan", "listas", "diario", "retos"):
        t["elegir_mi_cine"](vista)
        foto(f"9-mi-cine-{vista}", 8)
    pid = rec.recomendar(opciones_vacias(), cuantas=1)[0]["id"]
    f = rec.ficha(pid) if hasattr(rec, "ficha") else {}
    personas = [x for gente in (f.get("personas") or {}).values() for x in gente]
    if personas:
        t["abrir_persona"](personas[0]["id"])
        foto("10-persona", 6)
        cerrar_vista()
    c = universos.corrientes_para_ti(rec, 3)
    if c:
        t["abrir_etiqueta"](c[0]["id"], c[0]["nombre"])
        foto("11-corriente", 6)
        cerrar_vista()
    m = universos.maratones_para_ti(rec, 3)
    if m:
        t["abrir_maraton"](m[0]["id"])
        foto("12-maraton", 6)
        cerrar_vista()
    almas = f.get("almas") or []
    if almas:
        t["abrir_alma"](almas[0]["id"])
        foto("13-alma", 6)
        cerrar_vista()
    abrir_ficha(pid)
    time.sleep(5)
    t["elegir_listas"](pid)
    foto("14-ficha-listas", 4)
    t["abrir_retiradas"]()
    foto("15-retiradas", 5)
    cerrar_vista()
    cerrar_vista()
    # 1.7.2: diario completo, árbol, votar sin repintar todo, fluidez
    barra.selected_index = estado["seccion"] = 3
    for modo in ("todo", "mes", "anio"):
        estado["diario_modo"] = modo
        t["elegir_mi_cine"]("diario")
        foto(f"20-diario-{modo}", 6)
    abrir_ficha(pid)
    time.sleep(4)
    votar, quitar = estado["_ficha_votar"]
    antes = time.time()
    votar(7)
    print(f"votar en la ficha: {time.time() - antes:.2f} s", flush=True)
    foto("21-ficha-votada", 3)
    quitar()
    t["abrir_arbol"](pid)
    foto("22-arbol-completo", 8)
    cerrar_vista()
    cerrar_vista()
    tiempos = []
    for vuelta in range(3):
        for i in range(5):
            antes = time.time()
            barra.selected_index = estado["seccion"] = i
            mostrar()
            tiempos.append(time.time() - antes)
    print("cambiar de pestaña: " + " ".join(f"{x:.2f}" for x in tiempos), flush=True)
    seguidas = [r["id"] for r in rec.recomendar(opciones_vacias(), cuantas=6)]
    tiempos = []
    for p_ in seguidas:
        antes = time.time()
        abrir_ficha(p_)
        tiempos.append(time.time() - antes)
        time.sleep(1)
        cerrar_vista()
    print("abrir fichas seguidas: " + " ".join(f"{x:.2f}" for x in tiempos), flush=True)
    foto("23-tras-fichas", 3)
    # 1.7.1: galería, TMDb, estética
    t["abrir_galeria"](pid)
    foto("16-galeria", 10)
    cerrar_vista()
    barra.selected_index = estado["seccion"] = 2
    mostrar()
    t["buscar_tmdb"]("Superman", [])
    foto("17-buscar-tmdb", 6)
    t["abrir_ficha_tmdb"](1061474)
    foto("18-ficha-tmdb", 10)
    cerrar_vista()
    import estilo
    con_huella = next((p for p in list(rec.fichas)[:20000] if estilo.es_pelicula(rec, p)
                       and estilo.tiene_huella(rec, p)), None)
    if con_huella:
        abrir_ficha(con_huella)
        foto("19-ficha-con-estetica", 8)
        cerrar_vista()


def recorrido_sin_fa(page, estado, barra, mostrar, abrir_ficha, cerrar_vista, foto):
    """Con KINORA_CAPTURAS_TODO y una carpeta vacía: «Empezar sin ordenador», votar 20,
    Para ti, una ficha de TMDb votando y Mis votos."""
    import sin_fa
    t = estado["_prueba"]
    t["entrar_sin_fa"]()
    foto("s1-votar", 12)
    pelis = sin_fa.para_votar(1, [])
    for i, f in enumerate(pelis[:20]):
        sin_fa.votar(f["tmdb_id"], 4 + i % 7)
    print("votadas", min(20, len(pelis)), flush=True)
    barra.selected_index = estado["seccion"] = 0
    mostrar()
    foto("s2-para-ti", 20)
    t["abrir_ficha_tmdb"](1061474)
    foto("s3-ficha-tmdb", 10)
    sin_fa.votar(1061474, 7)
    cerrar_vista()
    barra.selected_index = estado["seccion"] = 3
    mostrar()
    foto("s4-mis-votos", 6)
    barra.selected_index = estado["seccion"] = 2
    mostrar()
    t["buscar_tmdb"]("Kubrick", [])
    foto("s5-buscar", 8)


if __name__ == "__main__":
    ft.run(main, assets_dir=str(CARPETA_APP / "assets"))
