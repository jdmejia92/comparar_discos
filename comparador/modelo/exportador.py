"""Exportación de resultados a CSV."""

import csv
from pathlib import Path

from .entidades import ResultadoComparacion

RUTA_CSV_POR_DEFECTO = Path.home() / "Desktop" / "comparacion_archivos.csv"

# Una celda que empieza con estos caracteres se interpreta como fórmula en Excel/Numbers.
# Los nombres de archivo de un disco externo no son de confianza (inyección de CSV).
_PREFIJOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def sanear_celda(valor: str) -> str:
    return f"'{valor}" if valor.startswith(_PREFIJOS_FORMULA) else valor


def ruta_libre(ruta: Path | str | None = None) -> Path:
    """``ruta`` si no existe; si ya existe, la primera libre: «informe (2).csv», «informe (3).csv»..."""
    destino = original = Path(ruta).expanduser() if ruta else RUTA_CSV_POR_DEFECTO
    n = 2
    while destino.exists():
        destino = original.with_name(f"{original.stem} ({n}){original.suffix}")
        n += 1
    return destino


def exportar_csv(resultado: ResultadoComparacion, ruta: Path | str | None = None) -> Path:
    """Escribe ``estado, ruta_relativa, detalle`` para cada archivo y devuelve la ruta usada.

    ``utf-8-sig`` añade la marca que Excel necesita para mostrar bien las tildes. Los nombres con
    una codificación dañada se escriben con ``\\udcXX`` en vez de interrumpir la exportación.
    """
    destino = Path(ruta).expanduser() if ruta else RUTA_CSV_POR_DEFECTO
    with destino.open("w", newline="", encoding="utf-8-sig", errors="backslashreplace") as f:
        w = csv.writer(f)
        w.writerow(["estado", "ruta_relativa", "detalle"])
        for estado, rel, detalle in resultado.filas():
            w.writerow([estado.value, sanear_celda(rel), sanear_celda(detalle)])
    return destino
