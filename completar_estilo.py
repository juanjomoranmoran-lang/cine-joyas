"""
La huella visual de cada película: cómo se ve, medido en sus fotogramas de TMDb.

De cada película pide a TMDb (una sola petición) sus imágenes y su equipo técnico completo,
y de ahí saca:
  - El diseño de producción y el vestuario (completan la autoría: dirección, fotografía,
    montaje y música ya estaban).
  - Hasta 4 fotogramas sin texto, en tamaño pequeño (w300, unos 20 KB), de los que mide:
    si es en blanco y negro, saturación, brillo, contraste, temperatura de color (cálida o
    fría), en qué tonos se reparte el color y su paleta (los 5 colores dominantes).

No guarda las imágenes, solo los números. Solo usa TMDb (nunca FilmAffinity), a ritmo
tranquilo, y solo pide lo que falta, así que se puede relanzar cuando se quiera.

Uso:  python completar_estilo.py [minutos]     (por defecto, 20 minutos por tanda)
Primero tus películas (las que más te gustaron antes), luego las candidatas.
"""
import colorsys
import io
import json
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import requests
from PIL import Image, ImageStat

import config
import completar_creditos
import completar_tmdb
from descargar_votos import RUTA_BD

IMAGENES = "https://image.tmdb.org/t/p/w300"
MAX_FOTOGRAMAS = 4
TONOS = 12                      # el círculo de color, en porciones de 30 grados
PAUSA = 0.15                    # segundos entre películas: TMDb admite mucho más

ESQUEMA = """
CREATE TABLE IF NOT EXISTS estilo_visual (
    fa_id INTEGER PRIMARY KEY, fotogramas INTEGER, bn REAL, saturacion REAL, brillo REAL,
    contraste REAL, calidez REAL, tonos TEXT, paleta TEXT, fecha TEXT
);
CREATE TABLE IF NOT EXISTS imagenes (fa_id INTEGER PRIMARY KEY, datos TEXT, fecha TEXT);
"""

# Puestos de TMDb que completan la autoría visual (el resto ya los guarda completar_creditos)
ROLES_ARTE = {"Production Design": "Diseño de producción", "Costume Design": "Vestuario"}


# ---------- medir un fotograma ----------

