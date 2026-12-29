"""Controlador de la ventana Tkinter.

La comparación corre en un hilo secundario. Tkinter no es thread-safe, así que ese hilo
nunca toca la interfaz: deja mensajes en una cola y el hilo principal los lee con
``root.after`` para actualizar la vista.
"""

import queue
import threading
import tkinter as tk
from pathlib import Path

from ..modelo import (
    RUTA_CSV_POR_DEFECTO,
    CarpetaInvalidaError,
    ComparacionCancelada,
    Estado,
    Fase,
    OpcionesComparacion,
    Progreso,
    ResultadoComparacion,
    comparar,
    exportar_csv,
    interpretar_ruta,
    listar_volumenes,
    validar_carpetas,
)
from ..vista import formatear_entero
from ..vista.veredicto import AVISO_CACHE, redactar_veredicto
from ..vista.vista_gui import VistaPrincipal

MAX_FILAS = 5000  # filas en la tabla; el CSV siempre lleva todas
INTERVALO_SONDEO_MS = 100

ETIQUETAS = {
    Estado.IDENTICO: "Idéntico",
    Estado.DISTINTO: "Distinto",
    Estado.SOLO_A: "Solo en A",
    Estado.SOLO_B: "Solo en B",
    Estado.MOVIDO: "Movido",
    Estado.ERROR: "Error",
    Estado.OMITIDO: "Omitido",
}
PLURALES = {
    Estado.IDENTICO: "Idénticos",
    Estado.DISTINTO: "Distintos",
    Estado.SOLO_A: "Solo en A",
    Estado.SOLO_B: "Solo en B",
    Estado.MOVIDO: "Movidos",
    Estado.ERROR: "Errores",
    Estado.OMITIDO: "Omitidos",
}
DIFERENCIAS = frozenset(Estado) - {Estado.IDENTICO, Estado.OMITIDO}
FILTROS: dict[str, frozenset[Estado] | None] = {
    "Solo diferencias": DIFERENCIAS,
    "Todos": None,
    **{PLURALES[e]: frozenset({e}) for e in Estado},
}

# ("progreso", Progreso) | ("resultado", ResultadoComparacion) | ("error", Exception) | ("cancelado", None)
type Mensaje = tuple[str, object]


