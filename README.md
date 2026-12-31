# Comparador de carpetas y discos

![Python](https://img.shields.io/badge/Python-3.14%2B-3776AB?logo=python&logoColor=white)
![Tkinter](https://img.shields.io/badge/GUI-Tkinter-informational)
![Dependencias](https://img.shields.io/badge/dependencias-0-brightgreen)
![Arquitectura](https://img.shields.io/badge/arquitectura-MVC-blueviolet)
![Licencia](https://img.shields.io/badge/licencia-MIT-yellow)

Herramienta de escritorio y de terminal para **comparar dos carpetas, discos o volúmenes** (un disco externo con su copia de seguridad, un pendrive con una carpeta de Descargas...) y saber exactamente qué archivos son iguales, cuáles cambiaron, cuáles faltan en cada lado y cuáles están en otra carpeta.

![Ventana principal del comparador](docs/captura.png)

## ¿Para qué sirve?

Antes de borrar un disco, formatear un pendrive o dar por buena una copia de seguridad, hace falta confirmar que **todo está copiado y sin cambios**. Hacerlo a mano con miles de archivos es imposible; esta herramienta lo hace en minutos y deja un informe en CSV.

## Características

- **Interfaz gráfica** (Tkinter) y **modo terminal**, ambos sobre la misma lógica.
- **Elección manual de lo que se compara**: desplegable con los volúmenes montados, botón *Examinar…* o ruta escrita a mano. En la terminal se pueden pasar como argumentos, elegir de una lista numerada o arrastrar la carpeta.
- Clasifica cada archivo como **idéntico**, **distinto**, **solo en A**, **solo en B**, **movido** (el mismo archivo, en otra carpeta) o **error de lectura**.
- Comparación por **tamaño** y, opcionalmente, por **contenido** con hash BLAKE2b.
- **Lee los dos discos a la vez**, cada uno en su propio hilo, para tardar menos sin dejar de leer ningún byte.
- **Veredicto final**: solo dice *Respaldo completo* si lo ha demostrado; si no, explica por qué no.
- **Nada desaparece en silencio**: los archivos de sistema, las carpetas vacías y los enlaces que no se comparan aparecen como *omitidos*.
- **Progreso en vivo** y botón **Cancelar**; la ventana no se congela con discos grandes.
- Tabla de resultados con **filtro por estado** y **búsqueda**.
- **Exportación a CSV** con todos los archivos.
- Ignora la "basura" del sistema: `.DS_Store`, los `._*` que macOS crea junto a otros archivos, `Thumbs.db`, `.Spotlight-V100`, `.Trashes`, `$RECYCLE.BIN`, etc.
- **Sin dependencias externas**: solo la biblioteca estándar de Python.

## Instalación

### App para Mac (sin terminal ni Python)

1. Descarga el `.zip` de la [última versión](https://github.com/jdmejia92/comparar_discos/releases/latest) y ábrelo.
2. Arrastra **Comparador de carpetas** a tu carpeta *Aplicaciones* y ábrela con doble clic.
3. La primera vez, macOS la bloqueará porque no está firmada con una cuenta de desarrollador de Apple. Para permitirla, ve a **Ajustes del Sistema → Privacidad y seguridad** y pulsa **Abrir igualmente**.
4. Cuando macOS pida permiso para acceder a tus discos o carpetas, acéptalo: si no, sus archivos no se podrán leer.

Funciona en Macs con Apple Silicon y con Intel. Si prefieres no autorizar una app sin firmar, instálala con Python o [créala tú mismo](#crear-la-app-de-mac) a partir del código.

### Con Python (macOS, Linux y Windows)

Necesitas **Python 3.14 o superior** con Tkinter. El instalador oficial de [python.org](https://www.python.org/downloads/) ya lo incluye; en Linux puede que tengas que instalarlo aparte (p. ej. `sudo apt install python3-tk`).

```bash
git clone https://github.com/jdmejia92/comparar_discos.git
cd comparar_discos

python3.14 -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .venv\Scripts\activate           # Windows

pip install .
```

Esto crea dos comandos: `comparar-discos` (ventana) y `comparar-discos-cli` (terminal). También puedes usarlo sin instalar nada, con `python main.py` y `python main.py --cli`.

> Probado en **macOS**. El código contempla también Linux y Windows, pero aún no se ha probado en ellos.

## Uso

### Interfaz gráfica

Abre la app o ejecuta `comparar-discos`.

1. Elige la **carpeta A** y la **carpeta B**: desde el desplegable de volúmenes, con *Examinar…* o escribiendo la ruta.
2. Marca o desmarca **Comparar contenido (hash)**.
3. Pulsa **Comparar**. Puedes **Cancelar** en cualquier momento.
4. Revisa el resumen, filtra o busca en la tabla y pulsa **Exportar CSV…** si quieres el informe completo.

También puedes abrir la ventana con las carpetas ya elegidas:

```bash
comparar-discos /Volumes/DISCO_ORIGINAL /Volumes/DISCO_COPIA
```

### Terminal

```bash
# Te pregunta las carpetas (lista numerada de volúmenes, ruta escrita o arrastrada)
comparar-discos-cli

# Pasando las carpetas directamente
comparar-discos-cli /Volumes/DISCO_ORIGINAL /Volumes/DISCO_COPIA

# Solo por tamaño (más rápido) y guardando el CSV donde quieras
comparar-discos-cli /ruta/A /ruta/B --sin-hash --csv ~/Desktop/informe.csv
```

| Opción | Descripción |
|---|---|
| `carpeta_a`, `carpeta_b` | Carpetas, discos o volúmenes a comparar (opcionales). |
| `--cli` | Usa la terminal en lugar de la ventana (`comparar-discos-cli` ya lo incluye). |
| `--sin-hash` | Compara solo por tamaño. Más rápido, pero no detecta cambios que mantienen el tamaño. |
| `--csv RUTA` | Dónde guardar el CSV en modo terminal. Por defecto `~/Desktop/comparacion_archivos.csv`. Si ya existe, no lo reemplaza: guarda `… (2).csv`. |

Ejemplo de salida:

```text
[21:55:42] Escaneando A: /Volumes/DISCO_ORIGINAL
  5 archivos encontrados.
[21:55:42] Escaneando B: /Volumes/DISCO_COPIA
  5 archivos encontrados.
[21:55:42] Comparando 3 archivos en común (tamaño + hash)
  Comparando [##############################] 3/3 (100.0%)
[21:55:42] Verificando 1 posibles movidos (hash)
  Verificando movidos [##############################] 1/1 (100.0%)

  Idénticos ................ 1
  Distintos ................ 2
  Solo en A ................ 1
  Solo en B ................ 1
  Movidos/renombrados ...... 1
  Errores de lectura ....... 0
  Omitidos (sin comparar) .. 0

✘ Respaldo NO verificado
  Motivos: 2 distintos; 1 falta en B; 1 falta en A; 1 movido.
```

## Resultados

| Estado | Significado |
|---|---|
| `identico` | Misma ruta, mismo tamaño y (si se activa) mismo contenido. |
| `distinto` | Misma ruta, pero cambió el tamaño o el contenido. |
| `solo_en_a` | Solo existe en la carpeta A. |
| `solo_en_b` | Solo existe en la carpeta B. |
| `movido` | Mismo nombre, tamaño y (si se activa) contenido, pero en otra ruta: se movió el archivo o se renombró su carpeta. |
| `error` | No se pudo leer entero (permisos, enlace roto, lectura incompleta...). |
| `omitido` | No se compara: archivo o carpeta de sistema, carpeta vacía o enlace a una carpeta. El detalle indica el lado y el motivo. |

### Cuándo dice «Respaldo completo»

Solo si se cumple **todo** esto; en cualquier otro caso dice *Respaldo NO verificado* y enumera los motivos:

- Se comparó el contenido (sin `--sin-hash`) y hay al menos un archivo.
- No hay archivos distintos, exclusivos de un lado, movidos ni errores de lectura. Los movidos cuentan porque dos copias en un disco pueden corresponder a una sola en el otro.
- Nada cambió durante la comparación: al terminar se vuelven a listar las dos carpetas.

Hay dos cosas que no lo impiden, pero siempre se avisan junto al veredicto:

- Los elementos *omitidos*: archivos de sistema, carpetas vacías y enlaces a carpetas. Un archivo `._algo` **sin su original** no se omite: se compara como cualquier otro, porque podría ser lo único que falta en la copia.
- `.DocumentRevisions-V100` y `.TemporaryItems` en la raíz de un disco, carpetas internas de macOS que no se pueden leer.

**Para verificar una copia recién hecha**, expulsa y reconecta los discos antes de comparar. Si no, el sistema puede servir los archivos desde la memoria, y se estaría comprobando la memoria y no el disco.

El CSV tiene tres columnas y se guarda en UTF-8 con BOM, para que Excel muestre bien las tildes:

```csv
estado,ruta_relativa,detalle
identico,igual.txt,
distinto,tam.txt,tamaño 3 vs 6
movido,viejo/foto.jpg,nuevo/foto.jpg
```

## Cómo funciona

1. **Escaneo**: recorre ambas carpetas y anota la ruta relativa y el tamaño de cada archivo, saltando los archivos y carpetas del sistema. Si un nombre solo se diferencia en cómo está codificada una tilde (`ú` como un carácter o como `u` + tilde, algo habitual al copiar entre discos con formatos distintos), se trata como el mismo.
2. **Comparación**: los archivos con la misma ruta relativa se comparan primero por tamaño; si coincide y está activado, se calcula su hash BLAKE2b por bloques de 1 MiB. Si A y B están en volúmenes distintos, se leen a la vez; si están en el mismo, por turnos.
3. **Movidos**: entre los archivos que solo están en un lado, los que coinciden en nombre y tamaño son candidatos. Con la comparación por contenido activada, solo se marcan como movidos si también coincide su hash; si no, siguen como "solo en A" y "solo en B".
4. **Revisión final**: se vuelven a listar A y B para detectar cambios ocurridos durante la comparación, y se comprueba que cada archivo haya acabado en alguna categoría.

## Arquitectura (MVC)

El código sigue el patrón **Modelo–Vista–Controlador**: la lógica no sabe nada de la interfaz, y la ventana y la terminal son dos vistas intercambiables sobre el mismo modelo.

```text
comparar_discos/
├── main.py                     # Abre el programa sin instalarlo
├── comparar_carpetas.py        # Compatibilidad con la versión anterior (lanza el modo terminal)
├── comparador/
│   ├── __main__.py             # Punto de entrada: ventana por defecto, --cli para terminal
│   ├── modelo/                 # Lógica pura, sin print ni tkinter
│   │   ├── entidades.py        # Opciones, progreso, resultado, estados y errores
│   │   ├── escaner.py          # Recorrido de carpetas y hash BLAKE2b
│   │   ├── comparador.py       # Validación y comparación de A contra B
│   │   ├── exportador.py       # Exportación a CSV
│   │   └── volumenes.py        # Detección de discos montados (macOS, Linux, Windows)
│   ├── vista/
│   │   ├── vista_gui.py        # Ventana Tkinter (vista pasiva)
│   │   ├── vista_cli.py        # Salida y preguntas por terminal
│   │   └── veredicto.py        # Texto del veredicto, común a ventana y terminal
│   └── controlador/
│       ├── controlador_gui.py  # Hilo de trabajo + cola para no bloquear la ventana
│       └── controlador_cli.py  # Flujo del modo terminal
├── crear_app_mac.sh            # Genera la app de Mac y su .zip
├── app_mac.spec                # Receta de PyInstaller que usa el script anterior
└── tests/test_modelo.py        # Pruebas automáticas (unittest)
```

**Decisiones técnicas destacadas**

- **Ventana fluida**: la comparación corre en un hilo secundario que nunca toca Tkinter; envía su progreso a una cola que la ventana lee cada 100 ms.
- **Cancelación real**: se comprueba entre archivos y entre bloques de lectura, así que responde incluso con archivos de varios GB.
- **Un hilo y una cola por disco**: el límite es la velocidad de los discos, no Python. Cada disco lee sus archivos en orden y sin esperar al otro. `hashlib` y la lectura liberan el GIL, así que los hilos trabajan realmente en paralelo.
- **BLAKE2b en lugar de MD5**: MD5 está roto criptográficamente; BLAKE2b es seguro e igual de rápido.
- **CSV seguro**: las celdas que empiezan por `=`, `+`, `-` o `@` se neutralizan con `'` para evitar la [inyección de fórmulas](https://owasp.org/www-community/attacks/CSV_Injection) al abrir el informe en Excel o Numbers.
- **Python moderno**: `type` aliases, `match`, `dataclass(slots=True)`, `Path.walk()` y anotaciones diferidas de Python 3.14.

## Crear la app de Mac

```bash
./crear_app_mac.sh
```

Descarga [PyInstaller](https://pyinstaller.org) en un entorno temporal y deja el `.zip` con la app en `dist/`. Necesita el Python de [python.org](https://www.python.org/downloads/), que es el que sirve para Apple Silicon e Intel a la vez.

## Pruebas

```bash
python -m unittest discover tests -v
```

Cubren la clasificación de cada caso, la verificación de los movidos, la comparación sin hash, la cancelación, los avisos de progreso, los archivos ilegibles, los enlaces simbólicos, la validación de rutas y la exportación del CSV. Además, **sabotean respaldos a propósito** (un solo bit cambiado, archivos cortados, faltantes o ilegibles, lecturas incompletas, cambios a mitad de la comparación) para asegurar que nunca se den por completos.

## Limitaciones

- Con `--sin-hash` (o *Comparar contenido* desmarcado), la detección de movidos es una **heurística** (nombre + tamaño): dos archivos distintos con el mismo nombre y tamaño en rutas diferentes se marcarían como movidos. No la uses para decidir qué borrar.
- Un archivo al que se le **cambió el nombre** no se detecta como movido: aparece como "solo en A" y "solo en B".
- Los **enlaces simbólicos a carpetas no se siguen**, para evitar bucles y duplicados.
- No se comparan fechas, permisos ni etiquetas, solo el contenido de los archivos.
- Si A y B son dos **particiones del mismo disco mecánico**, se leerán a la vez y puede ser más lento; el resultado es igual de fiable.
- La tabla de la ventana muestra hasta **5.000 filas** por filtro; el CSV siempre contiene todas.
- Con la comparación por contenido activada, el tiempo depende de cuántos datos haya que leer: en discos grandes puede tardar.

## Cómo contribuir

Las ideas, los avisos de errores y los cambios son bienvenidos. Lo que más ayuda ahora:

- **Probarlo en Windows y Linux** y contar qué funciona y qué no.
- **Detectar los archivos a los que se les cambió el nombre**, que hoy aparecen como "solo en A" y "solo en B".

Para avisar de un error o proponer una idea, abre un [issue](https://github.com/jdmejia92/comparar_discos/issues) e indica tu sistema operativo, qué hiciste y qué mensaje salió. Antes de adjuntar capturas o informes, revisa que no muestren nombres de archivos privados.

Para proponer un cambio en el código:

1. Haz un *fork* del repositorio y crea una rama.
2. Haz el cambio y, si afecta a la comparación, añade una prueba. La regla principal es que un respaldo dudoso **nunca** aparezca como completo.
3. Comprueba que pasan todas las pruebas: `python -m unittest discover tests`.
4. Abre un *pull request* que explique qué cambia y por qué.

## Autor

Creado por **Juan Daniel Mejia Hoyos**.

## Licencia

Distribuido bajo la [licencia MIT](LICENSE). Puedes usar, modificar y compartir esta herramienta libremente, siempre que conserves el aviso de copyright con el nombre del autor.
