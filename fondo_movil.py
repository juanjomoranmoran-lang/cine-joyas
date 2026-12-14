"""
Kinora sigue trabajando con la app cerrada (Android).

Android congela una app en cuanto deja de verse, y con ella el motor (motor_movil.py) que
lee FilmAffinity. Para que siga, la app pone un «servicio en primer plano»: una
notificación fija («Kinora · leyendo tus votos...») mientras haya algo que hacer. Lo da
flet-android-notifications (su servicio va declarado en el manifiesto: android.yml lo
añade con flet-android-notifications-patch tras «flet build»).

  - Mientras el motor trabaja (leyendo, completando), además, un «wake lock» parcial
    mantiene el procesador despierto con la pantalla apagada (si no, las esperas entre
    petición y petición se alargarían horas).
  - Cuando todo está al día se suelta el wake lock y la notificación lo dice, con la hora
    de la próxima revisión: el móvil duerme y Kinora se despierta con él.
  - Se puede apagar en Yo («Seguir actualizando con Kinora cerrado»).

Uso (desde movil.py):
    fondo = Fondo(page)          # en main, una vez (en el hilo principal)
    fondo.situacion(datos)       # con lo que devuelve motor_movil.situacion()
    fondo.apagar()
"""
import os
import threading
import time

import config

CLAVE = "segundo_plano_movil"        # ajuste: "no" lo apaga (por defecto, encendido)
ID_NOTIFICACION = 7
CANAL = "kinora_fondo"
MINIMO_ENTRE_CAMBIOS = 30            # segundos: la notificación no se reescribe más a menudo
TRABAJANDO = ("empezando", "leyendo", "completando")


def activado():
    return config.leer(CLAVE) != "no"


def activar(si):
    config.guardar(CLAVE, None if si else "no")


class Fondo:
    def __init__(self, page):
        self.page = page
        self.servicio = None
        self.wake_lock = None
        self.encendido = False
        self.texto = None
        self.ultimo = 0
        self.permiso_pedido = False
        self._cerrojo = threading.Lock()
        self.fallos = 0
        import flet as ft
        if page.platform != ft.PagePlatform.ANDROID:
            return                    # solo en el móvil
        try:
            from flet_android_notifications import FletAndroidNotifications
            self.servicio = FletAndroidNotifications()
        except Exception as error:
            print("fondo_movil: sin notificaciones:", repr(error))
        try:
            # Aquí, en el hilo principal: pyjnius solo encuentra las clases de la app en él
            from jnius import autoclass
            actividad = autoclass(os.environ["MAIN_ACTIVITY_HOST_CLASS_NAME"]).mActivity
            Context = autoclass("android.content.Context")
            PowerManager = autoclass("android.os.PowerManager")
            energia = actividad.getSystemService(Context.POWER_SERVICE)
            self.wake_lock = energia.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,
                                                 "kinora:motor")
            self.wake_lock.setReferenceCounted(False)
        except Exception as error:
            print("fondo_movil: sin wake lock:", repr(error))

    def disponible(self):
        return self.servicio is not None

    def _llamar(self, metodo, *args, **opciones):
        async def llamada():
            return await metodo(*args, **opciones)
        return self.page.run_task(llamada).result(20)

    def _despierto(self, si):
        if self.wake_lock is None:
            return
        try:
            if si and not self.wake_lock.isHeld():
                self.wake_lock.acquire()
            elif not si and self.wake_lock.isHeld():
                self.wake_lock.release()
        except Exception as error:
            print("fondo_movil, wake lock:", repr(error))

    def _poner(self, texto, trabajando):
        if not self.permiso_pedido:
            self.permiso_pedido = True
            try:
                self._llamar(self.servicio.request_permissions)
            except Exception as error:
                print("fondo_movil, permiso:", repr(error))
        self._llamar(
            self.servicio.start_foreground_service, ID_NOTIFICACION, "Kinora", texto,
            foreground_service_types=["special_use"], ongoing=True, auto_cancel=False,
            channel_id=CANAL, channel_name="Actualización en segundo plano",
            channel_description="Kinora lee FilmAffinity con la app cerrada",
            importance="low", play_sound=False, enable_vibration=False, silent=True,
            only_alert_once=True, show_progress=trabajando, indeterminate=trabajando,
            show_when=False)

    def situacion(self, s):
        """Pone, cambia o quita la notificación según lo que hace el motor."""
        if not self.disponible():
            return
        with self._cerrojo:
            if not activado() or not s.get("en_marcha"):
                self.apagar()
                return
            trabajando = s.get("fase") in TRABAJANDO
            texto = texto_notificacion(s)
            ahora = time.time()
            if self.encendido and (texto == self.texto or
                                   ahora - self.ultimo < MINIMO_ENTRE_CAMBIOS):
                self._despierto(trabajando)
                return
            try:
                self._poner(texto, trabajando)
                self.encendido, self.texto, self.ultimo = True, texto, ahora
                self.fallos = 0
            except Exception as error:
                print("fondo_movil:", repr(error))
                self.fallos += 1
                if self.fallos >= 3:      # este móvil no lo deja: no se insiste más
                    self.servicio = None
            self._despierto(trabajando)

    def apagar(self):
        self._despierto(False)
        if self.encendido and self.servicio is not None:
            try:
                self._llamar(self.servicio.stop_foreground_service)
            except Exception as error:
                print("fondo_movil, parar:", repr(error))
        self.encendido = False
        self.texto = None


def texto_notificacion(s):
    """Una línea corta para la notificación."""
    fase = s.get("fase")
    votos = f"{s.get('votos', 0):,}".replace(",", ".")
    if fase == "freno":
        return f"Pausa que pide FilmAffinity; sigo a las {s.get('libre') or 'pocas horas'}."
    if fase == "al_dia":
        siguiente = (s.get("siguiente") or "")[11:16]
        return (f"Todo al día ({votos} votos)."
                + (f" Próxima revisión a las {siguiente}." if siguiente else ""))
    if fase == "fallo":
        return "Algo ha fallado; lo reintento en un rato."
    if fase == "completando":
        return "Completando pósters y datos de tus películas..."
    if not s.get("completos"):
        return f"Leyendo tus votos de FilmAffinity ({votos} hasta ahora)..."
    paso = (s.get("paso") or "").strip()
    return (paso[:90] if paso else "Actualizando tus datos de cine...")
