"""Pruebas del modelo. Ejecutar desde la raíz del proyecto:

    .venv/bin/python -m unittest discover tests -v
"""

import contextlib
import csv
import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from comparador.modelo import (
    CarpetaInvalidaError,
    ComparacionCancelada,
    Estado,
    Fase,
    Motivo,
    OpcionesComparacion,
    ResultadoComparacion,
    comparar,
    escanear,
    exportar_csv,
    ruta_libre,
    sanear_celda,
    validar_carpetas,
)
from comparador.controlador.controlador_cli import ControladorCLI
from comparador.modelo import comparador as mod_comparador
from comparador.modelo import escaner as mod_escaner
from comparador.modelo.entidades import Entrada
from comparador.vista.veredicto import redactar_veredicto
from comparador.vista.vista_cli import limpiar_ruta_escrita

ES_WINDOWS = os.name == "nt"
# root lo lee todo y en Windows chmod(0) no impide leer: ahí no se puede simular un archivo ilegible
SIN_PERMISOS = ES_WINDOWS or getattr(os, "geteuid", lambda: 0)() == 0


def escribir(raiz: Path, rel: str, contenido: str) -> Path:
    ruta = raiz / rel
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


def enlazar(enlace: Path, destino: Path) -> None:
    try:
        enlace.symlink_to(destino, target_is_directory=True)
    except OSError as exc:  # Windows sin modo de desarrollador
        raise unittest.SkipTest(f"no se pueden crear enlaces: {exc}") from exc


class BaseFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.a = base / "A"
        self.b = base / "B"
        self.salida = base / "salida"
        for carpeta in (self.a, self.b, self.salida):
            carpeta.mkdir()

        escribir(self.a, "igual.txt", "hola")
        escribir(self.b, "igual.txt", "hola")
        escribir(self.a, "tam_distinto.txt", "abc")
        escribir(self.b, "tam_distinto.txt", "abcdef")
        escribir(self.a, "sub/mismo_tam.txt", "aaaa")
        escribir(self.b, "sub/mismo_tam.txt", "bbbb")
        escribir(self.a, "solo_a.txt", "x")
        escribir(self.b, "solo_b.txt", "y")
        escribir(self.a, "viejo/movido.jpg", "contenido movido")
        escribir(self.b, "nuevo/movido.jpg", "contenido movido")
        # Deben ignorarse
        escribir(self.a, ".DS_Store", "basura")
        escribir(self.a, "._igual.txt", "basura")
        escribir(self.a, ".Trashes/borrado.txt", "basura")
        escribir(self.b, ".Spotlight-V100/indice", "basura")

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestComparar(BaseFixture):
    def test_clasifica_cada_caso(self) -> None:
        r = comparar(OpcionesComparacion(self.a, self.b))
        self.assertEqual(r.total_a, 5)
        self.assertEqual(r.total_b, 5)
        self.assertEqual(r.iguales, ["igual.txt"])
        self.assertEqual(
            r.distintos,
            [
                ("sub/mismo_tam.txt", "mismo tamaño, contenido distinto"),
                ("tam_distinto.txt", "tamaño 3 vs 6"),
            ],
        )
        self.assertEqual(r.solo_a, ["solo_a.txt"])
        self.assertEqual(r.solo_b, ["solo_b.txt"])
        self.assertEqual(r.movidos, [("viejo/movido.jpg", "nuevo/movido.jpg")])
        self.assertEqual(r.errores, [])

    def test_sin_hash_solo_compara_tamano(self) -> None:
        r = comparar(OpcionesComparacion(self.a, self.b, comparar_contenido=False))
        self.assertEqual(r.iguales, ["igual.txt", "sub/mismo_tam.txt"])
        self.assertEqual(r.distintos, [("tam_distinto.txt", "tamaño 3 vs 6")])

    def test_cancelacion(self) -> None:
        cancelar = threading.Event()
        cancelar.set()
        with self.assertRaises(ComparacionCancelada):
            comparar(OpcionesComparacion(self.a, self.b), cancelar=cancelar)

    def test_progreso_avisa_cada_fase(self) -> None:
        avisos = []
        comparar(OpcionesComparacion(self.a, self.b), on_progreso=avisos.append)
        inicios = [p.fase for p in avisos if p.es_inicio]
        self.assertEqual(
            inicios,
            [
                Fase.ESCANEANDO_A,
                Fase.ESCANEANDO_B,
                Fase.COMPARANDO,
                Fase.VERIFICANDO_MOVIDOS,
                Fase.REVISANDO_CAMBIOS,
            ],
        )
        for fase, total in ((Fase.COMPARANDO, 3), (Fase.VERIFICANDO_MOVIDOS, 1)):
            ultimo = [p for p in avisos if p.fase is fase][-1]
            self.assertEqual((ultimo.actual, ultimo.total), (total, total))

    def test_resumen_y_filas(self) -> None:
        r = comparar(OpcionesComparacion(self.a, self.b))
        self.assertEqual(
            r.resumen(),
            {
                Estado.IDENTICO: 1,
                Estado.DISTINTO: 2,
                Estado.SOLO_A: 1,
                Estado.SOLO_B: 1,
                Estado.MOVIDO: 1,
                Estado.ERROR: 0,
                Estado.OMITIDO: 4,
            },
        )
        self.assertEqual(len(list(r.filas())), 10)
        self.assertEqual(list(r.filas([Estado.SOLO_B])), [(Estado.SOLO_B, "solo_b.txt", "")])

    @unittest.skipIf(SIN_PERMISOS, "aquí no se puede simular un archivo ilegible")
    def test_archivo_ilegible_se_registra_como_error(self) -> None:
        bloqueado = escribir(self.a, "bloqueado.bin", "1234")
        escribir(self.b, "bloqueado.bin", "1234")
        bloqueado.chmod(0)
        try:
            r = comparar(OpcionesComparacion(self.a, self.b))
        finally:
            bloqueado.chmod(0o644)
        self.assertEqual(len(r.errores), 1)
        self.assertIn("bloqueado.bin", r.errores[0][0])
        self.assertNotIn("bloqueado.bin", r.iguales)

    def test_movido_exige_mismo_contenido(self) -> None:
        escribir(self.a, "camara1/IMG_0001.JPG", "foto uno")
        escribir(self.b, "camara2/IMG_0001.JPG", "foto dos")
        r = comparar(OpcionesComparacion(self.a, self.b))
        self.assertEqual(r.movidos, [("viejo/movido.jpg", "nuevo/movido.jpg")])
        self.assertIn("camara1/IMG_0001.JPG", r.solo_a)
        self.assertIn("camara2/IMG_0001.JPG", r.solo_b)

        sin_hash = comparar(OpcionesComparacion(self.a, self.b, comparar_contenido=False))
        self.assertIn(("camara1/IMG_0001.JPG", "camara2/IMG_0001.JPG"), sin_hash.movidos)

    def test_movido_con_varios_candidatos_en_b(self) -> None:
        escribir(self.a, "origen/IMG_0001.JPG", "foto uno")
        escribir(self.b, "copia/IMG_0001.JPG", "foto uno")
        escribir(self.b, "otra/IMG_0001.JPG", "foto dos")
        r = comparar(OpcionesComparacion(self.a, self.b))
        self.assertIn(("origen/IMG_0001.JPG", "copia/IMG_0001.JPG"), r.movidos)
        self.assertNotIn("origen/IMG_0001.JPG", r.solo_a)
        self.assertIn("otra/IMG_0001.JPG", r.solo_b)

    @unittest.skipIf(SIN_PERMISOS, "aquí no se puede simular un archivo ilegible")
    def test_movido_ilegible_no_se_confirma(self) -> None:
        escribir(self.a, "antes/bloqueado.bin", "1234")
        bloqueado = escribir(self.b, "despues/bloqueado.bin", "1234")
        bloqueado.chmod(0)
        try:
            r = comparar(OpcionesComparacion(self.a, self.b))
        finally:
            bloqueado.chmod(0o644)
        self.assertEqual([ruta for ruta, _ in r.errores], [str(bloqueado)])
        self.assertEqual(r.movidos, [("viejo/movido.jpg", "nuevo/movido.jpg")])
        self.assertIn("antes/bloqueado.bin", r.solo_a)
        self.assertIn("despues/bloqueado.bin", r.solo_b)


