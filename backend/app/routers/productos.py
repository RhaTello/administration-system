import csv
import io
import re
import unicodedata
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, or_
from typing import Optional
from app.database import get_db
from app import models
from app.schemas import ProductoCreate, ProductoUpdate, ProductoResponse


def _normalizar(s: str) -> str:
    """Quita acentos y pasa a minúsculas para comparación flexible."""
    return ''.join(
        c for c in unicodedata.normalize('NFD', s.lower())
        if unicodedata.category(c) != 'Mn'
    )

router = APIRouter(prefix="/productos", tags=["productos"])

_NOTACION_CIENTIFICA = re.compile(r"^\d+([.,]\d+)?[eE][+-]?\d+$")


def _query_con_relaciones(db: Session):
    return db.query(models.Producto).options(
        joinedload(models.Producto.familia).joinedload(models.Familia.categoria)
    )


def _conflicto_codigo(db: Session, valor: str, excluir_id: int | None = None):
    """Producto distinto cuyo SKU o código de barras ya es `valor`.
    Evita que un escaneo pueda corresponder a dos productos."""
    query = db.query(models.Producto).filter(
        or_(models.Producto.sku == valor, models.Producto.codigo_barras == valor)
    )
    if excluir_id is not None:
        query = query.filter(models.Producto.id != excluir_id)
    return query.first()


def _validar_codigo_barras(db: Session, codigo: str | None, excluir_id: int | None = None):
    if not codigo:
        return
    otro = _conflicto_codigo(db, codigo, excluir_id)
    if otro:
        raise HTTPException(status_code=400, detail=f"El código de barras '{codigo}' ya corresponde al producto {otro.sku}")