def medir(imagen):
    """Rasgos de un fotograma (PIL.Image): diccionario de números entre 0 y 1."""
    img = imagen.convert("RGB")
    img.thumbnail((160, 160))
    gris = img.convert("L")
    hsv = img.convert("HSV")
    h, s, v = (list(c.getdata()) for c in hsv.split())
    n = len(h)
    sat = sum(s) / (255 * n)
    r, g, b = ImageStat.Stat(img).mean
    tonos = [0.0] * TONOS
    peso_total = 0.0
    for hh, ss, vv in zip(h, s, v):
        peso = ss * vv
        if peso > 900:                    # los grises y las sombras no tienen tono
            tonos[hh * TONOS // 256] += peso
            peso_total += peso
    tonos = [t / peso_total for t in tonos] if peso_total else tonos
    # Blanco y negro (o virado: sepia, azulado): poco color, y el que hay, de un solo tono
    concentrado = max(tonos) if peso_total else 1.0
    monocromo = sat < 0.07 or (sat < 0.18 and concentrado > 0.8)
    return {
        "bn": 1.0 if monocromo else 0.0,
        "saturacion": sat,
        "brillo": ImageStat.Stat(gris).mean[0] / 255,
        "contraste": ImageStat.Stat(gris).stddev[0] / 128,
        "calidez": (r - b) / 255,
        "tonos": tonos,
    }


def paleta(imagenes, colores=5):
    """Los colores dominantes de unos fotogramas: [(«#rrggbb», proporción)]."""
    piezas = []
    for im in imagenes:
        im = im.convert("RGB")
        im.thumbnail((120, 120))
        piezas.append(im)
    ancho = sum(p.width for p in piezas)
    alto = max(p.height for p in piezas)
    lienzo = Image.new("RGB", (ancho, alto))
    x = 0
    for p in piezas:
        lienzo.paste(p, (x, 0))
        x += p.width
    lienzo = lienzo.crop((0, 0, x, min(p.height for p in piezas)))
    q = lienzo.quantize(colors=colores, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    cuenta = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in cuenta)
    salida = []
    for c, i in cuenta:
        rr, gg, bb = pal[3 * i:3 * i + 3]
        salida.append(("#%02x%02x%02x" % (rr, gg, bb), round(c / total, 3)))
    # De oscuro a claro dentro de lo que pesa cada uno: la franja se lee mejor
    return salida


def huella(imagenes):
    """Media de los rasgos de varios fotogramas, más la paleta."""
    medidas = [medir(im) for im in imagenes]
    n = len(medidas)
    datos = {k: sum(m[k] for m in medidas) / n
             for k in ("bn", "saturacion", "brillo", "contraste", "calidez")}
    datos["tonos"] = [sum(m["tonos"][i] for m in medidas) / n for i in range(TONOS)]
    datos["paleta"] = paleta(imagenes)
    datos["fotogramas"] = n
    return datos


# ---------- pedir a TMDb ----------

def _sesion():
    token = config.token_tmdb()
    if not token:
        return None
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
    return s


def conectar():
    bd = sqlite3.connect(RUTA_BD, timeout=60)
    bd.executescript(completar_creditos.ESQUEMA)
    bd.executescript(ESQUEMA)
    return bd


def _guardar_arte(bd, fa_id, d):
    for m in (d.get("credits") or {}).get("crew", []):
        rol = ROLES_ARTE.get(m.get("job"))
        if rol:
            bd.execute("INSERT INTO personas VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                       "nombre = excluded.nombre, foto = COALESCE(excluded.foto, foto)",
                       (m["id"], m.get("name"), m.get("profile_path")))
            bd.execute("INSERT OR IGNORE INTO creditos VALUES (?, ?, ?, 0, NULL)",
                       (fa_id, m["id"], rol))


def _guardar_galeria(bd, fa_id, imagenes):
    """Aprovecha la petición para dejar lista la galería de la ficha (como al_momento)."""
    if bd.execute("SELECT 1 FROM imagenes WHERE fa_id = ?", (fa_id,)).fetchone():
        return

    def ordenar(lista, maximo, preferido=None):
        lista = sorted(lista, key=lambda i: (
            i.get("iso_639_1") != preferido if preferido else False,
            -(i.get("vote_average") or 0), -(i.get("vote_count") or 0)))
        return [{"ruta": i["file_path"], "ancho": i.get("width"), "alto": i.get("height")}
                for i in lista[:maximo]]
    fondos = imagenes.get("backdrops", [])
    escenas = [i for i in fondos if not i.get("iso_639_1")] or fondos
    datos = {"fotogramas": ordenar(escenas, 40), "carteles": ordenar(
        imagenes.get("posters", []), 12, "es")}
    bd.execute("INSERT OR REPLACE INTO imagenes VALUES (?, ?, ?)",
               (fa_id, json.dumps(datos), date.today().isoformat()))


def una(fa_id, sesion=None, bd=None):
    """Calcula la huella de una película. True si ha podido (con o sin fotogramas)."""
    propia_bd = bd is None
    bd = bd or conectar()
    sesion = sesion or _sesion()
    try:
        if not sesion:
            return False
        fila = bd.execute("SELECT tmdb_pelicula FROM correspondencias WHERE fa_id = ?",
                          (fa_id,)).fetchone()
        tmdb_id = fila[0] if fila else None
        if not tmdb_id:
            fila = bd.execute("SELECT tmdb_id FROM tmdb WHERE fa_id = ? AND tipo = 'pelicula'",
                              (fa_id,)).fetchone()
            tmdb_id = fila[0] if fila else None
        if not tmdb_id:
            return False
        try:
            r = completar_tmdb.pedir(sesion, f"/movie/{tmdb_id}",
                                     append_to_response="images,credits",
                                     include_image_language="es,null,en")
        except requests.RequestException:
            return False
        if r.status_code == 401:
            raise SystemExit("TMDb rechaza el token: revisa la clave en Ajustes")
        if r.status_code != 200:
            bd.execute("INSERT OR REPLACE INTO estilo_visual (fa_id, fotogramas, fecha) "
                       "VALUES (?, 0, ?)", (fa_id, date.today().isoformat()))
            bd.commit()
            return True
        d = r.json()
        imagenes = d.get("images") or {}
        fondos = imagenes.get("backdrops", [])
        # Los fotogramas sin texto (sin idioma) son escenas; los más valorados primero
        escenas = sorted([i for i in fondos if not i.get("iso_639_1")],
                         key=lambda i: (-(i.get("vote_count") or 0),
                                        -(i.get("vote_average") or 0)))
        def bajar(i):
            try:
                rr = sesion.get(IMAGENES + i["file_path"], timeout=20)
                if rr.status_code == 200:
                    im = Image.open(io.BytesIO(rr.content))
                    im.load()
                    return im
            except (requests.RequestException, OSError):
                pass
            return None
        # Los fotogramas, a la vez (son del servidor de imágenes, no de la API)
        with ThreadPoolExecutor(MAX_FOTOGRAMAS) as hilos:
            fotos = [im for im in hilos.map(bajar, escenas[:MAX_FOTOGRAMAS]) if im]
        hoy = date.today().isoformat()
        _guardar_arte(bd, fa_id, d)
        _guardar_galeria(bd, fa_id, imagenes)
        if fotos:
            h = huella(fotos)
            bd.execute("INSERT OR REPLACE INTO estilo_visual VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (fa_id, h["fotogramas"], h["bn"], h["saturacion"], h["brillo"],
                        h["contraste"], h["calidez"],
                        json.dumps([round(t, 4) for t in h["tonos"]]),
                        json.dumps(h["paleta"]), hoy))
        else:
            bd.execute("INSERT OR REPLACE INTO estilo_visual (fa_id, fotogramas, fecha) "
                       "VALUES (?, 0, ?)", (fa_id, hoy))
        bd.commit()
        return True
    finally:
        if propia_bd:
            bd.close()