class ControladorGUI:
    def __init__(
        self,
        root: tk.Tk,
        carpeta_a: str | None = None,
        carpeta_b: str | None = None,
        comparar_contenido: bool = True,
    ) -> None:
        self.root = root
        self.vista = VistaPrincipal(root)
        self.resultado: ResultadoComparacion | None = None
        self._hilo: threading.Thread | None = None
        self._cancelar = threading.Event()
        self._cola: queue.SimpleQueue[Mensaje] = queue.SimpleQueue()
        self._id_sondeo: str | None = None

        v = self.vista
        v.bind_comparar(self.comparar)
        v.bind_cancelar(self.cancelar)
        v.bind_exportar(self.exportar)
        v.bind_examinar(self.examinar)
        v.bind_refrescar(self.refrescar_volumenes)
        v.bind_filtro(self.actualizar_tabla)
        v.bind_cerrar(self.cerrar)

        v.set_opciones_filtro(list(FILTROS))
        v.set_aviso_previo(AVISO_CACHE)
        v.set_comparar_contenido(comparar_contenido)
        for lado, valor in (("A", carpeta_a), ("B", carpeta_b)):
            if valor:
                v.set_carpeta(lado, valor)
        self.refrescar_volumenes()
        self._mostrar_resumen(None)

    # ------------------------------------------------------------------ acciones

    def comparar(self) -> None:
        if self._en_curso():
            return
        datos = self.vista.obtener_formulario()
        try:
            ruta_a, ruta_b = validar_carpetas(datos.carpeta_a, datos.carpeta_b)
        except CarpetaInvalidaError as exc:
            self.vista.mostrar_error("Carpetas no válidas", str(exc))
            return

        opciones = OpcionesComparacion(ruta_a, ruta_b, comparar_contenido=datos.comparar_contenido)
        self.resultado = None
        self._cancelar = threading.Event()
        self.vista.limpiar_resultados()
        self._mostrar_resumen(None)
        self.vista.set_ejecutando(True)
        self.vista.mostrar_progreso("Iniciando…", None)
        self._hilo = threading.Thread(
            target=self._trabajar,
            args=(opciones, self._cancelar, self._cola),
            name="comparador",
            daemon=True,
        )
        self._hilo.start()
        self._programar_sondeo()

    def cancelar(self) -> None:
        if self._en_curso():
            self._cancelar.set()
            self.vista.mostrar_progreso("Cancelando…", None)

    def exportar(self) -> None:
        if self.resultado is None:
            return
        ruta = self.vista.pedir_ruta_csv(RUTA_CSV_POR_DEFECTO)
        if not ruta:
            return
        try:
            guardado = exportar_csv(self.resultado, ruta)
        except (OSError, ValueError) as exc:
            self.vista.mostrar_error("No se pudo guardar el CSV", str(exc))
            return
        self.vista.mostrar_info("CSV exportado", f"Resultados guardados en:\n{guardado}")

    def examinar(self, lado: str) -> None:
        actual = self.vista.obtener_carpeta(lado)
        if actual.strip() and interpretar_ruta(actual).is_dir():
            inicial = interpretar_ruta(actual)
        elif Path("/Volumes").is_dir():
            inicial = Path("/Volumes")
        else:
            inicial = Path.home()
        ruta = self.vista.pedir_carpeta(f"Elige la carpeta {lado}", inicial)
        if ruta:
            self.vista.set_carpeta(lado, ruta)

    def refrescar_volumenes(self) -> None:
        self.vista.set_volumenes([str(p) for p in listar_volumenes()])

    def actualizar_tabla(self) -> None:
        if self.resultado is None:
            return
        filtro, busqueda = self.vista.obtener_filtro()
        estados = FILTROS.get(filtro, DIFERENCIAS)
        termino = busqueda.strip().casefold()
        filas: list[tuple[str, str, str]] = []
        total = 0
        for estado, ruta, detalle in self.resultado.filas(estados):
            if termino and termino not in ruta.casefold() and termino not in detalle.casefold():
                continue
            total += 1
            if len(filas) < MAX_FILAS:
                if estado is Estado.MOVIDO:
                    detalle = f"→ {detalle}"
                filas.append((ETIQUETAS[estado], ruta, detalle))
        self.vista.mostrar_filas(filas, total)

    def cerrar(self) -> None:
        self._cancelar.set()
        if self._id_sondeo is not None:
            self.root.after_cancel(self._id_sondeo)
            self._id_sondeo = None
        self.root.destroy()

    # ------------------------------------------------------------------ hilo de trabajo

    @staticmethod
    def _trabajar(
        opciones: OpcionesComparacion, cancelar: threading.Event, cola: queue.SimpleQueue[Mensaje]
    ) -> None:
        """Corre en el hilo secundario: solo usa el modelo y la cola, nunca tkinter."""
        try:
            resultado = comparar(opciones, on_progreso=lambda p: cola.put(("progreso", p)), cancelar=cancelar)
        except ComparacionCancelada:
            cola.put(("cancelado", None))
        except Exception as exc:  # cualquier fallo se muestra en la ventana
            cola.put(("error", exc))
        else:
            cola.put(("resultado", resultado))

    def _en_curso(self) -> bool:
        return self._hilo is not None and self._hilo.is_alive()

    def _programar_sondeo(self) -> None:
        self._id_sondeo = self.root.after(INTERVALO_SONDEO_MS, self._sondear)

    def _sondear(self) -> None:
        self._id_sondeo = None
        ultimo: Progreso | None = None
        while True:
            try:
                tipo, dato = self._cola.get_nowait()
            except queue.Empty:
                break
            match tipo:
                case "progreso":
                    ultimo = dato  # solo se pinta el más reciente
                case "resultado":
                    self._al_terminar(dato)
                    return
                case "cancelado":
                    self._al_detenerse("Comparación cancelada.")
                    return
                case "error":
                    self._al_detenerse("La comparación falló.")
                    self.vista.mostrar_error("Error durante la comparación", str(dato))
                    return
        if ultimo is not None:
            self._mostrar_progreso(ultimo)
        self._programar_sondeo()

    # ------------------------------------------------------------------ actualización de la vista

    def _mostrar_progreso(self, p: Progreso) -> None:
        match p.fase:
            case Fase.ESCANEANDO_A | Fase.ESCANEANDO_B:
                lado = "A" if p.fase is Fase.ESCANEANDO_A else "B"
                texto = f"Escaneando carpeta {lado}… {formatear_entero(p.actual)} archivos encontrados"
                self.vista.mostrar_progreso(texto, None)
            case Fase.COMPARANDO:
                texto = (
                    f"Comparando… {formatear_entero(p.actual)} de "
                    f"{formatear_entero(p.total or 0)} archivos en común"
                )
                self.vista.mostrar_progreso(texto, p.fraccion)
            case Fase.VERIFICANDO_MOVIDOS:
                texto = (
                    f"Verificando movidos… {formatear_entero(p.actual)} de "
                    f"{formatear_entero(p.total or 0)}"
                )
                self.vista.mostrar_progreso(texto, p.fraccion)
            case Fase.REVISANDO_CAMBIOS:
                self.vista.mostrar_progreso("Revisando si algo cambió durante la comparación…", None)

    def _al_terminar(self, resultado: ResultadoComparacion) -> None:
        self.resultado = resultado
        self.vista.set_ejecutando(False)
        self.vista.set_exportar_habilitado(True)
        self.vista.finalizar_progreso(f"✔ Comparación terminada en {resultado.duracion:.1f} s.")
        self._mostrar_resumen(resultado)
        self.actualizar_tabla()

    def _al_detenerse(self, texto: str) -> None:
        self.vista.set_ejecutando(False)
        self.vista.set_exportar_habilitado(False)
        self.vista.finalizar_progreso(texto, completado=False)

    def _mostrar_resumen(self, r: ResultadoComparacion | None) -> None:
        conteos = r.resumen() if r else dict.fromkeys(Estado, 0)
        contadores = [(PLURALES[e], conteos[e]) for e in Estado]
        if r is None:
            detalle = ""
            self.vista.ocultar_veredicto()
        else:
            titulo, lineas = redactar_veredicto(r)
            self.vista.mostrar_veredicto(titulo, "\n".join(lineas), bien=r.respaldo_completo)
            detalle = (
                f"A: {r.carpeta_a}  ({formatear_entero(r.total_a)} archivos)\n"
                f"B: {r.carpeta_b}  ({formatear_entero(r.total_b)} archivos)"
            )
        self.vista.mostrar_resumen(contadores, detalle)
