"""
Cine Joyas: novedades de cada versión, para enseñarlas al abrir la app tras actualizar.

La más nueva va primero. Al publicar una versión, añade aquí su entrada (texto breve, para
cualquier usuario) antes de cambiar config.VERSION.

Uso en la consola:
    python novedades.py          -> todas las novedades
    python novedades.py 1.1.2    -> las que hay desde la 1.1.2 (sin incluirla)
"""
import sys

import config

CLAVE_VISTA = "version_vista"     # ajuste: última versión cuyas novedades se enseñaron

NOVEDADES = [
    ("1.9.0", [
        "Android: Kinora sigue leyendo FilmAffinity con la app cerrada (y la pantalla "
        "apagada). Mientras trabaja verás una notificación fija, que es lo que Android pide; "
        "cuando todo está al día, lo dice y el móvil duerme. Se apaga en Yo.",
    ]),
    ("1.8.1", [
        "Android sin ordenador: «Entrar en FilmAffinity» (en Yo). Escribes tu usuario y "
        "contraseña en la propia página de FilmAffinity (Kinora no los ve) y, con esa "
        "sesión, el móvil encuentra tus almas gemelas nuevas, lee tus amigos y pone en "
        "FilmAffinity los votos que haces en el móvil.",
    ]),
    ("1.8.0", [
        "Android sin ordenador: pon tu usuario de FilmAffinity (o, si ya traes tus datos, "
        "Yo > «Actualizar desde el móvil») y el propio móvil lee tus votos, lo nuevo de tus "
        "almas gemelas, las corrientes, las fichas y TMDb, al mismo ritmo prudente que el "
        "ordenador, mientras Kinora está abierto.",
        "Android: en modo sin ordenador, Google Drive es solo la copia de seguridad: el móvil "
        "sube la suya una vez al día y nunca la cambia por la del ordenador.",
    ]),
    ("1.7.3", [
        "Android: las fichas ya no se hacen esperar la primera vez: lo que necesitan (su "
        "familia, «Te recordará a…», la estética) se prepara en segundo plano al abrir Kinora.",
    ]),
    ("1.7.2", [
        "Android: el Diario enseña todo tu historial de votos, del más reciente al más "
        "antiguo y con el mes de cabecera, o el resumen de cada mes o año que elijas.",
        "Android: «Ver árbol completo» en la ficha: padres, abuelos y bisabuelos de la "
        "película, y sus hijas, nietas y bisnietas.",
        "Android: más fluida. Votar ya no redibuja la ficha, la ficha aparece al momento y "
        "se completa sola, y al volver a una pestaña sale tal como la dejaste.",
        "Android: al aceptar en Google vuelves solo a Kinora, y una barra te enseña cómo va "
        "la bajada de tus datos.",
    ]),
    ("1.7.1", [
        "Android: toca el póster de una ficha para ver su galería de fotogramas y carteles.",
        "Android: «Buscar también en TMDb» encuentra películas y personas que aún no están "
        "en tu base de datos, con su ficha (Me interesa, listas, dónde verla, reparto, "
        "recomendadas). Las páginas de cada persona enseñan también el resto de su "
        "filmografía.",
        "Android: en la ficha, su estética (la paleta de sus fotogramas) y «De estética "
        "parecida».",
        "Android sin ordenador: quien no usa Kinora en el PC puede empezar en el móvil sin "
        "FilmAffinity, votando películas conocidas y recibiendo recomendaciones de TMDb.",
    ]),
    ("1.7.0", [
        "Android, mucho más completo: en Para ti eliges Películas, Documentales, Series o "
        "Volver a ver (con «Retirar»), y filtras por Gratis, Lo puedo ver hoy, Joyas poco "
        "conocidas y década.",
        "Android: nueva sección «Mi cine» con Me interesan, tus listas (crear, añadir desde "
        "la ficha, quitar, borrar), el Diario y los Retos.",
        "Android: la ficha trae reparto y equipo, géneros, corrientes y temas, relacionadas, "
        "su árbol, la saga y tus almas gemelas que la han visto; y se puede añadir a una lista.",
        "Android: páginas de cada persona, corriente, maratón y alma gemela; Sugerencias con "
        "Maratones y Corrientes para ti; el buscador encuentra también personas; y en Yo, "
        "Mis plataformas.",
        "Android: lo que cambias en el móvil (plataformas, retiradas, retos) ya no se pierde "
        "al bajar una copia nueva del ordenador.",
    ]),
    ("1.6.4", [
        "«Ver en VLC»: si una película está en tu Jellyfin (o en el de un amigo), su ficha "
        "tiene un botón que la abre en VLC con el archivo original y sus subtítulos, y "
        "sigue por donde lo dejaste. Si tu conexión no da para el original, Kinora elige "
        "una calidad que quepa.",
        "En el ordenador, Kinora vigila VLC mientras ves la película: si se queda cargando, "
        "baja la calidad sola y sigue en el mismo punto. Al acabar, la marca como vista en "
        "Jellyfin y te pide la nota.",
        "Varios Jellyfin a la vez: en Ajustes (ordenador) o en Yo (móvil) conecta el tuyo y "
        "los de tus amigos con su dirección, usuario y contraseña. Kinora busca la película "
        "en todos.",
        "Hace falta tener VLC instalado (videolan.org, o Google Play en el móvil).",
    ]),
    ("1.6.3", [
        "Android: «Conectar con Google» ya abre el navegador (antes daba un error).",
        "Android: avisa cuando hay una versión nueva, con un botón para descargarla; se "
        "instala encima sin perder nada. También en Yo > «Buscar actualizaciones».",
        "Puente con Letterboxd (Ajustes, debajo de «Tus amigos de FilmAffinity»): si tienes "
        "cuenta allí, pon tu usuario y Kinora te propone pasar a FilmAffinity las notas que "
        "pongas en Letterboxd (también salen en «Hoy en Kinora»), y te prepara un archivo "
        "para llevar tus notas de FilmAffinity a Letterboxd. Sin usuario, no hace nada.",
    ]),
    ("1.6.2", [
        "Kinora para Android: descarga el APK desde la página de la versión en GitHub. "
        "Usa los datos de tu ordenador a través de tu Google Drive: tus votos y marcas del "
        "móvil vuelven al ordenador, y él los pasa a FilmAffinity.",
        "«Enlazar el móvil (QR)», en Copia en Google Drive: conecta Kinora del móvil a tu "
        "Drive apuntando la cámara a un código, sin iniciar sesión en Google en el móvil.",
        "El APK pesa mucho menos (unos 57 MB en vez de 147): solo lleva lo de los móviles "
        "actuales (arm64).",
        "En el móvil, al abrir solo se baja la copia completa del ordenador cuando hay una "
        "nueva; si no, se intercambian los votos sin parar la app.",
    ]),
    ("1.6.1", [
        "«Actividad de tus amigos»: lo que van votando tus amigos de FilmAffinity, del más "
        "nuevo al más antiguo y agrupado por días (hoy, ayer, esta semana...), con su "
        "póster y su nota. Se abre desde «Hoy en Kinora», en Sugerencias.",
        "Con algo de cotilleo: si coincidís («los dos le disteis un 9»), si no podéis estar "
        "más lejos, las rachas («Bitax lleva 6 películas este fin de semana») y la primera "
        "película que vota de un director que te encanta.",
        "Lo más jugoso también sale en «Hoy en Kinora».",
        "Los votos de tus amigos se miran una vez al día, para que «ayer» sea ayer de "
        "verdad.",
        "Tu título de personaje (en Tu nivel) refleja ahora el conjunto de tus gustos: "
        "sale de la película que mejor reúne tus rasgos dominantes, no de tu nota más alta "
        "suelta.",
        "Las listas también viajan entre tus equipos con la copia en Google Drive.",
    ]),
    ("1.6.0", [
        "Cine Joyas ahora se llama Kinora, con un aspecto nuevo: tema oscuro por defecto, "
        "letra Outfit y acento ámbar. Si lo prefieres claro, o igual que Windows, se cambia "
        "en Ajustes > Aspecto. Tus datos, votos y ajustes siguen donde estaban.",
        "«Hoy en Kinora», arriba en Sugerencias: cada día, unas pocas líneas con lo nuevo "
        "para ti. Lo que han votado tus amigos y no has visto («Travis le ha dado un 9 "
        "a…»), las películas que suben a lo alto de tus recomendaciones, lo que acaba de "
        "llegar gratis o a tus plataformas, el reencuentro del día y cómo va tu reto. Si "
        "no hay nada nuevo, «La propuesta de hoy». Cada línea abre su ficha.",
        "Tus amigos de FilmAffinity se leen solos: en cuanto hay sesión, si nunca se "
        "leyeron o hace más de una semana. Kinora te avisa de quién ha entrado y quién ya "
        "no está. El botón de Ajustes sigue ahí para leerlos al momento.",
        "Los votos de tus amigos llegan repartidos, unas pocas páginas cada vez entre lo "
        "demás, para no forzar a FilmAffinity. Primero lo más reciente de todos; después, "
        "una vez por semana, solo lo nuevo de cada uno.",
    ]),
    ("1.5.0", [
        "Tu nivel de cinéfilo, del 1 al 300, con un título de cine que te asigna la app "
        "según lo que más te gusta («Replicante Nexus-6 de la lluvia de Los Ángeles», "
        "«Vigilante del Hotel Overlook»...) y un rango que sube con el nivel, de "
        "«Figurante de Cinecittà» a «Ciudadano Kane». Con atributos y logros, en el "
        "Diario y en Ajustes, donde puedes ponerte un alias.",
        "«Te recordará a…» en cada ficha: películas parecidas en la historia, en la forma de "
        "contar (narrador poco fiable, giro final, cuarta pared...), en la estética y en "
        "quién las hizo, con el porqué.",
        "Looks con nombre («teal & orange», «verdoso», «noir de alto contraste»...) en la "
        "ficha y la estantería «Por su look» en Sugerencias.",
        "Tus amigos de FilmAffinity: en cada ficha, cuáles la han visto y su nota, y «Lo que "
        "más gusta a tus amigos» en Sugerencias.",
        "Kinora sin FilmAffinity: para quien no tiene cuenta. Eliges tus géneros, "
        "votas películas conocidas de una cuadrícula y con 20 votos te recomienda a partir "
        "de TMDb, con el porqué de cada una.",
        "Aviso legal y atribuciones (con el logo de TMDB y JustWatch) en Ajustes > Acerca "
        "de Kinora y en la bienvenida.",
    ]),
    ("1.4.0", [
        "Dónde verla: en cada ficha, las plataformas de España donde está, separadas en "
        "suscripción, gratis, alquiler y compra.",
        "«Mis plataformas» en Ajustes: marca las que tienes y la casilla «Lo puedo ver hoy» "
        "enseñará solo lo que está en ellas. Las tarjetas te dicen «En Filmin» cuando "
        "está en una de las tuyas.",
        "Lo gratuito, a la vista: «Gratis en RTVE Play» (o 3Cat, Plex, Pluto TV, Rakuten TV "
        "con anuncios...) en tarjetas y fichas, la casilla «Gratis» para ver solo eso y, en "
        "Sugerencias, «Gratis y para ti». «Lo puedo ver hoy» también cuenta lo gratuito.",
        "Mis listas: crea tus propias listas («Ciclo Kurosawa», «Para Navidad»...), añade "
        "películas desde la ficha o las tarjetas y mira cuántas llevas vistas. Están dentro "
        "de «Me interesan».",
        "Retos: una película de cada década, un clásico al mes, la filmografía de un "
        "director, tu reto anual... con su progreso y propuestas para completarlos.",
    ]),
    ("1.3.0", [
        "«Volver a ver» es mucho más larga y cambia cada vez que entras: reencuentros con "
        "películas que te gustaron hace años y segundas oportunidades para las que no.",
        "Arriba, una segunda oportunidad destacada, con el porqué: tu nota, la de "
        "FilmAffinity y lo que tiene que ver con tus gustos de ahora.",
        "«Retirar de Volver a ver» quita una película de esa lista. Las retiradas se pueden "
        "recuperar desde «Ver las que retiraste».",
        "Nueva pestaña «Diario»: lo que has visto cada mes y cada año, con un resumen "
        "(tu media, la mejor y la peor, directores, géneros, descubrimientos y primeras "
        "veces) y la lista día a día.",
        "El número de versión se ve en la barra de arriba y en Ajustes.",
        "Esta pantalla: al actualizar, verás aquí lo nuevo. También se puede consultar en Ajustes.",
    ]),
    ("1.2.0", [
        "Al empezar, la app te pregunta tus géneros y corrientes favoritos.",
        "Maratones también por corrientes, a mano desde arriba de Sugerencias.",
        "En cada ficha, «Su árbol»: lo que vino antes y lo que vino después de esa película.",
        "«De estética parecida»: películas con fotografía, diseño y vestuario afines.",
        "Sugerencias sin fin: muchos más «Porque te gustó…», distintos en cada visita.",
    ]),
    ("1.1.2", [
        "Las series documentales pasan a Documentales.",
        "Más documentales y series de tus almas gemelas desde la primera descarga.",
    ]),
    ("1.1.1", [
        "Las maratones solo proponen películas.",
        "Nombres clave sin repetidos y flecha para volver atrás desde ellos.",
    ]),
    ("1.1.0", [
        "Corrientes de cine: vecinas, puentes, nombres clave, maratones y «Corrientes para ti».",
        "Tus géneros y corrientes favoritos pesan en las recomendaciones.",
        "En las fichas, los géneros y las palabras clave se pueden pulsar.",
    ]),
]


