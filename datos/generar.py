"""Genera el dataset sintético: python datos/generar.py {1m,10m,100m}"""
import argparse
import os
import random
from multiprocessing import get_context
from pathlib import Path

SEMILLA = 42
TAMANOS = {"1m": 1_000_000, "10m": 10_000_000, "100m": 100_000_000}
FILAS_POR_BLOQUE = 250_000
CATEGORIAS = [
    "alimentos", "bebidas", "belleza", "calzado", "deportes",
    "electronica", "farmacia", "ferreteria", "floristeria", "hogar",
    "iluminacion", "jardineria", "joyeria", "jugueteria", "libros",
    "mascotas", "musica", "oficina", "papeleria", "ropa",
]
CANTIDADES = range(1, 11)
PRECIOS = range(100, 100_000)


def generar_bloque(numero, primera, ultima):
    # Cada bloque tiene su propia semilla: el resultado no depende de los procesos.
    azar = random.Random(f"{SEMILLA}-{numero}")
    n = ultima - primera + 1
    filas = zip(
        range(primera, ultima + 1),
        azar.choices(CATEGORIAS, k=n),
        azar.choices(CANTIDADES, k=n),
        azar.choices(PRECIOS, k=n),
    )
    return "".join([f"{i},{c},{q},{p}\n" for i, c, q, p in filas]).encode()


def generar(ruta, filas, filas_por_bloque=FILAS_POR_BLOQUE):
    bloques = [
        (numero, inicio + 1, min(inicio + filas_por_bloque, filas))
        for numero, inicio in enumerate(range(0, filas, filas_por_bloque))
    ]
    procesos = min(len(bloques), 6, max(1, (os.cpu_count() or 1) // 2))
    temporal = Path(f"{ruta}.tmp")
    with open(temporal, "wb") as archivo, get_context("spawn").Pool(procesos) as pool:
        archivo.write(b"id,categoria,cantidad,precio_centavos\n")
        # Por tandas, para no acumular bloques en memoria.
        for i in range(0, len(bloques), procesos):
            archivo.writelines(pool.starmap(generar_bloque, bloques[i:i + procesos]))
    temporal.replace(ruta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tamano", choices=TAMANOS)
    tamano = parser.parse_args().tamano
    ruta = Path(__file__).resolve().parent / f"sintetico_{tamano}.csv"
    generar(ruta, TAMANOS[tamano])
    print(f"{ruta}: {TAMANOS[tamano]:,} filas, {ruta.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
