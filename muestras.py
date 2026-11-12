import time
from pathlib import Path

import requests

CABECERAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
}

PAGINAS = {
    "tema_giallo_lista.html": "https://www.filmaffinity.com/es/movietopic.php?topic=150356&orderby=avg-desc&chv=list&nodoc",
}

carpeta = Path("muestras")
carpeta.mkdir(exist_ok=True)

for nombre, url in PAGINAS.items():
    r = requests.get(url, headers=CABECERAS, timeout=20)
    (carpeta / nombre).write_text(r.text, encoding="utf-8")
    print(f"{nombre}: código {r.status_code}, {len(r.text)} caracteres")
    time.sleep(3)