"""Implementación con Polars en modo streaming."""
import json

import polars as pl

from puro import I64_MAX, I64_MIN, leer_config, patron_numero


def numero(columna, decimales):
    """Expresiones (es_valido, entero escalado) de una columna de texto."""
    texto = pl.col(columna)
    valido = texto.str.contains(f"^{patron_numero(decimales)}$")
    if decimales:
        partes = texto.str.split_exact(".", 1).struct
        fraccion = partes.field("field_1").fill_null("").str.pad_end(decimales, "0")
        texto = pl.concat_str(partes.field("field_0"), fraccion)
    # Si es válido pero no cabe en 64 bits, queda nulo.
    return valido, texto.cast(pl.Int64, strict=False)


def filtrar(filas, config):
    """Marca cada fila: omitida, desbordada o cumple el filtro.

    No descarta filas aquí para contar las omitidas en la misma pasada.
    """
    filtro_valido, filtro = numero(*config["filtro"])
    valor_valido, valor = numero(*config["sumar"])
    valida = filtro_valido & valor_valido
    desborda = filtro.is_null() | valor.is_null()
    producto = valor.cast(pl.Int128)
    if config["multiplicar_por"] is not None:
        factor_valido, factor = numero(*config["multiplicar_por"])
        valida &= factor_valido
        desborda |= factor.is_null()
        producto *= factor.cast(pl.Int128)
    return filas.select(
        grupo=pl.col(config["agrupar_por"]),
        valida=valida,
        desborda=desborda,
        cumple=valida & (filtro >= config["minimo"]).fill_null(False),
        valor=producto,
    )


def agrupar_y_sumar(filas):
    cumple = pl.col("cumple")
    fuera_de_rango = ~pl.col("valor").is_between(I64_MIN, I64_MAX)
    return filas.group_by("grupo").agg(
        total=pl.when(cumple).then(pl.col("valor")).otherwise(0).sum(),
        cumplen=cumple.sum(),
        omitidas=(~pl.col("valida")).sum(),
        desborda=(
            (pl.col("valida") & pl.col("desborda")) | (cumple & fuera_de_rango)
        ).fill_null(False).any(),
    )


def ordenar(totales):
    return totales.sort(["total", "grupo"], descending=[True, False])


def procesar(ruta_config):
    config = leer_config(ruta_config)
    filas = pl.scan_csv(
        config["ruta"],
        separator=config["separador"],
        infer_schema=False,  # todo como texto: la validación es nuestra
        empty_string_is_null=False,
        glob=False,
    )
    columnas = [config["agrupar_por"], config["filtro"][0], config["sumar"][0]]
    if config["multiplicar_por"] is not None:
        columnas.append(config["multiplicar_por"][0])
    encabezado = filas.collect_schema().names()
    for columna in columnas:
        if columna not in encabezado:
            raise ValueError(f"no existe la columna {columna!r}")

    totales = ordenar(agrupar_y_sumar(filtrar(filas, config))).collect(engine="streaming")
    if totales["desborda"].any():
        raise OverflowError("un número o producto no cabe en 64 bits")
    grupos = []
    for grupo, total, cumplen in totales.select("grupo", "total", "cumplen").iter_rows():
        if cumplen:
            if not I64_MIN <= total <= I64_MAX:
                raise OverflowError("un total no cabe en 64 bits")
            grupos.append({"grupo": grupo, "total": total})
    omitidas = int(totales["omitidas"].sum())
    return json.dumps({"filas_omitidas": omitidas, "grupos": grupos}, ensure_ascii=False)
