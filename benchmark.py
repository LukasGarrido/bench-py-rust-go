"""Mide las cuatro implementaciones: python benchmark.py datos/<dataset>.json"""
import argparse
import ctypes
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
RESULTADOS = RAIZ / "resultados"
BIBLIOTECAS = {
    "rust": RAIZ / "librerias/rust/target/release/libbench_rust.so",
    "go": RAIZ / "librerias/go/libbench_go.so",
}
IMPLEMENTACIONES = {
    "python": "Python puro",
    "polars": "Python con Polars",
    "rust": "Rust",
    "go": "Go",
}
UN_NUCLEO = {"POLARS_MAX_THREADS": "1", "GOMAXPROCS": "1"}
FILAS_DATASET_GRANDE = 10_000_000


# --- Implementaciones ---

def cargar(implementacion):
    """Devuelve `procesar(ruta_config) -> JSON` de una implementación."""
    if implementacion in BIBLIOTECAS:
        return _cargar_biblioteca(BIBLIOTECAS[implementacion])
    carpeta = str(RAIZ / "librerias/python")
    if carpeta not in sys.path:
        sys.path.insert(0, carpeta)
    if implementacion == "python":
        import puro as modulo
    elif implementacion == "polars":
        import con_polars as modulo
    else:
        raise ValueError(f"implementación desconocida: {implementacion}")
    return modulo.procesar


def _cargar_biblioteca(ruta):
    biblioteca = ctypes.CDLL(str(ruta))
    biblioteca.procesar.argtypes = [ctypes.c_char_p]
    # c_void_p conserva el puntero, necesario para liberarlo.
    biblioteca.procesar.restype = ctypes.c_void_p
    biblioteca.liberar.argtypes = [ctypes.c_void_p]
    biblioteca.liberar.restype = None

    def procesar(ruta_config):
        puntero = biblioteca.procesar(os.fsencode(ruta_config))
        try:
            texto = ctypes.string_at(puntero).decode("utf-8")
        finally:
            biblioteca.liberar(puntero)
        if texto.startswith('{"error"'):
            raise RuntimeError(json.loads(texto)["error"])
        return texto

    return procesar


# --- Medición ---

def memoria_maxima():
    # VmHWM empieza de cero en cada proceso; ru_maxrss puede heredar la del padre.
    for linea in Path("/proc/self/status").read_text().splitlines():
        if linea.startswith("VmHWM:"):
            return int(linea.split()[1]) * 1024
    raise RuntimeError("no se pudo leer la memoria máxima del proceso")


def medir_en_este_proceso(implementacion, ruta_config):
    os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})
    procesar = cargar(implementacion)
    inicio = time.perf_counter()
    texto = procesar(ruta_config)
    segundos = time.perf_counter() - inicio
    memoria = memoria_maxima()
    return {"segundos": segundos, "memoria_max_bytes": memoria, "resultado": json.loads(texto)}


def _en_proceso_nuevo(*argumentos):
    proceso = subprocess.run(
        [sys.executable, str(RAIZ / "benchmark.py"), *argumentos],
        env={**os.environ, **UN_NUCLEO},
        capture_output=True, text=True, encoding="utf-8",
    )
    if proceso.returncode != 0:
        raise RuntimeError(f"falló {' '.join(argumentos)} ({proceso.returncode}):\n{proceso.stderr}")
    return json.loads(proceso.stdout)


def medir(implementacion, ruta_config):
    return _en_proceso_nuevo("--medir", implementacion, ruta_config)


def contar_filas(ruta_config):
    return _en_proceso_nuevo("--contar", ruta_config)


def contar_filas_en_este_proceso(ruta_config):
    import polars as pl

    config = json.loads(Path(ruta_config).read_text(encoding="utf-8"))
    filas = pl.scan_csv(
        config["ruta"], separator=config["separador"], infer_schema=False, glob=False
    )
    return filas.select(pl.len()).collect(engine="streaming").item()


def comparar(resultados):
    """Falla si alguna implementación no coincide con la primera."""
    (referencia, esperado), *otros = resultados.items()
    distintos = [nombre for nombre, resultado in otros if resultado != esperado]
    if distintos:
        raise RuntimeError(f"resultado distinto al de {referencia}: {', '.join(distintos)}")


def repeticiones(filas):
    return 10 if filas <= FILAS_DATASET_GRANDE else 3


def resumir(mediciones):
    return {
        "mediana_segundos": statistics.median(m["segundos"] for m in mediciones),
        "memoria_max_bytes": max(m["memoria_max_bytes"] for m in mediciones),
    }


