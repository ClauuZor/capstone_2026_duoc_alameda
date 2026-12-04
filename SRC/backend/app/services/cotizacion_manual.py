"""Cotizaciones creadas en Cotiza+ con el formulario (no leídas de un PDF de Drive)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.orm import Session

from app.models.cliente import Cliente
from app.models.cotizacion import Cotizacion
from app.models.item_cotizacion import ItemCotizacion
from app.schemas.cotizacion import ClienteNuevo, CotizacionNueva
from app.services.atributos import preparar
from app.services.etiquetas import normalizar
from app.services.extraccion import TASA_IVA, a_clp, categoria_item, limpiar_comuna


class CotizacionInvalida(ValueError):
    """Los datos no permiten crear la cotización (por ejemplo, un descuento mayor que el subtotal)."""


class NumeroOcupado(CotizacionInvalida):
    """Ya hay una cotización de la empresa con ese número."""


def siguiente_numero(db: Session, empresa_id: int) -> str:
    """Siguiente correlativo: el mayor número puramente numérico de la empresa, más uno."""
    maximo = db.scalar(
        select(func.max(cast(Cotizacion.numero, BigInteger))).where(
            Cotizacion.empresa_id == empresa_id,
            Cotizacion.numero.regexp_match(r"^[0-9]{1,15}$"),
        )
    )
    return str((maximo or 0) + 1)


def _cliente(db: Session, empresa_id: int, datos: ClienteNuevo) -> Cliente:
    """Reutiliza el cliente con el mismo RUT o, si no lo hay, con el mismo nombre."""
    cliente = None
    if datos.rut:
        cliente = db.scalar(select(Cliente).where(Cliente.empresa_id == empresa_id, Cliente.rut == datos.rut))
    if cliente is None:
        stmt = select(Cliente).where(Cliente.empresa_id == empresa_id, func.lower(Cliente.nombre) == datos.nombre.lower())
        if datos.rut:
            # Con RUT solo se reutiliza un cliente del mismo nombre que aún no tenga RUT.
            stmt = stmt.where(Cliente.rut.is_(None))
        cliente = db.scalars(stmt.order_by(Cliente.id)).first()
    if cliente is None:
        cliente = Cliente(empresa_id=empresa_id, nombre=datos.nombre)
        db.add(cliente)
    if datos.rut and not cliente.rut:
        cliente.rut = datos.rut
    # Lo que se escribe en el formulario es lo más reciente: actualiza el contacto.
    if datos.telefono:
        cliente.telefono = datos.telefono
    if datos.email:
        cliente.email = datos.email
    return cliente


def _formato(etiqueta: str, valor: str | None) -> str | None:
    """La comuna se limpia igual que al extraer ("ñuñoa, R.M." -> "Ñuñoa")."""
    normal = normalizar(etiqueta)
    return limpiar_comuna(valor) if normal and normal[0] == "comuna" else valor


def _metros(valor: float | None) -> Decimal | None:
    return Decimal(str(valor)).quantize(Decimal("0.001")) if valor else None


def crear_cotizacion(db: Session, empresa_id: int, datos: CotizacionNueva) -> Cotizacion:
    numero = datos.numero or siguiente_numero(db, empresa_id)
    ocupado = db.scalar(select(Cotizacion.id).where(Cotizacion.empresa_id == empresa_id, Cotizacion.numero == numero))
    if ocupado:
        raise NumeroOcupado(f"Ya existe una cotización con el número {numero}")

    items: list[ItemCotizacion] = []
    for linea, item in enumerate(datos.items, start=1):
        cantidad = Decimal(str(item.cantidad)).quantize(Decimal("0.01"))
        subtotal = a_clp(cantidad * item.precio_unitario)
        categoria, es_servicio = categoria_item(item.descripcion)
        ancho, alto = _metros(item.ancho_m), _metros(item.alto_m)
        m2 = (ancho * alto * cantidad).quantize(Decimal("0.01")) if ancho and alto and not es_servicio else None
        items.append(
            ItemCotizacion(
                linea=linea,
                descripcion=item.descripcion,
                cantidad=cantidad,
                unidad=item.unidad,
                precio_unitario=item.precio_unitario,
                total=subtotal,
                denominacion=item.denominacion.upper() if item.denominacion else None,
                ancho_m=ancho,
                alto_m=alto,
                m2=m2,
                categoria=categoria,
                es_servicio=es_servicio,
            )
        )

    bruto = sum(int(i.total) for i in items)
    if datos.descuento > bruto:
        raise CotizacionInvalida("El descuento no puede ser mayor que el subtotal")
    neto = bruto - datos.descuento
    iva = a_clp(Decimal(neto) * TASA_IVA)

    # Mismos formatos que la extracción y la misma escritura que los valores ya registrados
    # ("Maipú" y no "maipu"), para que los filtros los agrupen.
    atributos = preparar(db, empresa_id, {etiqueta: _formato(etiqueta, valor) for etiqueta, valor in datos.atributos.items()})

    cotizacion = Cotizacion(
        empresa_id=empresa_id,
        numero=numero,
        cliente=_cliente(db, empresa_id, datos.cliente),
        fecha=datos.fecha,
        fecha_vencimiento=datos.fecha_vencimiento,
        subtotal=neto,
        iva=iva,
        total=neto + iva,
        descuento=datos.descuento,
        proyecto=datos.proyecto or None,
        direccion=datos.direccion or None,
        items=items,
        atributos=atributos,
    )
    db.add(cotizacion)
    db.commit()
    db.refresh(cotizacion)
    return cotizacion
