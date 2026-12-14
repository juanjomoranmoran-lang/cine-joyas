#!/bin/bash
# Toca en el emulador el primer elemento cuyo texto (o descripción) contenga $1
# («exacto» como $2: que sea exactamente $1; «encima»: el campo justo encima de ese botón). Deja el volcado de pantalla en $3 si se da.
adb shell uiautomator dump /sdcard/u.xml >/dev/null 2>&1
adb shell cat /sdcard/u.xml > u.xml
[ -n "$3" ] && cp u.xml "$3"
python3 - "$1" "${2:-}" <<'PY'
import re, subprocess, sys
texto, modo = sys.argv[1], sys.argv[2]
exacto = modo in ("exacto", "encima")
xml = open("u.xml", encoding="utf-8", errors="ignore").read()
for m in re.finditer(r"<node [^>]*>", xml):
    nodo = m.group(0)
    valores = [v.replace("&#10;", "\n") for v in re.findall(r'(?:text|content-desc|hint)="([^"]*)"', nodo)]
    if any((v == texto) if exacto else (texto in v) for v in valores):
        b = list(map(int, re.findall(r"\d+", re.search(r'bounds="([^"]*)"', nodo).group(1))))
        x, y = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
        if modo == "encima":            # el campo de texto que va justo encima del botón
            x, y = 480, b[1] - 90
        subprocess.run(["adb", "shell", "input", "tap", str(x), str(y)])
        print("tocado:", texto, x, y)
        sys.exit(0)
print("NO ENCONTRADO:", texto)
sys.exit(1)
PY