def medir_dataset(ruta_config):
    config = json.loads(Path(ruta_config).read_text(encoding="utf-8"))
    filas = contar_filas(ruta_config)
    tamano = Path(config["ruta"]).stat().st_size
    veces = repeticiones(filas)
    print(f"{config['nombre']}: {filas:,} filas, {tamano:,} bytes, {veces} repeticiones", flush=True)

    calentamiento = {}
    for nombre in IMPLEMENTACIONES:
        calentamiento[nombre] = medir(nombre, ruta_config)["resultado"]
        print(f"  calentamiento {nombre}: listo", flush=True)
    comparar(calentamiento)
    referencia = calentamiento["python"]

    mediciones = {nombre: [] for nombre in IMPLEMENTACIONES}
    for vuelta in range(1, veces + 1):
        # Alternadas: un cambio en la carga del equipo afecta a todas por igual.
        for nombre in IMPLEMENTACIONES:
            medicion = medir(nombre, ruta_config)
            comparar({"calentamiento": referencia, nombre: medicion.pop("resultado")})
            mediciones[nombre].append(medicion)
            print(f"  {vuelta}/{veces} {nombre}: {medicion['segundos']:.3f} s", flush=True)

    return {
        "dataset": config["nombre"],
        "filas": filas,
        "tamano_bytes": tamano,
        "repeticiones": veces,
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "equipo": describir_equipo(),
        "implementaciones": {
            nombre: {**resumir(m), "mediciones": m} for nombre, m in mediciones.items()
        },
        "resultado": referencia,
    }


# --- Informe ---

def describir_equipo():
    def campo(ruta, clave):
        for linea in Path(ruta).read_text().splitlines():
            if linea.startswith(clave):
                return linea.split(":", 1)[1].strip()
        return "desconocido"

    return {
        "sistema": platform.platform(),
        "procesador": campo("/proc/cpuinfo", "model name"),
        "ram": campo("/proc/meminfo", "MemTotal"),
        "python": platform.python_version(),
    }


def tabla(informe):
    filas = [
        f"# {informe['dataset']}",
        "",
        f"- Filas: {informe['filas']:,}",
        f"- Tamaño: {informe['tamano_bytes'] / 1e6:,.1f} MB",
        f"- Repeticiones: {informe['repeticiones']}",
        f"- Fecha: {informe['fecha']}",
        *(f"- {clave.capitalize()}: {valor}" for clave, valor in informe["equipo"].items()),
        "",
        "| Implementación | Tiempo (mediana) | Mín – máx | Memoria máxima | Veces el más rápido |",
        "|---|---:|---:|---:|---:|",
    ]
    datos = informe["implementaciones"]
    mejor = min(d["mediana_segundos"] for d in datos.values())
    for nombre, d in sorted(datos.items(), key=lambda par: par[1]["mediana_segundos"]):
        tiempos = [m["segundos"] for m in d["mediciones"]]
        filas.append(
            f"| {IMPLEMENTACIONES[nombre]} | {d['mediana_segundos']:.3f} s "
            f"| {min(tiempos):.3f} – {max(tiempos):.3f} s "
            f"| {d['memoria_max_bytes'] / 1e6:.1f} MB | {d['mediana_segundos'] / mejor:.1f}× |"
        )
    return "\n".join(filas) + "\n"


def pasar_tests():
    proceso = subprocess.run([sys.executable, "-m", "pytest", "-q", str(RAIZ / "tests")], cwd=RAIZ)
    if proceso.returncode != 0:
        sys.exit("Los tests no pasan: no se mide.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--medir", choices=IMPLEMENTACIONES, help=argparse.SUPPRESS)
    parser.add_argument("--contar", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("dataset", help="ruta al JSON del dataset")
    opciones = parser.parse_args()
    if opciones.medir:
        print(json.dumps(medir_en_este_proceso(opciones.medir, opciones.dataset)))
        return
    if opciones.contar:
        print(contar_filas_en_este_proceso(opciones.dataset))
        return

    pasar_tests()
    informe = medir_dataset(opciones.dataset)
    RESULTADOS.mkdir(exist_ok=True)
    base = RESULTADOS / informe["dataset"]
    base.with_suffix(".json").write_text(
        json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    base.with_suffix(".md").write_text(tabla(informe), encoding="utf-8")
    print("\n" + tabla(informe))


if __name__ == "__main__":
    main()