def pendientes(bd):
    """Las películas sin huella: primero las tuyas (de más a menos nota), luego las que más
    apoyo tienen (votos de tus almas gemelas y fama)."""
    yo = config.mi_usuario()
    return [p for (p,) in bd.execute("""
        SELECT t.fa_id FROM tmdb t
        LEFT JOIN votos v ON v.pelicula_id = t.fa_id AND v.usuario_id = ?
        LEFT JOIN peliculas p ON p.id = t.fa_id
        WHERE t.tipo = 'pelicula' AND t.tmdb_id IS NOT NULL
          AND t.fa_id NOT IN (SELECT fa_id FROM estilo_visual)
        ORDER BY v.nota IS NULL, v.nota DESC,
                 (SELECT COUNT(*) FROM votos a WHERE a.pelicula_id = t.fa_id) DESC,
                 COALESCE(p.num_votos, t.votos_tmdb * 5, 0) DESC
    """, (yo,))]


def main():
    minutos = float(sys.argv[1]) if len(sys.argv) > 1 else 20
    sesion = _sesion()
    if not sesion:
        raise SystemExit("Falta la clave de TMDb")
    bd = conectar()
    lista = pendientes(bd)
    hechas_antes = bd.execute("SELECT COUNT(*) FROM estilo_visual WHERE fotogramas > 0"
                              ).fetchone()[0]
    print(f"Películas sin huella visual: {len(lista)} (ya la tienen {hechas_antes})")
    fin = time.time() + minutos * 60
    hechas = 0
    for i, fa_id in enumerate(lista, 1):
        if time.time() > fin:
            break
        if una(fa_id, sesion, bd):
            hechas += 1
        if i % 100 == 0:
            print(f"  {i}/{len(lista)}")
            sys.stdout.flush()
        time.sleep(PAUSA)
    total = bd.execute("SELECT COUNT(*) FROM estilo_visual WHERE fotogramas > 0").fetchone()[0]
    print(f"Huellas nuevas: {hechas}; con huella visual: {total}; "
          f"quedan {max(0, len(lista) - hechas)}")
    bd.close()


if __name__ == "__main__":
    main()
