# bench-py-rust-go

Compara la velocidad y la memoria de Python, Rust y Go al procesar un CSV grande.

> **Estado:** en definición. La estructura está creada, pero todavía no hay código ni resultados.

## Implementaciones
- Python puro
- Python con Polars (modo streaming)
- Rust (librería compartida)
- Go (librería compartida)

`benchmark.py` llama y mide las cuatro. Rust y Go se llaman con `ctypes`.

## Tarea
1. Filtrar las filas con `cantidad >= 5`.
2. Agrupar por `categoria` y sumar `cantidad * precio_centavos`.
3. Ordenar por total de mayor a menor (empates por categoría).

Todas devuelven el mismo JSON: `[{"categoria": str, "total": int}]`

## Datos
CSV generado con semilla fija (42), con 20 categorías y estas columnas:
`id,categoria,cantidad,precio_centavos`

| Filas | Uso | Repeticiones |
|---|---|---|
| 1 millón | Desarrollo | 10 |
| 10 millones | Intermedia | 10 |
| 100 millones (~2,8 GB) | Prueba principal | 3 a 5 |

Los CSV no se suben al repositorio.

## Reglas de medición
- Un solo núcleo.
- El CSV se lee por partes, nunca completo en memoria.
- Cada medición corre en un proceso nuevo.
- Una pasada de calentamiento que no se cuenta.
- Se reportan la mediana del tiempo y la memoria máxima.
- Antes de medir, los tests deben confirmar que las cuatro dan el mismo resultado.

## Estructura
```
benchmark.py                 # llama y mide las implementaciones
datos/generar.py             # genera los CSV
librerias/python/            # puro.py y con_polars.py
librerias/rust/              # Cargo.toml y src/lib.rs
librerias/go/                # go.mod y lib.go
tests/test_resultados.py     # comprueba que los resultados coinciden
resultados/                  # resultados de las mediciones
```

## Licencia
Ver [LICENSE](LICENSE).
