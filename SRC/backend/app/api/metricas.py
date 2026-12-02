from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import case, distinct, exists, extract, func, select

from app.api import mapeo
from app.api.cotizaciones import FiltrosDep, filtrar_cotizaciones
from app.api.deps import Db, UsuarioActual
from app.models.cliente import Cliente
from app.models.cotizacion import Cotizacion
from app.models.item_cotizacion import ItemCotizacion
from app.schemas.metricas import CampoDetectado, MetricaDistribucion, MetricaPeriodo, MetricasResumen
from app.services.atributos import perfil_campos

router = APIRouter(prefix="/metricas", tags=["Métricas"])


@router.get("/anios", response_model=list[int])
def anios_disponibles(db: Db, usuario: UsuarioActual):
    anio = extract("year", Cotizacion.fecha)
    filas = db.scalars(
        select(anio).where(Cotizacion.empresa_id == usuario.empresa_id).distinct().order_by(anio.desc())
    ).all()
    return [int(a) for a in filas]


@router.get("/resumen", response_model=MetricasResumen)
def resumen(db: Db, usuario: UsuarioActual, filtros: FiltrosDep):
    con_instalacion = exists().where(
        ItemCotizacion.cotizacion_id == Cotizacion.id, ItemCotizacion.categoria == "Instalación"
    )
    stmt = select(
        func.count(Cotizacion.id),
        func.count(distinct(Cotizacion.cliente_id)),
        func.coalesce(func.sum(Cotizacion.subtotal), 0),
        func.coalesce(func.sum(Cotizacion.total), 0),
        func.coalesce(func.sum(Cotizacion.descuento), 0),
        func.count(case((Cotizacion.descuento > 0, 1))),
        func.count(case((con_instalacion, 1))),
    )
    cantidad, clientes, neto, total, descuento, con_descuento, instalacion = db.execute(
        filtrar_cotizaciones(stmt, usuario.empresa_id, filtros)
    ).one()

    m2 = db.scalar(
        filtrar_cotizaciones(
            select(func.coalesce(func.sum(ItemCotizacion.m2), 0))
            .join(Cotizacion, Cotizacion.id == ItemCotizacion.cotizacion_id)
            .where(ItemCotizacion.es_servicio.is_(False)),
            usuario.empresa_id,
            filtros,
        )
    )
    return MetricasResumen(
        total_cotizaciones=cantidad,
        clientes_unicos=clientes,
        monto_neto_total=mapeo.clp(neto),
        monto_total=mapeo.clp(total),
        descuento_total=mapeo.clp(descuento),
        cotizaciones_con_descuento=con_descuento,
        m2_cotizados=round(float(m2 or 0), 1),
        cotizaciones_con_instalacion=instalacion,
    )


@router.get("/por-periodo", response_model=list[MetricaPeriodo])
def por_periodo(db: Db, usuario: UsuarioActual, filtros: FiltrosDep, granularidad: Literal["mes", "anio"]):
    anio_col = extract("year", Cotizacion.fecha).label("anio")
    columnas = [anio_col]
    if granularidad == "mes":
        columnas.append(extract("month", Cotizacion.fecha).label("mes"))

    stmt = select(*columnas, func.count(Cotizacion.id), func.coalesce(func.sum(Cotizacion.subtotal), 0))
    stmt = filtrar_cotizaciones(stmt, usuario.empresa_id, filtros)
    stmt = stmt.group_by(*columnas).order_by(*columnas)

    resultado = []
    for fila in db.execute(stmt).all():
        if granularidad == "mes":
            a, m, cantidad, monto = fila
            periodo = f"{int(a):04d}-{int(m):02d}"
        else:
            a, cantidad, monto = fila
            periodo = f"{int(a):04d}"
        resultado.append(MetricaPeriodo(periodo=periodo, cantidad=cantidad, monto_neto=mapeo.clp(monto)))
    return resultado


@router.get("/campos", response_model=list[CampoDetectado])
def campos(db: Db, usuario: UsuarioActual):
    """Atributos de las cotizaciones de la empresa, detectados al extraer (se adaptan a su rubro).

    El frontend arma con ellos los filtros, los gráficos del resumen y el formulario.
    """
    return [CampoDetectado.model_validate(p, from_attributes=True) for p in perfil_campos(db, usuario.empresa_id)]


@router.get("/distribucion", response_model=list[MetricaDistribucion])
def distribucion(
    db: Db,
    usuario: UsuarioActual,
    filtros: FiltrosDep,
    dimension: Annotated[str, Query(pattern=r"^[a-z0-9_]{1,40}$")],
    limite: Annotated[int, Query(ge=1, le=50)] = 10,
):
    """Cotizaciones y monto neto agrupados de mayor a menor monto.

    `dimension`: `cliente`, `producto` (ítems por categoría, sin servicios: cantidad = unidades,
    monto = suma de subtotales) o la clave de cualquier atributo de GET /metricas/campos.
    """
    if dimension == "producto":
        clave = ItemCotizacion.categoria
        stmt = (
            select(clave, func.coalesce(func.sum(ItemCotizacion.cantidad), 0), func.coalesce(func.sum(ItemCotizacion.total), 0))
            .join(Cotizacion, Cotizacion.id == ItemCotizacion.cotizacion_id)
            .where(ItemCotizacion.es_servicio.is_(False), clave.is_not(None))
        )
    else:
        clave = Cliente.nombre if dimension == "cliente" else Cotizacion.atributos[dimension].astext
        stmt = select(clave, func.count(Cotizacion.id), func.coalesce(func.sum(Cotizacion.subtotal), 0)).where(clave.is_not(None))
        if dimension == "cliente":
            stmt = stmt.join(Cliente, Cliente.id == Cotizacion.cliente_id)

    stmt = filtrar_cotizaciones(stmt, usuario.empresa_id, filtros)
    monto = func.coalesce(func.sum(ItemCotizacion.total if dimension == "producto" else Cotizacion.subtotal), 0)
    filas = db.execute(stmt.group_by(clave).order_by(monto.desc(), clave).limit(limite)).all()
    return [MetricaDistribucion(clave=c, cantidad=int(n), monto_neto=mapeo.clp(m)) for c, n, m in filas]

