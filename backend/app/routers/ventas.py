from datetime import date, time, datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from app.database import get_db
from app import models
from app.schemas import VentaCreate, VentaUpdate, VentaResponse
from app.services.inventario import bloquear_escritura, validar_stock, asignar_netos

router = APIRouter(prefix="/ventas", tags=["ventas"])


def _producto_con_familia(db, producto_id):
    return (
        db.query(models.Producto)
        .options(joinedload(models.Producto.familia).joinedload(models.Familia.categoria))
        .filter(models.Producto.id == producto_id)
        .first()
    )


def _descripcion(producto):
    partes = [producto.familia.categoria.nombre, producto.familia.nombre]
    if producto.medida:
        partes.append(producto.medida)
    if producto.material:
        partes.append(producto.material)
    return " ".join(partes)


def _factura_vigente(db, venta_id):
    return db.query(models.Factura).filter(
        models.Factura.venta_id == venta_id, models.Factura.status != "canceled"
    ).first()


@router.put("/{venta_id}", response_model=VentaResponse)
def editar_venta(venta_id: int, datos: VentaUpdate, db: Session = Depends(get_db)):
    """Reemplaza los productos de una nota vigente.

    Los productos que ya estaban en la nota conservan el precio con el que se vendieron;
    los nuevos toman el precio actual. El inventario solo se ajusta por la diferencia.
    """
    bloquear_escritura(db)
    venta = db.get(models.Venta, venta_id)
    if not venta:
        raise HTTPException(404, "Venta no encontrada")
    if venta.estado == "cancelada":
        raise HTTPException(400, "No se puede editar una nota cancelada")
    if _factura_vigente(db, venta_id):
        raise HTTPException(400, "Esta venta tiene una factura vigente y no se puede editar. Cancela primero la factura desde Facturas")

    anteriores = {}  # producto_id -> primera línea original (precio, costo, descripción)
    cantidad_anterior = {}
    for item in venta.items:
        anteriores.setdefault(item.producto_id, item)
        cantidad_anterior[item.producto_id] = cantidad_anterior.get(item.producto_id, 0) + item.cantidad

    cantidad_nueva = {}
    for item in datos.items:
        cantidad_nueva[item.producto_id] = cantidad_nueva.get(item.producto_id, 0) + item.cantidad

    # Valida existencias solo de lo que se agrega respecto a la nota original
    aumentos = [
        (pid, cant - cantidad_anterior.get(pid, 0))
        for pid, cant in cantidad_nueva.items()
        if cant > cantidad_anterior.get(pid, 0)
    ]
    validar_stock(db, aumentos)

    productos = {}
    for pid in set(cantidad_anterior) | set(cantidad_nueva):
        if cantidad_nueva.get(pid, 0) == cantidad_anterior.get(pid, 0):
            productos[pid] = db.get(models.Producto, pid)  # sin cambio; puede no existir ya
            continue
        producto = _producto_con_familia(db, pid)
        if not producto:
            original = anteriores.get(pid)
            nombre = original.sku if original else f"ID {pid}"
            raise HTTPException(400, f"No se puede ajustar el inventario: el producto '{nombre}' fue eliminado")
        if pid not in anteriores and producto.precio is None:
            raise HTTPException(400, f"El producto '{producto.sku}' no tiene precio definido")
        productos[pid] = producto

    nuevos_detalles = []
    for pid, cantidad in cantidad_nueva.items():
        original = anteriores.get(pid)
        if original:
            sku, descripcion = original.sku, original.descripcion
            precio, costo = original.precio_unitario, original.costo_unitario
        else:
            producto = productos[pid]
            sku, descripcion = producto.sku, _descripcion(producto)
            precio, costo = producto.precio, producto.costo
        nuevos_detalles.append(models.VentaItem(
            venta_id=venta.id,
            producto_id=pid,
            sku=sku,
            descripcion=descripcion,
            cantidad=cantidad,
            precio_unitario=precio,
            costo_unitario=costo,
            subtotal=round(precio * cantidad, 2),
        ))

    for pid in set(cantidad_anterior) | set(cantidad_nueva):
        diferencia = cantidad_nueva.get(pid, 0) - cantidad_anterior.get(pid, 0)
        if diferencia:
            productos[pid].stock -= diferencia

    for item in list(venta.items):
        db.delete(item)
    db.flush()

    subtotal = round(sum(d.subtotal for d in nuevos_detalles), 2)
    venta.descuento = datos.descuento
    venta.total = round(subtotal - round(subtotal * datos.descuento / 100, 2), 2)
    venta.fecha_modificacion = datetime.now()
    for detalle in nuevos_detalles:
        db.add(detalle)
    asignar_netos(nuevos_detalles, venta.total)
    db.commit()
    db.refresh(venta)
    return venta


