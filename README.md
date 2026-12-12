# 💎 Cine Joyas

**Un recomendador de cine para usuarios de FilmAffinity.** Lee tus votos y los de tus almas
gemelas y te propone joyas poco conocidas, clásicos, corrientes de culto, documentales,
series y películas que merece la pena volver a ver. Pensado para el cine de videoclub, no
para el último estreno de la plataforma de turno.

> Proyecto personal y sin ánimo de lucro. No está afiliado a FilmAffinity, TMDB, JustWatch
> ni Jellyfin, ni cuenta con su aval. Cada persona usa su propia cuenta; sus datos se guardan
> solo en su equipo (y, si lo activa, en su Google Drive). No redistribuye datos de FilmAffinity.

<!-- Capturas: guárdalas en docs/capturas/ con estos nombres y se verán aquí -->
![Recomendaciones](docs/capturas/recomendaciones.png)
![Ficha de una película](docs/capturas/ficha.png)

## Qué hace

- **Recomendaciones explicadas.** Cada película dice por qué te la propone:
  *«3 almas gemelas le dan 9 o más · Mario Bava · giallo · joya poco conocida»*.
- **Pestañas:** Recomendadas, Sugerencias, Me interesan, Documentales, Series y Volver a ver.
  Las recomendaciones se filtran por década (o «Clásicos», antes de 1970), país y «Solo joyas
  poco conocidas». Tus almas gemelas se abren desde su estantería en Sugerencias.
- **Buscador:** títulos, directores y actores de tu base de datos y, debajo, más personas y
  películas de TMDb. Todo se abre dentro de la aplicación: lo que aún no está en tu base de
  datos tiene una ficha hecha con TMDb (nunca se abre FilmAffinity en el navegador).
- **Al cerrar la ventana** pregunta si seguir actualizando en segundo plano; si sigue, deja un
  icono junto al reloj (abrir, revisar ahora o detener del todo). Se puede fijar en Ajustes.
- **Me interesan:** tu lista de películas que quieres ver pronto (botón «Me interesa» en
  cada recomendación y ficha); al votarlas salen solas.
- **Sugerencias:** estanterías de «Porque te gustó X», lo que adoran tus almas gemelas y
  estrenos recientes (cines y plataformas, de TMDb) que encajan con tus gustos.
- **Siempre al día:** sigue actualizando en segundo plano aunque cierres la ventana (tus votos
  nuevos cada 3 horas) y, si quieres, empieza solo al encender el equipo. Se cambia en Ajustes.
- **Volver a ver:** películas que votaste bajo hace años y que hoy probablemente valorarías mejor.
- **Almas gemelas:** cuánto coincides con cada una y qué adoran que tú no has visto.
- **Fichas al estilo FilmAffinity:** galería de fotogramas y carteles (pasa el ratón por el póster), reparto, guion, música y productoras, todos pulsables;
  sagas, secuelas y remakes; dónde verla en España; y las notas de tus almas gemelas.
- **Filtros** por década y por país.
- **Vota desde la ficha** del 1 al 10, con un clic: el voto se pone también en tu cuenta de
  FilmAffinity.
- **Jellyfin (opcional):** qué ver de tu propia biblioteca, ordenado para ti.
- **Google Drive (opcional):** copia de seguridad y los mismos datos en varios equipos.

### Atajos de teclado

- **Flechas arriba/abajo, Re Pág/Av Pág, Inicio/Fin** (y la barra espaciadora): recorren la lista; al acercarte al final se cargan más películas.
- **Alt + flecha izquierda**: atrás.
- En la galería, **flechas izquierda/derecha** (o arrastrar la imagen con el ratón) para pasar las fotos y **Esc** para volver a la ficha.

## Instalación (Windows)

1. Descarga `CineJoyas-…-windows-portable.zip` de la página de
   [versiones](../../releases).
2. Descomprímelo donde quieras, por ejemplo en `Documentos`.
3. Abre **`Cine Joyas.exe`**.

No hace falta instalar nada más. Como el programa no va firmado, Windows puede avisar de
«editor desconocido»: pulsa *Más información → Ejecutar de todas formas*.

### La primera vez

1. Pulsa **Conectar con FilmAffinity**. Se abre una ventanita con la página normal de
   FilmAffinity: inicia sesión como siempre (la aplicación no ve tu contraseña). Al entrar,
   Cine Joyas lee quién eres y quiénes son tus almas gemelas, y la ventanita se cierra sola.
2. Eso es todo: en unos minutos tendrás tus votos y ya podrás ver recomendaciones; el resto
   (las favoritas de tus almas gemelas, las fichas) se completa en segundo plano.

