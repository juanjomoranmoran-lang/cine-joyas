import requests
from pathlib import Path

URL = "https://www.filmaffinity.com/es/userratings.php"

# Nos presentamos como un navegador normal
CABECERAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
}

import config
parametros = {"user_id": str(config.usuario_o_salir()), "p": 1, "orderby": "rating-date", "chv": "list"}

respuesta = requests.get(URL, params=parametros, headers=CABECERAS, timeout=20)
print("Código de respuesta:", respuesta.status_code)
print("Tamaño de la página:", len(respuesta.text), "caracteres")

# Guardamos la página para estudiar su estructura
carpeta = Path("muestras")
carpeta.mkdir(exist_ok=True)
(carpeta / "votos_p1.html").write_text(respuesta.text, encoding="utf-8")
print("Guardada en muestras/votos_p1.html")