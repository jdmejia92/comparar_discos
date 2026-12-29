#!/usr/bin/env python3
"""Compatibilidad con el script anterior: ejecuta el comparador en modo terminal.

  python comparar_carpetas.py [A] [B] [--sin-hash] [--csv RUTA]
"""

import sys

from comparador.__main__ import main_cli

if __name__ == "__main__":
    sys.exit(main_cli())
