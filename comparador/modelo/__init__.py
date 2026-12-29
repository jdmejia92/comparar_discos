"""Modelo: lógica de comparación sin dependencias de interfaz."""

from .comparador import comparar, interpretar_ruta, validar_carpetas
from .entidades import (
    IGNORAR,
    IGNORAR_DIRS,
    CarpetaInvalidaError,
    ComparacionCancelada,
    ComparadorError,
    Estado,
    Fase,
    Motivo,
    OpcionesComparacion,
    Progreso,
    ResultadoComparacion,
)
from .escaner import escanear, hash_archivo
from .exportador import RUTA_CSV_POR_DEFECTO, exportar_csv, ruta_libre, sanear_celda
from .volumenes import listar_volumenes

__all__ = [
    "IGNORAR",
    "IGNORAR_DIRS",
    "RUTA_CSV_POR_DEFECTO",
    "CarpetaInvalidaError",
    "ComparacionCancelada",
    "ComparadorError",
    "Estado",
    "Fase",
    "Motivo",
    "OpcionesComparacion",
    "Progreso",
    "ResultadoComparacion",
    "comparar",
    "escanear",
    "exportar_csv",
    "hash_archivo",
    "interpretar_ruta",
    "listar_volumenes",
    "ruta_libre",
    "sanear_celda",
    "validar_carpetas",
]
