"""
Saca tus almas gemelas de la página guardada desde el navegador
y las añade a la base de datos (y a almas.txt), con su nombre y su afinidad según FilmAffinity.
De paso, si aún no estaba configurado, apunta tu usuario de FilmAffinity.
(Lo mismo se puede hacer desde la ventana: Ajustes > Almas gemelas.)

Uso:  python extraer_almas.py muestras\\almas_gemelas.html
"""
import json
import re
import sys
from pathlib import Path

import config
MI_USUARIO = config.mi_usuario()   # tu usuario de FilmAffinity (lo guarda la ventana; ver config.py)
ARCHIVO = Path("almas.txt")


def ya_apuntadas():
    ids = set()
    if ARCHIVO.exists():
        for linea in ARCHIVO.read_text(encoding="utf-8").splitlines():
            m = re.search(r"user_id=(\d+)", linea) or re.match(r"\s*(\d+)", linea)
            if m:
                ids.add(int(m.group(1)))
    return ids


def leer_almas(html):
    """FilmAffinity guarda la lista dentro de la página, en window.SoulmatesBootstrap."""
    m = re.search(r"window\.SoulmatesBootstrap\s*=\s*(\{.*?\});\s*</script>", html, re.S)
    if not m:
        return []
    datos = json.loads(m.group(1))
    almas = []
    for s in datos.get("soulmates", []):
        usuario = s.get("userData", {})
        uid = s.get("sm_id") or usuario.get("userId")
        if not uid or (MI_USUARIO and uid == MI_USUARIO) or usuario.get("deleted"):
            continue
        almas.append({
            "id": int(uid),
            "nick": (usuario.get("nick") or "").replace("#", ""),
            "afinidad": s.get("affinity"),
            "comunes": s.get("mcount"),
            "votos": usuario.get("ratingCount"),
        })
    return almas


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    html = Path(sys.argv[1]).read_text(encoding="utf-8", errors="ignore")
    leido = config.leer_pagina_almas(html)
    if not leido or not leido[2]:
        print("No he encontrado la lista de almas gemelas en esa página. Adjúntamela y lo miro.")
        return
    usuario, nombre, almas = leido
    if not config.mi_usuario():
        config.guardar("usuario_fa", usuario)
        config.guardar("nombre_fa", nombre)
        print(f"Tu usuario de FilmAffinity: {nombre} ({usuario})")
    config.guardar_almas(almas)

    apuntadas = ya_apuntadas()
    nuevas = [a for a in almas if a["id"] not in apuntadas]
    with ARCHIVO.open("a", encoding="utf-8") as f:
        for a in nuevas:
            f.write(f"{a['id']}  # {a['nick']}\n")

    print(f"Encontradas {len(almas)} almas gemelas; {len(nuevas)} nuevas añadidas a {ARCHIVO}\n")
    for a in almas:
        afinidad = f"{a['afinidad'] * 100:.1f}%".replace(".", ",") if a["afinidad"] else "?"
        print(f"  {afinidad:>6}  {a['nick']:<22} {a['comunes']:>4} en común, "
              f"{a['votos']:>6} votos  [{a['id']}]")


if __name__ == "__main__":
    main()