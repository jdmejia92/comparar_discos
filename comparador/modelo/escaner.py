"""Recorrido de carpetas y cálculo de hashes."""

import errno
import hashlib
import stat
import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from .entidades import (
    IGNORAR,
    IGNORAR_DIRS,
    CarpetaInvalidaError,
    ComparacionCancelada,
    Entrada,
    Fase,
    Inventario,
    Progreso,
)

type CallbackProgreso = Callable[[Progreso], None]
# Hash del archivo, el error que impidió leerlo, o None si no había que leer nada
type ResultadoHash = str | OSError | None

TAM_BLOQUE = 1024 * 1024
AVISAR_CADA = 100  # archivos encontrados entre cada aviso de progreso
PARES_EN_COLA = 32  # cuántos archivos puede adelantarse un disco al otro


def _sin_progreso(_progreso: Progreso) -> None:
    pass


def revisar_cancelacion(cancelar: threading.Event | None) -> None:
    if cancelar is not None and cancelar.is_set():
        raise ComparacionCancelada("Comparación cancelada por el usuario.")


def describir_error(exc: OSError) -> str:
    return exc.strerror or str(exc)


def hash_archivo(
    ruta: Path,
    cancelar: threading.Event | None = None,
    bloque: int = TAM_BLOQUE,
    *,
    tamano: int | None = None,
) -> str:
    """Hash BLAKE2b del archivo, leyendo por bloques y atendiendo la cancelación.

    Si se indica ``tamano`` y no se leyeron exactamente esos bytes, lanza ``OSError``: una
    lectura incompleta no puede demostrar que dos archivos son iguales.
    """
    h = hashlib.blake2b()
    leidos = 0
    with ruta.open("rb") as f:
        while chunk := f.read(bloque):
            revisar_cancelacion(cancelar)
            h.update(chunk)
            leidos += len(chunk)
    if tamano is not None and leidos != tamano:
        raise OSError(errno.EIO, f"lectura incompleta: {leidos} de {tamano} bytes", str(ruta))
    return h.hexdigest()


def intentar_hash(entrada: Entrada | None, cancelar: threading.Event | None = None) -> ResultadoHash:
    """Como ``hash_archivo``, pero devuelve el ``OSError`` en vez de lanzarlo."""
    if entrada is None:
        return None
    revisar_cancelacion(cancelar)
    try:
        return hash_archivo(entrada.ruta, cancelar, tamano=entrada.tamano)
    except OSError as exc:
        return exc


def hashes_por_pares(
    pares: Iterable[tuple[Entrada | None, Entrada | None]],
    cancelar: threading.Event,
    *,
    a_la_vez: bool,
) -> Iterator[tuple[ResultadoHash, ResultadoHash]]:
    """Calcula los hashes de cada par (A, B) y los entrega en el mismo orden.

    Con ``a_la_vez`` cada disco tiene su propio hilo y su propia cola, así que ninguno espera
    al otro. Sin él se lee todo por turnos, que es lo mejor si A y B están en el mismo disco.
    Si algo interrumpe el recorrido, activa ``cancelar`` para que los hilos paren enseguida.
    """
    if not a_la_vez:
        for ea, eb in pares:
            yield intentar_hash(ea, cancelar), intentar_hash(eb, cancelar)
        return

    cola: deque[tuple[Future[ResultadoHash], Future[ResultadoHash]]] = deque()
    with (
        ThreadPoolExecutor(1, thread_name_prefix="disco-A") as disco_a,
        ThreadPoolExecutor(1, thread_name_prefix="disco-B") as disco_b,
    ):
        try:
            for ea, eb in pares:
                cola.append(
                    (disco_a.submit(intentar_hash, ea, cancelar), disco_b.submit(intentar_hash, eb, cancelar))
                )
                if len(cola) >= PARES_EN_COLA:
                    fa, fb = cola.popleft()
                    yield fa.result(), fb.result()
            while cola:
                fa, fb = cola.popleft()
                yield fa.result(), fb.result()
        except BaseException:  # incluye Ctrl+C: sin esto habría que esperar a leer el archivo entero
            cancelar.set()
            raise


def escanear(
    base: Path | str,
    fase: Fase,
    etiqueta: str,
    *,
    ignorar: frozenset[str] = IGNORAR,
    ignorar_dirs: frozenset[str] = IGNORAR_DIRS,
    errores: list[tuple[str, str]] | None = None,
    omitidos: list[tuple[str, str]] | None = None,
    on_progreso: CallbackProgreso | None = None,
    cancelar: threading.Event | None = None,
) -> Inventario:
    """Devuelve {ruta_relativa: Entrada} de todos los archivos bajo ``base``.

    Ignora los nombres de ``ignorar``, los archivos ``._*`` con los que macOS acompaña a otro y
    no entra en las carpetas de ``ignorar_dirs``. Un ``._*`` sin su original se compara como
    cualquier archivo: podría ser lo único que falta en el otro lado. Todo lo que deja fuera se anota en ``omitidos``, y los
    archivos o carpetas ilegibles, en ``errores``: nada desaparece sin dejar rastro.
    """
    raiz = Path(base)
    if not raiz.is_dir():
        raise CarpetaInvalidaError(f"No existe la carpeta: {base}")
    errores = [] if errores is None else errores
    omitidos = [] if omitidos is None else omitidos
    notificar = on_progreso or _sin_progreso
    notificar(Progreso(fase, 0, None, f"Escaneando {etiqueta}: {raiz}", es_inicio=True))

    def al_fallar(exc: OSError) -> None:
        errores.append((exc.filename or str(raiz), describir_error(exc)))

    def omitir(ruta: Path, motivo: str) -> None:
        omitidos.append((ruta.relative_to(raiz).as_posix(), f"{etiqueta}: {motivo}"))

    archivos: Inventario = {}
    for carpeta, subcarpetas, nombres in raiz.walk(on_error=al_fallar):
        revisar_cancelacion(cancelar)
        if not subcarpetas and not nombres and carpeta != raiz:
            omitir(carpeta, "carpeta vacía")
        hermanos = {*subcarpetas, *nombres}
        for d in subcarpetas:
            if d in ignorar_dirs:
                omitir(carpeta / d, "carpeta de sistema")
        subcarpetas[:] = [d for d in subcarpetas if d not in ignorar_dirs]
        for nombre in nombres:
            ruta = carpeta / nombre
            if nombre in ignorar or nombre in ignorar_dirs:
                omitir(ruta, "archivo de sistema")
                continue
            if nombre.startswith("._") and nombre[2:] in hermanos | ignorar | ignorar_dirs:
                omitir(ruta, "datos auxiliares de macOS")
                continue
            try:
                info = ruta.stat()
            except OSError as exc:
                errores.append((str(ruta), describir_error(exc)))
                continue
            if not stat.S_ISREG(info.st_mode):  # los enlaces a carpetas no se siguen
                omitir(ruta, "enlace a carpeta" if stat.S_ISDIR(info.st_mode) else "archivo especial")
                continue
            archivos[ruta.relative_to(raiz).as_posix()] = Entrada(ruta, info.st_size, info.st_mtime_ns)
            if len(archivos) % AVISAR_CADA == 0:
                revisar_cancelacion(cancelar)
                notificar(Progreso(fase, len(archivos), None, f"{len(archivos)} archivos encontrados..."))

    total = len(archivos)
    notificar(Progreso(fase, total, total, f"{total} archivos encontrados."))
    return archivos
