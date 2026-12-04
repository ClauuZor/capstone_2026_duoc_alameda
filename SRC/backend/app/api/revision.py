"""Módulo "Revisión con IA": revisa los documentos con error y verifica los duplicados."""
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import Db, UsuarioActual
from app.core.config import settings
from app.models.cotizacion import Cotizacion
from app.models.documento import Documento, EstadoDocumento
from app.schemas.cotizacion import Pagina
from app.schemas.revision import AccionRevision, CotizacionVinculada, DocumentoRevision, ProgresoRevision, ResumenRevision
from app.services import revision_ia
from app.services.ingesta import IngestaNoDisponible

log = logging.getLogger(__name__)

router = APIRouter(prefix="/revision", tags=["Revisión con IA"])

Tipo = Literal["errores", "duplicados", "todos"]
POR_DECIDIR = ("version_modificada", "cotizacion_distinta")


def _a_respuesta(db, d: Documento) -> DocumentoRevision:
    cotizacion = None
    if d.cotizacion is not None:
        cotizacion = CotizacionVinculada(id=d.cotizacion.id, numero=d.cotizacion.numero, cliente=d.cotizacion.cliente.nombre)
    original = revision_ia.documento_original(db, d) if d.estado == EstadoDocumento.DUPLICADO else None
    return DocumentoRevision(
        id=d.id,
        nombre_archivo=d.nombre_archivo,
        estado=d.estado,
        error=d.error,
        url_drive=d.url_drive,
        veredicto=d.revision_veredicto,
        detalle=d.revision_detalle,
        fecha_revision=d.revision_fecha,
        resuelta=d.revision_resuelta,
        cotizacion=cotizacion,
        original_nombre=original.nombre_archivo if original else None,
        original_url=original.url_drive if original else None,
    )


@router.get("/resumen", response_model=ResumenRevision)
def resumen(db: Db, usuario: UsuarioActual):
    base = select(func.count()).select_from(Documento).where(Documento.empresa_id == usuario.empresa_id)
    con_estado = lambda *estados: base.where(Documento.estado.in_(estados))  # noqa: E731
    return ResumenRevision(
        errores=db.scalar(con_estado(EstadoDocumento.ERROR)),
        duplicados=db.scalar(con_estado(EstadoDocumento.DUPLICADO)),
        pendientes=db.scalar(
            con_estado(EstadoDocumento.ERROR, EstadoDocumento.DUPLICADO).where(
                Documento.revision_veredicto.is_(None) | (Documento.revision_veredicto == "fallo")
            )
        ),
        por_decidir=db.scalar(
            base.where(
                Documento.estado == EstadoDocumento.DUPLICADO,
                Documento.revision_veredicto.in_(POR_DECIDIR),
                Documento.revision_resuelta.is_(False),
            )
        ),
        ia_disponible=settings.ia_disponible,
        por_veredicto=dict(
            db.execute(
                select(Documento.revision_veredicto, func.count())
                .where(Documento.empresa_id == usuario.empresa_id, Documento.revision_veredicto.is_not(None))
                .group_by(Documento.revision_veredicto)
            ).all()
        ),
    )


@router.get("/documentos", response_model=Pagina[DocumentoRevision])
def listar(
    db: Db,
    usuario: UsuarioActual,
    tipo: Literal["errores", "duplicados", "por_decidir", "revisados"] = "por_decidir",
    veredicto: Annotated[str | None, Query(max_length=30)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Documentos de la revisión. Con `veredicto`, solo los de ese veredicto (los que esperan decisión primero)."""
    stmt = select(Documento).where(Documento.empresa_id == usuario.empresa_id)
    if veredicto:
        stmt = stmt.where(Documento.revision_veredicto == veredicto)
    elif tipo == "errores":
        stmt = stmt.where(Documento.estado == EstadoDocumento.ERROR)
    elif tipo == "duplicados":
        stmt = stmt.where(Documento.estado == EstadoDocumento.DUPLICADO)
    elif tipo == "por_decidir":
        stmt = stmt.where(
            Documento.estado == EstadoDocumento.DUPLICADO,
            Documento.revision_veredicto.in_(POR_DECIDIR),
            Documento.revision_resuelta.is_(False),
        )
    else:  # revisados: todo lo que pasó por la revisión, incluidas las recuperadas y las resueltas
        stmt = stmt.where(Documento.revision_veredicto.is_not(None))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    documentos = db.scalars(
        stmt.options(selectinload(Documento.cotizacion).selectinload(Cotizacion.cliente))
        .order_by(Documento.revision_resuelta, Documento.revision_fecha.desc().nulls_last(), Documento.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Pagina[DocumentoRevision](
        items=[_a_respuesta(db, d) for d in documentos], total=total or 0, page=page, page_size=page_size
    )


def _progreso(p) -> ProgresoRevision:
    return ProgresoRevision(estado="inactivo") if p is None else ProgresoRevision.model_validate(p)


@router.post("/iniciar", response_model=ProgresoRevision, status_code=202)
def iniciar(usuario: UsuarioActual, tipo: Tipo = "todos", solo_pendientes: bool = True):
    """Revisa con IA, en segundo plano, los documentos con error y/o duplicados (por defecto, solo los no revisados)."""
    try:
        return _progreso(revision_ia.iniciar_revision(usuario.empresa_id, tipo=tipo, solo_pendientes=solo_pendientes))
    except IngestaNoDisponible as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/progreso", response_model=ProgresoRevision)
def progreso(usuario: UsuarioActual):
    return _progreso(revision_ia.progreso_de(usuario.empresa_id))


@router.post("/cancelar", response_model=ProgresoRevision)
def cancelar(usuario: UsuarioActual):
    p = revision_ia.cancelar_revision(usuario.empresa_id)
    if p is None or p.estado != "en_curso":
        raise HTTPException(status_code=409, detail="No hay una revisión en curso")
    return _progreso(p)


def _documento(db, usuario, documento_id: int) -> Documento:
    d = db.scalar(select(Documento).where(Documento.id == documento_id, Documento.empresa_id == usuario.empresa_id))
    if d is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return d


@router.post("/documentos/{documento_id}/revisar", response_model=DocumentoRevision)
def revisar_uno(documento_id: int, db: Db, usuario: UsuarioActual):
    _documento(db, usuario, documento_id)
    try:
        d = revision_ia.revisar_uno(db, usuario.empresa, documento_id)
    except IngestaNoDisponible as e:
        raise HTTPException(status_code=409, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return _a_respuesta(db, d)


@router.post("/documentos/{documento_id}/accion", response_model=DocumentoRevision)
def aplicar(documento_id: int, datos: AccionRevision, db: Db, usuario: UsuarioActual):
    """Confirma la decisión sobre un duplicado: mantener, reemplazar (usar esta versión) o separar (registrar aparte)."""
    d = _documento(db, usuario, documento_id)
    try:
        d = revision_ia.aplicar_accion(db, usuario.empresa, d, datos.accion)
    except (ValueError, IngestaNoDisponible) as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))
    return _a_respuesta(db, d)