La versión portable ya trae una clave de TMDb. Si ejecutas el código con Python, necesitas
la tuya, gratuita: crea una cuenta en [TMDb](https://www.themoviedb.org/), entra en
*Ajustes → API* y copia el «API Read Access Token».

Si la ventanita no funciona en tu equipo, en *Otras formas de empezar* puedes elegir
[tu página de almas gemelas](https://www.filmaffinity.com/es/soulmates.php) guardada con
`Ctrl + S`, o escribir solo tu número de usuario.

## Cómo consulta FilmAffinity

FilmAffinity no tiene API pública, así que la aplicación lee sus páginas públicas **como lo
haría una persona: despacio**. Hace unas 45 peticiones por hora, sin rachas, y si
FilmAffinity pide que pare, se detiene durante horas. Por eso la primera descarga completa
puede llevar un día, aunque las recomendaciones están disponibles mucho antes.

Para saber quién eres y quiénes son tus almas gemelas, abre la página de FilmAffinity en
una ventanita de navegador donde inicias sesión tú: el captcha lo pasas tú, como siempre,
y la sesión se guarda solo en tu equipo (`datos\navegador`).
Con esa misma sesión, los votos que pones en la aplicación se pasan a tu cuenta de
FilmAffinity uno a uno, eligiendo la nota en la ficha como lo harías tú (se puede
desactivar en Ajustes).

Todo lo demás se completa con fuentes abiertas que sí lo permiten:
[TMDb](https://www.themoviedb.org/) (géneros, palabras clave, repartos, recomendaciones) y
[Wikidata](https://www.wikidata.org/) (correspondencias, sagas, secuelas y remakes).

La aplicación no usa proxies, no se salta ninguna protección y no comparte ni publica datos
de FilmAffinity. Cada persona descarga solo lo suyo, para su propio uso.

## Tus datos

Todo se guarda **en tu equipo**, en la carpeta `datos` junto al programa: una base de datos
SQLite con tus votos y lo descargado. Tus claves (Jellyfin, Google y, si
quieres, tu propia clave de TMDb) van en un archivo `.env` en la misma carpeta, y la sesión de FilmAffinity en
`datos\navegador`. La aplicación no envía tus datos a nadie. Si conectas Google
Drive, la copia va a una carpeta oculta de **tu** Drive que solo ve esta aplicación.

**Actualizaciones:** al abrirse, una vez al día, pregunta a GitHub cuál es la última versión
publicada (no envía nada tuyo). Si hay una nueva, avisa arriba; con «Actualizar ahora» la
descarga, se cierra, copia los archivos nuevos encima (la carpeta `datos` no se toca) y se
vuelve a abrir.

**Publicar una versión nueva:** sube `VERSION` en `config.py`, haz commit en `main` y
crea la etiqueta con ese número (`git tag v1.2.0` y `git push origin main v1.2.0`).
GitHub construye el ejecutable solo (`.github/workflows/publicar.yml`) y lo publica en
*Releases*; las copias instaladas lo ven al abrirse. Para que el ejecutable lleve la clave
de TMDb y la app de Google, guárdalas como secretos del repositorio (`TMDB_TOKEN`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`). Sin `TMDB_TOKEN` no construye nada: la
versión se sube a mano (una release con esa etiqueta y el zip de `construir.ps1`
adjunto). El repositorio debe ser público: si no,
nadie puede descargarlo ni la aplicación puede ver las versiones nuevas.

## Para desarrolladores

Python 3.13 + [Flet](https://flet.dev/) (interfaz), SQLite, requests y BeautifulSoup.

```powershell
git clone https://github.com/juanjomoranmoran-lang/cine-joyas.git
cd cine-joyas
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python cine_joyas.py
```

Construir la versión portable: `.\construir.ps1` (deja el zip en `dist\`).

| Archivo | Qué hace |
|---|---|
| `cine_joyas.py` | Punto de entrada (ventana y scripts empaquetados) |
| `ventana.py` | Interfaz: listas, fichas, bienvenida, ajustes |
| `recomendador.py` | El corazón: perfil de gustos, almas gemelas y puntuación |
| `gestor_descargas.py` | Cola de descargas de FilmAffinity a ritmo seguro |
| `descargar_votos.py`, `descargar_corrientes.py`, `enriquecer_fichas.py` | Lectura de las páginas de FilmAffinity |
| `completar_tmdb.py`, `completar_creditos.py`, `completar_colecciones.py` | Datos de TMDb |
| `wikidata.py`, `relaciones_wikidata.py` | Correspondencias y relaciones de Wikidata |
| `jellyfin.py`, `nube.py`, `diario.py` | Jellyfin, Google Drive y sincronización de votos |
| `conectar_fa.py` | Ventanita «Conectar con FilmAffinity» (pywebview) |
| `votar_fa.py` | Pasa a tu cuenta de FilmAffinity los votos que pones en la aplicación |
| `segundo_plano.py` | Lanza y sigue el gestor en segundo plano; arranque con Windows |
| `actualizar.py` | Busca versiones nuevas en GitHub y se actualiza sola |
| `bandeja.py` | Icono junto al reloj mientras se actualiza con la ventana cerrada |
| `estrenos.py` | Estrenos recientes de TMDb para la sección Sugerencias |
| `al_momento.py` | Reparto, equipo, filmografías e imágenes (galería) de TMDb, al momento |
| `config.py` | Usuario, ajustes y claves |

## Licencia

[MIT](LICENSE). Los datos de películas pertenecen a sus fuentes.

This product uses the TMDB API but is not endorsed or certified by TMDB. Los datos de
«Dónde verla» son de JustWatch, a través de TMDB.
