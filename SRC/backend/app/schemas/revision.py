from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ResumenRevision(BaseModel):
    errores: int
    duplicados: int
    pendientes: int
    """Documentos con error o duplicados que aún no se revisan con IA."""
    por_decidir: int
    """Revisados que esperan una decisión (versión modificada o cotización distinta)."""
    ia_disponible: bool
    por_veredicto: dict[str, int] = {}
    """Documentos revisados por veredicto (se calcula desde la base, sobrevive a reinicios)."""


class CotizacionVinculada(BaseModel):
    id: int
    numero: str
    cliente: str


class DocumentoRevision(BaseModel):
    id: int
    nombre_archivo: str
    estado: str
    error: str | None
    url_drive: str | None
    veredicto: str | None
    detalle: str | None
    fecha_revision: datetime | None
    resuelta: bool
    cotizacion: CotizacionVinculada | None
    original_nombre: str | None
    original_url: str | None


class ProgresoRevision(BaseModel):
    estado: Literal["inactivo", "en_curso", "terminado", "cancelado", "fallido"]
    total: int = 0
    revisados: int = 0
    por_veredicto: dict[str, int] = {}
    mensaje: str | None = None
    inicio: datetime | None = None
    fin: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AccionRevision(BaseModel):
    accion: Literal["mantener", "reemplazar", "separar"]