def _numeros(version):
    try:
        return tuple(int(x) for x in str(version).strip().lstrip("v").split("."))
    except ValueError:
        return (0,)


def desde(vista, hasta=None):
    """Las novedades posteriores a «vista» y hasta la versión actual, la más nueva primero.
    Sin «vista» (quien venía de una versión sin esta pantalla): solo la actual."""
    hasta = _numeros(hasta or config.VERSION)
    validas = [(v, l) for v, l in NOVEDADES if _numeros(v) <= hasta]
    if not vista:
        return validas[:1]
    return [(v, l) for v, l in validas if _numeros(v) > _numeros(vista)]


def todas(hasta=None):
    hasta = _numeros(hasta or config.VERSION)
    return [(v, l) for v, l in NOVEDADES if _numeros(v) <= hasta]


def pendientes():
    """Lo que hay que enseñar al abrir (lista vacía si ya se vio)."""
    vista = config.leer(CLAVE_VISTA)
    if vista == config.VERSION:
        return []
    return desde(vista)


def marcar_vistas():
    config.guardar(CLAVE_VISTA, config.VERSION)


if __name__ == "__main__":
    lista = desde(sys.argv[1]) if len(sys.argv) > 1 else todas(hasta="99")
    for version, cosas in lista:
        print(f"Kinora {version}")
        for c in cosas:
            print(f"  - {c}")
        print()
