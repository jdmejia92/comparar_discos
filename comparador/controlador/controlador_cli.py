"""Controlador del modo terminal."""

import time

from ..modelo import (
    CarpetaInvalidaError,
    OpcionesComparacion,
    comparar,
    exportar_csv,
    interpretar_ruta,
    listar_volumenes,
    ruta_libre,
    validar_carpetas,
)
from ..vista import vista_cli
from ..vista.veredicto import AVISO_CACHE


class ControladorCLI:
    def __init__(
        self,
        carpeta_a: str | None = None,
        carpeta_b: str | None = None,
        *,
        comparar_contenido: bool = True,
        ruta_csv: str | None = None,
    ) -> None:
        self.carpeta_a = carpeta_a
        self.carpeta_b = carpeta_b
        self.comparar_contenido = comparar_contenido
        self.ruta_csv = ruta_csv

    def ejecutar(self) -> int:
        """Devuelve el código de salida: 0 ok, 1 error, 130 cancelado."""
        vista_cli.preparar_salida()
        try:
            a = self._obtener_carpeta("A", self.carpeta_a)
            b = self._obtener_carpeta("B", self.carpeta_b)
            ruta_a, ruta_b = validar_carpetas(a, b)
            if self.comparar_contenido:
                vista_cli.aviso(AVISO_CACHE)
            inicio = time.perf_counter()
            opciones = OpcionesComparacion(ruta_a, ruta_b, comparar_contenido=self.comparar_contenido)
            resultado = comparar(opciones, on_progreso=vista_cli.mostrar_progreso)
        except CarpetaInvalidaError as exc:
            vista_cli.error(str(exc))
            return 1
        except (KeyboardInterrupt, EOFError):
            vista_cli.aviso("\nCancelado por el usuario.")
            return 130

        vista_cli.log("Comparación terminada. Resumen:")
        vista_cli.imprimir_resumen(resultado)
        try:
            ruta = exportar_csv(resultado, ruta_libre(self.ruta_csv))
        except OSError as exc:
            vista_cli.error(f"No se pudo guardar el CSV: {exc}")
            return 1
        vista_cli.log(f"CSV guardado en: {ruta}")
        vista_cli.log(f"✔ Listo en {time.perf_counter() - inicio:.1f} s")
        return 0

    @staticmethod
    def _obtener_carpeta(etiqueta: str, valor: str | None) -> str:
        """Usa la carpeta dada por argumento o la pide por consola hasta que sea válida."""
        if valor:
            return valor
        volumenes = listar_volumenes()
        while True:
            texto = vista_cli.pedir_carpeta(etiqueta, volumenes)
            if texto.strip() and interpretar_ruta(texto).is_dir():
                return texto
            vista_cli.error(f"«{texto}» no es una carpeta válida. Inténtalo de nuevo.")
