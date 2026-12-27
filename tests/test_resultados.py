"""Comprueba que las cuatro implementaciones cumplen el mismo contrato."""
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "datos")]

import benchmark  # noqa: E402
import generar  # noqa: E402

I64_MAX = 2**63 - 1
IMPLEMENTACIONES = ["python", "polars", "rust", "go"]


@pytest.fixture(params=IMPLEMENTACIONES)
def implementacion(request):
    return request.param


@pytest.fixture
def ejecutar(implementacion, tmp_path):
    """Escribe el CSV y su configuración, y devuelve el resultado ya leído."""

    def _ejecutar(csv, **cambios):
        ruta = crear_dataset(tmp_path, csv, **cambios)
        return json.loads(benchmark.cargar(implementacion)(str(ruta)))

    return _ejecutar


def crear_dataset(carpeta, csv, **cambios):
    ruta_csv = carpeta / "datos.csv"
    ruta_csv.write_bytes(csv if isinstance(csv, bytes) else csv.encode())
    config = {
        "nombre": "prueba",
        "ruta": str(ruta_csv),
        "separador": ",",
        "agrupar_por": "g",
        "sumar": {"columna": "p", "decimales": 0},
        "multiplicar_por": {"columna": "c", "decimales": 0},
        "filtro": {"columna": "c", "decimales": 0, "minimo": 5},
    }
    config.update(cambios)
    config = {k: v for k, v in config.items() if v is not None}
    ruta = carpeta / "prueba.json"
    ruta.write_text(json.dumps(config), encoding="utf-8")
    return ruta


def esperado(*grupos, omitidas=0):
    return {
        "filas_omitidas": omitidas,
        "grupos": [{"grupo": g, "total": t} for g, t in grupos],
    }


SIN_PRODUCTO = {
    "multiplicar_por": None,
    "filtro": {"columna": "p", "decimales": 0, "minimo": -(2**63)},
}


# --- La tarea ---

def test_filtra_agrupa_multiplica_y_ordena(ejecutar):
    csv = "id,g,c,p\n1,a,5,10\n2,b,6,100\n3,a,4,999\n4,a,7,1\n"
    assert ejecutar(csv) == esperado(("b", 600), ("a", 57))


def test_sin_multiplicar_por(ejecutar):
    assert ejecutar("g,c,p\na,5,10\na,9,1\nb,4,7\n", multiplicar_por=None) == esperado(("a", 11))


def test_empates_en_orden_de_bytes_utf8(ejecutar):
    csv = "g,c,p\n\U0001f600,5,1\n\uff5e,5,1\nñ,5,1\nz,5,1\nZ,5,1\n"
    grupos = ["Z", "z", "ñ", "\uff5e", "\U0001f600"]
    assert ejecutar(csv) == esperado(*[(g, 5) for g in grupos])


def test_totales_negativos(ejecutar):
    assert ejecutar("g,p\na,-5\nb,+3\na,-0\n", **SIN_PRODUCTO) == esperado(("b", 3), ("a", -5))


def test_sin_filas(ejecutar):
    assert ejecutar("g,c,p\n") == esperado()


def test_ninguna_fila_pasa_el_filtro(ejecutar):
    assert ejecutar("g,c,p\na,1,1\n") == esperado()


# --- Filas omitidas ---

@pytest.mark.parametrize("malo", [
    "", '""', "abc", "1.0", " 7", "7 ", "1e3", "1_0", "٧", "+", "-", ".", ".5", "5.", "0x1", "NaN", "--1", '"7\n"',
])
def test_omite_numeros_invalidos(ejecutar, malo):
    csv = f"g,c,p\na,5,10\na,5,{malo}\na,{malo},5\n"
    assert ejecutar(csv) == esperado(("a", 50), omitidas=2)


def test_omite_antes_de_filtrar(ejecutar):
    assert ejecutar("g,c,p\na,1,x\nb,5,1\n") == esperado(("b", 5), omitidas=1)


def test_columna_no_usada_no_provoca_omision(ejecutar):
    assert ejecutar("id,g,c,p\nx,a,5,1\n,a,5,1\n") == esperado(("a", 10))


