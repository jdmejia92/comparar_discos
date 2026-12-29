"""Comparación de dos carpetas: idénticos, distintos, exclusivos de cada lado y movidos."""

import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from .entidades import (
    CARPETAS_INTERNAS,
    CarpetaInvalidaError,
    Entrada,
    Fase,
    Inventario,
    OpcionesComparacion,
    Progreso,
    ResultadoComparacion,
)
from .escaner import (
    CallbackProgreso,
    ResultadoHash,
    describir_error,
    escanear,
    hashes_por_pares,
    intentar_hash,
    revisar_cancelacion,
)


def interpretar_ruta(texto: Path | str) -> Path:
    """La ruta tal cual si existe; si no, sin los espacios ni las comillas de alrededor.

    Hay carpetas cuyo nombre termina en espacio: recortarlo siempre impediría elegirlas.
    """
    ruta = Path(texto).expanduser()
    return ruta if ruta.exists() else Path(str(texto).strip().strip("'\"")).expanduser()


def validar_carpetas(carpeta_a: Path | str | None, carpeta_b: Path | str | None) -> tuple[Path, Path]:
    """Comprueba que A y B existen, son carpetas, no son la misma y ninguna contiene a la otra."""
    rutas: list[Path] = []
    for etiqueta, valor in (("A", carpeta_a), ("B", carpeta_b)):
        texto = str(valor) if valor is not None else ""
        if not texto.strip(" '\""):
            raise CarpetaInvalidaError(f"Falta indicar la carpeta {etiqueta}.")
        ruta = interpretar_ruta(texto)
        if not ruta.exists():
            raise CarpetaInvalidaError(f"La carpeta {etiqueta} no existe:\n{ruta}")
        if not ruta.is_dir():
            raise CarpetaInvalidaError(f"La ruta {etiqueta} no es una carpeta:\n{ruta}")
        rutas.append(ruta)
    a, b = rutas
    # samefile compara la carpeta real: en macOS «Fotos» y «FOTOS» suelen ser la misma
    if a.samefile(b):
        raise CarpetaInvalidaError("Las carpetas A y B son la misma. Elige dos distintas.")
    for dentro, fuera, texto in ((a, b, "A está dentro de la B"), (b, a, "B está dentro de la A")):
        if any(padre.samefile(fuera) for padre in dentro.resolve().parents):
            raise CarpetaInvalidaError(f"La carpeta {texto}. Elige dos carpetas separadas.")
    return a, b


def _en_discos_distintos(a: Path, b: Path) -> bool:
    return a.stat().st_dev != b.stat().st_dev


def _normalizar(nombre: str) -> str:
    """Una «ú» puede guardarse como un carácter o como «u» + tilde: se ven igual y son el mismo nombre."""
    return unicodedata.normalize("NFC", nombre)


def _unificar_nombres(a: Inventario, b: Inventario) -> Inventario:
    """Devuelve ``b`` con las rutas escritas como en ``a`` cuando solo cambia la codificación de las tildes.

    Cada ``Entrada`` conserva su ruta real. Si dos archivos del mismo lado tienen el mismo nombre
    normalizado, se dejan como están: no se puede saber cuál corresponde a cuál.
    """

    def por_nombre(inventario: Inventario) -> dict[str, list[str]]:
        grupos: dict[str, list[str]] = {}
        for rel in inventario:
            grupos.setdefault(_normalizar(rel), []).append(rel)
        return grupos

    en_a, en_b = por_nombre(a), por_nombre(b)
    equivalencias = {
        rutas_b[0]: en_a[nombre][0]
        for nombre, rutas_b in en_b.items()
        if len(rutas_b) == 1 and len(en_a.get(nombre, ())) == 1
    }
    return {equivalencias.get(rel, rel): entrada for rel, entrada in b.items()}


