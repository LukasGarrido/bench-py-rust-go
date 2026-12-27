# bench-py-rust-go

Compara la velocidad y la memoria de Python, Rust y Go al procesar CSV grandes. Se puede usar con cualquier CSV que cumpla los requisitos.

> **Estado:** en definición. La estructura está creada, pero todavía no hay código ni resultados.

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
El CSV debe estar en UTF-8, con encabezado y comillas estándar, y tener una columna para agrupar y al menos una numérica. Se describe con un JSON en `datos/`:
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

`decimales` indica cuántos decimales tiene la columna (por ejemplo, 2 para `19.90`).

### Dataset sintético
Se genera con semilla fija (42), con 20 categorías y estas columnas:
`id,categoria,cantidad,precio_centavos`

| Filas | Uso | Repeticiones |
|---|---|---|
| 1 millón | Desarrollo | 10 |
| 10 millones | Intermedia | 10 |
| 100 millones (~2,8 GB) | Prueba principal | 3 a 5 |

Los demás datasets usan 10 repeticiones hasta 10 millones de filas y de 3 a 5 si son más grandes.

Los CSV no se suben al repositorio.

## Reglas de medición
- Un solo núcleo.
- El CSV se lee por partes, nunca completo en memoria.
- Cada medición corre en un proceso nuevo.
- Una pasada de calentamiento que no se cuenta.
- Cada resultado indica dataset, filas y tamaño.
- Se reportan la mediana del tiempo y la memoria máxima.
- Antes de medir, los tests deben confirmar que las cuatro dan el mismo resultado.

## Estructura
```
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
