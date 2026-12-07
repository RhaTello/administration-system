import { parseError } from './helpers'

const BASE = '/api/productos'

export async function getProductos(filtros = {}) {
  const params = new URLSearchParams()
  Object.entries(filtros).forEach(([k, v]) => { if (v != null && v !== '') params.append(k, v) })
  const res = await fetch(`${BASE}/?${params}`)
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function createProducto(data) {
  const res = await fetch(`${BASE}/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function updateProducto(id, data) {
  const res = await fetch(`${BASE}/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

export async function deleteProducto(id) {
  const res = await fetch(`${BASE}/${id}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(await parseError(res))
}

// Búsqueda exacta por SKU o código de barras (escaneo). Devuelve null si no existe.
export async function getProductoPorCodigo(codigo) {
  const res = await fetch(`${BASE}/por-codigo?${new URLSearchParams({ codigo })}`)
  if (res.status === 404) return null
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}

// Devuelve null si el producto ya no existe.
export async function getProducto(id) {
  const res = await fetch(`${BASE}/${id}`)
  if (res.status === 404) return null
  if (!res.ok) throw new Error(await parseError(res))
  return res.json()
}
