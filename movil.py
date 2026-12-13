"""
Kinora para el móvil (Android): la misma marca y las mismas recomendaciones que en el
ordenador, hechas para el pulgar.

  - Abajo, cinco secciones: Para ti, Sugerencias, Buscar, Diario y Yo.
  - Tarjetas grandes; la ficha ocupa toda la pantalla, con los votos del 1 al 10 en una
    fila para el pulgar, «Me interesa», tus amigos, dónde verla y «Te recordará a…».
  - Sugerencias: «Hoy en Kinora» arriba, la actividad de tus amigos y filas deslizables.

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
SECCIONES = [("Para ti", ft.Icons.AUTO_AWESOME_OUTLINED, ft.Icons.AUTO_AWESOME),
             ("Sugerencias", ft.Icons.EXPLORE_OUTLINED, ft.Icons.EXPLORE),
             ("Buscar", ft.Icons.SEARCH, ft.Icons.SEARCH),
             ("Diario", ft.Icons.BOOK_OUTLINED, ft.Icons.BOOK),
             ("Yo", ft.Icons.PERSON_OUTLINE, ft.Icons.PERSON)]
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

    estado = {"rec": None, "seccion": 0, "mas": [], "baraja": None}
    candado = threading.RLock()          # el recomendador no admite dos consultas a la vez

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

    def tarjeta_grande(r):
        """Para ti: póster grande a la izquierda, título, por qué y dónde verla."""
        rec = estado["rec"]
        razones = r.get("razones") or []
        donde = []
        try:
            donde = rec.en_mis_plataformas(r["id"]) or rec.gratis_en(r["id"])[0]
        except Exception:
            pass
        filas = [texto(r["titulo"], 18, peso="semi", max_lines=2,
                       overflow=ft.TextOverflow.ELLIPSIS),
                 texto(" · ".join(str(x) for x in (r.get("anio"),
                       ", ".join(r.get("directores") or [])[:40] or None) if x), 13, C["GRIS"])]
        if razones:
            filas.append(texto(razones[0], 13, C["TEXTO"], max_lines=3,
                               overflow=ft.TextOverflow.ELLIPSIS))
        pie = []
        if r.get("nota_fa"):
            pie.append(caja_nota(round(r["nota_fa"], 1), tamano=13))
        if donde:
            pie.append(ft.Container(texto("En " + donde[0], 12, C["ACENTO_TEXTO"], "medio"),
                                    padding=ft.Padding(8, 3, 8, 3), border_radius=8,
                                    bgcolor=C["TONO"]))
        if pie:
            filas.append(ft.Row(pie, spacing=8, wrap=True))
        return ft.Container(
            bgcolor=C["PANEL"], border_radius=22, border=ft.Border.all(1, C["LINEA"]),
            padding=10, on_click=lambda e, p=r["id"]: abrir_ficha(p),
            content=ft.Row([poster(poster_grande(r.get("poster")), 120, 180, 16),
                            ft.Column(filas, spacing=6, expand=True,
                                      alignment=ft.MainAxisAlignment.CENTER)],
                           spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def mini(r, pie=None):
        """Póster con título debajo, para las filas deslizables."""
        return ft.Container(
            width=124, on_click=lambda e, p=r["id"]: abrir_ficha(p),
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

    def pintar(controles, mas=None, hacer=None):
        lista.controls = [c for c in controles if c is not None]
        estado["mas"], estado["hacer"] = list(mas or []), hacer
        page.update()

    def cargando(mensaje="Un momento..."):
        return ft.Container(ft.Row([ft.ProgressRing(width=18, height=18, stroke_width=2,
                                                    color=C["ACENTO"]),
                                    texto(mensaje, 14, C["GRIS"])], spacing=12),
                            padding=ft.Padding(4, 30, 4, 30))

    def cambiar_seccion(e):
        estado["seccion"] = e.control.selected_index
        mostrar()

    barra = ft.NavigationBar(
        selected_index=0, on_change=cambiar_seccion, bgcolor=C["PANEL"],
        indicator_color=C["TONO"],
        destinations=[ft.NavigationBarDestination(
            icon=i, selected_icon=s, label=n) for n, i, s in SECCIONES])

    def mostrar():
        if estado["rec"] is None:
            pantalla_sin_datos()
            return
        [para_ti, sugerencias_, buscar, diario_, yo][estado["seccion"]]()

    # ---------- Para ti ----------

    def para_ti():
        rec = estado["rec"]
        with candado:
            recos = rec.recomendar(opciones_vacias(), cuantas=200)
        cabeza = [titulo_seccion("Para ti", "Lo que mejor encaja contigo, con el porqué")]
        pintar(cabeza + [tarjeta_grande(r) for r in recos[:POR_TANDA]],
               recos[POR_TANDA:], tarjeta_grande)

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
            piezas.append(fila_deslizable("Gratis y para ti", "Sin pagar: RTVE Play, "
                                          "3Cat, Plex...", gratis))
            piezas.append(fila_deslizable("Lo que más gusta a tus amigos",
                                          "Sus 8, 9 y 10 que no has visto", de_amigos))
            baraja.apartar(r["id"] for r in gratis + de_amigos)
            tanda = baraja.tanda(8)
        for e in tanda:
            piezas.append(fila_deslizable(e["titulo"], e.get("explicacion"), e["peliculas"]))
        if estado["seccion"] == 1:
            pintar(piezas)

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
        elif not estado["rec"]:
            resultados.controls = [texto("Primero conecta tu Google Drive (en Yo) para traer "
                                         "tus datos del ordenador.", 14, C["GRIS"])]
        else:
            with candado:
                encontradas = estado["rec"].buscar(valor, 40)
                filas = [estado["rec"]._fila(x["id"] if isinstance(x, dict) else x)
                         for x in encontradas]
            resultados.controls = ([fila_resultado(r) for r in filas] or
                                   [texto("No encuentro nada con eso.", 14, C["GRIS"])])
        page.update()
    campo.on_submit = al_buscar
    campo.on_change = lambda e: al_buscar() if len(e.control.value or "") >= 3 else None

    def buscar():
        pintar([titulo_seccion("Buscar"), campo, resultados])

    # ---------- Diario ----------

    def diario_():
        import mi_diario
        rec = estado["rec"]
        with candado:
            d = mi_diario.Diario(rec)
            periodo = d.este_mes()
            res = d.resumen(periodo)
            if not res.get("total"):
                anteriores = d.con_votos("mes")
                if anteriores:
                    periodo = anteriores[0][0]
                    res = d.resumen(periodo)
        cabeza = [titulo_seccion("Diario", "Lo que has visto, según tus votos")]
        if res.get("total"):
            datos = [("Películas", res.get("peliculas", 0)), ("Tu media",
                     nota_corta(round(res["media"], 1)))]
            cabeza.append(panel(ft.Column([
                texto(res["nombre"].capitalize(), 17, peso="semi"),
                ft.Row([ft.Column([texto(str(v), 24, C["ACENTO_TEXTO"], "semi"),
                                   texto(n, 12, C["GRIS"])], spacing=0)
                        for n, v in datos], spacing=30)], spacing=8)))
        entradas = list(reversed(sorted(res.get("entradas") or [])))

        def hacer(e):
            fecha, pid, nota = e
            r = rec._fila(pid)
            return ft.Container(
                padding=8, border_radius=16, bgcolor=C["PANEL"],
                on_click=lambda ev, p=pid: abrir_ficha(p),
                content=ft.Row([poster(r.get("poster"), 46, 69, 10),
                                ft.Column([texto(r["titulo"], 15, peso="medio", max_lines=2),
                                           texto(fecha_larga(fecha) or "", 12, C["GRIS"])],
                                          spacing=3, expand=True),
                                caja_nota(nota, propia=True)], spacing=12))
        pintar(cabeza + [hacer(e) for e in entradas[:20]], entradas[20:], hacer)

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
        controles.append(panel_nube())
        try:
            controles.append(panel_jellyfin())
        except Exception as error:
            print("panel jellyfin:", repr(error))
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

    def cambiar_tema(e):
        valor = list(e.control.selected)[0] if e.control.selected else "oscuro"
        config.guardar("tema_movil", valor)
        aviso("El tema nuevo se verá al volver a abrir Kinora.")

    # ---------- sincronización con el PC (Google Drive) ----------

    def panel_nube():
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

        pintar_nube()
        estado["pintar_nube"] = pintar_nube
        return panel(ft.Column([texto("Tu ordenador y el móvil", 16, peso="semi"),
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
                        resultado = movil_nube.sincronizar(lambda t, f=None: None)
                        cargar_recomendador()
                else:
                    # Solo intercambia votos y marcas: la app sigue usable, y el recomendador
                    # se recarga aparte solo si han llegado cambios de otros equipos
                    with candado:
                        resultado = movil_nube.sincronizar(lambda t, f=None: None)
                    if (resultado or {}).get("cambios"):
                        nuevo = Recomendador()
                        with candado:
                            viejo, estado["rec"] = estado["rec"], nuevo
                        if viejo:
                            viejo.cerrar()
                aviso((resultado or {}).get("texto") or "Sincronizado.")
            except Exception as error:
                aviso(str(error) or "No se ha podido sincronizar.")
                with candado:
                    if estado["rec"] is None and config.RUTA_BD.exists():
                        cargar_recomendador()
            finally:
                estado["sincronizando"] = False
                sincronizando.visible = False
                mostrar()
        en_hilo(tarea)

    def pantalla_sin_datos():
        lista.controls = [
            ft.Container(height=30),
            ft.Image(src="marca/simbolo.png", height=72, fit=ft.BoxFit.CONTAIN),
            texto("Bienvenido a Kinora", 24, peso="semi", text_align=ft.TextAlign.CENTER),
            texto("En el móvil, Kinora usa los datos de tu ordenador: tus votos, tus almas "
                  "gemelas, tus amigos y tus recomendaciones. Conecta el mismo Google Drive "
                  "que en Kinora del ordenador (Ajustes > Copia en Google Drive) y los traigo.",
                  14, C["GRIS"], text_align=ft.TextAlign.CENTER),
            panel_nube()]
        page.update()

    # ---------- ficha a pantalla completa ----------

    def abrir_ficha(pid):
        rec = estado["rec"]
        with candado:
            f = rec.ficha(pid)
        cuerpo = ft.ListView(expand=True, spacing=14, padding=ft.Padding(16, 6, 16, 30))

        def pintar_ficha():
            with candado:
                f.update(rec.ficha(pid))
            datos = " · ".join(str(x) for x in (f.get("anio"), f.get("pais"),
                               f"{f['duracion']} min" if f.get("duracion") else None) if x)
            piezas = [ft.Row([poster(poster_grande(f.get("poster")), 150, 225, 18),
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
            piezas.append(panel(ft.Column([texto("Tu nota", 15, peso="semi"),
                                           selector_nota(), fila_marcas()], spacing=12)))
            if f.get("sinopsis"):
                piezas.append(texto(f["sinopsis"], 14, max_lines=12,
                                    overflow=ft.TextOverflow.ELLIPSIS))
            piezas += [x for x in (bloque_donde(), bloque_amigos(), bloque_recuerda()) if x]
            cuerpo.controls = piezas
            page.update()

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
            aviso(f"Votada con un {n}. Al sincronizar irá a tu ordenador, y él la pasa a "
                  "FilmAffinity.")
            pintar_ficha()
            sincronizar_en_silencio()

        def quitar():
            with candado:
                rec.quitar_voto(pid)
            pintar_ficha()
            sincronizar_en_silencio()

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
                              on_click=lambda e: marcar(None if marca == "vista" else "vista"))],
                spacing=8, wrap=True)

        def marcar(marca):
            with candado:
                if marca:
                    rec.marcar(pid, marca)
                else:
                    rec.quitar_marca(pid)
            pintar_ficha()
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

        vista_detalle(f"/ficha/{pid}", f["titulo"] or "", cuerpo)
        en_hilo(buscar_en_jellyfin)
        cuerpo.controls = [cargando()]
        page.update()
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

    def sincronizar_en_silencio():
        """Tras votar o marcar, sube los cambios (si hay Drive conectado) sin molestar."""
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
            page.update()

    def vista_detalle(ruta, titulo, cuerpo):
        """Una pantalla a pantalla completa (ficha, muro), con flecha para volver."""
        arriba = ft.Container(ft.Row([
            ft.IconButton(ft.Icons.ARROW_BACK, icon_color=C["TEXTO"],
                          on_click=lambda e: cerrar_vista()),
            texto(titulo, 17, peso="semi", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                  expand=True)], spacing=4), padding=ft.Padding(6, 8, 12, 0))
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

    def cargar_recomendador():
        if config.RUTA_BD.exists():
            estado["rec"] = Recomendador()

    page.views.clear()
    # En las capturas, la barra de abajo va dentro de la pantalla (para que salga en la foto)
    foto_raiz = ft.Screenshot(ft.Container(
        ft.Column([cabecera, aviso_version, lista] + ([barra] if CAPTURAS else []), spacing=0,
                  expand=True),
        bgcolor=C["FONDO"], expand=True), expand=True)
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
        foto("1-para-ti", 6)
        for i, nombre in ((1, "2-sugerencias"), (2, "3-buscar"), (3, "4-diario"), (4, "5-yo")):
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
    finally:
        threading.Timer(3, lambda: os._exit(0)).start()


if __name__ == "__main__":
    ft.run(main, assets_dir=str(CARPETA_APP / "assets"))
