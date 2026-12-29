"""Detección de discos y volúmenes montados."""

import getpass
import os
import sys
from pathlib import Path


def listar_volumenes() -> list[Path]:
    """Volúmenes montados: /Volumes en macOS, /media y /mnt en Linux, unidades en Windows."""
    match sys.platform:
        case "darwin":
            bases = [Path("/Volumes")]
        case "win32":
            return [Path(unidad) for unidad in os.listdrives()]
        case _:
            usuario = getpass.getuser()
            bases = [Path("/media") / usuario, Path("/run/media") / usuario, Path("/mnt")]

    volumenes: list[Path] = []
    for base in bases:
        try:
            hijos = sorted(base.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            continue
        volumenes.extend(p for p in hijos if not p.name.startswith(".") and p.is_dir())
    return volumenes