class TestEscanear(BaseFixture):
    def test_ignora_archivos_y_carpetas_del_sistema(self) -> None:
        inventario = escanear(self.a, Fase.ESCANEANDO_A, "A")
        self.assertEqual(
            sorted(inventario),
            ["igual.txt", "solo_a.txt", "sub/mismo_tam.txt", "tam_distinto.txt", "viejo/movido.jpg"],
        )
        entrada = inventario["tam_distinto.txt"]
        self.assertEqual((entrada.ruta, entrada.tamano), (self.a / "tam_distinto.txt", 3))

    def test_no_sigue_enlaces_a_carpetas(self) -> None:
        enlazar(self.a / "enlace", self.b)
        inventario = escanear(self.a, Fase.ESCANEANDO_A, "A")
        self.assertFalse(any(rel.startswith("enlace") for rel in inventario))

    def test_carpeta_inexistente(self) -> None:
        with self.assertRaises(CarpetaInvalidaError):
            escanear(self.a / "no_existe", Fase.ESCANEANDO_A, "A")


class TestValidarCarpetas(BaseFixture):
    def test_validas(self) -> None:
        self.assertEqual(validar_carpetas(str(self.a), self.b), (self.a, self.b))

    def test_errores(self) -> None:
        archivo = self.a / "igual.txt"
        for a, b in (
            ("", self.b),
            (self.a, None),
            (self.a / "no_existe", self.b),
            (archivo, self.b),
            (self.a, self.a),
            (self.a, self.a / "sub" / ".."),
            (self.a, self.a / "sub"),
            (self.a / "sub", self.a),
        ):
            with self.subTest(a=a, b=b), self.assertRaises(CarpetaInvalidaError):
                validar_carpetas(a, b)

    @unittest.skipIf(ES_WINDOWS, "Windows no admite nombres terminados en espacio")
    def test_nombre_terminado_en_espacio(self) -> None:
        espacio = self.a.with_name("Perú ")
        espacio.mkdir()
        self.assertEqual(validar_carpetas(str(espacio), self.b), (espacio, self.b))
        # Escrita, y arrastrada a la Terminal: escapa los espacios y añade uno al final
        for escrita in (str(espacio), str(espacio).replace(" ", "\\ ") + " ", f"'{espacio}' "):
            with self.subTest(escrita=escrita):
                self.assertEqual(limpiar_ruta_escrita(escrita), str(espacio))

    def test_espacios_y_comillas_sobrantes(self) -> None:
        for texto in (f"  {self.a} ", f'"{self.a}"', f"'{self.a}' "):
            with self.subTest(texto=texto):
                self.assertEqual(validar_carpetas(texto, self.b), (self.a, self.b))
        for vacio in ("   ", "''"):
            with self.subTest(vacio=vacio), self.assertRaisesRegex(CarpetaInvalidaError, "Falta indicar"):
                validar_carpetas(vacio, self.b)

    def test_misma_carpeta_con_otras_mayusculas(self) -> None:
        otra = self.a.with_name("a")
        if not otra.exists():
            self.skipTest("el disco distingue mayúsculas")
        with self.assertRaises(CarpetaInvalidaError):
            validar_carpetas(self.a, otra)