@router.post("/{venta_id}/cancelar", response_model=VentaResponse)
def cancelar_venta(venta_id: int, db: Session = Depends(get_db)):
    bloquear_escritura(db)
    venta = db.get(models.Venta, venta_id)
    if not venta:
        raise HTTPException(404, "Venta no encontrada")
    if venta.estado == "cancelada":
        return venta
    if _factura_vigente(db, venta_id):
        raise HTTPException(400, "Esta venta tiene una factura vigente. Cancela primero la factura y confirma su estado desde Facturas")
    productos = {}
    for item in venta.items:
        producto = db.get(models.Producto, item.producto_id)
        if not producto:
            raise HTTPException(400, f"No se puede devolver inventario: el producto '{item.sku}' fue eliminado")
        productos[item.producto_id] = producto
    for item in venta.items:
        productos[item.producto_id].stock += item.cantidad
    venta.estado = "cancelada"
    venta.fecha_cancelacion = datetime.now()
    db.commit()
    db.refresh(venta)
    return venta


@router.post("/", response_model=VentaResponse, status_code=201)
def crear_venta(datos: VentaCreate, db: Session = Depends(get_db)):
    bloquear_escritura(db)
    validar_stock(db, [(i.producto_id, i.cantidad) for i in datos.items])
    items_validados = []

    for item in datos.items:
        producto = _producto_con_familia(db, item.producto_id)
        if not producto:
            raise HTTPException(status_code=400, detail=f"Producto ID {item.producto_id} no encontrado")
        if producto.precio is None:
            raise HTTPException(status_code=400, detail=f"El producto '{producto.sku}' no tiene precio definido")

        items_validados.append({
            "producto": producto,
            "sku": producto.sku,
            "descripcion": _descripcion(producto),
            "cantidad": item.cantidad,
            "precio_unitario": producto.precio,
            "subtotal": round(producto.precio * item.cantidad, 2),
        })

    subtotal = round(sum(i["subtotal"] for i in items_validados), 2)
    monto_descuento = round(subtotal * datos.descuento / 100, 2)
    total = round(subtotal - monto_descuento, 2)

    venta = models.Venta(total=total, descuento=datos.descuento, notas=datos.notas)
    db.add(venta)
    db.flush()  # obtiene venta.id sin hacer commit aún

    detalles = []
    for item in items_validados:
        detalle = models.VentaItem(
            venta_id=venta.id,
            producto_id=item["producto"].id,
            sku=item["sku"],
            descripcion=item["descripcion"],
            cantidad=item["cantidad"],
            precio_unitario=item["precio_unitario"],
            costo_unitario=item["producto"].costo,
            subtotal=item["subtotal"],
        )
        db.add(detalle)
        detalles.append(detalle)
        item["producto"].stock -= item["cantidad"]

    asignar_netos(detalles, total)
    db.commit()
    db.refresh(venta)
    return venta


@router.get("/", response_model=list[VentaResponse])
def listar_ventas(
    fecha_desde: Optional[date] = Query(None),
    fecha_hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(models.Venta).options(joinedload(models.Venta.items), joinedload(models.Venta.factura))
    if fecha_desde:
        query = query.filter(models.Venta.fecha >= datetime.combine(fecha_desde, time.min))
    if fecha_hasta:
        query = query.filter(models.Venta.fecha <= datetime.combine(fecha_hasta, time.max))
    return query.order_by(models.Venta.fecha.desc()).all()


@router.get("/{venta_id}", response_model=VentaResponse)
def obtener_venta(venta_id: int, db: Session = Depends(get_db)):
    venta = (
        db.query(models.Venta)
        .options(joinedload(models.Venta.items))
        .filter(models.Venta.id == venta_id)
        .first()
    )
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    return venta
