"""Entidades del dominio: opciones, progreso, resultado y errores de la comparación."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

IGNORAR = frozenset({".DS_Store", "Thumbs.db", "desktop.ini", ".localized"})
IGNORAR_DIRS = frozenset(
    {
        ".Spotlight-V100",
        ".fseventsd",
        ".Trashes",
        "System Volume Information",
        "$RECYCLE.BIN",
    }
)


# Carpetas internas de macOS en la raíz de un disco: nadie puede leerlas sin permisos de
# administrador y no contienen archivos del usuario. Su error no impide dar por bueno un respaldo.
CARPETAS_INTERNAS = frozenset({".DocumentRevisions-V100", ".TemporaryItems"})


class Estado(StrEnum):
    """Estado de un archivo tras la comparación (el valor es el texto que va al CSV)."""

    IDENTICO = "identico"
    DISTINTO = "distinto"
    SOLO_A = "solo_en_a"
    SOLO_B = "solo_en_b"
    MOVIDO = "movido"
    ERROR = "error"
    OMITIDO = "omitido"  # no se compara: archivo de sistema, carpeta vacía o enlace a carpeta


class Fase(StrEnum):
    ESCANEANDO_A = "escaneando A"
    ESCANEANDO_B = "escaneando B"
    COMPARANDO = "comparando"
    VERIFICANDO_MOVIDOS = "verificando movidos"
    REVISANDO_CAMBIOS = "revisando cambios"


class Motivo(StrEnum):
    """Razón por la que una comparación no demuestra que el respaldo esté completo."""

    SIN_CONTENIDO = "sin contenido"
    SIN_ARCHIVOS = "sin archivos"
    DISTINTOS = "distintos"
    SOLO_A = "solo en A"
    SOLO_B = "solo en B"
    MOVIDOS = "movidos"
    ERRORES = "errores"
    CAMBIOS = "cambios"
    SIN_CLASIFICAR = "sin clasificar"


class Entrada(NamedTuple):
    """Un archivo encontrado al escanear."""

    ruta: Path  # ruta absoluta
    tamano: int  # bytes
    modificado: int  # fecha de modificación en nanosegundos


# ruta relativa (posix) -> Entrada
type Inventario = dict[str, Entrada]
# (estado, ruta relativa, detalle)
type Fila = tuple[Estado, str, str]


class ComparadorError(Exception):
    """Error base del comparador."""


class CarpetaInvalidaError(ComparadorError):
    """La carpeta indicada no existe, no es una carpeta o A y B son la misma."""


class ComparacionCancelada(ComparadorError):
    """El usuario canceló la comparación."""


@dataclass(slots=True, frozen=True)
class OpcionesComparacion:
    carpeta_a: Path
    carpeta_b: Path
    comparar_contenido: bool = True
    ignorar: frozenset[str] = IGNORAR
    ignorar_dirs: frozenset[str] = IGNORAR_DIRS


@dataclass(slots=True, frozen=True)
class Progreso:
    """Aviso de avance que el modelo envía a quien lo escuche (vista CLI o GUI)."""

    fase: Fase
    actual: int
    total: int | None  # None mientras se escanea (no se sabe cuántos archivos hay)
    mensaje: str = ""
    es_inicio: bool = False

    @property
    def fraccion(self) -> float | None:
        if self.total is None:
            return None
        return self.actual / self.total if self.total else 1.0


@dataclass(slots=True)
class ResultadoComparacion:
    carpeta_a: Path
    carpeta_b: Path
    total_a: int = 0
    total_b: int = 0
    iguales: list[str] = field(default_factory=list)
    distintos: list[tuple[str, str]] = field(default_factory=list)  # (ruta, detalle)
    solo_a: list[str] = field(default_factory=list)
    solo_b: list[str] = field(default_factory=list)
    movidos: list[tuple[str, str]] = field(default_factory=list)  # (ruta en A, ruta en B)
    errores: list[tuple[str, str]] = field(default_factory=list)  # (ruta, mensaje)
    # Parte de ``errores`` que se debe solo a CARPETAS_INTERNAS en la raíz de un disco
    errores_internos: list[tuple[str, str]] = field(default_factory=list)
    omitidos: list[tuple[str, str]] = field(default_factory=list)  # (ruta, lado y motivo)
    cambios: list[str] = field(default_factory=list)  # lo que cambió mientras se comparaba
    sin_clasificar: list[str] = field(default_factory=list)  # debe quedar siempre vacía
    contenido_comparado: bool = True
    duracion: float = 0.0

    def motivos(self) -> dict[Motivo, int]:
        """Todo lo que impide dar el respaldo por completo, con cuántos casos hay de cada uno."""
        conteos = {
            Motivo.SIN_CONTENIDO: int(not self.contenido_comparado),
            Motivo.SIN_ARCHIVOS: int(self.total_a == 0 or self.total_b == 0),
            Motivo.DISTINTOS: len(self.distintos),
            Motivo.SOLO_A: len(self.solo_a),
            Motivo.SOLO_B: len(self.solo_b),
            Motivo.MOVIDOS: len(self.movidos),
            Motivo.ERRORES: len(self.errores) - len(self.errores_internos),
            Motivo.CAMBIOS: len(self.cambios),
            Motivo.SIN_CLASIFICAR: len(self.sin_clasificar),
        }
        return {motivo: n for motivo, n in conteos.items() if n}

    @property
    def respaldo_completo(self) -> bool:
        """True solo si se demostró que A y B tienen los mismos archivos con el mismo contenido."""
        return not self.motivos() and len(self.iguales) == self.total_a == self.total_b

    def resumen(self) -> dict[Estado, int]:
        return {
            Estado.IDENTICO: len(self.iguales),
            Estado.DISTINTO: len(self.distintos),
            Estado.SOLO_A: len(self.solo_a),
            Estado.SOLO_B: len(self.solo_b),
            Estado.MOVIDO: len(self.movidos),
            Estado.ERROR: len(self.errores),
            Estado.OMITIDO: len(self.omitidos),
        }

    def filas(self, estados: Iterable[Estado] | None = None) -> Iterator[Fila]:
        """Recorre los resultados como filas (estado, ruta, detalle), opcionalmente filtradas."""
        incluir = set(Estado) if estados is None else set(estados)
        if Estado.IDENTICO in incluir:
            yield from ((Estado.IDENTICO, r, "") for r in self.iguales)
        if Estado.DISTINTO in incluir:
            yield from ((Estado.DISTINTO, r, d) for r, d in self.distintos)
        if Estado.SOLO_A in incluir:
            yield from ((Estado.SOLO_A, r, "") for r in self.solo_a)
        if Estado.SOLO_B in incluir:
            yield from ((Estado.SOLO_B, r, "") for r in self.solo_b)
        if Estado.MOVIDO in incluir:
            yield from ((Estado.MOVIDO, a, b) for a, b in self.movidos)
        if Estado.ERROR in incluir:
            yield from ((Estado.ERROR, r, m) for r, m in self.errores)
        if Estado.OMITIDO in incluir:
            yield from ((Estado.OMITIDO, r, d) for r, d in self.omitidos)
