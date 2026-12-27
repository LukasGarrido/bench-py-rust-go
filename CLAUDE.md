# bench-py-rust-go

Benchmark que compara velocidad y memoria de Python, Rust y Go al procesar CSV grandes. Sirve para cualquier CSV que cumpla los requisitos, no para un dataset fijo.

## Estado
Las cuatro implementaciones, los tests y la medición están completos. Los resultados están en `resultados/`.

## Implementaciones
- Python puro
- Python con Polars (modo streaming)
- Rust (librería compartida)
- Go (librería compartida)

`benchmark.py <dataset.json>` llama y mide las cuatro. Rust y Go se llaman con `ctypes`.

## Entorno
Todo corre en Docker (Linux); no instalar Rust, Go ni Polars en el equipo.
```
docker compose build                                      # tras cambiar el código
docker compose run --rm bench                             # tests
docker compose run --rm bench python datos/generar.py 1m  # 1m, 10m o 100m
docker compose run --rm bench python benchmark.py datos/sintetico_1m.json
```
Los CSV viven en el volumen `csv`; al arrancar se copia ahí lo que haya en `datos/`.

## Estructura
```
Dockerfile, compose.yaml, requirements.txt
benchmark.py
datos/{generar.py, <dataset>.json}
librerias/python/{puro.py, con_polars.py}
librerias/rust/{Cargo.toml, src/lib.rs}
librerias/go/{go.mod, lib.go}
tests/test_resultados.py
resultados/
```

## Datos
Cada dataset se describe con un JSON en `datos/`:
```json
{
  "nombre": "sintetico_1m",
  "ruta": "datos/sintetico_1m.csv",
  "separador": ",",
  "agrupar_por": "categoria",
  "sumar": {"columna": "precio_centavos", "decimales": 0},
  "multiplicar_por": {"columna": "cantidad", "decimales": 0},
  "filtro": {"columna": "cantidad", "decimales": 0, "minimo": 5}
}
```
`multiplicar_por` es opcional; el resto es obligatorio.

Requisitos del CSV:
- UTF-8, con encabezado y comillas estándar (RFC 4180).
- Mismo número de campos en todas las filas, sin líneas en blanco
  (Polars no las distingue de campos vacíos).
- Sin `\r\n` dentro de campos entre comillas (Go los convierte en `\n`).
- Una columna para agrupar y al menos una numérica.

Dataset sintético (tests y medición por tamaño):
- Lo genera `datos/generar.py` con semilla fija (42).
- Columnas: `id,categoria,cantidad,precio_centavos`; 20 categorías.
- Tamaños: 1 millón (desarrollo), 10 millones (intermedia) y 100 millones (~2,6 GB, principal). Un JSON por tamaño.

No subir los CSV al repo (`datos/*.csv` en `.gitignore`).

## Tarea
La operación es siempre la misma; las columnas las define cada dataset.
1. Filtrar las filas con `filtro.columna >= filtro.minimo`.
2. Agrupar por `agrupar_por` y sumar `sumar` (multiplicado por `multiplicar_por`, si existe).
3. Ordenar por total de mayor a menor (empates por grupo, en orden de bytes UTF-8).

## Contrato
- Cada implementación expone `procesar(ruta_config)`, que recibe la ruta al JSON del dataset, y devuelve JSON:
  `{"filas_omitidas": int, "grupos": [{"grupo": str, "total": int}]}`
- Internamente usa `filtrar`, `agrupar_y_sumar` y `ordenar`
  (en Polars, sus operaciones equivalentes).
- No escribir nombres de columnas en el código: siempre salen de la configuración.
- Rust y Go exportan una interfaz C. El texto devuelto se libera con `liberar`.
- Si algo falla, Rust y Go devuelven `{"error": "..."}` y Python lanza una excepción.
- Totales en enteros de 64 bits; si se desbordan, es un error. También lo es un número o
  un producto que no quepa. En la suma solo cuenta el total final, no los parciales.
- Los decimales se tratan como enteros escalados según `decimales`, nunca como flotantes.
  El total queda escalado por la suma de los decimales de `sumar` y `multiplicar_por`.
- Una fila se omite y se cuenta en `filas_omitidas` si alguna columna numérica usada
  está vacía, no es un número o tiene más decimales que los declarados.
  Se revisa antes del filtro.
- Número válido: `[+-]?dígitos[.dígitos]`, sin espacios ni exponentes.
- `decimales` va de 0 a 18. `minimo` se escribe en las unidades de la columna, sin escalar.
- Un grupo vacío es un grupo válido (`""`).

## Reglas de medición
- Un solo núcleo (`POLARS_MAX_THREADS=1`, `GOMAXPROCS=1` y proceso fijado a una CPU).
- Leer por partes; nunca cargar todo el CSV en memoria.
- Cada medición corre en un proceso nuevo.
- Una pasada de calentamiento que no se cuenta.
- Repeticiones: 10 hasta 10 millones de filas; de 3 a 5 para datasets más grandes.
- Reportar dataset, filas y tamaño junto a cada resultado.
- Reportar la mediana del tiempo y la memoria máxima.
- Rust con `--release`; Go con `-buildmode=c-shared`.

## Reglas de trabajo
- Los tests deben pasar antes de medir: las cuatro dan el mismo resultado
  (grupos y filas omitidas) en el dataset que se va a medir.
- No optimizar una implementación sin revisar las demás.
- No agregar dependencias sin preguntar.
- No inventar ni editar resultados a mano.

## Equipo
- Windows 11 Home, Intel Core 5 210H (8 núcleos), 16 GB de RAM, SSD NVMe Micron de 512 GB.
- Docker Desktop (WSL2) con 7,5 GB de RAM.
