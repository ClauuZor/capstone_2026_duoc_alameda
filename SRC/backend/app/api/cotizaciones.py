import logging
import unicodedata
import re
from dataclasses import dataclass, field
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import extract, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.api import mapeo
from app.api.deps import Db, UsuarioActual
from app.models.campo_cotizacion import CampoCotizacion
from app.models.cliente import Cliente
from app.models.cotizacion import Cotizacion
from app.models.item_cotizacion import ItemCotizacion
from app.schemas.cotizacion import CotizacionDetalle, CotizacionNueva, CotizacionResumen, Pagina, SiguienteNumero
from app.services import cotizacion_manual, drive
from app.services.ingesta import refresh_token_empresa
from app.services.pdf_cotizacion import generar_pdf

log = logging.getLogger(__name__)
router = APIRouter(prefix="/cotizaciones", tags=["Cotizaciones"])

# Parámetros con significado propio; cualquier otro es un filtro por atributo (?material=PVC).
PARAMETROS_FIJOS = {
    "cliente_id", "anio", "q", "monto_min", "monto_max", "page", "page_size",
    "dimension", "limite", "granularidad", "version",
}
CLAVE_ATRIBUTO = re.compile(r"[a-z0-9_]{1,40}")


@dataclass
class Filtros:
    """Filtros comunes del listado y de las métricas."""

    cliente_id: int | None = None
    anio: int | None = None
    # {clave: valor}; las claves válidas dependen de cada empresa (GET /metricas/campos).
    atributos: dict[str, str] = field(default_factory=dict)