def _verificar_movidos(
    candidatos: list[tuple[str, list[str]]],
    a: Inventario,
    b: Inventario,
    errores: list[tuple[str, str]],
    notificar: CallbackProgreso,
    cancelar: threading.Event,
    a_la_vez: bool,
) -> list[tuple[str, str]]:
    """Empareja cada archivo de A con el primer candidato de B que tenga el mismo contenido.

    Los archivos ilegibles se anotan en ``errores`` y nunca confirman un movido.
    """
    if not candidatos:
        return []

    def hash_o_none(ruta: Path, resultado: ResultadoHash) -> str | None:
        if isinstance(resultado, OSError):
            errores.append((str(ruta), f"no se pudo leer: {describir_error(resultado)}"))
            return None
        return resultado

    # Cada archivo de A se lee a la vez que su primer candidato de B. Los archivos de A con el
    # mismo nombre y tamaño comparten candidatos: el primero se lee una sola vez (None = ya leído).
    pares: list[tuple[Entrada, Entrada | None]] = []
    ya_pedidos: set[str] = set()
    for ra, rutas_b in candidatos:
        pares.append((a[ra], None if rutas_b[0] in ya_pedidos else b[rutas_b[0]]))
        ya_pedidos.add(rutas_b[0])

    total = len(candidatos)
    notificar(
        Progreso(
            Fase.VERIFICANDO_MOVIDOS, 0, total, f"Verificando {total} posibles movidos (hash)", es_inicio=True
        )
    )
    movidos: list[tuple[str, str]] = []
    hashes_b: dict[str, str | None] = {}  # un archivo de B puede ser candidato de varios de A
    hashes = hashes_por_pares(pares, cancelar, a_la_vez=a_la_vez)
    for i, ((ra, rutas_b), (leido_a, leido_b)) in enumerate(zip(candidatos, hashes, strict=True), 1):
        revisar_cancelacion(cancelar)
        hash_a = hash_o_none(a[ra].ruta, leido_a)
        if leido_b is not None:
            hashes_b[rutas_b[0]] = hash_o_none(b[rutas_b[0]].ruta, leido_b)
        if hash_a is not None:
            for rb in rutas_b:
                if rb not in hashes_b:
                    hashes_b[rb] = hash_o_none(b[rb].ruta, intentar_hash(b[rb], cancelar))
                if hashes_b[rb] == hash_a:
                    movidos.append((ra, rb))
                    break
        if i % 10 == 0 or i == total:
            notificar(Progreso(Fase.VERIFICANDO_MOVIDOS, i, total))
    return movidos


def _detectar_cambios(
    opciones: OpcionesComparacion,
    a: Inventario,
    b: Inventario,
    notificar: CallbackProgreso,
    cancelar: threading.Event,
    a_la_vez: bool,
) -> list[str]:
    """Vuelve a listar A y B y devuelve lo que apareció, desapareció o cambió desde el escaneo."""

    def revisar(carpeta: Path, fase: Fase, lado: str, antes: Inventario) -> list[str]:
        try:
            ahora = escanear(
                carpeta,
                fase,
                lado,
                ignorar=opciones.ignorar,
                ignorar_dirs=opciones.ignorar_dirs,
                cancelar=cancelar,
            )
        except CarpetaInvalidaError:
            return [f"{lado}: la carpeta dejó de estar disponible"]
        return [f"{lado}: {rel}" for rel in sorted({rel for rel, _ in antes.items() ^ ahora.items()})]

    fase = Fase.REVISANDO_CAMBIOS
    notificar(Progreso(fase, 0, None, "Revisando si algo cambió durante la comparación", es_inicio=True))
    with ThreadPoolExecutor(2 if a_la_vez else 1) as hilos:
        en_a = hilos.submit(revisar, opciones.carpeta_a, Fase.ESCANEANDO_A, "A", a)
        en_b = hilos.submit(revisar, opciones.carpeta_b, Fase.ESCANEANDO_B, "B", b)
        try:
            cambios = en_a.result() + en_b.result()
        except BaseException:
            cancelar.set()
            raise
    notificar(Progreso(fase, 1, 1, f"{len(cambios)} cambios durante la comparación."))
    return cambios


