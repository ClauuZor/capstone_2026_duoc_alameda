from pydantic import BaseModel


class MetricasResumen(BaseModel):
    total_cotizaciones: int
    clientes_unicos: int
    monto_neto_total: int
    monto_total: int = 0
    """Suma de totales con IVA."""
    descuento_total: int = 0
    cotizaciones_con_descuento: int = 0
    m2_cotizados: float = 0
    """Superficie de los ítems que traen medidas (sin servicios)."""
    cotizaciones_con_instalacion: int = 0


class MetricaPeriodo(BaseModel):
    periodo: str
    cantidad: int
    monto_neto: int


class MetricaDistribucion(BaseModel):
    clave: str
    cantidad: int
    """Cotizaciones; en la dimensión "producto", unidades cotizadas."""
    monto_neto: int


class CampoDetectado(BaseModel):
    """Un atributo que aparece en las cotizaciones de la empresa (detectado al extraer)."""

    clave: str
    """Nombre en la API: parámetro de filtro (?clave=valor) y `dimension` de /distribucion."""
    etiqueta: str
    """Nombre para mostrar: "Tipo de cliente"."""
    cotizaciones: int
    """En cuántas cotizaciones aparece."""
    valores_distintos: int
    relevante: bool
    """Sirve para filtrar y graficar: aparece seguido y agrupa (pocos valores distintos).
    Los no relevantes (notas, códigos casi únicos) solo se muestran en el detalle."""
    opciones: list[str]
    """Valores del más al menos frecuente (hasta 60), solo en los relevantes."""