@router.get("/", response_model=list[ProductoResponse])
def listar_productos(
    sku: Optional[str] = Query(None),
    familia_id: Optional[int] = Query(None),
    categoria_id: Optional[int] = Query(None),
    material: Optional[str] = Query(None),
    medida: Optional[str] = Query(None),
    tipo_medida: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    query = _query_con_relaciones(db)

    if sku:
        query = query.filter(or_(
            models.Producto.sku.ilike(f"%{sku}%"),
            models.Producto.codigo_barras.ilike(f"%{sku}%"),
        ))
    if familia_id:
        query = query.filter(models.Producto.familia_id == familia_id)
    if categoria_id:
        query = query.join(models.Familia).filter(models.Familia.categoria_id == categoria_id)
    if material:
        query = query.filter(models.Producto.material.ilike(f"%{material}%"))
    if medida:
        query = query.filter(models.Producto.medida.ilike(f"%{medida}%"))
    if tipo_medida:
        query = query.filter(models.Producto.tipo_medida == tipo_medida)

    return query.all()


@router.get("/por-codigo", response_model=ProductoResponse)
def obtener_por_codigo(codigo: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    """Búsqueda exacta para escaneo: acepta el SKU o el código de barras del producto."""
    valor = codigo.strip()
    q = _query_con_relaciones(db)
    producto = (
        q.filter(models.Producto.sku == valor).first()
        or q.filter(models.Producto.codigo_barras == valor).first()
    )
    if not producto:
        # Respaldo sin distinguir mayúsculas, solo si la coincidencia es única
        candidatos = q.filter(or_(
            func.lower(models.Producto.sku) == valor.lower(),
            func.lower(models.Producto.codigo_barras) == valor.lower(),
        )).limit(2).all()
        if len(candidatos) == 1:
            producto = candidatos[0]
    if not producto:
        raise HTTPException(status_code=404, detail=f"No hay un producto con SKU o código de barras '{valor}'")
    return producto


@router.get("/{producto_id}", response_model=ProductoResponse)
def obtener_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = _query_con_relaciones(db).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto


@router.post("/", response_model=ProductoResponse, status_code=201)
def crear_producto(datos: ProductoCreate, db: Session = Depends(get_db)):
    if db.query(models.Producto).filter(models.Producto.sku == datos.sku).first():
        raise HTTPException(status_code=400, detail=f"Ya existe un producto con SKU '{datos.sku}'")

    if db.query(models.Producto).filter(models.Producto.codigo_barras == datos.sku).first():
        raise HTTPException(status_code=400, detail=f"El SKU '{datos.sku}' ya es el código de barras de otro producto")

    if not db.query(models.Familia).filter(models.Familia.id == datos.familia_id).first():
        raise HTTPException(status_code=400, detail="Familia no encontrada")

    _validar_codigo_barras(db, datos.codigo_barras)

    producto = models.Producto(**datos.model_dump())
    db.add(producto)
    db.commit()
    db.refresh(producto)

    return _query_con_relaciones(db).filter(models.Producto.id == producto.id).first()


@router.put("/{producto_id}", response_model=ProductoResponse)
def actualizar_producto(producto_id: int, datos: ProductoUpdate, db: Session = Depends(get_db)):
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    cambios = datos.model_dump(exclude_unset=True)

    if "sku" in cambios:
        duplicado = db.query(models.Producto).filter(
            models.Producto.sku == cambios["sku"],
            models.Producto.id != producto_id,
        ).first()
        if duplicado:
            raise HTTPException(status_code=400, detail=f"Ya existe un producto con SKU '{cambios['sku']}'")
        if db.query(models.Producto).filter(
            models.Producto.codigo_barras == cambios["sku"],
            models.Producto.id != producto_id,
        ).first():
            raise HTTPException(status_code=400, detail=f"El SKU '{cambios['sku']}' ya es el código de barras de otro producto")

    if "codigo_barras" in cambios:
        _validar_codigo_barras(db, cambios["codigo_barras"], producto_id)

    if "familia_id" in cambios:
        if not db.query(models.Familia).filter(models.Familia.id == cambios["familia_id"]).first():
            raise HTTPException(status_code=400, detail="Familia no encontrada")

    for campo, valor in cambios.items():
        setattr(producto, campo, valor)

    db.commit()

    return _query_con_relaciones(db).filter(models.Producto.id == producto_id).first()


@router.delete("/{producto_id}", status_code=204)
def eliminar_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    db.delete(producto)
    db.commit()


@router.post("/importar")
async def importar_productos(archivo: UploadFile = File(...), db: Session = Depends(get_db)):
    if not archivo.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="El archivo debe ser .csv")

    contenido = await archivo.read()
    texto = contenido.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(texto))

    if not reader.fieldnames or not {"sku", "familia"}.issubset(set(reader.fieldnames)):
        raise HTTPException(status_code=400, detail="El CSV debe tener al menos las columnas: sku, familia")

    # Caches para no hacer queries por fila
    # familias_unicas: nombre → familia (solo si no hay duplicados con ese nombre)
    # familias_duplicadas: nombres que aparecen en más de una categoría
    todas_familias = db.query(models.Familia).options(joinedload(models.Familia.categoria)).all()
    familias_por_nombre: dict[str, list] = {}
    for f in todas_familias:
        familias_por_nombre.setdefault(f.nombre.lower(), []).append(f)

    # Mapeo normalizado → nombre canónico en DB
    tipos_medida_map = {_normalizar(t.nombre): t.nombre for t in db.query(models.TipoMedida).all()}
    materiales_map = {_normalizar(m.nombre): m.nombre for m in db.query(models.Material).all()}

    importados = 0
    actualizados = 0
    errores = []

    for i, fila in enumerate(reader, start=2):
        sku = fila.get("sku", "").strip()
        familia_nombre = fila.get("familia", "").strip()

        if not sku:
            errores.append({"fila": i, "sku": "", "error": "SKU vacío"})
            continue
        if not familia_nombre:
            errores.append({"fila": i, "sku": sku, "error": "Familia vacía"})
            continue

        categoria_nombre = fila.get("categoria", "").strip() if "categoria" in (reader.fieldnames or []) else ""
        candidatas = familias_por_nombre.get(familia_nombre.lower(), [])

        if not candidatas:
            errores.append({"fila": i, "sku": sku, "error": f"Familia '{familia_nombre}' no encontrada"})
            continue

        if len(candidatas) > 1:
            if not categoria_nombre:
                nombres_cat = ", ".join(f.categoria.nombre for f in candidatas)
                errores.append({"fila": i, "sku": sku, "error": f"Familia '{familia_nombre}' existe en varias categorías ({nombres_cat}). Agrega la columna 'categoria' al CSV."})
                continue
            matches = [f for f in candidatas if f.categoria.nombre.lower() == categoria_nombre.lower()]
            if not matches:
                errores.append({"fila": i, "sku": sku, "error": f"Familia '{familia_nombre}' no encontrada en categoría '{categoria_nombre}'"})
                continue
            familia = matches[0]
        else:
            familia = candidatas[0]
            # Si se proporcionó categoría, validar que coincida
            if categoria_nombre and familia.categoria.nombre.lower() != categoria_nombre.lower():
                errores.append({"fila": i, "sku": sku, "error": f"Familia '{familia_nombre}' no pertenece a la categoría '{categoria_nombre}'"})
                continue

        # Resolución flexible de tipo_medida (acepta variaciones de mayúsculas/acentos)
        tipo_medida_raw = fila.get("tipo_medida", "").strip()
        tipo_medida_val = None
        if tipo_medida_raw:
            tipo_medida_val = tipos_medida_map.get(_normalizar(tipo_medida_raw))
            if tipo_medida_val is None:
                errores.append({"fila": i, "sku": sku, "error": f"tipo_medida desconocido: '{tipo_medida_raw}'"})
                continue

        # Resolución flexible de material
        material_raw = fila.get("material", "").strip()
        material_val = None
        if material_raw:
            material_val = materiales_map.get(_normalizar(material_raw))
            if material_val is None:
                errores.append({"fila": i, "sku": sku, "error": f"material desconocido: '{material_raw}'"})
                continue

        try:
            precio_str = fila.get("precio", "").strip()
            costo_str = fila.get("costo", "").strip()
            stock_str = fila.get("stock", "").strip()

            precio = float(precio_str) if precio_str else None
            costo = float(costo_str) if costo_str else None
            stock = int(stock_str) if stock_str else 0
            medida = fila.get("medida", "").strip() or None
            clave_prod_serv = fila.get("clave_prod_serv", "").strip().upper() or None
            clave_unidad = fila.get("clave_unidad", "").strip().upper() or None
            codigo_barras = (fila.get("codigo_barras") or "").strip()
            # La exportación escribe ="..." para que Excel lo conserve como texto
            if codigo_barras.startswith('="') and codigo_barras.endswith('"'):
                codigo_barras = codigo_barras[2:-1].strip()
            codigo_barras = codigo_barras or None
            if codigo_barras and _NOTACION_CIENTIFICA.match(codigo_barras):
                errores.append({"fila": i, "sku": sku, "error": f"Código de barras '{codigo_barras}' en notación científica: en Excel da formato de Texto a la columna codigo_barras"})
                continue

            existente = db.query(models.Producto).filter(models.Producto.sku == sku).first()

            if codigo_barras:
                otro = _conflicto_codigo(db, codigo_barras, existente.id if existente else None)
                if otro and otro.sku != sku:
                    errores.append({"fila": i, "sku": sku, "error": f"Código de barras '{codigo_barras}' ya corresponde al producto {otro.sku}"})
                    continue
            if existente:
                existente.familia_id = familia.id
                existente.medida = medida
                existente.material = material_val
                existente.tipo_medida = tipo_medida_val
                existente.precio = precio
                existente.costo = costo
                existente.stock = stock
                if clave_prod_serv is not None:
                    existente.clave_prod_serv = clave_prod_serv
                if clave_unidad is not None:
                    existente.clave_unidad = clave_unidad
                if codigo_barras is not None:
                    existente.codigo_barras = codigo_barras
                actualizados += 1
            else:
                db.add(models.Producto(
                    sku=sku,
                    familia_id=familia.id,
                    medida=medida,
                    material=material_val,
                    tipo_medida=tipo_medida_val,
                    precio=precio,
                    costo=costo,
                    stock=stock,
                    clave_prod_serv=clave_prod_serv,
                    clave_unidad=clave_unidad,
                    codigo_barras=codigo_barras,
                ))
                importados += 1
        except ValueError as e:
            errores.append({"fila": i, "sku": sku, "error": f"Valor inválido: {e}"})

    if importados > 0 or actualizados > 0:
        db.commit()

    return {"importados": importados, "actualizados": actualizados, "errores": errores}
