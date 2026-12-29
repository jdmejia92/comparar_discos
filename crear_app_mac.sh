#!/bin/bash
# Crea la app de Mac y deja su .zip en dist/, listo para subir a GitHub Releases.
# Uso: ./crear_app_mac.sh   (PYTHON=/ruta/a/python3 para elegir otro intérprete)
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3.14}"
# Se trabaja fuera del proyecto: si está en una carpeta sincronizada con iCloud (Documentos,
# Escritorio), macOS añade atributos a la app y su firma deja de ser válida.
TEMPORAL="$(mktemp -d)"
trap 'rm -rf "$TEMPORAL"' EXIT
APP="$TEMPORAL/dist/Comparador de carpetas.app"

"$PYTHON" -m venv "$TEMPORAL/entorno"
PY="$TEMPORAL/entorno/bin/python"
"$PY" -m pip install --quiet --disable-pip-version-check "pyinstaller>=6.22,<7"
"$PY" -m PyInstaller --noconfirm --log-level WARN \
    --workpath "$TEMPORAL/build" --distpath "$TEMPORAL/dist" app_mac.spec
codesign --verify --deep --strict "$APP"

VERSION="$("$PY" -c 'import comparador; print(comparador.__version__)')"
ZIP="dist/Comparador-de-carpetas-$VERSION-mac.zip"
mkdir -p dist
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"
echo "Listo: $ZIP"
