# bench-py-rust-go

Compara la velocidad y la memoria de Python, Rust y Go al procesar CSV grandes. Se puede usar con cualquier CSV que cumpla los requisitos.

## Uso
Todo corre en Docker; no hace falta instalar Rust, Go ni Polars.
```
docker compose build
docker compose run --rm bench                                             # tests
docker compose run --rm bench python datos/generar.py 1m                  # 1m, 10m o 100m
docker compose run --rm bench python benchmark.py datos/sintetico_1m.json # medir
```
Repite `docker compose build` si cambias el código. Los informes quedan en `resultados/` (`.md` con la tabla y `.json` con cada medición).

Los CSV viven en un volumen de Docker, porque leer una carpeta de Windows desde Docker es más lento. Para borrar la imagen y el volumen: `docker compose down -v --rmi local`.

## Resultados
Mediana del tiempo por tamaño del dataset sintético (24 MB, 249 MB y 2,6 GB):

| Implementación | 1 millón | 10 millones | 100 millones | Memoria máxima (100 M) | Veces Rust (100 M) |
|---|---:|---:|---:|---:|---:|
| Rust | 0,066 s | 0,680 s | 6,570 s | 21,2 MB | 1,0× |
| Go | 0,118 s | 1,195 s | 11,777 s | 28,6 MB | 1,8× |
| Python con Polars | 0,137 s | 1,382 s | 12,203 s | 299,6 MB | 1,9× |
| Python puro | 1,402 s | 14,222 s | 136,908 s | 19,7 MB | 20,8× |

Medido en un Intel Core 5 210H con Docker Desktop (WSL2, 7,5 GB de RAM), en un solo núcleo. Polars está pensado para usar varios, así que aquí no muestra todo su potencial. Detalle de cada medición en [resultados/](resultados/).

## Implementaciones
- Python puro
- Python con Polars (modo streaming)
- Rust (librería compartida)
- Go (librería compartida)

`benchmark.py <dataset.json>` llama y mide las cuatro. Rust y Go se llaman con `ctypes`.

## Tarea
La operación es siempre la misma; las columnas las define cada dataset.
1. Filtrar las filas con `filtro.columna >= filtro.minimo`.
2. Agrupar por `agrupar_por` y sumar `sumar` (multiplicado por `multiplicar_por`, si existe).
3. Ordenar por total de mayor a menor (empates por grupo, en orden de bytes UTF-8).

Todas devuelven el mismo JSON:
`{"filas_omitidas": int, "grupos": [{"grupo": str, "total": int}]}`

Las filas con números vacíos o inválidos se omiten y se cuentan. Los decimales se suman de forma exacta, como enteros escalados.

## Datos
### Usar tu propio dataset
Copia el CSV y su JSON en `datos/`; al arrancar, el contenedor los copia al volumen.

El CSV debe:
- Estar en UTF-8, con encabezado y comillas estándar (RFC 4180).
- Tener el mismo número de campos en todas las filas, sin líneas en blanco.
- No tener saltos `\r\n` dentro de campos entre comillas (Go los convierte en `\n`).
- Tener una columna para agrupar y al menos una numérica.

Se describe con un JSON:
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

`decimales` indica cuántos decimales tiene la columna, de 0 a 18 (por ejemplo, 2 para `19.90`). `minimo` se escribe en las unidades de la columna (por ejemplo, `19.90`). `separador` es un carácter ASCII.

Un número válido es `[+-]?dígitos[.dígitos]`: sin espacios, exponentes ni separadores de miles.

### Dataset sintético
Se genera con semilla fija (42), con 20 categorías y estas columnas:
`id,categoria,cantidad,precio_centavos`

| Filas | Uso | Repeticiones |
|---|---|---|
| 1 millón | Desarrollo | 10 |
| 10 millones | Intermedia | 10 |
| 100 millones (~2,6 GB) | Prueba principal | 3 a 5 |

Los demás datasets usan 10 repeticiones hasta 10 millones de filas y de 3 a 5 si son más grandes.

Los CSV no se suben al repositorio.

## Reglas de medición
- Un solo núcleo: cada proceso queda fijado a una CPU.
- El CSV se lee por partes, nunca completo en memoria.
- Cada medición corre en un proceso nuevo.
- Una pasada de calentamiento que no se cuenta. Deja el CSV en la caché del sistema si cabe en la RAM, así que se mide sobre todo el procesamiento, no el disco.
- Las implementaciones se alternan en cada repetición.
- El tiempo cubre solo `procesar`, sin el arranque de Python ni la carga de la librería.
- La memoria es la máxima de todo el proceso, incluido el intérprete de Python que llama a Rust y Go.
- Cada resultado indica dataset, filas y tamaño.
- Se reportan la mediana del tiempo y la memoria máxima.
- Antes de medir corren los tests y se comprueba que las cuatro dan el mismo resultado en ese dataset. Si no coinciden, no se mide.

## Estructura
```
Dockerfile, compose.yaml     # entorno con las cuatro implementaciones
requirements.txt             # versiones de Polars y pytest
benchmark.py                 # llama y mide las implementaciones
datos/generar.py             # genera el dataset sintético
datos/<dataset>.json         # describe cada dataset
librerias/python/            # puro.py y con_polars.py
librerias/rust/              # Cargo.toml y src/lib.rs
librerias/go/                # go.mod y lib.go
tests/test_resultados.py     # comprueba que los resultados coinciden
resultados/                  # resultados de las mediciones
```

## Licencia
Ver [LICENSE](LICENSE).
