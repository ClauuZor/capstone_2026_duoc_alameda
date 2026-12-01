"""Esquemas de respuesta del contrato de API (SRC/docs/contrato-api.md).

Los montos se exponen como enteros (CLP). Pydantic v2 serializa Decimal como
string, por eso los esquemas usan int y la conversión se hace en app.api.mapeo.
"""
from datetime import date
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.services.extraccion import normalizar_rut

T = TypeVar("T")


class ClienteResumen(BaseModel):
    id: int
    nombre: str
    rut: str | None


class AtributosCotizacion(BaseModel):
    """Atributos comerciales extraídos del PDF; null si el formato no los trae."""

    tipo_cliente: str | None = None
    comuna: str | None = None
    material: str | None = None
    color: str | None = None
    vidrio: str | None = None
    vendedor: str | None = None


class CotizacionResumen(AtributosCotizacion):
    id: int
    numero: str
    fecha: date
    cliente: ClienteResumen
    cantidad_items: int
    monto_neto: int
    iva: int
    total: int
    descuento: int = 0


class ItemCotizacion(BaseModel):
    id: int
    linea: int
    descripcion: str
    cantidad: float
    unidad: str | None
    precio_unitario: int
    subtotal: int
    denominacion: str | None = None
    ancho_m: float | None = None
    alto_m: float | None = None
    m2: float | None = None
    categoria: str | None = None
    es_servicio: bool = False


class DocumentoOrigen(BaseModel):
    nombre_archivo: str
    url_drive: str | None


class CotizacionDetalle(CotizacionResumen):
    items: list[ItemCotizacion]
    documento: DocumentoOrigen
    # "importada": leída de un PDF de Drive; "creada": hecha en Cotiza+ con el formulario.
    origen: Literal["importada", "creada"] = "importada"
    proyecto: str | None = None
    direccion: str | None = None
    fecha_vencimiento: date | None = None
    cliente_telefono: str | None = None
    cliente_email: str | None = None
    subtotal_bruto: int


class Pagina(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ------------------------------------------------------------------ creación de cotizaciones


def _texto(maximo: int):
    return Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=maximo)]


class ClienteNuevo(BaseModel):
    """Si ya existe un cliente con ese RUT (o, sin RUT, con ese nombre) se reutiliza."""

    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=255)]
    rut: _texto(20) = None
    email: _texto(255) = None
    telefono: _texto(30) = None

    @field_validator("rut")
    @classmethod
    def rut_valido(cls, rut: str | None) -> str | None:
        if not rut:
            return None
        normalizado = normalizar_rut(rut)
        if normalizado is None:
            raise ValueError("El RUT no es válido (revisa el dígito verificador)")
        return normalizado

    @field_validator("email", "telefono")
    @classmethod
    def vacio_es_nulo(cls, valor: str | None) -> str | None:
        return valor or None


class ItemNuevo(BaseModel):
    descripcion: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    cantidad: float = Field(gt=0, le=100_000)
    precio_unitario: int = Field(ge=0, le=10_000_000_000)
    unidad: _texto(20) = None
    # Código de la pieza en el plano (V01, P02…).
    denominacion: _texto(20) = None
    # Medidas en metros.
    ancho_m: float | None = Field(default=None, gt=0, le=50)
    alto_m: float | None = Field(default=None, gt=0, le=50)


class CotizacionNueva(BaseModel):
    # Sin número se usa el siguiente correlativo de la empresa.
    numero: _texto(100) = None
    fecha: date
    fecha_vencimiento: date | None = None
    cliente: ClienteNuevo
    proyecto: _texto(255) = None
    direccion: _texto(255) = None
    comuna: _texto(100) = None
    tipo_cliente: _texto(50) = None
    material: _texto(50) = None
    color: _texto(50) = None
    vidrio: _texto(50) = None
    vendedor: _texto(100) = None
    descuento: int = Field(default=0, ge=0)
    items: list[ItemNuevo] = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def coherente(self):
        if self.fecha_vencimiento and self.fecha_vencimiento < self.fecha:
            raise ValueError("La fecha de vencimiento no puede ser anterior a la de emisión")
        return self


class SiguienteNumero(BaseModel):
    numero: str
