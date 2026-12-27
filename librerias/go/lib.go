// Implementación en Go, expuesta como interfaz C.
package main

// #include <stdlib.h>
import "C"

import (
	"bufio"
	"bytes"
	"encoding/csv"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"math/bits"
	"os"
	"slices"
	"strings"
	"unicode/utf8"
	"unsafe"
)

const (
	maxDecimales = 18
	tamanoBufer  = 1 << 20
)

type columna struct {
	Columna   *string `json:"columna"`
	Decimales *int    `json:"decimales"`
}

type configuracion struct {
	Ruta           *string  `json:"ruta"`
	Separador      *string  `json:"separador"`
	AgruparPor     *string  `json:"agrupar_por"`
	Sumar          *columna `json:"sumar"`
	MultiplicarPor *columna `json:"multiplicar_por"`
	Filtro         *struct {
		columna
		// Texto tal como está escrito, para no pasar por flotantes.
		Minimo json.RawMessage `json:"minimo"`
	} `json:"filtro"`
	minimo int64
}

func leerConfig(ruta string) (*configuracion, error) {
	datos, err := os.ReadFile(ruta)
	if err != nil {
		return nil, err
	}
	config := &configuracion{}
	if err := json.Unmarshal(datos, config); err != nil {
		return nil, fmt.Errorf("configuración inválida: %w", err)
	}
	if err := config.validar(); err != nil {
		return nil, fmt.Errorf("configuración inválida: %w", err)
	}
	return config, nil
}

func (c *configuracion) validar() error {
	if c.Ruta == nil || c.Separador == nil || c.AgruparPor == nil || c.Sumar == nil || c.Filtro == nil {
		return errors.New("faltan campos obligatorios")
	}
	s := *c.Separador
	if len(s) != 1 || s[0] >= utf8.RuneSelf || strings.Contains("\"\r\n", s) {
		return errors.New("separador debe ser un carácter ASCII")
	}
	columnas := []*columna{c.Sumar, &c.Filtro.columna}
	if c.MultiplicarPor != nil {
		columnas = append(columnas, c.MultiplicarPor)
	}
	for _, col := range columnas {
		if col.Columna == nil || col.Decimales == nil {
			return errors.New("cada columna numérica necesita columna y decimales")
		}
		if *col.Decimales < 0 || *col.Decimales > maxDecimales {
			return fmt.Errorf("decimales debe estar entre 0 y %d", maxDecimales)
		}
	}
	minimo, estado := escalar(string(c.Filtro.Minimo), *c.Filtro.Decimales)
	if estado != valido {
		return errors.New("filtro.minimo no es válido")
	}
	c.minimo = minimo
	return nil
}

type estado int

const (
	valido estado = iota
	noEsNumero
	desborde
)

// escalar convierte [+-]?[0-9]+(\.[0-9]{1,decimales})? en un entero escalado.
func escalar(texto string, decimales int) (int64, estado) {
	negativo := false
	if len(texto) > 0 && (texto[0] == '-' || texto[0] == '+') {
		negativo = texto[0] == '-'
		texto = texto[1:]
	}
	if len(texto) == 0 {
		return 0, noEsNumero
	}
	punto := -1
	desbordado := false
	var valor uint64
	agregar := func(cifra uint64) {
		// Con valor <= MaxInt64/10, valor*10+9 cabe de sobra en uint64.
		if valor > math.MaxInt64/10 {
			desbordado = true
			return
		}
		valor = valor*10 + cifra
	}
	for i := 0; i < len(texto); i++ {
		b := texto[i]
		switch {
		case b >= '0' && b <= '9':
			agregar(uint64(b - '0'))
		case b == '.' && punto < 0 && i > 0:
			punto = i
		default:
			return 0, noEsNumero
		}
	}
	fraccion := 0
	if punto >= 0 {
		fraccion = len(texto) - punto - 1
		if fraccion == 0 || fraccion > decimales {
			return 0, noEsNumero
		}
	}
	for ; fraccion < decimales; fraccion++ {
		agregar(0)
	}
	limite := uint64(math.MaxInt64)
	if negativo {
		limite++
	}
	if desbordado || valor > limite {
		return 0, desborde
	}
	if negativo {
		return int64(-valor), valido
	}
	return int64(valor), valido
}

func multiplicar(a, b int64) (int64, bool) {
	if a == 0 || b == 0 {
		return 0, true
	}
	p := a * b
	if (a == -1 && b == math.MinInt64) || (b == -1 && a == math.MinInt64) || p/b != a {
		return 0, false
	}
	return p, true
}

// suma128 acumula enteros de 64 bits sin desbordarse.
type suma128 struct {
	alto int64
	bajo uint64
}

func (s *suma128) sumar(v int64) {
	var acarreo uint64
	s.bajo, acarreo = bits.Add64(s.bajo, uint64(v), 0)
	s.alto += v>>63 + int64(acarreo)
}

func (s *suma128) total() (int64, bool) {
	total := int64(s.bajo)
	return total, s.alto == total>>63
}

type posiciones struct {
	grupo, filtro, sumar, factor int
}

