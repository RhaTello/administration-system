import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Eye, Printer, Pencil } from 'lucide-react'
import Modal from '../components/Modal'
import TicketImprimible from '../components/TicketImprimible'
import { getVentas, cancelarVenta } from '../api/ventas'
import { getProducto } from '../api/productos'
import { guardarNota, hayNotaEnCurso, leerNota } from '../notaEnCurso'

function formatFecha(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function hoy() {
  return formatFecha(new Date())
}

function diasAtras(n) {
  const d = new Date()
  d.setDate(d.getDate() - n)
  return formatFecha(d)
}

export default function Historial() {
  const [ventas, setVentas] = useState([])
  const [filtros, setFiltros] = useState({ fecha_desde: hoy(), fecha_hasta: hoy() })
  const [atajoActivo, setAtajoActivo] = useState('Hoy')
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState(null)
  const [detalle, setDetalle] = useState(null)
  const [cancelando, setCancelando] = useState(false)
  const [errorCancelacion, setErrorCancelacion] = useState(null)
  const [abriendoEdicion, setAbriendoEdicion] = useState(false)
  const navigate = useNavigate()

  useEffect(() => { setErrorCancelacion(null) }, [detalle?.id])

  // Carga la nota en la pantalla de Ventas para agregar o quitar productos
  async function editarNota() {
    const enCurso = leerNota()
    if (hayNotaEnCurso() && enCurso.ventaId !== detalle.id) {
      const que = enCurso.ventaId ? `la edición de la nota #${String(enCurso.ventaId).padStart(4, '0')}` : 'una venta sin cobrar'
      if (!confirm(`En Ventas tienes ${que}. Si continúas se descartará. ¿Continuar?`)) return
    }
    setAbriendoEdicion(true)
    setErrorCancelacion(null)
    try {
      const cantidades = new Map()
      const preciosOriginales = {}
      for (const item of detalle.items) {
        cantidades.set(item.producto_id, (cantidades.get(item.producto_id) ?? 0) + item.cantidad)
        preciosOriginales[item.producto_id] ??= item.precio_unitario
      }
      const ids = [...cantidades.keys()]
      const productos = await Promise.all(ids.map(getProducto))
      const faltante = ids.findIndex((_, i) => !productos[i])
      if (faltante !== -1) {
        const sku = detalle.items.find(i => i.producto_id === ids[faltante]).sku
        throw new Error(`No se puede editar: el producto '${sku}' ya no existe en inventario`)
      }
      guardarNota({
        carrito: productos.map(p => ({ producto: p, cantidad: cantidades.get(p.id) })),
        descuento: detalle.descuento,
        ventaId: detalle.id,
        preciosOriginales,
      })
      navigate('/ventas')
    } catch (e) {
      setErrorCancelacion(e.message)
      setAbriendoEdicion(false)
    }
  }

  async function cancelarNota() {
    if (!confirm(`¿Cancelar la nota #${detalle.id}? Se devolverán todos sus artículos al inventario y dejará de contar en las ventas.`)) return
    setCancelando(true)
    setErrorCancelacion(null)
    try {
      const actualizada = await cancelarVenta(detalle.id)
      setVentas(lista => lista.map(v => v.id === actualizada.id ? actualizada : v))
      setDetalle(actualizada)
    } catch (e) { setErrorCancelacion(e.message) }
    finally { setCancelando(false) }
  }

  useEffect(() => {
    setCargando(true)
    setError(null)
    getVentas(filtros)
      .then(setVentas)
      .catch(e => setError(e.message))
      .finally(() => setCargando(false))
  }, [filtros])

  const vigentes = ventas.filter(v => v.estado !== 'cancelada')
  const totalMonto = vigentes.reduce((s, v) => s + v.total, 0)
  const totalPiezas = vigentes.reduce((s, v) => v.items.reduce((si, i) => si + i.cantidad, 0) + s, 0)

  const atajos = [
    { label: 'Hoy',          desde: hoy(),         hasta: hoy() },
    { label: 'Últimos 7 días', desde: diasAtras(6), hasta: hoy() },
    { label: 'Últimos 30 días', desde: diasAtras(29), hasta: hoy() },
  ]

  function setAtajo(label, desde, hasta) {
    setAtajoActivo(label)
    setFiltros({ fecha_desde: desde, fecha_hasta: hasta })
  }

  return (
    <div className="p-6">
      <h1 className="text-xl font-semibold text-gray-800 mb-5">Historial de ventas</h1>

      {/* Barra de filtros */}
      <div className="flex items-center gap-3 mb-5 flex-wrap">
        <div className="flex gap-1">
          {atajos.map(a => (
            <button
              key={a.label}
              onClick={() => setAtajo(a.label, a.desde, a.hasta)}
              className={`px-3 py-1.5 rounded text-sm border transition-colors ${
                atajoActivo === a.label
                  ? 'bg-blue-600 text-white border-blue-600'
                  : 'text-gray-600 border-gray-300 hover:bg-gray-50'
              }`}
            >
              {a.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-sm text-gray-600">
          <span>Del</span>
          <input
            type="date"
            value={filtros.fecha_desde}
            onChange={e => { setAtajoActivo(null); setFiltros(f => ({ ...f, fecha_desde: e.target.value })) }}
            className="border border-gray-300 rounded px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <span>al</span>
          <input
            type="date"
            value={filtros.fecha_hasta}
            onChange={e => { setAtajoActivo(null); setFiltros(f => ({ ...f, fecha_hasta: e.target.value })) }}
            className="border border-gray-300 rounded px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
      </div>

      {/* Resumen del período */}
      {!cargando && ventas.length > 0 && (
        <div className="grid grid-cols-3 gap-4 mb-5">
          <div className="bg-white border border-gray-200 rounded-lg p-4">
            <p className="text-xs text-gray-500 mb-1">Ventas vigentes</p>
            <p className="text-2xl font-bold text-gray-900">{vigentes.length}</p>
          </div>
          <div className="bg-white border border-gray-200 rounded-lg p-4">
            <p className="text-xs text-gray-500 mb-1">Piezas vendidas</p>
            <p className="text-2xl font-bold text-gray-900">{totalPiezas}</p>
          </div>
          <div className="bg-white border border-gray-200 rounded-lg p-4">
            <p className="text-xs text-gray-500 mb-1">Total recaudado</p>
            <p className="text-2xl font-bold text-green-700">${totalMonto.toFixed(2)}</p>
          </div>
        </div>
      )}

      {error && <div className="bg-red-50 text-red-700 text-sm p-3 rounded mb-4">{error}</div>}

      {/* Tabla */}
      <div className="bg-white border border-gray-200 rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 border-b border-gray-200">
            <tr>
              {['Folio', 'Fecha', 'Hora', 'Artículos', 'Descuento', 'Total', ''].map(h => (
                <th key={h} className="text-left px-4 py-3 font-medium text-gray-600 whitespace-nowrap">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {cargando ? (
              <tr><td colSpan={7} className="text-center py-10 text-gray-400">Cargando...</td></tr>
            ) : ventas.length === 0 ? (
              <tr><td colSpan={7} className="text-center py-10 text-gray-400">Sin ventas en el período seleccionado</td></tr>
            ) : ventas.map(v => {
              const fecha = new Date(v.fecha)
              const piezas = v.items.reduce((s, i) => s + i.cantidad, 0)
              return (
                <tr key={v.id} className="hover:bg-gray-50 cursor-pointer" onClick={() => setDetalle(v)}>
                  <td className="px-4 py-3 font-mono font-medium text-gray-900">
                    #{String(v.id).padStart(4, '0')}
                    {v.estado === 'cancelada'
                      ? <span className="block text-xs text-red-700 mt-1">Cancelada</span>
                      : v.fecha_modificacion && <span className="block text-xs text-amber-700 mt-1">Editada</span>}
                  </td>
                  <td className="px-4 py-3 text-gray-700">
                    {fecha.toLocaleDateString('es-MX')}
                  </td>
                  <td className="px-4 py-3 text-gray-500">
                    {fecha.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' })}
                  </td>
                  <td className="px-4 py-3 text-gray-700">
                    {piezas} {piezas === 1 ? 'pza' : 'pzas'}
                    <span className="text-gray-400 text-xs ml-1">({v.items.length} prod.)</span>
                  </td>
                  <td className="px-4 py-3">
                    {v.descuento > 0
                      ? <span className="text-xs bg-orange-50 text-orange-700 px-2 py-0.5 rounded">{v.descuento}%</span>
                      : <span className="text-gray-400">—</span>}
                  </td>
                  <td className="px-4 py-3 font-semibold text-gray-900">${v.total.toFixed(2)}</td>
                  <td className="px-4 py-3">
                    <button
                      onClick={e => { e.stopPropagation(); setDetalle(v) }}
                      className="text-gray-400 hover:text-blue-600 transition-colors"
                    >
                      <Eye size={15} />
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Ticket oculto para impresión */}
      {detalle && <TicketImprimible venta={detalle} />}

      {/* Modal de detalle */}
      {detalle && (
        <Modal
          titulo={`Ticket #${String(detalle.id).padStart(4, '0')}`}
          onCerrar={() => { if (!cancelando && !abriendoEdicion) setDetalle(null) }}
          pie={(
            <div>
              {errorCancelacion && <p role="alert" className="text-sm text-red-700 mb-3">{errorCancelacion}</p>}
              <div className="flex gap-2 flex-wrap">
              {detalle.estado !== 'cancelada' && <button onClick={cancelarNota} disabled={cancelando || abriendoEdicion}
                className="flex-1 py-2.5 rounded text-sm text-white bg-red-600 hover:bg-red-700 disabled:opacity-50">
                {cancelando ? 'Cancelando...' : 'Cancelar nota'}
              </button>}
              {detalle.estado !== 'cancelada' && <button onClick={editarNota}
                disabled={cancelando || abriendoEdicion || detalle.facturada}
                title={detalle.facturada ? 'Tiene una factura vigente: cancela primero la factura desde Facturas' : 'Agregar o quitar productos de esta nota'}
                className="flex-1 flex items-center justify-center gap-2 py-2.5 rounded font-medium text-sm text-amber-800 bg-amber-100 hover:bg-amber-200 disabled:opacity-50 disabled:cursor-not-allowed">
                <Pencil size={15} /> {abriendoEdicion ? 'Abriendo...' : 'Editar nota'}
              </button>}
              <button
                onClick={() => window.print()}
                className="flex-1 flex items-center justify-center gap-2 bg-blue-600 text-white py-2.5 rounded font-medium text-sm hover:bg-blue-700"
              >
                <Printer size={15} /> Reimprimir
              </button>
              <button
                onClick={() => setDetalle(null)}
                disabled={cancelando}
                className="flex-1 py-2.5 rounded font-medium text-sm text-gray-600 bg-gray-100 hover:bg-gray-200"
              >
                Cerrar
              </button>
              </div>
            </div>
          )}
        >
          <div className="ticket-preview">
            <TicketImprimible venta={detalle} />
          </div>
        </Modal>
      )}
    </div>
  )
}
