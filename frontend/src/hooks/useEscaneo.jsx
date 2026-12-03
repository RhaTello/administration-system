import { useEffect, useRef, useState } from 'react'
import { getProductoPorCodigo } from '../api/productos'

/**
 * Agrega un producto al presionar Enter en el campo de búsqueda.
 * Los lectores de código de barras escriben el código y envían Enter; también
 * sirve para teclear a mano el SKU completo o el código de barras.
 *
 * onEncontrado(producto) agrega el producto; si devuelve un texto, se muestra como error.
 * limpiar() vacía el campo de búsqueda para el siguiente escaneo.
 */
export function useEscaneo({ onEncontrado, limpiar }) {
  const [aviso, setAviso] = useState(null)
  const timer = useRef(null)

  useEffect(() => () => clearTimeout(timer.current), [])

  function mostrar(tipo, texto) {
    clearTimeout(timer.current)
    setAviso({ tipo, texto })
    timer.current = setTimeout(() => setAviso(null), tipo === 'ok' ? 2000 : 4000)
  }

  async function onKeyDown(e) {
    if (e.key !== 'Enter') return
    const codigo = e.currentTarget.value.trim()
    if (!codigo) return
    e.preventDefault()
    // Se limpia antes de consultar para no mezclar con el siguiente escaneo
    limpiar()
    try {
      const producto = await getProductoPorCodigo(codigo)
      if (!producto) return mostrar('error', `"${codigo}" no corresponde a ningún SKU ni código de barras registrado`)
      const error = onEncontrado(producto)
      if (error) mostrar('error', error)
      else mostrar('ok', `Agregado: ${producto.sku}`)
    } catch (err) {
      mostrar('error', err.message)
    }
  }

  return { onKeyDown, aviso }
}

export function AvisoEscaneo({ aviso }) {
  if (!aviso) return null
  const estilo = aviso.tipo === 'ok' ? 'text-green-700 bg-green-50' : 'text-red-700 bg-red-50'
  return <p className={`mt-2 text-xs px-2 py-1 rounded ${estilo}`}>{aviso.texto}</p>
}
