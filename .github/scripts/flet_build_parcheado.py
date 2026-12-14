"""flet build, pero justo antes de compilar con Flutter se parchea el proyecto generado
(build/flutter) con flet-android-notifications: el servicio en primer plano en el
manifiesto y el desugaring en Gradle (fondo_movil.py). Así todo lo demás (entorno de
serious_python, firma, argumentos) lo sigue poniendo flet, como siempre.

Uso: python flet_build_parcheado.py build apk . --yes ...   (los mismos argumentos que flet)
"""
import os
import sys

from flet_android_notifications.patcher import patch_android_project
from flet_cli.commands import build_base

original = build_base.BaseBuildCommand._run_flutter_command


def con_parche(self):
    if self.flutter_dir and (self.flutter_dir / "android").exists():
        resultado = patch_android_project(
            self.flutter_dir,
            foreground_service_type="specialUse",
            foreground_service_subtype=os.environ.get(
                "KINORA_SUBTIPO_SERVICIO",
                "Lee a ritmo lento los votos de cine del usuario en FilmAffinity "
                "mientras la app está cerrada"))
        print("Parche de flet-android-notifications:", resultado, flush=True)
    return original(self)


build_base.BaseBuildCommand._run_flutter_command = con_parche

from flet.cli import main  # noqa: E402

sys.argv = ["flet", *sys.argv[1:]]
sys.exit(main())