def test_grupo_solo_con_filas_omitidas_no_aparece(ejecutar):
    assert ejecutar("g,c,p\na,,1\n") == esperado(omitidas=1)


# --- Decimales ---

def test_decimales_exactos(ejecutar):
    csv = "g,c,p\na,5.5,0.10\na,6,-0.05\na,5.4,9\na,7,19.9\nb,6,1.234\nb,6.25,1\n"
    assert ejecutar(
        csv,
        sumar={"columna": "p", "decimales": 2},
        multiplicar_por={"columna": "c", "decimales": 1},
        filtro={"columna": "c", "decimales": 1, "minimo": 5.5},
    ) == esperado(("a", 550 - 300 + 139300), omitidas=2)


def test_misma_columna_con_distintos_decimales(ejecutar):
    csv = "g,c,p\na,5,1\na,5.5,1\n"
    assert ejecutar(csv, multiplicar_por={"columna": "c", "decimales": 1}) == esperado(
        ("a", 50), omitidas=1
    )


# --- Formato CSV ---

def test_comillas_rfc4180_y_crlf(ejecutar):
    csv = 'g,c,p\r\n"a,""b""\nc","5","2"\r\n"a,""b""\nc",5,1\r\n'
    assert ejecutar(csv) == esperado(('a,"b"\nc', 15))


def test_grupo_vacio_es_valido(ejecutar):
    assert ejecutar('g,c,p\n,5,1\n"",5,2\nNA,5,1\n') == esperado(("", 15), ("NA", 5))


def test_separador_y_nombres_configurables(ejecutar):
    csv = "año;país\n3;Perú\n4;Perú"
    assert ejecutar(
        csv,
        separador=";",
        agrupar_por="país",
        sumar={"columna": "año", "decimales": 0},
        multiplicar_por=None,
        filtro={"columna": "año", "decimales": 0, "minimo": 0},
    ) == esperado(("Perú", 7))


def test_bom(ejecutar):
    assert ejecutar(b"\xef\xbb\xbfg,c,p\na,5,1\n") == esperado(("a", 5))


def test_grupo_largo(ejecutar):
    grupo = "x" * 300_000
    assert ejecutar(f"g,c,p\n{grupo},5,1\n") == esperado((grupo, 5))


# --- Desbordes y errores ---

def test_limites_de_64_bits(ejecutar):
    csv = f"g,p\na,{I64_MAX}\nb,{-I64_MAX - 1}\nc,{'0' * 40}7\n"
    assert ejecutar(csv, **SIN_PRODUCTO) == esperado(("a", I64_MAX), ("c", 7), ("b", -I64_MAX - 1))


def test_solo_importa_el_total_final(ejecutar):
    csv = f"g,p\na,{I64_MAX}\na,1\na,-1\n"
    assert ejecutar(csv, **SIN_PRODUCTO) == esperado(("a", I64_MAX))


def test_numero_enorme_en_fila_omitida_no_es_error(ejecutar):
    assert ejecutar(f"g,c,p\na,x,{'9' * 30}\na,{'9' * 30},x\n") == esperado(omitidas=2)


@pytest.mark.parametrize("csv", [
    pytest.param(f"g,c,p\na,5,{I64_MAX}\n", id="producto"),
    pytest.param(f"g,c,p\na,1,{I64_MAX + 1}\n", id="valor"),
    pytest.param(f"g,c,p\na,1,-{I64_MAX + 2}\n", id="valor_negativo"),
    pytest.param(f"g,c,p\na,5,{I64_MAX // 5}\na,5,{I64_MAX // 5}\n", id="total"),
])
def test_desborde_es_error(ejecutar, csv):
    with pytest.raises(Exception, match="64 bits"):
        ejecutar(csv)


def test_columna_inexistente_es_error(ejecutar):
    with pytest.raises(Exception, match="no_existe"):
        ejecutar("g,c,p\na,5,1\n", agrupar_por="no_existe")


