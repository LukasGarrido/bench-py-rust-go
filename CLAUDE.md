# bench-py-rust-go

Benchmark que compara velocidad y memoria de Python, Rust y Go al procesar un CSV grande.

## Estado
El proyecto está en definición. No crear código ni archivos sin que se pida.

## Implementaciones
- Python puro
- Python con Polars (modo streaming)
- Rust (librería compartida)
- Go (librería compartida)

`benchmark.py` llama y mide las cuatro. Rust y Go se llaman con `ctypes`.

## Estructura
```
benchmark.py
datos/generar.py
librerias/python/{puro.py, con_polars.py}
librerias/rust/{Cargo.toml, src/lib.rs}
librerias/go/{go.mod, lib.go}
tests/test_resultados.py
resultados/
```

## Datos
- CSV generado por `datos/generar.py` con semilla fija (42).
- Columnas: `id,categoria,cantidad,precio_centavos`; 20 categorías.
- Prueba principal: 100 millones de filas (~2,8 GB).
- Para desarrollar: 1 millón. Intermedia: 10 millones.
- No subir los CSV al repo (`datos/*.csv` en `.gitignore`).

## Tarea
1. Filtrar las filas con `cantidad >= 5`.
2. Agrupar por `categoria` y sumar `cantidad * precio_centavos`.
3. Ordenar por total de mayor a menor (empates por categoría).

## Contrato
- Cada implementación expone `procesar(ruta_csv)` y devuelve JSON:
  `[{"categoria": str, "total": int}]`
- Internamente usa `filtrar`, `agrupar_y_sumar` y `ordenar`
  (en Polars, sus operaciones equivalentes).
- Rust y Go exportan una interfaz C. El texto devuelto se libera con `liberar`.
- Totales en enteros de 64 bits.

## Reglas de medición
- Un solo núcleo (`POLARS_MAX_THREADS=1`, `GOMAXPROCS=1`).
- Leer por partes; nunca cargar todo el CSV en memoria.
- Cada medición corre en un proceso nuevo.
- Una pasada de calentamiento que no se cuenta.
- Repeticiones: 10 para 1 y 10 millones; de 3 a 5 para 100 millones.
- Reportar la mediana del tiempo y la memoria máxima.
- Rust con `--release`; Go con `-buildmode=c-shared`.

## Reglas de trabajo
- Los tests deben pasar antes de medir: las cuatro dan el mismo resultado.
- No optimizar una implementación sin revisar las demás.
- No agregar dependencias sin preguntar.
- No inventar ni editar resultados a mano.

## Pendiente
- Sistema operativo, RAM y disco del equipo.
