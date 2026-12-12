"""
Cine Joyas: retos de cine, calculados con tus votos.

Cada reto se acepta (y se puede abandonar). Unos cuentan solo lo que votas desde que lo
aceptas (las décadas, los países nuevos, el clásico al mes, el cine mudo); otros cuentan
también lo que ya habías visto (la filmografía de un director, una maratón, el reto anual).
Se guardan en ajustes (clave «retos»), dentro de cine.db: viajan en la copia de Drive.

Uso en la consola:
    python retos.py              -> tus retos y su progreso, y los que puedes aceptar
"""
import json
from datetime import date

import config
import recomendador as R

CLAVE = "retos"
OBJETIVOS_ANUALES = (25, 50, 75, 100, 150, 200)
DECADA_INICIAL = 1920
CLASICO_ANTES_DE = 1970
MUDO_ANTES_DE = 1929

CATALOGO = [
    ("anual", "Reto anual", "Un número de películas en el año, el que tú elijas."),
    ("decadas", "Una película de cada década",
     "Desde los años 20 hasta hoy, una película de cada década. Cuenta lo que votes desde "
     "que lo aceptas."),
    ("paises", "Cinco países nuevos",
     "Una película de cinco países de los que aún no habías visto nada."),
    ("clasico_mes", "Un clásico al mes",
     "Durante doce meses, al menos una película anterior a 1970 cada mes."),
    ("mudo", "Cine mudo", "Tres películas anteriores a 1929."),
    ("filmografia", "La filmografía de un director",
     "Todas las películas que conozco de un director que te gusta mucho."),
    ("maraton", "Completa una maratón",
     "Las películas de una maratón de una corriente, hasta el final."),
]
NOMBRES = {i: t for i, t, _ in CATALOGO}


# ---------- guardar ----------

def guardados():
    try:
        return json.loads(config.leer(CLAVE) or "{}")
    except ValueError:
        return {}


def _guardar(datos):
    config.guardar(CLAVE, json.dumps(datos, ensure_ascii=False))


def abandonar(rid):
    datos = guardados()
    datos.pop(rid, None)
    _guardar(datos)


# ---------- ayudas ----------

def _peliculas(rec):
    """Tus votos de películas (sin series, documentales ni cortos): [(fecha, pid, nota)]."""
    import mi_diario
    diario = getattr(rec, "_diario_retos", None)
    if diario is None:
        diario = rec._diario_retos = mi_diario.Diario(rec)
    return [e for e in diario.entradas if diario.clase(e[1]) == "pelicula"]


def _candidatas(rec):
    """Las recomendaciones de siempre, calculadas una vez, para proponer."""
    if getattr(rec, "_retos_candidatas", None) is None:
        rec._retos_candidatas = rec.recomendar(R.opciones_vacias(), cuantas=1500)
    return rec._retos_candidatas


