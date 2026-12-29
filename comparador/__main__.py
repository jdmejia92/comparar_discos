"""Comparador de carpetas, discos o volúmenes.

Uso (sin instalar, ``python main.py`` en lugar de ``comparar-discos``):
  comparar-discos                        abre la ventana
  comparar-discos A B                    abre la ventana con A y B ya elegidas
  comparar-discos-cli [A] [B]            modo terminal (pide las carpetas que falten)
      [--sin-hash] [--csv RUTA]

Este archivo usa solo sintaxis compatible con Python antiguos para poder avisar
de la versión mínima antes de importar el resto del programa.
"""

import argparse
import sys

VERSION_MINIMA = (3, 14)


def _verificar_version():
    if sys.version_info < VERSION_MINIMA:
        actual = ".".join(str(n) for n in sys.version_info[:3])
        minima = ".".join(str(n) for n in VERSION_MINIMA)
        sys.exit(
            "Este programa requiere Python {} o superior (estás usando {} en {}).\n"
            "Ejecútalo con el entorno del proyecto:  .venv/bin/python main.py".format(
                minima, actual, sys.executable
            )
        )


def crear_parser():
    parser = argparse.ArgumentParser(
        description="Compara dos carpetas, discos o volúmenes: idénticos, distintos, "
        "exclusivos de cada lado y movidos/renombrados.",
    )
    parser.add_argument("carpeta_a", nargs="?", help="carpeta, disco o volumen A")
    parser.add_argument("carpeta_b", nargs="?", help="carpeta, disco o volumen B")
    parser.add_argument("--cli", action="store_true", help="usar la terminal en lugar de la ventana")
    parser.add_argument(
        "--sin-hash",
        action="store_true",
        help="comparar solo por tamaño (más rápido, no detecta cambios con el mismo tamaño)",
    )
    parser.add_argument(
        "--csv",
        metavar="RUTA",
        help="dónde guardar el CSV en modo terminal (por defecto ~/Desktop/comparacion_archivos.csv); "
        "si ya existe, no se reemplaza: se añade un número al nombre",
    )
    return parser


def main(argv=None) -> int:
    _verificar_version()
    args = crear_parser().parse_args(argv)
    if args.cli:
        from .controlador.controlador_cli import ControladorCLI

        controlador = ControladorCLI(
            args.carpeta_a,
            args.carpeta_b,
            comparar_contenido=not args.sin_hash,
            ruta_csv=args.csv,
        )
        return controlador.ejecutar()

    import tkinter as tk

    from .controlador.controlador_gui import ControladorGUI

    root = tk.Tk()
    ControladorGUI(root, args.carpeta_a, args.carpeta_b, comparar_contenido=not args.sin_hash)
    root.mainloop()
    return 0


def main_cli() -> int:
    """Igual que ``main``, pero siempre en modo terminal."""
    return main(["--cli"] + sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