def comparar(
    opciones: OpcionesComparacion,
    on_progreso: CallbackProgreso | None = None,
    cancelar: threading.Event | None = None,
) -> ResultadoComparacion:
    """Compara ``opciones.carpeta_a`` con ``opciones.carpeta_b``.

    Lanza ``CarpetaInvalidaError`` si alguna no existe y ``ComparacionCancelada`` si se
    activa ``cancelar``. Es seguro llamarla desde un hilo secundario: no toca la interfaz.
    """
    inicio = time.perf_counter()
    notificar = on_progreso or (lambda _p: None)
    cancelar = threading.Event() if cancelar is None else cancelar
    res = ResultadoComparacion(
        carpeta_a=opciones.carpeta_a,
        carpeta_b=opciones.carpeta_b,
        contenido_comparado=opciones.comparar_contenido,
    )
    comunes_escaneo = dict(
        ignorar=opciones.ignorar,
        ignorar_dirs=opciones.ignorar_dirs,
        errores=res.errores,
        omitidos=res.omitidos,
        on_progreso=notificar,
        cancelar=cancelar,
    )
    a = escanear(opciones.carpeta_a, Fase.ESCANEANDO_A, "A", **comunes_escaneo)
    b_original = escanear(opciones.carpeta_b, Fase.ESCANEANDO_B, "B", **comunes_escaneo)
    b = _unificar_nombres(a, b_original)
    res.total_a, res.total_b = len(a), len(b)
    raices = {str(c / d) for c in (opciones.carpeta_a, opciones.carpeta_b) if c.is_mount() for d in CARPETAS_INTERNAS}
    res.errores_internos = [(ruta, m) for ruta, m in res.errores if ruta in raices]
    a_la_vez = _en_discos_distintos(opciones.carpeta_a, opciones.carpeta_b)

    solo_a, solo_b = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
    comunes = sorted(a.keys() & b.keys())

    total = len(comunes)
    modo = "tamaño + hash" if opciones.comparar_contenido else "solo tamaño"
    notificar(
        Progreso(Fase.COMPARANDO, 0, total, f"Comparando {total} archivos en común ({modo})", es_inicio=True)
    )
    paso = 10 if opciones.comparar_contenido else 500
    # Solo se leen los archivos cuyo tamaño coincide; los demás ya se sabe que son distintos
    pares = (
        (a[rel], b[rel])
        if opciones.comparar_contenido and a[rel].tamano == b[rel].tamano
        else (None, None)
        for rel in comunes
    )
    con_error: set[str] = set()
    hashes = hashes_por_pares(pares, cancelar, a_la_vez=a_la_vez)
    for i, (rel, (hash_a, hash_b)) in enumerate(zip(comunes, hashes, strict=True), 1):
        revisar_cancelacion(cancelar)
        ta, tb = a[rel].tamano, b[rel].tamano
        fallos = [h for h in (hash_a, hash_b) if isinstance(h, OSError)]
        if ta != tb:
            res.distintos.append((rel, f"tamaño {ta} vs {tb}"))
        elif not opciones.comparar_contenido:
            res.iguales.append(rel)
        elif fallos:  # se mira antes que la igualdad: un error nunca cuenta como idéntico
            con_error.add(rel)
            res.errores.extend((f.filename or rel, f"no se pudo leer: {describir_error(f)}") for f in fallos)
        elif hash_a is not None and hash_a == hash_b:
            res.iguales.append(rel)
        else:
            res.distintos.append((rel, "mismo tamaño, contenido distinto"))
        if i % paso == 0 or i == total:
            notificar(Progreso(Fase.COMPARANDO, i, total))

    # Posibles movidos: mismo nombre + tamaño en distinta ruta. Puede haber varios en B.
    idx_b: dict[tuple[str, int], list[str]] = {}
    for rb in solo_b:
        idx_b.setdefault((_normalizar(PurePosixPath(rb).name), b[rb].tamano), []).append(rb)
    candidatos: list[tuple[str, list[str]]] = []
    for ra in solo_a:
        clave = (_normalizar(PurePosixPath(ra).name), a[ra].tamano)
        if clave in idx_b:
            candidatos.append((ra, idx_b[clave]))
    if opciones.comparar_contenido:
        movidos = _verificar_movidos(candidatos, a, b, res.errores, notificar, cancelar, a_la_vez)
    else:
        movidos = [(ra, rutas_b[-1]) for ra, rutas_b in candidatos]
    movidos_a = {x for x, _ in movidos}
    movidos_b = {y for _, y in movidos}
    res.solo_a = [r for r in solo_a if r not in movidos_a]
    res.solo_b = [r for r in solo_b if r not in movidos_b]
    res.movidos = movidos

    # Red de seguridad: todo archivo escaneado tiene que haber acabado en alguna categoría
    vistos = {*res.iguales, *(r for r, _ in res.distintos), *con_error}
    res.sin_clasificar = sorted(
        (a.keys() - vistos - set(res.solo_a) - movidos_a) | (b.keys() - vistos - set(res.solo_b) - movidos_b)
    )
    if opciones.comparar_contenido:
        res.cambios = _detectar_cambios(opciones, a, b_original, notificar, cancelar, a_la_vez)

    res.duracion = time.perf_counter() - inicio
    return res