@pytest.mark.parametrize("cambios", [
    {"filtro": None},
    {"separador": ";;"},
    {"sumar": {"columna": "p", "decimales": -1}},
    {"sumar": {"columna": "p", "decimales": 19}},
    {"filtro": {"columna": "c", "decimales": 0, "minimo": 5.5}},
    {"filtro": {"columna": "c", "decimales": 0, "minimo": "x"}},
])
def test_configuracion_invalida_es_error(ejecutar, cambios):
    with pytest.raises(Exception, match="configuración"):
        ejecutar("g,c,p\na,5,1\n", **cambios)


def test_archivo_inexistente_es_error(implementacion):
    with pytest.raises(Exception, match="(?i)no such file"):
        benchmark.cargar(implementacion)("no_existe.json")


# --- Datos sintéticos ---

def test_generador_es_reproducible(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    generar.generar(a, 5_000, filas_por_bloque=1_000)
    generar.generar(b, 5_000, filas_por_bloque=1_000)
    assert a.read_bytes() == b.read_bytes()
    lineas = a.read_text(encoding="utf-8").splitlines()
    assert lineas[0] == "id,categoria,cantidad,precio_centavos"
    assert [fila.split(",")[0] for fila in lineas[1:]] == [str(i) for i in range(1, 5_001)]
    assert len({fila.split(",")[1] for fila in lineas[1:]}) == 20


def test_coinciden_en_datos_sinteticos(tmp_path):
    ruta_csv = tmp_path / "s.csv"
    generar.generar(ruta_csv, 50_000)
    ruta = crear_dataset(
        tmp_path, ruta_csv.read_bytes(),
        agrupar_por="categoria",
        sumar={"columna": "precio_centavos", "decimales": 0},
        multiplicar_por={"columna": "cantidad", "decimales": 0},
        filtro={"columna": "cantidad", "decimales": 0, "minimo": 5},
    )
    # Referencia independiente de las implementaciones.
    totales = {}
    for linea in ruta_csv.read_text(encoding="utf-8").splitlines()[1:]:
        _, categoria, cantidad, precio = linea.split(",")
        if int(cantidad) >= 5:
            totales[categoria] = totales.get(categoria, 0) + int(cantidad) * int(precio)
    referencia = esperado(*sorted(totales.items(), key=lambda x: (-x[1], x[0])))
    for nombre in IMPLEMENTACIONES:
        assert json.loads(benchmark.cargar(nombre)(str(ruta))) == referencia, nombre


# --- Medición ---

def test_medicion_en_proceso_nuevo(implementacion, tmp_path):
    ruta = crear_dataset(tmp_path, "g,c,p\na,5,1\n")
    medicion = benchmark.medir(implementacion, str(ruta))
    assert medicion["resultado"] == esperado(("a", 5))
    assert medicion["segundos"] > 0
    assert medicion["memoria_max_bytes"] > 1_000_000


def test_medicion_informa_el_error_del_proceso(tmp_path):
    ruta = crear_dataset(tmp_path, "g,c,p\na,5,1\n", agrupar_por="no_existe")
    with pytest.raises(RuntimeError, match="no_existe"):
        benchmark.medir("python", str(ruta))


def test_comparar_rechaza_resultados_distintos():
    igual = esperado(("a", 1))
    benchmark.comparar({"python": igual, "go": igual})
    with pytest.raises(RuntimeError, match="go"):
        benchmark.comparar({"python": igual, "go": esperado(("a", 1), omitidas=1)})


def test_repeticiones_segun_filas():
    assert benchmark.repeticiones(10_000_000) == 10
    assert 3 <= benchmark.repeticiones(10_000_001) <= 5


def test_resumen_usa_mediana_y_maximo():
    mediciones = [{"segundos": s, "memoria_max_bytes": m} for s, m in [(9, 1), (1, 7), (2, 3)]]
    assert benchmark.resumir(mediciones) == {"mediana_segundos": 2, "memoria_max_bytes": 7}


def test_contar_filas_respeta_comillas(tmp_path):
    ruta = crear_dataset(tmp_path, 'g,c,p\n"a\nb",5,1\nc,5,1\n')
    assert benchmark.contar_filas(str(ruta)) == 2
