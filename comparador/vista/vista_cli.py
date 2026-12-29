"""Vista de terminal: mensajes con hora, barra de progreso, resumen y preguntas por consola."""

import io
import shlex
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from ..modelo import Fase, Progreso, ResultadoComparacion
from .veredicto import redactar_veredicto

MAX_LISTADO = 200  # archivos por sección en pantalla; el resto va al CSV


def preparar_salida() -> None:
    """Un nombre que la terminal no puede mostrar sale como ``\\udcXX`` en vez de cortar el programa."""
    for salida in (sys.stdout, sys.stderr):
        if isinstance(salida, io.TextIOWrapper):
            salida.reconfigure(errors="backslashreplace")


def log(msg: str) -> None:
    """Mensaje de estado con hora, ej. [12:45:03] Escaneando..."""
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def error(msg: str) -> None:
    print(f"[ERROR] {msg}", file=sys.stderr, flush=True)


def aviso(msg: str) -> None:
    print(msg, flush=True)


def barra(actual: int, total: int, prefijo: str = "", ancho: int = 30) -> None:
    """Barra de progreso en una sola línea (se sobreescribe con \\r)."""
    frac = actual / total if total else 1
    lleno = int(ancho * frac)
    texto = f"\r{prefijo} [{'#' * lleno}{'-' * (ancho - lleno)}] {actual}/{total} ({frac:6.1%})"
    sys.stdout.write(texto)
    if actual >= total:
        sys.stdout.write("\n")
    sys.stdout.flush()


def mostrar_progreso(p: Progreso) -> None:
    if p.es_inicio:
        log(p.mensaje)
    elif p.fase is Fase.COMPARANDO:
        if p.total:
            barra(p.actual, p.total, "  Comparando")
    elif p.fase is Fase.VERIFICANDO_MOVIDOS:
        if p.total:
            barra(p.actual, p.total, "  Verificando movidos")
    else:
        fin = "      \n" if p.total is not None else ""
        sys.stdout.write(f"\r  {p.mensaje}{fin}")
        sys.stdout.flush()


def imprimir_resumen(r: ResultadoComparacion) -> None:
    print(f"\nA: {r.carpeta_a}  ->  {r.total_a} archivos")
    print(f"B: {r.carpeta_b}  ->  {r.total_b} archivos\n")
    for etiqueta, n in (
        ("Idénticos", len(r.iguales)),
        ("Distintos", len(r.distintos)),
        ("Solo en A", len(r.solo_a)),
        ("Solo en B", len(r.solo_b)),
        ("Movidos/renombrados", len(r.movidos)),
        ("Errores de lectura", len(r.errores)),
        ("Omitidos (sin comparar)", len(r.omitidos)),
    ):
        print(f"  {etiqueta + ' ':.<26} {n}")
    print()

    for titulo, items in (
        ("SOLO EN A", r.solo_a),
        ("SOLO EN B", r.solo_b),
        ("DISTINTOS", [f"{ruta}  ({d})" for ruta, d in r.distintos]),
        ("MOVIDOS/RENOMBRADOS", [f"{x}  ->  {y}" for x, y in r.movidos]),
        ("ERRORES DE LECTURA", [f"{ruta}  ({m})" for ruta, m in r.errores]),
        ("CAMBIOS DURANTE LA COMPARACIÓN", r.cambios),
        ("SIN CLASIFICAR", r.sin_clasificar),
    ):
        if items:
            print(f"--- {titulo} ---")
            for i in items[:MAX_LISTADO]:
                print(f"  {i}")
            if len(items) > MAX_LISTADO:
                print(f"  ... y {len(items) - MAX_LISTADO} más (ver CSV)")
            print()

    titulo, lineas = redactar_veredicto(r)
    print(titulo)
    for linea in lineas:
        print(f"  {linea}")
    print()


def limpiar_ruta_escrita(texto: str) -> str:
    """Acepta rutas escritas a mano o arrastradas a la Terminal (con '\\ ' o comillas)."""
    if Path(texto).expanduser().is_dir():  # p. ej. una carpeta cuyo nombre termina en espacio
        return texto
    try:
        partes = shlex.split(texto)
    except ValueError:  # p. ej. un apóstrofo suelto en "Fotos de Ana's"
        return texto
    return partes[0] if len(partes) == 1 else texto


def pedir_carpeta(etiqueta: str, volumenes: Sequence[Path]) -> str:
    """Pregunta por consola la carpeta ``etiqueta``. Lanza EOFError si se cierra la entrada."""
    print(f"\nCarpeta {etiqueta}:")
    if volumenes:
        print("  Volúmenes detectados:")
        for i, v in enumerate(volumenes, 1):
            print(f"    {i}) {v}")
        pregunta = "  Número de volumen o ruta de una carpeta (puedes arrastrarla aquí): "
    else:
        pregunta = "  Ruta de la carpeta (puedes arrastrarla aquí): "
    texto = input(pregunta)
    if texto.strip().isdigit() and 1 <= int(texto) <= len(volumenes):
        return str(volumenes[int(texto) - 1])
    return limpiar_ruta_escrita(texto)