func ubicar(config *configuracion, encabezado []string) (posiciones, error) {
	var err error
	posicion := func(nombre string) int {
		i := slices.Index(encabezado, nombre)
		if i < 0 && err == nil {
			err = fmt.Errorf("no existe la columna %q", nombre)
		}
		return i
	}
	pos := posiciones{
		grupo:  posicion(*config.AgruparPor),
		filtro: posicion(*config.Filtro.Columna),
		sumar:  posicion(*config.Sumar.Columna),
		factor: -1,
	}
	if config.MultiplicarPor != nil {
		pos.factor = posicion(*config.MultiplicarPor.Columna)
	}
	return pos, err
}

type destino int

const (
	omitida destino = iota
	descartada
	cumple
)

func filtrar(fila []string, config *configuracion, pos *posiciones) (int64, destino, error) {
	filtro, e1 := escalar(fila[pos.filtro], *config.Filtro.Decimales)
	valor, e2 := escalar(fila[pos.sumar], *config.Sumar.Decimales)
	factor, e3 := int64(1), valido
	if pos.factor >= 0 {
		factor, e3 = escalar(fila[pos.factor], *config.MultiplicarPor.Decimales)
	}
	if e1 != valido || e2 != valido || e3 != valido {
		if e1 == noEsNumero || e2 == noEsNumero || e3 == noEsNumero {
			return 0, omitida, nil
		}
		return 0, omitida, errors.New("un número no cabe en 64 bits")
	}
	if filtro < config.minimo {
		return 0, descartada, nil
	}
	producto, cabe := multiplicar(valor, factor)
	if !cabe {
		return 0, omitida, errors.New("un producto no cabe en 64 bits")
	}
	return producto, cumple, nil
}

func agruparYSumar(lector *csv.Reader, config *configuracion) (map[string]*suma128, int64, error) {
	encabezado, err := lector.Read()
	if err != nil && err != io.EOF {
		return nil, 0, err
	}
	pos, err := ubicar(config, encabezado)
	if err != nil {
		return nil, 0, err
	}
	totales := map[string]*suma128{}
	var omitidas int64
	for {
		fila, err := lector.Read()
		if err == io.EOF {
			return totales, omitidas, nil
		}
		if err != nil {
			return nil, 0, err
		}
		valor, destino, err := filtrar(fila, config, &pos)
		if err != nil {
			return nil, 0, err
		}
		switch destino {
		case omitida:
			omitidas++
		case cumple:
			total := totales[fila[pos.grupo]]
			if total == nil {
				total = &suma128{}
				// Copia para no retener en memoria la fila completa.
				totales[strings.Clone(fila[pos.grupo])] = total
			}
			total.sumar(valor)
		}
	}
}

type grupo struct {
	Grupo string `json:"grupo"`
	Total int64  `json:"total"`
}

func ordenar(totales map[string]*suma128) ([]grupo, error) {
	grupos := make([]grupo, 0, len(totales))
	for nombre, suma := range totales {
		total, cabe := suma.total()
		if !cabe {
			return nil, errors.New("un total no cabe en 64 bits")
		}
		if !utf8.ValidString(nombre) {
			return nil, errors.New("un grupo no es UTF-8 válido")
		}
		grupos = append(grupos, grupo{nombre, total})
	}
	slices.SortFunc(grupos, func(a, b grupo) int {
		if a.Total != b.Total {
			if a.Total > b.Total {
				return -1
			}
			return 1
		}
		return strings.Compare(a.Grupo, b.Grupo)
	})
	return grupos, nil
}

type resultado struct {
	FilasOmitidas int64   `json:"filas_omitidas"`
	Grupos        []grupo `json:"grupos"`
}

func ejecutar(rutaConfig string) (salida []byte, err error) {
	defer func() {
		if fallo := recover(); fallo != nil {
			err = fmt.Errorf("fallo interno en Go: %v", fallo)
		}
	}()
	config, err := leerConfig(rutaConfig)
	if err != nil {
		return nil, err
	}
	archivo, err := os.Open(*config.Ruta)
	if err != nil {
		return nil, err
	}
	defer archivo.Close()
	bufer := bufio.NewReaderSize(archivo, tamanoBufer)
	if inicio, _ := bufer.Peek(3); bytes.Equal(inicio, []byte("\xef\xbb\xbf")) { // BOM opcional
		bufer.Discard(3)
	}
	lector := csv.NewReader(bufer)
	lector.Comma = rune((*config.Separador)[0])
	lector.ReuseRecord = true
	totales, omitidas, err := agruparYSumar(lector, config)
	if err != nil {
		return nil, err
	}
	grupos, err := ordenar(totales)
	if err != nil {
		return nil, err
	}
	return json.Marshal(resultado{omitidas, grupos})
}

// procesar devuelve el JSON del resultado, o {"error": "..."} si algo falla.
// El texto se libera con liberar.
//
//export procesar
func procesar(rutaConfig *C.char) *C.char {
	salida, err := ejecutar(C.GoString(rutaConfig))
	if err != nil {
		salida, _ = json.Marshal(map[string]string{"error": err.Error()})
	}
	return C.CString(string(salida))
}

//export liberar
func liberar(texto *C.char) {
	C.free(unsafe.Pointer(texto))
}

func main() {}
