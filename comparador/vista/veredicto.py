"""Texto del veredicto final, común a la ventana y a la terminal.

El modelo decide si el respaldo está completo y por qué no; aquí solo se redacta.
"""

from ..modelo import Motivo, ResultadoComparacion
from . import formatear_entero

AVISO_CACHE = (
    "Antes de la verificación final, expulsa y reconecta los discos: si acabas de copiar, "
    "macOS puede leer los archivos de la memoria y no del disco."
)

# (texto para 1, texto para varios); {n} es la cantidad
_TEXTOS = {
    Motivo.SIN_CONTENIDO: ("no se comparó el contenido, solo el tamaño",) * 2,
    Motivo.SIN_ARCHIVOS: ("no hay archivos que comparar en A, en B o en ninguna",) * 2,
    Motivo.DISTINTOS: ("{n} distinto", "{n} distintos"),
    Motivo.SOLO_A: ("{n} falta en B", "{n} faltan en B"),
    Motivo.SOLO_B: ("{n} falta en A", "{n} faltan en A"),
    Motivo.MOVIDOS: ("{n} movido", "{n} movidos"),
    Motivo.ERRORES: ("{n} error de lectura", "{n} errores de lectura"),
    Motivo.CAMBIOS: (
        "{n} cambio mientras se comparaba",
        "{n} cambios mientras se comparaba",
    ),
    Motivo.SIN_CLASIFICAR: (
        "{n} archivo sin clasificar (fallo del programa)",
        "{n} archivos sin clasificar (fallo del programa)",
    ),
}


def redactar_veredicto(r: ResultadoComparacion) -> tuple[str, list[str]]:
    """(título, líneas de detalle) del resultado."""
    lineas: list[str] = []
    if r.respaldo_completo:
        titulo = "✔ Respaldo completo"
        total = formatear_entero(r.total_a)
        lineas.append(f"Archivos con el mismo contenido en A y B: {total} de {total}.")
        lineas.append(AVISO_CACHE)
    else:
        titulo = "✘ Respaldo NO verificado"
        textos = [_TEXTOS[m][n != 1].format(n=formatear_entero(n)) for m, n in r.motivos().items()]
        lineas.append("Motivos: " + "; ".join(textos) + ".")
        if r.cambios:
            ejemplo = r.cambios[0] + (" y otros" if len(r.cambios) > 1 else "")
            lineas.append(f"Cambió durante la comparación: {ejemplo}. Repítela cuando no haya copias en marcha.")
    if r.omitidos:
        lineas.append(f"No se compararon {formatear_entero(len(r.omitidos))} elementos: revísalos en «Omitidos».")
    if r.errores_internos:
        nombres = ", ".join(ruta for ruta, _ in r.errores_internos)
        lineas.append(f"Carpetas internas de macOS que no se pueden leer (normal): {nombres}")
    return titulo, lineas
