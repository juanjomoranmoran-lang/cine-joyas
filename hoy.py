"""
Kinora: «Hoy en Kinora», unas pocas líneas arriba en Sugerencias que cambian cada día.

  - Votos recientes de tus amigos de lo que no has visto («Travis le ha dado un 9 a…»).
  - Lo más jugoso del muro de tus amigos (muro.py): rachas, desacuerdos, coincidencias.
  - Películas que suben a lo alto de tus recomendaciones (comparando con otro día).
  - Llegadas: lo que acaba de llegar gratis o a tus plataformas (donde_ver.llegadas).
  - El reencuentro del día (de «Volver a ver») y cómo va uno de tus retos.
  - Lo que otros módulos hayan apuntado con anadir() (p. ej. tus amigos de Letterboxd).
  - Si no hay nada nuevo: «La propuesta de hoy».
Cada línea lleva el id de su película (la ventana abre la ficha al pulsarla). La elección
depende del día: dentro del mismo día se repite, al siguiente cambia.

Para que otro módulo añada líneas (desde cualquier proceso; se guardan en cine.db):

    import hoy
    hoy.anadir("Ana ha puesto 5 estrellas a", pid=12345, titulo="Perfect Days",
               despues=" en Letterboxd.", origen="letterboxd")

Uso en la consola:
    python hoy.py        -> las líneas de hoy
"""
import json
import random
import sqlite3
from datetime import date, timedelta

import config
from descargar_votos import RUTA_BD

LINEAS_MAX = 5
DIAS_AMIGOS = 10        # votos de amigos «recientes»: de estos últimos días
NOTA_AMIGO = 7          # ...y con esta nota o más
DIAS_LLEGADAS = 10
DIAS_EXTRA = 2          # lo que apunten otros módulos se enseña hoy y mañana
CLAVE_TOP = "hoy_top"   # ajuste: lo más alto de tus recomendaciones, de hoy y de otro día
TOP_HOY, TOP_ANTES = 10, 30
TIPOS_AMIGOS = ("amigos", "racha", "desacuerdo", "coincide")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS hoy_lineas (
    clave TEXT PRIMARY KEY, fecha TEXT, origen TEXT, texto TEXT, pid INTEGER,
    titulo TEXT, despues TEXT, peso INTEGER DEFAULT 5);
