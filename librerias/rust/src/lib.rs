//! Implementación en Rust, expuesta como interfaz C.

use std::collections::HashMap;
use std::error::Error;
use std::ffi::{CStr, CString, c_char};
use std::fs::File;
use std::panic::{AssertUnwindSafe, catch_unwind};

use csv::{ByteRecord, Reader, ReaderBuilder};
use serde_json::{Value, json};

type Resultado<T> = Result<T, Box<dyn Error>>;

const MAX_DECIMALES: u64 = 18;
const TAMANO_BUFER: usize = 1 << 20;

struct Columna {
    nombre: String,
    decimales: usize,
}

struct Config {
    ruta: String,
    separador: u8,
    agrupar_por: String,
    sumar: Columna,
    multiplicar_por: Option<Columna>,
    filtro: Columna,
    minimo: i64,
}

fn texto(datos: &Value, clave: &str) -> Resultado<String> {
    match datos[clave].as_str() {
        Some(valor) => Ok(valor.to_string()),
        None => Err(format!("configuración inválida: falta el texto {clave}").into()),
    }
}

fn columna(datos: &Value, clave: &str) -> Resultado<Columna> {
    let datos = &datos[clave];
    let decimales = datos["decimales"]
        .as_u64()
        .filter(|d| *d <= MAX_DECIMALES)
        .ok_or_else(|| {
            format!("configuración inválida: {clave}.decimales debe estar entre 0 y {MAX_DECIMALES}")
        })?;
    Ok(Columna { nombre: texto(datos, "columna")?, decimales: decimales as usize })
}

fn leer_config(ruta: &str) -> Resultado<Config> {
    let datos: Value = serde_json::from_slice(&std::fs::read(ruta)?)
        .map_err(|e| format!("configuración inválida: {e}"))?;
    let separador = match texto(&datos, "separador")?.as_bytes() {
        [b] if b.is_ascii() && !b"\"\r\n".contains(b) => *b,
        _ => return Err("configuración inválida: separador debe ser un carácter ASCII".into()),
    };
    let filtro = columna(&datos, "filtro")?;
    let minimo = match &datos["filtro"]["minimo"] {
        Value::Number(n) => escalar(n.to_string().as_bytes(), filtro.decimales).ok(),
        _ => None,
    }
    .ok_or("configuración inválida: filtro.minimo no es válido")?;
    Ok(Config {
        ruta: texto(&datos, "ruta")?,
        separador,
        agrupar_por: texto(&datos, "agrupar_por")?,
        sumar: columna(&datos, "sumar")?,
        multiplicar_por: match datos["multiplicar_por"] {
            Value::Null => None,
            _ => Some(columna(&datos, "multiplicar_por")?),
        },
        filtro,
        minimo,
    })
}

#[derive(Clone, Copy, PartialEq)]
enum Fallo {
    NoEsNumero,
    Desborde,
}

/// Convierte `[+-]?[0-9]+(\.[0-9]{1,decimales})?` en un entero escalado.
fn escalar(texto: &[u8], decimales: usize) -> Result<i64, Fallo> {
    let (negativo, cifras) = match texto {
        [b'-', resto @ ..] => (true, resto),
        [b'+', resto @ ..] => (false, resto),
        _ => (false, texto),
    };
    let mut punto = None;
    // Se acumula en negativo porque i64::MIN no tiene opuesto.
    let mut valor = Some(0i64);
    let agregar = |v: Option<i64>, cifra: u8| v?.checked_mul(10)?.checked_sub(cifra as i64);
    for (i, &b) in cifras.iter().enumerate() {
        match b {
            b'0'..=b'9' => valor = agregar(valor, b - b'0'),
            b'.' if punto.is_none() && i > 0 => punto = Some(i),
            _ => return Err(Fallo::NoEsNumero),
        }
    }
    let fraccion = match punto {
        None if cifras.is_empty() => return Err(Fallo::NoEsNumero),
        None => 0,
        Some(i) => cifras.len() - i - 1,
    };
    if fraccion > decimales || (punto.is_some() && fraccion == 0) {
        return Err(Fallo::NoEsNumero);
    }
    for _ in fraccion..decimales {
        valor = agregar(valor, 0);
    }
    if !negativo {
        valor = valor.and_then(i64::checked_neg);
    }
    valor.ok_or(Fallo::Desborde)
}

struct Posiciones {
    grupo: usize,
    filtro: usize,
    sumar: usize,
    factor: Option<(usize, usize)>,
}