def _decadas():
    return list(range(DECADA_INICIAL, date.today().year // 10 * 10 + 1, 10))


def _director_para(rec):
    """El director con más afinidad tuya del que te quedan películas por ver."""
    peliculas = {}
    for pid, (titulo, anio, pais, tipo, *_resto) in rec.fichas.items():
        if tipo != "Película":
            continue
        for d in (rec.fichas[pid][6] or "").split(", "):
            if d:
                peliculas.setdefault(d, []).append(pid)
    mejores = []
    for d, pids in peliculas.items():
        afinidad = rec.afinidad.get(f"director:{d}", 0)
        vistas = sum(p in rec.votos for p in pids)
        if 5 <= len(pids) <= 30 and vistas >= 3 and len(pids) - vistas >= 2 and afinidad > 0:
            mejores.append((afinidad, d))
    return max(mejores)[1] if mejores else None


def _maraton_para(rec):
    import universos
    try:
        for m in universos.maratones_para_ti(rec, 3):
            if m and m.get("peliculas") and m["vistas"] < len(m["peliculas"]):
                return {"eid": m["id"], "nombre": m["nombre"],
                        "ids": [f["id"] for f in m["peliculas"]]}
    except Exception:
        pass
    return None


def objetivo_anual_sugerido(rec):
    anio = date.today().year
    pasado = sum(1 for f, _, _ in _peliculas(rec) if f.startswith(str(anio - 1)))
    return min(OBJETIVOS_ANUALES, key=lambda o: abs(o - max(pasado, 25)))


def preparar(rec, rid):
    """Los datos con los que se aceptaría un reto (None si ahora no tiene sentido)."""
    if rid == "anual":
        return {"anio": date.today().year, "objetivo": objetivo_anual_sugerido(rec)}
    if rid == "filmografia":
        d = _director_para(rec)
        return {"director": d} if d else None
    if rid == "maraton":
        return _maraton_para(rec)
    return {}


def aceptar(rec, rid, params=None):
    params = params if params is not None else preparar(rec, rid)
    if params is None:
        return False
    if rid == "paises":
        params["vistos_antes"] = sorted({rec.fichas.get(p, (None,) * 3)[2]
                                         for _, p, _ in _peliculas(rec)} - {None})
    datos = guardados()
    datos[rid] = {"aceptado": date.today().isoformat(), "params": params, "completado": None}
    _guardar(datos)
    return True


def titulo(rid, st):
    p = st.get("params") or {}
    if rid == "anual":
        return f"{p.get('objetivo')} películas en {p.get('anio')}"
    if rid == "filmografia":
        return f"La filmografía de {p.get('director')}"
    if rid == "maraton":
        return f"Maratón: {p.get('nombre')}"
    return NOMBRES.get(rid, rid)


# ---------- progreso ----------

def progreso(rec, rid, st):
    """{"titulo", "cuenta", "objetivo", "hechas": [pid], "detalle", "completado"}."""
    p = st.get("params") or {}
    desde = st.get("aceptado") or "0000"
    pelis = _peliculas(rec)
    nuevas = [e for e in pelis if e[0] >= desde]
    ficha = lambda pid: rec.fichas.get(pid, (None,) * 7)
    hechas, objetivo, detalle = [], 1, ""

    if rid == "anual":
        hechas = [pid for f, pid, _ in pelis if f.startswith(str(p.get("anio")))]
        objetivo = p.get("objetivo") or 50
        hoy = date.today()
        if hoy.year == p.get("anio"):
            dias = (hoy - date(hoy.year, 1, 1)).days + 1
            esperado = round(objetivo * dias / (366 if hoy.year % 4 == 0 else 365))
            detalle = (f"Vas {len(hechas) - esperado} por delante del ritmo."
                       if len(hechas) > esperado else
                       f"Para ir al ritmo deberías llevar {esperado}." if len(hechas) < esperado
                       else "Vas justo al ritmo.")
    elif rid == "decadas":
        por_decada = {}
        for f, pid, _ in reversed(nuevas):
            anio = ficha(pid)[1]
            if anio and anio >= DECADA_INICIAL:
                por_decada.setdefault(anio // 10 * 10, pid)
        decadas = _decadas()
        hechas = [por_decada[d] for d in decadas if d in por_decada]
        objetivo = len(decadas)
        faltan = [d for d in decadas if d not in por_decada]
        if faltan:
            detalle = "Faltan: " + ", ".join(
                R.nombre_rasgo(f"decada:{d}", {}) for d in faltan)
    elif rid == "paises":
        antes = set(p.get("vistos_antes") or [])
        por_pais = {}
        for f, pid, _ in reversed(nuevas):
            pais = ficha(pid)[2]
            if pais and pais not in antes:
                por_pais.setdefault(pais, pid)
        hechas = list(por_pais.values())[:5]
        objetivo = 5
        if por_pais:
            detalle = "Ya: " + ", ".join(list(por_pais)[:5])
    elif rid == "clasico_mes":
        inicio = date.fromisoformat(desde)
        meses = [f"{inicio.year + (inicio.month - 1 + i) // 12:04d}-"
                 f"{(inicio.month - 1 + i) % 12 + 1:02d}" for i in range(12)]
        por_mes = {}
        for f, pid, _ in reversed(nuevas):
            if (ficha(pid)[1] or 9999) < CLASICO_ANTES_DE and f[:7] in meses:
                por_mes.setdefault(f[:7], pid)
        hechas = [por_mes[m] for m in meses if m in por_mes]
        objetivo = 12
        este = date.today().strftime("%Y-%m")
        if este in meses:
            detalle = ("Este mes ya está." if este in por_mes else
                       "Aún te falta el clásico de este mes.")
    elif rid == "mudo":
        hechas = [pid for f, pid, _ in nuevas if (ficha(pid)[1] or 9999) < MUDO_ANTES_DE][:3]
        objetivo = 3
    elif rid == "filmografia":
        d = p.get("director")
        todas = [pid for pid, f in rec.fichas.items() if f[3] == "Película"
                 and d in (f[6] or "").split(", ")]
        hechas = [pid for pid in todas if pid in rec.votos]
        objetivo = len(todas) or 1
    elif rid == "maraton":
        ids = p.get("ids") or []
        hechas = [pid for pid in ids if pid in rec.votos]
        objetivo = len(ids) or 1

    cuenta = min(len(hechas), objetivo)
    return {"id": rid, "titulo": titulo(rid, st), "cuenta": cuenta, "objetivo": objetivo,
            "hechas": hechas, "detalle": detalle, "completado": st.get("completado"),
            "aceptado": st.get("aceptado")}


def propuestas(rec, rid, st, cuantas=10):
    """Películas para avanzar en el reto, de las que no has visto."""
    p = st.get("params") or {}
    ficha = lambda pid: rec.fichas.get(pid, (None,) * 7)
    cand = [r["id"] for r in _candidatas(rec)]
    if rid == "anual":
        return cand[:cuantas]
    if rid == "decadas":
        hechas = {ficha(x)[1] // 10 * 10 for x in progreso(rec, rid, st)["hechas"]}
        elegidas, usadas = [], set()
        for pid in cand:
            anio = ficha(pid)[1]
            d = anio // 10 * 10 if anio else None
            if d in _decadas() and d not in hechas and d not in usadas:
                elegidas.append(pid)
                usadas.add(d)
        return sorted(elegidas, key=lambda x: ficha(x)[1])[:cuantas]
    if rid == "paises":
        fuera = set(p.get("vistos_antes") or []) | {ficha(x)[2] for x in
                                                    progreso(rec, rid, st)["hechas"]}
        elegidas, usados = [], set()
        for pid in cand:
            pais = ficha(pid)[2]
            if pais and pais not in fuera and pais not in usados:
                elegidas.append(pid)
                usados.add(pais)
        return elegidas[:cuantas]
    if rid == "clasico_mes":
        return [x for x in cand if (ficha(x)[1] or 9999) < CLASICO_ANTES_DE][:cuantas]
    if rid == "mudo":
        mudas = [x for x in cand if (ficha(x)[1] or 9999) < MUDO_ANTES_DE]
        if len(mudas) < cuantas:
            op = R.opciones_vacias()
            op["antes_de"] = MUDO_ANTES_DE
            mudas += [r["id"] for r in rec.recomendar(op, cuantas=cuantas)
                      if r["id"] not in mudas]
        return mudas[:cuantas]
    if rid == "filmografia":
        d = p.get("director")
        faltan = [pid for pid, f in rec.fichas.items() if f[3] == "Película"
                  and d in (f[6] or "").split(", ") and pid not in rec.votos]
        return sorted(faltan, key=lambda x: -(ficha(x)[4] or 0))[:cuantas]
    if rid == "maraton":
        return [pid for pid in p.get("ids") or [] if pid not in rec.votos][:cuantas]
    return []


def mis_retos(rec):
    """Los aceptados con su progreso: primero los que siguen en marcha."""
    lista = [progreso(rec, rid, st) for rid, st in guardados().items()]
    lista.sort(key=lambda r: (bool(r["completado"]), -(r["cuenta"] / r["objetivo"])))
    return lista


def comprobar(rec):
    """Marca los retos recién completados. Devuelve sus títulos (para avisar)."""
    datos = guardados()
    nuevos = []
    for rid, st in datos.items():
        if st.get("completado"):
            continue
        pr = progreso(rec, rid, st)
        if pr["cuenta"] >= pr["objetivo"]:
            st["completado"] = date.today().isoformat()
            nuevos.append(pr["titulo"])
    if nuevos:
        _guardar(datos)
    return nuevos


def disponibles(rec):
    """Los retos que aún no has aceptado, con cómo quedarían: [(id, título, texto, params)]."""
    ya = guardados()
    lista = []
    for rid, nombre, texto in CATALOGO:
        if rid in ya:
            continue
        params = preparar(rec, rid)
        if params is None:
            continue
        lista.append((rid, titulo(rid, {"params": params}) if params else nombre,
                      texto, params))
    return lista


if __name__ == "__main__":
    rec = R.Recomendador()
    for r in mis_retos(rec):
        estado = "completado" if r["completado"] else f"{r['cuenta']} de {r['objetivo']}"
        print(f"* {r['titulo']}: {estado}. {r['detalle']}")
    print("\nPuedes aceptar:")
    for rid, nombre, texto, params in disponibles(rec):
        print(f"  - {nombre}: {texto}")
