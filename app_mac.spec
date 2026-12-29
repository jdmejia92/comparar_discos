# Receta de PyInstaller para la app de Mac. Se usa desde crear_app_mac.sh.
import sys

sys.path.insert(0, SPECPATH)
from comparador import __version__

NOMBRE = "Comparador de carpetas"

a = Analysis(["main.py"], pathex=[SPECPATH])
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name=NOMBRE,
    console=False,
    target_arch="universal2",  # Apple Silicon e Intel; necesita el Python de python.org
)
app = BUNDLE(
    COLLECT(exe, a.binaries, a.datas, name=NOMBRE),
    name=f"{NOMBRE}.app",
    bundle_identifier="com.github.jdmejia92.comparar-discos",
    version=__version__,
)
