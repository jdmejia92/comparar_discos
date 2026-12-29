"""Vistas: presentación en terminal (vista_cli) y ventana Tkinter (vista_gui).

No se importa tkinter aquí para que el modo terminal funcione aunque no haya Tk.
"""


def formatear_entero(n: int) -> str:
    """12345 -> '12.345' (separador de miles en español)."""
    return f"{n:,}".replace(",", ".")
