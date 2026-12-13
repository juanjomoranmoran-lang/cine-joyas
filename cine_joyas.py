"""
Kinora: punto de entrada.

    python cine_joyas.py                          -> abre la ventana
    python cine_joyas.py --script gestor_descargas -> lanza un script (lo usa la propia
                                                      aplicación cuando va empaquetada)

Es también el programa que se empaqueta en «Kinora.exe» (ver construir.ps1).
"""
import os
import runpy
import sys

# Scripts que la aplicación puede lanzar como proceso aparte (construir.ps1 se los
# indica al empaquetador con --hidden-import, para que vayan dentro del ejecutable).
SCRIPTS = ("gestor_descargas", "wikidata", "completar_tmdb", "completar_creditos",
           "completar_colecciones", "relaciones_wikidata", "jellyfin", "nube", "config",
           "conectar_fa", "estrenos", "votar_fa", "completar_estilo", "donde_ver")


def main():
    import config
    os.chdir(config.CARPETA_APP)

    if len(sys.argv) > 2 and sys.argv[1] == "--script":
        nombre = sys.argv[2]
        if nombre not in SCRIPTS:
            raise SystemExit(f"No conozco el script «{nombre}».")
        if sys.stdout is None:              # empaquetada y sin archivo de salida
            sys.stdout = sys.stderr = open(os.devnull, "w")
        sys.argv = [f"{nombre}.py", *sys.argv[3:]]
        try:
            runpy.run_module(nombre, run_name="__main__", alter_sys=True)
        except Exception:
            # Un fallo de un proceso de fondo queda en su archivo de salida; nunca debe
            # sacar la ventana de error de Windows («Unhandled exception in script»).
            import traceback
            traceback.print_exc()
            sys.exit(1)
        return

    if config.CONGELADA:
        # El acceso de Inicio de Windows apunta a un ejecutable concreto: si se creó con
        # el de antes («Cine Joyas.exe»), se rehace con el que está abierto ahora
        try:
            import segundo_plano
            if segundo_plano.con_windows():
                segundo_plano.poner_con_windows(True)
        except OSError:
            pass

    import flet as ft
    import ventana
    ft.run(ventana.main, assets_dir=str(ventana.ASSETS))


if __name__ == "__main__":
    main()

