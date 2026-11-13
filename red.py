"""
Conexión tranquila con FilmAffinity: pausas entre peticiones, descansos frecuentes
y, si aun así la web pide calma, esperas largas y un ritmo más lento a partir de ahí.
"""
import random
import time

import requests

from descargar_votos import CABECERAS

PAUSA = (8, 14)                             # segundos entre peticiones
DESCANSO_CADA = 45                          # cada cuántas peticiones descansar
DESCANSO = 45 * 60                          # duración del descanso, en segundos
ESPERAS = [15 * 60, 30 * 60, 60 * 60]       # esperas si nos frenan
FRENO_MAXIMO = 4                            # como mucho, ir 4 veces más despacio


class Frenado(Exception):
    """FilmAffinity sigue pidiendo calma después de todas las esperas."""


class Conexion:
    def __init__(self):
        self.sesion = requests.Session()
        self.sesion.headers.update(CABECERAS)
        self.peticiones = 0
        self.factor = 1          # sube si FilmAffinity nos frena

    def get(self, url, **kwargs):
        if self.peticiones:
            time.sleep(random.uniform(*PAUSA) * self.factor)
            if self.peticiones % DESCANSO_CADA == 0:
                print(f"  (descanso de {DESCANSO // 60} minutos tras {self.peticiones} peticiones)")
                time.sleep(DESCANSO)
        self.peticiones += 1

        for espera in ESPERAS + [None]:
            try:
                r = self.sesion.get(url, timeout=30, **kwargs)
            except requests.RequestException as e:
                motivo = f"fallo de red ({e.__class__.__name__})"
            else:
                if r.status_code not in (403, 429, 503):
                    return r
                motivo = f"FilmAffinity pide calma (código {r.status_code})"
                if self.factor < FRENO_MAXIMO:
                    self.factor *= 2
                    print(f"  A partir de ahora iré {self.factor} veces más despacio.")
            if espera is None:
                raise Frenado(motivo)
            print(f"  {motivo}; espero {espera // 60} minutos y lo vuelvo a intentar")
            time.sleep(espera)