def leer_filtros(
    request: Request,
    cliente_id: Annotated[int | None, Query(gt=0)] = None,
    anio: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> Filtros:
    """Cliente, año y filtros por atributo. Los atributos dependen del rubro de cada empresa, así
    que no se declaran uno por uno: cualquier parámetro que no sea fijo, como `?material=PVC` o
    `?modelo=Nórdico`, filtra por ese campo (hasta 10 a la vez)."""
    atributos = {
        clave: valor[:100]
        for clave, valor in request.query_params.items()
        if clave not in PARAMETROS_FIJOS and CLAVE_ATRIBUTO.fullmatch(clave) and valor
    }
    if len(atributos) > 10:
        raise HTTPException(status_code=422, detail="Se admiten hasta 10 filtros por atributo")
    return Filtros(cliente_id=cliente_id, anio=anio, atributos=atributos)


FiltrosDep = Annotated[Filtros, Depends(leer_filtros)]


def filtrar_cotizaciones(stmt, empresa_id: int, filtros: Filtros | None = None):
    """Aplica los filtros. Siempre limita a la empresa del usuario."""
    stmt = stmt.where(Cotizacion.empresa_id == empresa_id)
    if filtros is None:
        return stmt
    if filtros.cliente_id is not None:
        stmt = stmt.where(Cotizacion.cliente_id == filtros.cliente_id)
    if filtros.anio is not None:
        stmt = stmt.where(extract("year", Cotizacion.fecha) == filtros.anio)
    if filtros.atributos:
        # "atributos @> {...}": usa el índice GIN.
        stmt = stmt.where(Cotizacion.atributos.contains(filtros.atributos))
    return stmt


@router.get("", response_model=Pagina[CotizacionResumen])
def listar_cotizaciones(
    db: Db,
    usuario: UsuarioActual,
    filtros: FiltrosDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    monto_min: Annotated[int | None, Query(ge=0)] = None,
    monto_max: Annotated[int | None, Query(ge=0)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    cantidad_items = (
        select(func.count(ItemCotizacion.id))
        .where(ItemCotizacion.cotizacion_id == Cotizacion.id)
        .correlate(Cotizacion)
        .scalar_subquery()
    )

    stmt = select(Cotizacion, cantidad_items).join(Cotizacion.cliente)
    stmt = filtrar_cotizaciones(stmt, usuario.empresa_id, filtros)
    if monto_min is not None:
        stmt = stmt.where(Cotizacion.subtotal >= monto_min)
    if monto_max is not None:
        stmt = stmt.where(Cotizacion.subtotal <= monto_max)

    if q and q.strip():
        patron = f"%{q.strip()}%"
        # El RUT se compara también sin puntos, para encontrar "12345678-9" y "12.345.678-9".
        rut_sin_puntos = func.replace(Cliente.rut, ".", "")
        stmt = stmt.where(
            or_(
                Cotizacion.numero.ilike(patron),
                Cliente.nombre.ilike(patron),
                Cliente.rut.ilike(patron),
                rut_sin_puntos.ilike(f"%{q.strip().replace('.', '')}%"),
                Cotizacion.proyecto.ilike(patron),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))

    filas = db.execute(
        stmt.options(joinedload(Cotizacion.cliente))
        .order_by(Cotizacion.fecha.desc(), Cotizacion.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return Pagina[CotizacionResumen](
        items=[mapeo.cotizacion_resumen(cot, n) for cot, n in filas],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


@router.get("/siguiente-numero", response_model=SiguienteNumero)
def siguiente_numero(db: Db, usuario: UsuarioActual):
    """Número que tendrá la próxima cotización creada sin indicar uno."""
    return SiguienteNumero(numero=cotizacion_manual.siguiente_numero(db, usuario.empresa_id))


@router.post("", response_model=CotizacionDetalle, status_code=201)
def crear_cotizacion(datos: CotizacionNueva, db: Db, usuario: UsuarioActual):
    try:
        creada = cotizacion_manual.crear_cotizacion(db, usuario.empresa_id, datos)
    except cotizacion_manual.CotizacionInvalida as e:
        db.rollback()
        raise HTTPException(status_code=409 if isinstance(e, cotizacion_manual.NumeroOcupado) else 422, detail=str(e))
    except IntegrityError:
        # Dos cotizaciones creadas al mismo tiempo con el mismo número.
        db.rollback()
        raise HTTPException(status_code=409, detail="Ese número de cotización acaba de usarse; inténtalo de nuevo")
    return mapeo.cotizacion_detalle(_cargar(db, creada.id, usuario.empresa_id))


def _cargar(db, cotizacion_id: int, empresa_id: int) -> Cotizacion:
    cotizacion = db.scalar(
        select(Cotizacion)
        .options(
            joinedload(Cotizacion.cliente),
            selectinload(Cotizacion.items),
            selectinload(Cotizacion.documentos),
        )
        .where(Cotizacion.id == cotizacion_id, Cotizacion.empresa_id == empresa_id)
    )
    # Una cotización de otra empresa responde 404, igual que una inexistente.
    if not cotizacion:
        raise HTTPException(status_code=404, detail="Cotización no encontrada")
    return cotizacion


@router.get("/{cotizacion_id}", response_model=CotizacionDetalle)
def obtener_cotizacion(cotizacion_id: int, db: Db, usuario: UsuarioActual):
    return mapeo.cotizacion_detalle(_cargar(db, cotizacion_id, usuario.empresa_id))


def _adjunto(contenido: bytes, nombre: str) -> Response:
    # filename= en ASCII para navegadores antiguos y filename*= con el nombre real (tildes, ñ).
    ascii_ = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().replace('"', "") or "cotizacion.pdf"
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nombre)}"},
    )


@router.get("/{cotizacion_id}/pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def descargar_pdf(
    cotizacion_id: int,
    db: Db,
    usuario: UsuarioActual,
    version: Literal["auto", "original", "generado"] = "auto",
):
    """PDF de la cotización.

    - `original`: el PDF de Google Drive del que se leyó (502 si Drive no responde).
    - `generado`: un PDF nuevo con el formato de Cotiza+.
    - `auto`: el original si existe y Drive responde; si no, el generado.
    """
    cotizacion = _cargar(db, cotizacion_id, usuario.empresa_id)
    origen = next(
        (d for d in sorted(cotizacion.documentos, key=lambda d: (d.estado != "procesado", d.id)) if d.url_drive),
        None,
    )

    if version != "generado":
        if origen is None:
            if version == "original":
                raise HTTPException(status_code=404, detail="Esta cotización no tiene un PDF original en Google Drive")
        else:
            try:
                servicio = drive.servicio_drive(refresh_token_empresa(db, usuario.empresa_id))
                return _adjunto(drive.descargar(servicio, origen.google_drive_id), origen.nombre_archivo)
            except Exception:
                log.warning("No se pudo descargar de Drive el PDF de la cotización %s", cotizacion_id, exc_info=True)
                if version == "original":
                    raise HTTPException(status_code=502, detail="No se pudo descargar el PDF desde Google Drive")

    etiquetas = dict(
        db.execute(select(CampoCotizacion.clave, CampoCotizacion.etiqueta).where(CampoCotizacion.empresa_id == usuario.empresa_id)).all()
    )
    contenido = generar_pdf(cotizacion, usuario.empresa, etiquetas)
    return _adjunto(contenido, f"Cotizacion {cotizacion.numero}.pdf")
