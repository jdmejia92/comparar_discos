"""Vista Tkinter: ventana principal del comparador.

Es una vista pasiva: muestra datos y avisa de las acciones del usuario mediante los
callbacks que registra el controlador (``bind_*``). No conoce el modelo ni decide nada.
"""

import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import formatear_entero

LADOS = ("A", "B")
COLOR_BIEN, COLOR_MAL = "#2e9e4f", "#d9453d"  # legibles en modo claro y oscuro
RETARDO_BUSQUEDA_MS = 250

type Accion = Callable[[], None]


@dataclass(slots=True, frozen=True)
class DatosFormulario:
    carpeta_a: str
    carpeta_b: str
    comparar_contenido: bool


class VistaPrincipal(ttk.Frame):
    def __init__(self, root: tk.Tk) -> None:
        super().__init__(root, padding=12)
        self.root = root
        root.title("Comparador de carpetas")
        root.minsize(820, 620)
        root.geometry("1000x720")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)

        self._carpetas = {lado: tk.StringVar() for lado in LADOS}
        self._combos: dict[str, ttk.Combobox] = {}
        self._botones_examinar: dict[str, ttk.Button] = {}
        self._comparar_contenido = tk.BooleanVar(value=True)
        self._filtro = tk.StringVar()
        self._busqueda = tk.StringVar()
        self._estado = tk.StringVar(value="Elige dos carpetas, discos o volúmenes y pulsa «Comparar».")
        self._detalle_resumen = tk.StringVar()
        self._titulo_veredicto = tk.StringVar()
        self._detalle_veredicto = tk.StringVar()
        self._aviso_filas = tk.StringVar()
        self._resumen_vars: dict[str, tk.StringVar] = {}
        self._on_filtro: Accion | None = None
        self._id_busqueda: str | None = None

        self._fuente_cifra = tkfont.nametofont("TkDefaultFont").copy()
        self._fuente_cifra.configure(size=self._fuente_cifra.cget("size") + 6, weight="bold")

        self._crear_seccion_carpetas()
        self._crear_acciones()
        self._crear_progreso()
        self._crear_resumen()
        self._crear_resultados()

    # ------------------------------------------------------------------ construcción

    def _crear_seccion_carpetas(self) -> None:
        marco = ttk.LabelFrame(self, text="Carpetas, discos o volúmenes a comparar", padding=10)
        marco.grid(row=0, column=0, sticky="ew")
        marco.columnconfigure(1, weight=1)
        for fila, lado in enumerate(LADOS):
            ttk.Label(marco, text=f"Carpeta {lado}:").grid(row=fila, column=0, sticky="w", padx=(0, 8), pady=3)
            combo = ttk.Combobox(marco, textvariable=self._carpetas[lado])
            combo.grid(row=fila, column=1, sticky="ew", pady=3)
            boton = ttk.Button(marco, text="Examinar…")
            boton.grid(row=fila, column=2, padx=(8, 0), pady=3)
            self._combos[lado] = combo
            self._botones_examinar[lado] = boton

        opciones = ttk.Frame(marco)
        opciones.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self._chk_contenido = ttk.Checkbutton(
            opciones,
            text="Comparar contenido (hash BLAKE2b) cuando el tamaño coincide",
            variable=self._comparar_contenido,
        )
        self._chk_contenido.pack(side="left")
        self._btn_refrescar = ttk.Button(opciones, text="↻ Actualizar volúmenes")
        self._btn_refrescar.pack(side="right")
        self._aviso_previo = ttk.Label(marco, justify="left")
        self._aviso_previo.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self._ajustar_al_ancho(self._aviso_previo)

    def _crear_acciones(self) -> None:
        marco = ttk.Frame(self)
        marco.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self._btn_comparar = ttk.Button(marco, text="Comparar", default="active")
        self._btn_comparar.pack(side="left")
        self._btn_cancelar = ttk.Button(marco, text="Cancelar", state="disabled")
        self._btn_cancelar.pack(side="left", padx=(8, 0))
        self._btn_exportar = ttk.Button(marco, text="Exportar CSV…", state="disabled")
        self._btn_exportar.pack(side="right")

    def _crear_progreso(self) -> None:
        marco = ttk.Frame(self)
        marco.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        marco.columnconfigure(0, weight=1)
        self._barra = ttk.Progressbar(marco, mode="determinate", maximum=100)
        self._barra.grid(row=0, column=0, sticky="ew")
        ttk.Label(marco, textvariable=self._estado).grid(row=1, column=0, sticky="w", pady=(4, 0))

    def _crear_resumen(self) -> None:
        marco = ttk.LabelFrame(self, text="Resumen", padding=10)
        marco.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self._marco_veredicto = ttk.Frame(marco)  # solo se muestra cuando hay resultado
        self._lbl_veredicto = ttk.Label(
            self._marco_veredicto, textvariable=self._titulo_veredicto, font=self._fuente_cifra
        )
        self._lbl_veredicto.pack(anchor="w")
        detalle = ttk.Label(self._marco_veredicto, textvariable=self._detalle_veredicto, justify="left")
        detalle.pack(fill="x", pady=(2, 8))
        self._ajustar_al_ancho(detalle)
        self._contadores = ttk.Frame(marco)
        self._contadores.pack(fill="x")
        ttk.Label(marco, textvariable=self._detalle_resumen, justify="left").pack(anchor="w", pady=(6, 0))

    def _crear_resultados(self) -> None:
        marco = ttk.LabelFrame(self, text="Resultados", padding=10)
        marco.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(1, weight=1)

        filtros = ttk.Frame(marco)
        filtros.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(filtros, text="Mostrar:").pack(side="left")
        self._combo_filtro = ttk.Combobox(filtros, textvariable=self._filtro, state="readonly", width=18)
        self._combo_filtro.pack(side="left", padx=(4, 16))
        ttk.Label(filtros, text="Buscar:").pack(side="left")
        ttk.Entry(filtros, textvariable=self._busqueda).pack(side="left", fill="x", expand=True, padx=(4, 0))

        tabla_marco = ttk.Frame(marco)
        tabla_marco.grid(row=1, column=0, sticky="nsew")
        tabla_marco.columnconfigure(0, weight=1)
        tabla_marco.rowconfigure(0, weight=1)
        self._tabla = ttk.Treeview(tabla_marco, columns=("estado", "ruta", "detalle"), show="headings")
        for columna, titulo, ancho, estirar in (
            ("estado", "Estado", 110, False),
            ("ruta", "Ruta relativa", 480, True),
            ("detalle", "Detalle", 260, True),
        ):
            self._tabla.heading(columna, text=titulo, anchor="w")
            self._tabla.column(columna, width=ancho, minwidth=80, stretch=estirar, anchor="w")
        vsb = ttk.Scrollbar(tabla_marco, orient="vertical", command=self._tabla.yview)
        hsb = ttk.Scrollbar(tabla_marco, orient="horizontal", command=self._tabla.xview)
        self._tabla.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self._tabla.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        ttk.Label(marco, textvariable=self._aviso_filas).grid(row=2, column=0, sticky="w", pady=(4, 0))

    @staticmethod
    def _ajustar_al_ancho(etiqueta: ttk.Label) -> None:
        """Parte el texto en varias líneas según el ancho que tenga la etiqueta."""
        etiqueta.bind("<Configure>", lambda e: etiqueta.configure(wraplength=e.width))

    # ------------------------------------------------------------------ eventos

    def bind_comparar(self, accion: Accion) -> None:
        self._btn_comparar.configure(command=accion)

    def bind_cancelar(self, accion: Accion) -> None:
        self._btn_cancelar.configure(command=accion)

    def bind_exportar(self, accion: Accion) -> None:
        self._btn_exportar.configure(command=accion)

    def bind_refrescar(self, accion: Accion) -> None:
        self._btn_refrescar.configure(command=accion)

    def bind_examinar(self, accion: Callable[[str], None]) -> None:
        for lado, boton in self._botones_examinar.items():
            boton.configure(command=lambda lado=lado: accion(lado))

    def bind_filtro(self, accion: Accion) -> None:
        """``accion`` se llama al cambiar el filtro o al escribir en la búsqueda."""
        self._on_filtro = accion
        self._combo_filtro.bind("<<ComboboxSelected>>", lambda _e: accion())
        self._busqueda.trace_add("write", self._busqueda_cambiada)

    def bind_cerrar(self, accion: Accion) -> None:
        self.root.protocol("WM_DELETE_WINDOW", accion)

    def _busqueda_cambiada(self, *_args: object) -> None:
        if self._id_busqueda is not None:
            self.after_cancel(self._id_busqueda)
        self._id_busqueda = self.after(RETARDO_BUSQUEDA_MS, self._disparar_filtro)

    def _disparar_filtro(self) -> None:
        self._id_busqueda = None
        if self._on_filtro is not None:
            self._on_filtro()

    # ------------------------------------------------------------------ lectura

    def obtener_formulario(self) -> DatosFormulario:
        return DatosFormulario(
            carpeta_a=self.obtener_carpeta("A"),
            carpeta_b=self.obtener_carpeta("B"),
            comparar_contenido=self._comparar_contenido.get(),
        )

    def obtener_carpeta(self, lado: str) -> str:
        return self._carpetas[lado].get()

    def obtener_filtro(self) -> tuple[str, str]:
        """(opción de filtro elegida, texto de búsqueda)."""
        return self._filtro.get(), self._busqueda.get()

    # ------------------------------------------------------------------ escritura

    def set_carpeta(self, lado: str, ruta: str | Path) -> None:
        self._carpetas[lado].set(str(ruta))

    def set_volumenes(self, rutas: Sequence[str]) -> None:
        for combo in self._combos.values():
            combo.configure(values=list(rutas))

    def set_comparar_contenido(self, activo: bool) -> None:
        self._comparar_contenido.set(activo)

    def set_aviso_previo(self, texto: str) -> None:
        self._aviso_previo.configure(text=texto)

    def set_opciones_filtro(self, opciones: Sequence[str]) -> None:
        self._combo_filtro.configure(values=list(opciones))
        if opciones:
            self._filtro.set(opciones[0])

    def set_ejecutando(self, en_curso: bool) -> None:
        estado = "disabled" if en_curso else "normal"
        for combo in self._combos.values():
            combo.configure(state=estado)
        for boton in (*self._botones_examinar.values(), self._btn_refrescar, self._btn_comparar):
            boton.configure(state=estado)
        self._chk_contenido.configure(state=estado)
        self._btn_cancelar.configure(state="normal" if en_curso else "disabled")
        if en_curso:
            self._btn_exportar.configure(state="disabled")

    def set_exportar_habilitado(self, habilitado: bool) -> None:
        self._btn_exportar.configure(state="normal" if habilitado else "disabled")

    def mostrar_progreso(self, texto: str, fraccion: float | None) -> None:
        """``fraccion`` None = avance desconocido (barra animada); 0..1 = porcentaje."""
        self._estado.set(texto)
        if fraccion is None:
            if str(self._barra.cget("mode")) != "indeterminate":
                self._barra.configure(mode="indeterminate")
                self._barra.start(15)
            return
        if str(self._barra.cget("mode")) == "indeterminate":
            self._barra.stop()
            self._barra.configure(mode="determinate")
        self._barra["value"] = fraccion * 100

    def finalizar_progreso(self, texto: str, completado: bool = True) -> None:
        self._barra.stop()
        self._barra.configure(mode="determinate")
        self._barra["value"] = 100 if completado else 0
        self._estado.set(texto)

    def mostrar_resumen(self, contadores: Sequence[tuple[str, int]], detalle: str) -> None:
        for columna, (nombre, valor) in enumerate(contadores):
            var = self._resumen_vars.get(nombre)
            if var is None:
                var = self._resumen_vars[nombre] = tk.StringVar()
                celda = ttk.Frame(self._contadores)
                celda.grid(row=0, column=columna, sticky="w", padx=(0, 28))
                ttk.Label(celda, text=nombre).pack(anchor="w")
                ttk.Label(celda, textvariable=var, font=self._fuente_cifra).pack(anchor="w")
            var.set(formatear_entero(valor))
        self._detalle_resumen.set(detalle)

    def mostrar_veredicto(self, titulo: str, detalle: str, *, bien: bool) -> None:
        self._titulo_veredicto.set(titulo)
        self._detalle_veredicto.set(detalle)
        self._lbl_veredicto.configure(foreground=COLOR_BIEN if bien else COLOR_MAL)
        self._marco_veredicto.pack(fill="x", before=self._contadores)

    def ocultar_veredicto(self) -> None:
        self._marco_veredicto.pack_forget()

    def mostrar_filas(self, filas: Sequence[tuple[str, str, str]], total: int) -> None:
        self._tabla.delete(*self._tabla.get_children())
        for fila in filas:
            self._tabla.insert("", "end", values=fila)
        if total == 0:
            self._aviso_filas.set("No hay elementos que coincidan con el filtro.")
        elif len(filas) < total:
            self._aviso_filas.set(
                f"Mostrando {formatear_entero(len(filas))} de {formatear_entero(total)} "
                "— exporta el CSV para ver la lista completa."
            )
        else:
            self._aviso_filas.set(f"{formatear_entero(total)} elementos.")

    def limpiar_resultados(self) -> None:
        self._tabla.delete(*self._tabla.get_children())
        self._aviso_filas.set("")

    # ------------------------------------------------------------------ diálogos

    def pedir_carpeta(self, titulo: str, inicial: str | Path) -> str | None:
        ruta = filedialog.askdirectory(parent=self.root, title=titulo, initialdir=str(inicial), mustexist=True)
        return ruta or None

    def pedir_ruta_csv(self, sugerida: Path) -> str | None:
        ruta = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar resultados a CSV",
            initialdir=str(sugerida.parent),
            initialfile=sugerida.name,
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("Todos los archivos", "*")],
        )
        return ruta or None

    def mostrar_error(self, titulo: str, mensaje: str) -> None:
        messagebox.showerror(titulo, mensaje, parent=self.root)

    def mostrar_info(self, titulo: str, mensaje: str) -> None:
        messagebox.showinfo(titulo, mensaje, parent=self.root)
