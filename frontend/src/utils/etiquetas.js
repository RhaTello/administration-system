import JsBarcode from 'jsbarcode'

// Etiquetas para productos que NO traen código de barras del proveedor.
// Hoja carta: 3 columnas × 8 filas de etiquetas de 63 × 30 mm
export const ETIQUETAS_POR_HOJA = 24

const SVG_NS = 'http://www.w3.org/2000/svg'

const escapar = s => String(s ?? '').replace(/[&<>"']/g, c => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
))

const ESTILOS = `
  @page { size: letter; margin: 10mm; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: Arial, Helvetica, sans-serif; color: #000; }
  .hoja {
    display: grid;
    grid-template-columns: repeat(3, 63mm);
    grid-auto-rows: 30mm;
    gap: 2mm;
    justify-content: center;
    break-after: page;
  }
  .hoja:last-child { break-after: auto; }
  .etiqueta {
    border: 1px dashed #999;
    padding: 2mm 1mm;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    text-align: center;
  }
  .sku { font-size: 11pt; font-weight: bold; word-break: break-all; line-height: 1.1; }
  .barras svg { display: block; width: 61mm; height: 13mm; margin: 1mm 0; }
  .desc { font-size: 7pt; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
`

// Code 128 acepta letras, números y símbolos como / " - . (los SKU de tornillería)
function svgCodigo(texto, doc) {
  const svg = doc.createElementNS(SVG_NS, 'svg')
  // width 1 = cada unidad del viewBox es un módulo; margin 10 = zona blanca mínima de Code 128
  JsBarcode(svg, texto, { format: 'CODE128', width: 1, height: 40, margin: 10, displayValue: false, xmlDocument: doc })
  svg.removeAttribute('width')
  svg.removeAttribute('height')
  svg.setAttribute('preserveAspectRatio', 'none')
  return new XMLSerializer().serializeToString(svg)
}

function etiquetaHtml(p, doc) {
  // El código contiene el SKU: al escanearlo, el sistema lo busca igual que si se tecleara
  const linea1 = [p.familia?.categoria?.nombre, p.familia?.nombre].filter(Boolean).join(' ')
  const linea2 = [p.medida, p.material, p.tipo_medida].filter(Boolean).join(' · ')
  let barras
  try {
    barras = svgCodigo(p.sku, doc)
  } catch {
    // Code 128 no admite acentos ni Ñ
    barras = '<div class="desc">Sin código: el SKU tiene acentos o Ñ</div>'
  }
  return `
    <div class="etiqueta">
      <div class="sku">${escapar(p.sku)}</div>
      <div class="barras">${barras}</div>
      ${linea1 ? `<div class="desc">${escapar(linea1)}</div>` : ''}
      ${linea2 ? `<div class="desc">${escapar(linea2)}</div>` : ''}
    </div>`
}

// Documento HTML completo con las etiquetas repartidas en hojas carta
export function generarHtmlEtiquetas(productos, doc = globalThis.document) {
  const etiquetas = productos.map(p => etiquetaHtml(p, doc))
  const hojas = []
  for (let i = 0; i < etiquetas.length; i += ETIQUETAS_POR_HOJA) {
    hojas.push(`<div class="hoja">${etiquetas.slice(i, i + ETIQUETAS_POR_HOJA).join('')}</div>`)
  }
  return `<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Etiquetas (${productos.length})</title>
  <style>${ESTILOS}</style>
</head>
<body>${hojas.join('')}</body>
</html>`
}

/**
 * Abre el diálogo de impresión con las etiquetas.
 * Se imprime desde un iframe oculto: no choca con el CSS de impresión del
 * ticket (80 mm) ni depende de que el navegador permita ventanas emergentes.
 */
export async function imprimirEtiquetas(productos) {
  const html = generarHtmlEtiquetas(productos)

  document.getElementById('etiquetas-iframe')?.remove()
  const iframe = document.createElement('iframe')
  iframe.id = 'etiquetas-iframe'
  iframe.setAttribute('aria-hidden', 'true')
  iframe.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden'
  document.body.appendChild(iframe)

  const idoc = iframe.contentDocument
  idoc.open()
  idoc.write(html)
  idoc.close()

  const win = iframe.contentWindow
  win.onafterprint = () => setTimeout(() => iframe.remove(), 0)
  await new Promise(r => setTimeout(r, 200))
  win.focus()
  win.print()
}