class TestRespaldo(unittest.TestCase):
    """Sabotajes: ningún respaldo dañado o dudoso puede pasar por completo.

    Cada prueba se hace por turnos y con los dos discos a la vez, porque las carpetas
    temporales están en el mismo disco y por sí solas nunca usarían la lectura en paralelo.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.numero = 0

    def crear(self) -> tuple[Path, Path]:
        self.numero += 1
        base = Path(self._tmp.name) / str(self.numero)
        for lado in ("A", "B"):
            escribir(base / lado, "nota.txt", "nota")
            escribir(base / lado, "vacio.txt", "")
            (base / lado / "sub").mkdir()
            (base / lado / "sub/video.bin").write_bytes(bytes(range(256)) * 12_000)
            for i in range(50):  # más que PARES_EN_COLA
                escribir(base / lado, f"muchos/{i:02}.txt", f"archivo {i}")
        return base / "A", base / "B"

    def probar(self, sabotaje, contenido: bool = True):
        """Entrega el resultado de comparar por turnos y a la vez tras aplicar ``sabotaje``."""
        for a_la_vez in (False, True):
            a, b = self.crear()
            sabotaje(a, b)
            with (
                self.subTest(a_la_vez=a_la_vez),
                mock.patch.object(mod_comparador, "_en_discos_distintos", return_value=a_la_vez),
            ):
                yield comparar(OpcionesComparacion(a, b, comparar_contenido=contenido))

    def test_respaldo_identico(self) -> None:
        for r in self.probar(lambda a, b: None):
            self.assertEqual(r.motivos(), {})
            self.assertTrue(r.respaldo_completo)
            self.assertEqual(len(r.iguales), 53)
            self.assertEqual(redactar_veredicto(r)[0], "✔ Respaldo completo")

    def test_un_bit_cambiado(self) -> None:
        for posicion in (0, 1_500_000, 3_071_999):

            def cambiar_bit(_a: Path, b: Path, posicion: int = posicion) -> None:
                datos = bytearray((b / "sub/video.bin").read_bytes())
                datos[posicion] ^= 1
                (b / "sub/video.bin").write_bytes(datos)

            for r in self.probar(cambiar_bit):
                self.assertEqual(r.distintos, [("sub/video.bin", "mismo tamaño, contenido distinto")])
                self.assertFalse(r.respaldo_completo)
                self.assertEqual(redactar_veredicto(r)[0], "✘ Respaldo NO verificado")

    def test_archivo_cortado_o_faltante(self) -> None:
        for r in self.probar(lambda a, b: os.truncate(b / "sub/video.bin", 100)):
            self.assertEqual(r.motivos(), {Motivo.DISTINTOS: 1})
        for r in self.probar(lambda a, b: (b / "nota.txt").unlink()):
            self.assertEqual(r.motivos(), {Motivo.SOLO_A: 1})
        for r in self.probar(lambda a, b: (a / "nota.txt").unlink()):
            self.assertEqual(r.motivos(), {Motivo.SOLO_B: 1})

    @unittest.skipIf(SIN_PERMISOS, "aquí no se puede simular un archivo ilegible")
    def test_archivo_ilegible_en_a_en_b_o_en_ambos(self) -> None:
        for lados in ((0,), (1,), (0, 1)):
            bloquear = lambda *discos, lados=lados: [(discos[i] / "nota.txt").chmod(0) for i in lados]  # noqa: E731
            for r in self.probar(bloquear):
                self.assertEqual(r.motivos(), {Motivo.ERRORES: len(lados)})
                self.assertNotIn("nota.txt", r.iguales)

    def test_lectura_incompleta_en_ambos_no_es_identico(self) -> None:
        """Si los dos discos devuelven menos bytes, los hashes coinciden, pero no vale."""
        real = mod_escaner.hash_archivo

        def hash_cortado(ruta, cancelar=None, bloque=1, *, tamano=None):
            if ruta.name == "video.bin":
                tamano += 1  # como si el disco hubiera entregado un byte de menos
            return real(ruta, cancelar, tamano=tamano)

        with mock.patch.object(mod_escaner, "hash_archivo", hash_cortado):
            for r in self.probar(lambda a, b: None):
                self.assertEqual(r.motivos(), {Motivo.ERRORES: 2})
                self.assertIn("lectura incompleta", r.errores[0][1])

    def test_tildes_codificadas_de_otra_forma_son_el_mismo_nombre(self) -> None:
        fin = "" if ES_WINDOWS else " "  # Windows no admite nombres terminados en espacio
        junta, separada = f"Per\u00fa{fin}", f"Peru\u0301{fin}"  # se ven igual: «Perú »

        for nombre_a, nombre_b in ((junta, separada), (separada, junta)):

            def preparar(a: Path, b: Path, contenido_b: str = "foto") -> None:
                escribir(a, f"{nombre_a}/niño.png", "foto")  # noqa: B023
                escribir(b, f"{nombre_b}/niño.png", contenido_b)  # noqa: B023

            for r in self.probar(preparar):
                self.assertTrue(r.respaldo_completo, r.motivos())
                self.assertIn(f"{nombre_a}/niño.png", r.iguales)
            # Mismo nombre no significa mismo contenido: hay que seguir detectando el daño
            for r in self.probar(lambda a, b: preparar(a, b, "fotO")):  # noqa: B023
                self.assertEqual(r.motivos(), {Motivo.DISTINTOS: 1})

    def test_movido_con_tilde_codificada_de_otra_forma(self) -> None:
        junta, separada = "cami\u00f3n.jpg", "camio\u0301n.jpg"
        for nombre_a, nombre_b in ((junta, separada), (separada, junta)):

            def preparar(a: Path, b: Path) -> None:
                escribir(a, f"p/{nombre_a}", "foto")  # noqa: B023
                escribir(b, f"q/{nombre_b}", "foto")  # noqa: B023

            for r in self.probar(preparar):
                self.assertEqual(r.motivos(), {Motivo.MOVIDOS: 1})

    def test_nombres_que_chocan_al_unificarlos_siguen_separados(self) -> None:
        junta, separada = "\u00fa.txt", "u\u0301.txt"
        una, otra = Entrada(Path("1"), 1, 1), Entrada(Path("2"), 2, 2)
        unificar = mod_comparador._unificar_nombres
        self.assertEqual(unificar({junta: una}, {separada: otra}), {junta: otra})
        # En los dos órdenes: si se confundieran, uno de los dos archivos desaparecería
        self.assertEqual(unificar({junta: una}, {junta: una, separada: otra}), {junta: una, separada: otra})
        self.assertEqual(unificar({junta: una}, {separada: otra, junta: una}), {junta: una, separada: otra})
        self.assertEqual(unificar({junta: una, separada: otra}, {separada: otra}), {separada: otra})

    def test_sin_hash_nunca_es_completo(self) -> None:
        for r in self.probar(lambda a, b: None, contenido=False):
            self.assertEqual(r.motivos(), {Motivo.SIN_CONTENIDO: 1})
            self.assertFalse(r.respaldo_completo)

    def test_carpetas_sin_archivos(self) -> None:
        a, b = Path(self._tmp.name) / "vacia1", Path(self._tmp.name) / "vacia2"
        a.mkdir()
        b.mkdir()
        r = comparar(OpcionesComparacion(a, b))
        self.assertEqual(r.motivos(), {Motivo.SIN_ARCHIVOS: 1})
        self.assertFalse(r.respaldo_completo)

    def test_dos_copias_en_a_y_una_en_b(self) -> None:
        def duplicar(a: Path, b: Path) -> None:
            escribir(a, "p/foto.jpg", "foto")
            escribir(a, "q/foto.jpg", "foto")
            escribir(b, "z/foto.jpg", "foto")

        for r in self.probar(duplicar):
            self.assertEqual(r.movidos, [("p/foto.jpg", "z/foto.jpg"), ("q/foto.jpg", "z/foto.jpg")])
            self.assertEqual(r.motivos(), {Motivo.MOVIDOS: 2})

    def test_omitidos_quedan_a_la_vista(self) -> None:
        def preparar(a: Path, b: Path) -> None:
            escribir(a, ".DS_Store", "x")
            escribir(a, "._nota.txt", "x")
            escribir(a, ".Trashes/borrado.txt", "x")
            (a / "vacia").mkdir()
            enlazar(a / "enlace", a / "sub")

        for r in self.probar(preparar):
            self.assertEqual(
                dict(r.omitidos),
                {
                    ".DS_Store": "A: archivo de sistema",
                    "._nota.txt": "A: datos auxiliares de macOS",
                    ".Trashes": "A: carpeta de sistema",
                    "vacia": "A: carpeta vacía",
                    "enlace": "A: enlace a carpeta",
                },
            )
            self.assertIn("No se compararon 5 elementos", " ".join(redactar_veredicto(r)[1]))

    def test_auxiliar_sin_su_original_se_compara(self) -> None:
        """Un ``._algo`` suelto podría ser lo único que falta en B: no se puede dar por completo."""
        for r in self.probar(lambda a, b: escribir(a, "._contrato.pdf", "x")):
            self.assertEqual(r.solo_a, ["._contrato.pdf"])
            self.assertFalse(r.respaldo_completo)
        # Los que acompañan a archivos de sistema siguen siendo basura aunque estén sueltos
        for r in self.probar(lambda a, b: escribir(a, "._.Trashes", "x")):
            self.assertTrue(r.respaldo_completo, r.motivos())
            self.assertEqual(r.omitidos, [("._.Trashes", "A: datos auxiliares de macOS")])

    def test_cambios_durante_la_comparacion(self) -> None:
        def cambiar_contenido(b: Path) -> None:
            (b / "nota.txt").write_text("ATON")  # mismo tamaño, después de haberse leído
            os.utime(b / "nota.txt", ns=(1, 1))

        for accion, esperado in (
            (cambiar_contenido, "B: nota.txt"),
            (lambda b: (b / "nota.txt").unlink(), "B: nota.txt"),
            (lambda b: escribir(b, "nuevo.txt", "x"), "B: nuevo.txt"),
            (lambda b: b.rename(b.with_name("expulsado")), "B: la carpeta dejó de estar disponible"),
        ):
            with self.subTest(esperado=esperado):
                a, b = self.crear()

                def al_avisar(p, accion=accion, b=b) -> None:
                    if p.fase is Fase.REVISANDO_CAMBIOS and p.es_inicio:
                        accion(b)

                r = comparar(OpcionesComparacion(a, b), on_progreso=al_avisar)
                self.assertEqual(r.cambios, [esperado])
                self.assertEqual(r.motivos(), {Motivo.CAMBIOS: 1})

    @unittest.skipIf(SIN_PERMISOS, "aquí no se puede simular una carpeta ilegible")
    def test_solo_se_perdonan_las_carpetas_internas_de_la_raiz_del_disco(self) -> None:
        a, b = self.crear()
        for rel in (".TemporaryItems", "sub/.TemporaryItems"):
            (b / rel).mkdir()
            (b / rel).chmod(0)
            self.addCleanup((b / rel).chmod, 0o755)
        for es_raiz, internos in ((True, 1), (False, 0)):
            with self.subTest(es_raiz=es_raiz), mock.patch.object(Path, "is_mount", return_value=es_raiz):
                r = comparar(OpcionesComparacion(a, b))
                self.assertEqual(len(r.errores), 2)
                self.assertEqual(len(r.errores_internos), internos)
                self.assertEqual(r.motivos(), {Motivo.ERRORES: 2 - internos})

    def test_archivo_sin_clasificar_impide_el_veredicto(self) -> None:
        r = ResultadoComparacion(Path("A"), Path("B"), total_a=2, total_b=2, iguales=["x"])
        self.assertFalse(r.respaldo_completo)
        r.sin_clasificar = ["y"]
        self.assertEqual(r.motivos(), {Motivo.SIN_CLASIFICAR: 1})

    def test_cancelar_a_mitad_de_lectura(self) -> None:
        """Al cancelar, los dos hilos paran sin terminar de leer los archivos pendientes."""
        a, b = self.crear()
        cancelar = threading.Event()
        leidos: list[Path] = []
        real = mod_escaner.hash_archivo

        def hash_lento(ruta, *args, **kwargs):
            leidos.append(ruta)
            time.sleep(0.005)
            return real(ruta, *args, **kwargs)

        def al_avisar(p) -> None:
            if p.fase is Fase.COMPARANDO and p.actual == 10:
                cancelar.set()

        with (
            mock.patch.object(mod_comparador, "_en_discos_distintos", return_value=True),
            mock.patch.object(mod_escaner, "hash_archivo", hash_lento),
            self.assertRaises(ComparacionCancelada),
        ):
            comparar(OpcionesComparacion(a, b), on_progreso=al_avisar, cancelar=cancelar)
        self.assertLess(len(leidos), 106)
        self.assertFalse([h for h in threading.enumerate() if h.name.startswith("disco-")])

    def test_cada_disco_tiene_su_hilo(self) -> None:
        a, b = self.crear()
        hilos: dict[str, set[str]] = {"A": set(), "B": set()}
        real = mod_escaner.hash_archivo

        def anotar(ruta, *args, **kwargs):
            hilos["A" if ruta.is_relative_to(a) else "B"].add(threading.current_thread().name)
            return real(ruta, *args, **kwargs)

        with mock.patch.object(mod_escaner, "hash_archivo", anotar):
            comparar(OpcionesComparacion(a, b))
            self.assertEqual(hilos["A"], hilos["B"])  # mismo disco: por turnos, en un solo hilo
            hilos["A"].clear()
            hilos["B"].clear()
            with mock.patch.object(mod_comparador, "_en_discos_distintos", return_value=True):
                comparar(OpcionesComparacion(a, b))
        self.assertEqual((hilos["A"], hilos["B"]), ({"disco-A_0"}, {"disco-B_0"}))


class TestExportarCSV(BaseFixture):
    def test_csv_completo(self) -> None:
        r = comparar(OpcionesComparacion(self.a, self.b))
        ruta = exportar_csv(r, self.salida / "out.csv")
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            filas = list(csv.reader(f))
        self.assertEqual(filas[0], ["estado", "ruta_relativa", "detalle"])
        self.assertIn(["movido", "viejo/movido.jpg", "nuevo/movido.jpg"], filas)
        self.assertIn(["distinto", "tam_distinto.txt", "tamaño 3 vs 6"], filas)
        self.assertEqual(sorted(f[0] for f in filas[1:]).count("identico"), 1)
        self.assertIn(["omitido", ".DS_Store", "A: archivo de sistema"], filas)
        self.assertEqual(len(filas), 11)

    def test_marca_para_excel(self) -> None:
        ruta = exportar_csv(ResultadoComparacion(self.a, self.b, iguales=["camión.jpg"]), self.salida / "out.csv")
        self.assertTrue(ruta.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn("camión.jpg", ruta.read_text(encoding="utf-8-sig"))

    def test_nombre_con_codificacion_danada(self) -> None:
        """Un nombre que no es UTF-8 válido no puede dejar el informe a medias."""
        r = ResultadoComparacion(self.a, self.b, iguales=["uno.txt", "mal\udce9.txt", "dos.txt"])
        lineas = exportar_csv(r, self.salida / "out.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lineas[1:], ["identico,uno.txt,", "identico,mal\\udce9.txt,", "identico,dos.txt,"])

    def test_ruta_libre(self) -> None:
        informe = self.salida / "informe.csv"
        self.assertEqual(ruta_libre(informe), informe)
        informe.write_text("anterior")
        self.assertEqual(ruta_libre(informe), self.salida / "informe (2).csv")
        (self.salida / "informe (2).csv").write_text("anterior")
        self.assertEqual(ruta_libre(str(informe)), self.salida / "informe (3).csv")

    def test_la_terminal_no_reemplaza_un_informe(self) -> None:
        informe = self.salida / "informe.csv"
        informe.write_text("anterior")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ControladorCLI(str(self.a), str(self.b), ruta_csv=str(informe)).ejecutar(), 0)
        self.assertEqual(informe.read_text(), "anterior")
        self.assertTrue((self.salida / "informe (2).csv").exists())

    def test_neutraliza_formulas(self) -> None:
        escribir(self.a, "=SUMA(A1).txt", "x1")
        r = comparar(OpcionesComparacion(self.a, self.b))
        ruta = exportar_csv(r, self.salida / "out.csv")
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            rutas = [fila[1] for fila in csv.reader(f)]
        self.assertIn("'=SUMA(A1).txt", rutas)
        self.assertFalse(any(celda.startswith("=") for celda in rutas))

    def test_sanear_celda(self) -> None:
        for peligroso in ("=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"):
            self.assertEqual(sanear_celda(peligroso), "'" + peligroso)
        self.assertEqual(sanear_celda("fotos/2024.jpg"), "fotos/2024.jpg")


if __name__ == "__main__":
    unittest.main()
