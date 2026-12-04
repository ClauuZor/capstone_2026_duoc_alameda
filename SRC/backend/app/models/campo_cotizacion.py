from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class CampoCotizacion(Base):
    """Nombre legible de cada atributo que aparece en las cotizaciones de una empresa.

    Se crea solo al extraer o crear cotizaciones (ver app.services.atributos): por ejemplo
    clave "tipo_de_cliente" -> etiqueta "Tipo de cliente".
    """

    __tablename__ = "campos_cotizacion"
    __table_args__ = (UniqueConstraint("empresa_id", "clave", name="uq_campo_empresa_clave"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), nullable=False, index=True)
    clave: Mapped[str] = mapped_column(String(40), nullable=False)
    etiqueta: Mapped[str] = mapped_column(String(100), nullable=False)
