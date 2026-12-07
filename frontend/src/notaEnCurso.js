// Nota de venta en curso (nueva o en edición), guardada en localStorage para que
// no se pierda al cambiar de página o recargar. La usan Ventas e Historial.
const CLAVE = 'venta-en-curso'

const VACIA = { carrito: [], descuento: 0, ventaId: null, preciosOriginales: {} }

export function leerNota() {
  try {
    const nota = JSON.parse(localStorage.getItem(CLAVE) || 'null')
    return {
      carrito: Array.isArray(nota?.carrito) ? nota.carrito : [],
      descuento: Number(nota?.descuento) || 0,
      ventaId: nota?.ventaId ?? null,
      // Precio con el que se vendió cada producto de una nota en edición (producto_id -> precio)
      preciosOriginales: nota?.preciosOriginales && typeof nota.preciosOriginales === 'object' ? nota.preciosOriginales : {},
    }
  } catch {
    return { ...VACIA }
  }
}

export function guardarNota(nota) {
  if (nota.carrito.length === 0 && !nota.descuento && nota.ventaId == null) localStorage.removeItem(CLAVE)
  else localStorage.setItem(CLAVE, JSON.stringify(nota))
}

export function hayNotaEnCurso() {
  const nota = leerNota()
  return nota.carrito.length > 0 || nota.ventaId != null
}
