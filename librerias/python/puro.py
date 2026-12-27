"""Implementación en Python puro (solo biblioteca estándar)."""
import csv
import json
import re
import sys

I64_MIN, I64_MAX = -(2**63), 2**63 - 1
MAX_DECIMALES = 18
TAMANO_BUFER = 1 << 20

csv.field_size_limit(sys.maxsize)


class Literal(str):
    """Número del JSON tal como está escrito, para no pasar por flotantes."""


def leer_config(ruta_config):
    """Lee y valida la configuración. `minimo` queda como entero escalado."""
    with open(ruta_config, encoding="utf-8") as archivo:
        datos = json.load(archivo, parse_int=Literal, parse_float=Literal)
    try:
        config = {
            "ruta": _texto(datos["ruta"]),
            "separador": _texto(datos["separador"]),
            "agrupar_por": _texto(datos["agrupar_por"]),
            "sumar": _columna(datos["sumar"]),
            "multiplicar_por": None,
            "filtro": _columna(datos["filtro"]),
        }
        if datos.get("multiplicar_por") is not None:
            config["multiplicar_por"] = _columna(datos["multiplicar_por"])
        separador = config["separador"]
        if len(separador) != 1 or not separador.isascii() or separador in '"\r\n':
            raise ValueError("separador debe ser un carácter ASCII")
        minimo = datos["filtro"]["minimo"]
        if not isinstance(minimo, Literal):
            raise ValueError("minimo debe ser un número")
        minimo = crear_escalador(config["filtro"][1])(minimo)
        if minimo is None or not I64_MIN <= minimo <= I64_MAX:
            raise ValueError("minimo no es válido para los decimales del filtro")
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"configuración inválida: {error}") from error
    config["minimo"] = minimo
    return config


def _texto(valor):
    if type(valor) is not str:
        raise ValueError(f"se esperaba un texto: {valor!r}")
    return valor


def _columna(datos):
    decimales = datos["decimales"]
    if not isinstance(decimales, Literal) or not re.fullmatch("[0-9]{1,2}", decimales):
        raise ValueError("decimales debe ser un entero")
    if int(decimales) > MAX_DECIMALES:
        raise ValueError(f"decimales debe estar entre 0 y {MAX_DECIMALES}")
    return _texto(datos["columna"]), int(decimales)


def patron_numero(decimales):
    fraccion = rf"(?:\.[0-9]{{1,{decimales}}})?" if decimales else ""
    return "[+-]?[0-9]+" + fraccion


def crear_escalador(decimales):
    """Devuelve una función texto -> entero escalado, o None si no es válido."""
    es_numero = re.compile(patron_numero(decimales)).fullmatch

    if decimales == 0:
        def escalar(texto):
            return int(texto) if es_numero(texto) else None
    else:
        def escalar(texto):
            if not es_numero(texto):
                return None
            entero, _, fraccion = texto.partition(".")
            return int(entero + fraccion.ljust(decimales, "0"))
    return escalar


def filtrar(filas, config, encabezado, omitidas):
    """Entrega (grupo, valor) de cada fila que cumple el filtro.

    Suma en `omitidas[0]` las filas con números no válidos.
    """
    def posicion(nombre):
        if nombre not in encabezado:
            raise ValueError(f"no existe la columna {nombre!r}")
        return encabezado.index(nombre)

    minimo = config["minimo"]
    i_grupo = posicion(config["agrupar_por"])
    i_filtro, escalar_filtro = posicion(config["filtro"][0]), crear_escalador(config["filtro"][1])
    i_sumar, escalar_sumar = posicion(config["sumar"][0]), crear_escalador(config["sumar"][1])
    con_factor = config["multiplicar_por"] is not None
    factor = 1
    if con_factor:
        columna, decimales = config["multiplicar_por"]
        i_factor, escalar_factor = posicion(columna), crear_escalador(decimales)
    campos = len(encabezado)

    for fila in filas:
        if len(fila) != campos:
            if not fila:  # línea en blanco
                continue
            raise ValueError(f"fila con {len(fila)} campos; se esperaban {campos}")
        filtro = escalar_filtro(fila[i_filtro])
        valor = escalar_sumar(fila[i_sumar])
        if con_factor:
            factor = escalar_factor(fila[i_factor])
        if filtro is None or valor is None or factor is None:
            omitidas[0] += 1
            continue
        if not (
            I64_MIN <= filtro <= I64_MAX
            and I64_MIN <= valor <= I64_MAX
            and I64_MIN <= factor <= I64_MAX
        ):
            raise OverflowError("un número no cabe en 64 bits")
        if filtro >= minimo:
            if con_factor:
                valor *= factor
                if not I64_MIN <= valor <= I64_MAX:
                    raise OverflowError("un producto no cabe en 64 bits")
            yield fila[i_grupo], valor


def agrupar_y_sumar(pares):
    totales = {}
    for grupo, valor in pares:
        if grupo in totales:
            totales[grupo] += valor
        else:
            totales[grupo] = valor
    return totales


def ordenar(totales):
    # El orden de str coincide con el de sus bytes UTF-8.
    grupos = sorted(totales.items(), key=lambda par: (-par[1], par[0]))
    for _, total in grupos:
        if not I64_MIN <= total <= I64_MAX:
            raise OverflowError("un total no cabe en 64 bits")
    return [{"grupo": grupo, "total": total} for grupo, total in grupos]


def procesar(ruta_config):
    config = leer_config(ruta_config)
    omitidas = [0]
    with open(config["ruta"], encoding="utf-8", newline="", buffering=TAMANO_BUFER) as archivo:
        if archivo.read(1) != "\ufeff":  # BOM opcional
            archivo.seek(0)
        filas = csv.reader(archivo, delimiter=config["separador"], strict=True)
        encabezado = next(filas, [])
        grupos = ordenar(agrupar_y_sumar(filtrar(filas, config, encabezado, omitidas)))
    return json.dumps({"filas_omitidas": omitidas[0], "grupos": grupos}, ensure_ascii=False)
