"""
El gestor de descargas dentro del móvil: Kinora en Android, sin ordenador.

Hace lo mismo que gestor_descargas.py en el PC (tus votos de FilmAffinity, corrientes,
fichas, TMDb y Wikidata), con el mismo ritmo prudente, las mismas pausas tras un freno y
el mismo orden, pero en un hilo de la propia app y mientras la app está abierta. Los
scripts auxiliares (TMDb, Wikidata...) corren dentro de la app (config.EN_PROCESO), porque
Android no deja lanzar procesos aparte.

Tus votos están en una página pública de FilmAffinity (userratings.php): no hace falta
entrar con tu cuenta para leerlos.

Uso (desde movil.py):
    motor_movil.arrancar(al_cambiar)   # al_cambiar(): hay datos nuevos, recarga
    motor_movil.situacion()            # qué está haciendo, para enseñarlo
    motor_movil.parar()
"""
import sqlite3
import sys
import threading
import traceback
from datetime import datetime, timedelta

import config

_hilo = None
_estado = {"paso": "", "fase": "parado", "desde": None, "error": None}
_al_cambiar = []

# Líneas del gestor que significan «ya hay algo nuevo que enseñar»
AVISOS_DE_CAMBIO = ("Primeras recomendaciones posibles", "Primeras recomendaciones listas",
                    "Pasada terminada", "[TMDb] Pósters y géneros listos")


class _Salida:
    """Copia de la salida (print) que recuerda la última línea del gestor, para enseñar en
    la app qué está haciendo, y avisa cuando hay datos nuevos. Solo cuenta lo que escriben
    los hilos del motor (los demás siguen escribiendo como siempre)."""

    def __init__(self, original):
        self.original = original

    def write(self, texto):
        try:
            self.original.write(texto)
        except Exception:
            pass
        if not threading.current_thread().name.startswith("motor"):
            return len(texto)
        for linea in texto.splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("(espero"):
                continue
            _estado["paso"] = linea
            if any(linea.startswith(a) for a in AVISOS_DE_CAMBIO):
                _avisar()
        return len(texto)

    def flush(self):
        try:
            self.original.flush()
        except Exception:
            pass

    def __getattr__(self, nombre):
        return getattr(self.original, nombre)


def _avisar():
    for funcion in list(_al_cambiar):
        try:
            funcion()
        except Exception as error:
            print("motor_movil, aviso:", repr(error))


def _repartir_usuario(numero):
    """Muchos módulos leen tu usuario al importarse (MI_USUARIO): los que ya se importaron
    antes de saberlo (en una instalación nueva) lo reciben aquí."""
    for modulo in list(sys.modules.values()):
        if getattr(modulo, "MI_USUARIO", 0) != numero and hasattr(modulo, "MI_USUARIO") \
                and getattr(modulo, "__file__", "") and \
                str(getattr(modulo, "__file__", "")).startswith(str(config.CARPETA_APP)):
            modulo.MI_USUARIO = numero


def en_marcha():
    return _hilo is not None and _hilo.is_alive()


def arrancar(al_cambiar=None):
    """Pone en marcha el motor (si no lo estaba ya). Hace falta tu usuario de FilmAffinity
    (config.leer('usuario_fa'))."""
    global _hilo
    if al_cambiar and al_cambiar not in _al_cambiar:
        _al_cambiar.append(al_cambiar)
    if en_marcha():
        return
    if not config.mi_usuario():
        raise ValueError("Falta tu usuario de FilmAffinity")
    config.EN_PROCESO = True
    _repartir_usuario(config.mi_usuario())
    if not isinstance(sys.stdout, _Salida):
        sys.stdout = _Salida(sys.stdout)
    _estado.update(fase="empezando", paso="Empezando...", error=None,
                   desde=datetime.now().isoformat(timespec="seconds"))
    _hilo = threading.Thread(target=_bucle, daemon=True, name="motor")
    _hilo.start()


def parar():
    try:
        import gestor_descargas
        gestor_descargas.PARAR.set()
        gestor_descargas.AHORA.set()
    except Exception:
        pass


def revisar_ahora():
    """Que empiece ya la siguiente pasada (o el vistazo a tus votos)."""
    import gestor_descargas
    gestor_descargas.AHORA.set()