fn ubicar(config: &Config, encabezado: &ByteRecord) -> Resultado<Posiciones> {
    let posicion = |nombre: &str| {
        encabezado
            .iter()
            .position(|campo| campo == nombre.as_bytes())
            .ok_or_else(|| format!("no existe la columna {nombre:?}"))
    };
    Ok(Posiciones {
        grupo: posicion(&config.agrupar_por)?,
        filtro: posicion(&config.filtro.nombre)?,
        sumar: posicion(&config.sumar.nombre)?,
        factor: match &config.multiplicar_por {
            Some(c) => Some((posicion(&c.nombre)?, c.decimales)),
            None => None,
        },
    })
}

enum Fila<'a> {
    Omitida,
    Descartada,
    Cumple(&'a [u8], i64),
}

fn filtrar<'a>(fila: &'a ByteRecord, config: &Config, pos: &Posiciones) -> Resultado<Fila<'a>> {
    let filtro = escalar(&fila[pos.filtro], config.filtro.decimales);
    let valor = escalar(&fila[pos.sumar], config.sumar.decimales);
    let factor = match pos.factor {
        Some((i, decimales)) => escalar(&fila[i], decimales),
        None => Ok(1),
    };
    let (filtro, valor, factor) = match (filtro, valor, factor) {
        (Ok(filtro), Ok(valor), Ok(factor)) => (filtro, valor, factor),
        (a, b, c) if [a, b, c].contains(&Err(Fallo::NoEsNumero)) => return Ok(Fila::Omitida),
        _ => return Err("un número no cabe en 64 bits".into()),
    };
    if filtro < config.minimo {
        return Ok(Fila::Descartada);
    }
    let producto = valor.checked_mul(factor).ok_or("un producto no cabe en 64 bits")?;
    Ok(Fila::Cumple(&fila[pos.grupo], producto))
}

fn agrupar_y_sumar(
    lector: &mut Reader<File>,
    config: &Config,
) -> Resultado<(HashMap<Vec<u8>, i128>, u64)> {
    let pos = ubicar(config, lector.byte_headers()?)?;
    let mut totales: HashMap<Vec<u8>, i128> = HashMap::new();
    let mut omitidas = 0;
    let mut fila = ByteRecord::new();
    while lector.read_byte_record(&mut fila)? {
        match filtrar(&fila, config, &pos)? {
            Fila::Omitida => omitidas += 1,
            Fila::Descartada => {}
            Fila::Cumple(grupo, valor) => match totales.get_mut(grupo) {
                Some(total) => *total += valor as i128,
                None => {
                    totales.insert(grupo.to_vec(), valor as i128);
                }
            },
        }
    }
    Ok((totales, omitidas))
}

fn ordenar(totales: HashMap<Vec<u8>, i128>) -> Resultado<Vec<(String, i64)>> {
    let mut grupos = Vec::with_capacity(totales.len());
    for (grupo, total) in totales {
        let total = i64::try_from(total).map_err(|_| "un total no cabe en 64 bits")?;
        grupos.push((String::from_utf8(grupo)?, total));
    }
    grupos.sort_unstable_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    Ok(grupos)
}

fn ejecutar(ruta_config: &str) -> Resultado<String> {
    let config = leer_config(ruta_config)?;
    let mut lector = ReaderBuilder::new()
        .delimiter(config.separador)
        .buffer_capacity(TAMANO_BUFER)
        .from_path(&config.ruta)?;
    let (totales, omitidas) = agrupar_y_sumar(&mut lector, &config)?;
    let grupos: Vec<Value> = ordenar(totales)?
        .into_iter()
        .map(|(grupo, total)| json!({"grupo": grupo, "total": total}))
        .collect();
    Ok(json!({"filas_omitidas": omitidas, "grupos": grupos}).to_string())
}

/// Devuelve el JSON del resultado, o `{"error": "..."}` si algo falla.
///
/// # Safety
/// `ruta_config` debe ser un texto C válido. El resultado se libera con `liberar`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn procesar(ruta_config: *const c_char) -> *mut c_char {
    let ruta = unsafe { CStr::from_ptr(ruta_config) };
    let salida = catch_unwind(AssertUnwindSafe(|| ejecutar(ruta.to_str()?)))
        .unwrap_or_else(|_| Err("fallo interno en Rust".into()))
        .unwrap_or_else(|error| json!({"error": error.to_string()}).to_string());
    // El JSON escapa los caracteres nulos, así que nunca contiene uno.
    CString::new(salida).unwrap_or_default().into_raw()
}

/// # Safety
/// `texto` debe venir de `procesar` y liberarse una sola vez.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn liberar(texto: *mut c_char) {
    if !texto.is_null() {
        drop(unsafe { CString::from_raw(texto) });
    }
}