"""

TIPOS_FUERA = ("Serie de TV", "Miniserie de TV", "Episodio", "Videojuego", "Videoclip",
               "Cortometraje", "Corto", "Interactivo")


def _conectar(ruta=RUTA_BD):
    bd = sqlite3.connect(ruta, timeout=30)
    bd.executescript(ESQUEMA)
    return bd


def linea(tipo, antes, pid=None, titulo=None, despues="", **extra):
    """Una línea: «antes» + título (resaltado) + «despues»; pid abre la ficha."""
    return {"tipo": tipo, "antes": antes, "titulo": titulo, "despues": despues,
            "pid": pid, **extra}


def texto_plano(l):
    titulo = f"«{l['titulo']}»" if l.get("titulo") else ""
    return f"{l['antes']}{titulo}{l.get('despues') or ''}"


# ---------- para otros módulos ----------

def anadir(texto, pid=None, titulo=None, despues="", origen="otros", fecha=None, peso=5,
           clave=None, ruta=RUTA_BD):
    """Apunta una línea para «Hoy en Kinora» (hoy y mañana). texto: lo que va antes del
    título; titulo: se resalta y, con pid, abre la ficha; peso: más alto, más arriba (los
    votos de amigos de FilmAffinity van con 6). Con la misma clave se sustituye la de antes
    (por defecto, origen + pid + fecha: una línea por película y día)."""
    fecha = fecha or date.today().isoformat()
    clave = clave or f"{origen}:{pid or texto}:{fecha}"
    bd = _conectar(ruta)
    try:
        bd.execute("INSERT OR REPLACE INTO hoy_lineas VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (clave, fecha, origen, texto, pid, titulo, despues, peso))
        limite = (date.today() - timedelta(days=30)).isoformat()
        bd.execute("DELETE FROM hoy_lineas WHERE fecha < ?", (limite,))
        bd.commit()
    finally:
        bd.close()


def _extra(hoy, ruta=RUTA_BD):
    bd = _conectar(ruta)
    try:
        desde = (hoy - timedelta(days=DIAS_EXTRA - 1)).isoformat()
        filas = bd.execute("SELECT origen, texto, pid, titulo, despues, peso, fecha "
                           "FROM hoy_lineas WHERE fecha >= ? ORDER BY fecha DESC, peso DESC",
                           (desde,)).fetchall()
    finally:
        bd.close()
    return [linea(o or "otros", t or "", p, ti, d or "", peso=pe or 5)
            for o, t, p, ti, d, pe, _ in filas]


# ---------- cada clase de línea ----------

def _titulo(rec, pid):
    f = rec.fichas.get(pid)
    if f and f[0]:
        return f[0], f[1]
    return rec.titulos_tmdb.get(pid), None


def _es_pelicula(rec, pid):
    f = rec.fichas.get(pid)
    return bool(f and f[0] and f[3] not in TIPOS_FUERA
                and "episodio" not in (f[0] or "").lower())


def _cuando(fecha, hoy):
    try:
        dias = (hoy - date.fromisoformat(fecha)).days
    except (TypeError, ValueError):
        return ""
    return {0: " hoy", 1: " ayer"}.get(dias, f" hace {dias} días" if 1 < dias < 15 else "")


def _anio(a):
    return f" ({a})" if a else ""


def de_amigos(rec, hoy, azar, cuantas=2):
    """Votos recientes de tus amigos de FilmAffinity de lo que no has visto."""
    import amigos
    try:
        bd = amigos.conectar()
    except sqlite3.Error:
        return []
    try:
        desde = (hoy - timedelta(days=DIAS_AMIGOS)).isoformat()
        filas = bd.execute(
            "SELECT v.pelicula_id, COALESCE(a.nick, a.nombre), v.nota, v.fecha "
            "FROM votos_amigos v JOIN amigos a ON a.usuario_id = v.usuario_id "
            "WHERE v.fecha >= ? AND v.nota >= ? ORDER BY v.fecha DESC, v.nota DESC",
            (desde, NOTA_AMIGO)).fetchall()
    finally:
        bd.close()
    fuera = set(rec.votos) | rec.marcadas()
    por_peli = {}
    for pid, nombre, nota, fecha in filas:
        if pid in fuera or not _es_pelicula(rec, pid):
            continue
        por_peli.setdefault(pid, []).append((nota, nombre, fecha))
    if not por_peli:
        return []
    # Primero lo que han votado más amigos y con mejor nota; entre las buenas, sorteo del día
    orden = sorted(por_peli, key=lambda p: (-len(por_peli[p]),
                                            -max(n for n, _, _ in por_peli[p]),
                                            -int(max(f for _, _, f in por_peli[p])
                                                 .replace("-", ""))))
    elegibles = orden[:6]
    azar.shuffle(elegibles)
    elegibles.sort(key=lambda p: -len(por_peli[p]))
    salida = []
    for pid in elegibles[:cuantas]:
        votos = sorted(por_peli[pid], reverse=True)
        titulo, anio = _titulo(rec, pid)
        nota, nombre, fecha = votos[0]
        if len(votos) == 1:
            antes = f"{nombre} le ha dado un {nota} a "
            despues = _anio(anio) + _cuando(fecha, hoy) + "."
        else:
            otros = votos[1:3]
            antes = (f"{nombre} ({nota})" + "".join(
                f"{', ' if i < len(otros) - 1 else ' y '}{n} ({x})"
                for i, (x, n, _) in enumerate(otros))
                     + (f" y {len(votos) - 3} más" if len(votos) > 3 else "")
                     + " han votado ")
            despues = _anio(anio) + "."
        salida.append(linea("amigos", antes, pid, titulo, despues, peso=6))
    return salida


def del_muro(rec, hoy, cuantas=2):
    """Lo más jugoso del muro de tus amigos de los últimos días."""
    import muro
    m = muro.Muro(rec, hoy)
    salida = []
    for _, e in m.jugosas(cuantas=cuantas):
        cuando = muro.cuando(e["fecha"], hoy)
        cuando = f"{cuando}, " if cuando else ""
        if e["tipo"] == "racha":
            salida.append(linea("racha", e["texto"], None, None, "", peso=6))
            continue
        titulo, anio = m.titulo(e["pid"])
        nombre, nota = e["nombre"], e["nota"]
        if e["clase"] == "desacuerdo":
            tuya = muro._num(rec.votos[e["pid"]][0])
            salida.append(linea("desacuerdo", f"{cuando}{nombre} le dio un {nota} a ",
                                e["pid"], titulo, f"{_anio(anio)}; tú, un {tuya}."))
        elif e["clase"] == "coincide":
            salida.append(linea("coincide", f"{cuando}{nombre} y tú coincidís: un {nota} a ",
                                e["pid"], titulo, _anio(anio) + "."))
        elif e["clase"] == "director":
            director = (e["comentario"] or "").split(" que vota")[0].replace(
                "Es la primera de ", "")
            salida.append(linea("amigos", f"{cuando}{nombre} ha votado ", e["pid"], titulo,
                                f"{_anio(anio)} con un {nota}: su primera de {director}, "
                                "que a ti te encanta."))
    for l in salida:
        if l["antes"]:
            l["antes"] = l["antes"][0].upper() + l["antes"][1:]
    return salida


def que_suben(rec, hoy, ruta=RUTA_BD):
    """Películas que hoy están arriba del todo en tus recomendaciones y otro día (el último
    que se miró, antes de hoy) estaban mucho más abajo o ni aparecían."""
    try:
        guardado = json.loads(config.leer(CLAVE_TOP, ruta=ruta) or "{}")
    except ValueError:
        guardado = {}
    if guardado.get("fecha") == hoy.isoformat() and guardado.get("ids"):
        ahora = guardado["ids"]
        antes = guardado.get("antes") or {}
        razones = guardado.get("razones") or {}
    else:
        recos = rec.recomendar(_opciones(), cuantas=TOP_ANTES)
        ahora = [r["id"] for r in recos]
        razones = {str(r["id"]): (r.get("razones") or [""])[0] for r in recos[:TOP_HOY]}
        antes = ({"fecha": guardado["fecha"], "ids": guardado.get("ids") or []}
                 if guardado.get("fecha") else {})
        config.guardar(CLAVE_TOP, json.dumps({"fecha": hoy.isoformat(), "ids": ahora,
                                              "antes": antes, "razones": razones}), ruta=ruta)
    try:
        dias = (hoy - date.fromisoformat(antes.get("fecha"))).days
    except (TypeError, ValueError):
        return []
    if not antes.get("ids") or dias > 14:
        return []
    previos = antes["ids"]
    fuera = set(rec.votos) | rec.marcadas()
    salida = []
    for puesto, pid in enumerate(ahora[:TOP_HOY]):
        if pid in fuera or (pid in previos and previos.index(pid) < 25):
            continue
        titulo, anio = _titulo(rec, pid)
        if not titulo:
            continue
        motivo = razones.get(str(pid)) or ""
        salida.append(linea(
            "sube", "", pid, titulo,
            f"{_anio(anio)} sube al número {puesto + 1} de tus recomendaciones"
            + (f": {motivo[0].lower()}{motivo[1:]}" if motivo else "") + "."))
    return salida[:1]


def _opciones():
    from recomendador import opciones_vacias
    return opciones_vacias()


def llegadas(rec, hoy):
    """Lo que acaba de llegar gratis o a tus plataformas y encaja contigo."""
    import donde_ver
    try:
        filas = donde_ver.llegadas_recientes(DIAS_LLEGADAS)
    except sqlite3.Error:
        return []
    mias = donde_ver.mis_plataformas()
    fuera = set(rec.votos) | rec.marcadas()
    donde = {}
    for pid, nombre, modalidad, fecha in filas:
        if pid in fuera or pid in donde or not _es_pelicula(rec, pid):
            continue
        visible = donde_ver.canonica(nombre)
        if donde_ver.gratuidad(nombre, modalidad) == "gratis":
            donde[pid] = ("gratis", donde_ver.nombre_visible(nombre))
        elif visible and visible in mias:
            donde[pid] = ("tuya", visible)
    if not donde:
        return []
    puntos = {r["id"]: r for r in rec.recomendar(_opciones(), cuantas=len(donde),
                                                 solo=list(donde))}
    mejores = sorted((p for p in donde if p in puntos),
                     key=lambda p: -puntos[p].get("puntos", 0))[:3]
    if not mejores:
        return []
    pid = mejores[0]
    clase, plataforma = donde[pid]
    titulo, anio = _titulo(rec, pid)
    return [linea("llega", "", pid, titulo, _anio(anio)
                  + (f" ya se puede ver gratis en {plataforma}." if clase == "gratis"
                     else f" acaba de llegar a {plataforma}, una de tus plataformas."))]


def reencuentro(rec, hoy, azar):
    try:
        volver = rec.volver_a_ver(azar=azar, recordar=False)
    except Exception:
        return []
    candidatas = [v for v in volver.get("lista") or [] if v["clase"] == "reencuentro"][:8]
    if not candidatas:
        return []
    v = azar.choice(candidatas)
    try:
        anos = hoy.year - int(v["tu_fecha"][:4])
    except (TypeError, ValueError):
        anos = 0
    return [linea("reencuentro", "Reencuentro del día: ", v["id"], v["titulo"],
                  f"{_anio(v.get('anio'))}. Le diste un {v['tu_nota']}"
                  + (f" hace {anos} años." if anos > 1 else "."))]


def reto(rec, hoy, azar):
    import retos
    try:
        guardados = retos.guardados()
        vivos = [r for r in retos.mis_retos(rec) if not r["completado"]]
    except Exception:
        return []
    if not vivos:
        return []
    r = azar.choice(vivos)
    try:
        propuesta = retos.propuestas(rec, r["id"], guardados.get(r["id"]) or {}, 1)
    except Exception:
        propuesta = []
    cuenta = f"Tu reto «{r['titulo']}»: llevas {r['cuenta']} de {r['objetivo']}"
    if propuesta:
        titulo, anio = _titulo(rec, propuesta[0])
        if titulo:
            return [linea("reto", cuenta + ". Para avanzar, ", propuesta[0], titulo,
                          _anio(anio) + ".")]
    return [linea("reto", cuenta + ".", None, None, "", reto=r["id"])]


def propuesta(rec, hoy, azar):
    """La propuesta de hoy: una de lo más alto de tus recomendaciones, sorteada por el día
    (mejor si la puedes ver hoy)."""
    recos = rec.recomendar(_opciones(), cuantas=20)
    if not recos:
        return []
    try:
        se_ve = [r for r in recos if rec.puedo_ver(r["id"])]
    except Exception:
        se_ve = []
    r = azar.choice(se_ve[:8] or recos[:12])
    motivo = (r.get("razones") or [""])[0]
    return [linea("propuesta", "La propuesta de hoy: ", r["id"], r["titulo"],
                  _anio(r.get("anio")) + (f". {motivo}." if motivo else "."))]


# ---------- todo junto ----------

def lineas(rec, hoy=None, ruta=RUTA_BD):
    """Las líneas de hoy, como mucho LINEAS_MAX, de la más nueva a la más «de siempre».
    Una sección que falla no estropea las demás."""
    hoy = hoy or date.today()
    azar = random.Random(f"{hoy.isoformat()}:{config.mi_usuario(ruta=ruta)}")

    def probar(funcion, *args):
        try:
            return funcion(*args)
        except Exception as error:      # que nunca rompa las Sugerencias
            print("hoy:", funcion.__name__, repr(error))
            return []

    de_amigos_ = probar(del_muro, rec, hoy) + probar(de_amigos, rec, hoy, azar)
    otras = (probar(_extra, hoy, ruta)[:2] + probar(que_suben, rec, hoy, ruta)
             + probar(llegadas, rec, hoy))
    vistas, salida = set(), []

    def poner(l, tope):
        if len(salida) >= tope or (l.get("pid") and l["pid"] in vistas):
            return False
        if l.get("pid"):
            vistas.add(l["pid"])
        salida.append(l)
        return True

    # Lo nuevo: como mucho 3 líneas de amigos (2 si hay otras novedades), luego lo demás
    for l in de_amigos_:
        if len(salida) >= (2 if otras else 3):
            break
        poner(l, LINEAS_MAX - 1)
    for l in otras:
        poner(l, LINEAS_MAX - 1)
    if not salida:
        for l in probar(propuesta, rec, hoy, azar):
            poner(l, LINEAS_MAX)
    for l in probar(reencuentro, rec, hoy, azar) + probar(reto, rec, hoy, azar):
        poner(l, LINEAS_MAX)
    return salida


if __name__ == "__main__":
    from recomendador import Recomendador
    rec = Recomendador()
    for l in lineas(rec):
        print(f"[{l['tipo']}] {texto_plano(l)}  -> {l.get('pid')}")