def _bucle():
    # Se importa aquí: gestor_descargas lee tu usuario al importarse
    import gestor_descargas as g
    from red import Frenado
    g.PARAR.clear()
    estado = g.leer_estado()
    bd = g.preparar_bd()
    try:
        while not g.PARAR.is_set():
            g.AHORA.clear()
            try:
                _estado["fase"] = "leyendo"
                g.esperar_tras_freno(estado)
                g.ajustar_ritmo(estado)
                con = g.ConexionPrudente(estado)
                hizo_algo = g.una_pasada(bd, con)
                g.guardar_estado(estado)
                if hizo_algo:
                    _estado["fase"] = "completando"
                    g.completar_con_tmdb(bd)
                    g.estilo_en_segundo_plano()
                print(f"Pasada terminada a las {datetime.now():%H:%M}.")
                _estado["fase"] = "al_dia"
            except Frenado as e:
                print(f"{e}.")
                _estado["fase"] = "freno"
                g.guardar_estado(estado)
                continue           # la siguiente vuelta espera las horas de pausa
            except g.Parado:
                return
            except Exception as error:
                traceback.print_exc()
                g.guardar_estado(estado)
                _estado.update(fase="fallo", error=repr(error))
                print(f"La pasada ha fallado; lo reintento en {g.MINUTOS_TRAS_FALLO} min.")
                g.AHORA.wait(g.MINUTOS_TRAS_FALLO * 60)
                continue
            # Hasta la siguiente pasada: cada hora, un vistazo a tus últimos votos
            siguiente = datetime.now() + timedelta(hours=g.HORAS_ENTRE_PASADAS)
            _estado["siguiente"] = siguiente.isoformat(timespec="minutes")
            while not g.PARAR.is_set():
                queda = (siguiente - datetime.now()).total_seconds()
                if queda <= 0:
                    break
                if g.AHORA.wait(min(queda, g.MINUTOS_VOTOS_RECIENTES * 60)):
                    break
                if (siguiente - datetime.now()).total_seconds() > 60:
                    g.vistazo_mis_votos(bd, estado)
    finally:
        _estado["fase"] = "parado"
        try:
            g.guardar_estado(estado)
        finally:
            bd.close()


def cuentas(ruta=None):
    """Lo que ya hay en el móvil: tus votos, películas conocidas y fichas."""
    ruta = ruta or config.RUTA_BD
    resultado = {"votos": 0, "peliculas": 0, "fichas": 0, "con_tmdb": 0}
    try:
        bd = sqlite3.connect(ruta, timeout=30)
    except sqlite3.Error:
        return resultado
    usuario = config.mi_usuario()
    consultas = {"votos": ("SELECT COUNT(*) FROM votos WHERE usuario_id = ?", (usuario,)),
                 "peliculas": ("SELECT COUNT(*) FROM peliculas", ()),
                 "fichas": ("SELECT COUNT(*) FROM fichas", ()),
                 "con_tmdb": ("SELECT COUNT(*) FROM tmdb WHERE tmdb_id IS NOT NULL", ())}
    try:
        for clave, (sql, parametros) in consultas.items():
            try:
                resultado[clave] = bd.execute(sql, parametros).fetchone()[0]
            except sqlite3.Error:
                pass
    finally:
        bd.close()
    return resultado


def situacion():
    """Para la app: fase (empezando, leyendo, completando, al_dia, freno, fallo, parado),
    el último paso que ha escrito el gestor y las cuentas."""
    datos = dict(_estado)
    datos["en_marcha"] = en_marcha()
    try:
        import gestor_descargas as g
        estado = g.leer_estado()
        if estado.get("ultimo_freno"):
            libre = (datetime.fromisoformat(estado["ultimo_freno"])
                     + timedelta(hours=g.HORAS_TRAS_FRENO))
            if datetime.now() < libre:
                datos["fase"] = "freno"
                datos["libre"] = libre.strftime("%H:%M")
        datos["completos"] = bool(_valor_gestor("mis_votos_completos"))
    except Exception:
        pass
    datos.update(cuentas())
    return datos


def _valor_gestor(clave):
    try:
        bd = sqlite3.connect(config.RUTA_BD, timeout=30)
        try:
            fila = bd.execute("SELECT valor FROM gestor WHERE clave = ?", (clave,)).fetchone()
            return fila[0] if fila else None
        finally:
            bd.close()
    except sqlite3.Error:
        return None


def autonomo():
    """¿Este móvil lee FilmAffinity por su cuenta (modo «solo móvil»)?"""
    return config.leer("modo") == "autonomo"


def activar(usuario):
    """Modo autónomo con este usuario de FilmAffinity (número o enlace del perfil)."""
    numero = config.usuario_de_texto(str(usuario))
    if not numero:
        raise ValueError("No reconozco ese usuario. Pega el enlace de tu perfil de "
                         "FilmAffinity o tu número de usuario.")
    config.preparar_tablas()
    config.guardar("usuario_fa", numero)
    config.guardar("modo", "autonomo")
    _repartir_usuario(numero)
    return numero
