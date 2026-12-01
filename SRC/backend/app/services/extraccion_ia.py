"""Respaldo con IA (HU-03): Claude lee el PDF cuando las reglas no logran extraer la cotización.

Se usa solo como respaldo, para mantener el control de los datos y un costo bajo:
la gran mayoría de los PDF los resuelven las reglas (app.services.extraccion).

- El PDF se envía completo como documento, así que también sirve para PDF escaneados.
- La respuesta se pide en JSON con un esquema estricto (salidas estructuradas).
- El resultado pasa por las mismas validaciones que las reglas: RUT con dígito
  verificador, montos que cuadran (neto + IVA = total), medidas, categorías y comuna.
- Si el modelo rechaza la solicitud, el servidor la reintenta en un modelo de respaldo.
"""
from __future__ import annotations

import base64
import logging
import re
import threading
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.services.extraccion import (
    COLORES,
    MATERIALES,
    VIDRIOS,
    DatosCotizacion,
    ExtraccionError,
    ItemExtraido,
    _primero,
    _titulo,
    a_clp,
    categoria_item,
    cuadrar_montos,
    limpiar_comuna,
    medidas_en_metros,
    normalizar_rut,
)

log = logging.getLogger(__name__)

METODO_IA = "ia"

INSTRUCCIONES = """Extraes datos de cotizaciones comerciales en PDF de una empresa chilena de ventanas, vidrios y aluminio.

Reglas:
- Copia los datos tal como aparecen en el documento; no inventes nada. Si un texto no está, usa "" (cadena vacía); si un monto no está, usa null.
- "numero": el número de la cotización (por ejemplo "00167-2020" o "7374"), sin el texto "N°".
- "fecha": la fecha de emisión de la cotización en formato YYYY-MM-DD (no la de vencimiento).
- "cliente_nombre": la persona o empresa a quien va dirigida la cotización (aparece como "Señores", "At.", "NOMBRE" o "Cliente"). Nunca el nombre de la empresa que emite la cotización ni el del vendedor.
- Montos en pesos chilenos como enteros, sin puntos ni símbolos. "monto_neto" es el valor neto final (después de descuentos), "iva" el IVA y "total" el total a pagar.
- "items": cada fila de la tabla de productos y servicios con cantidad, descripción, precio unitario y total de la línea. Omite filas sin precio.
- "vendedor": quien firma la cotización por parte de la empresa emisora.
- "es_cotizacion": false si el documento no es una cotización (por ejemplo, una factura, un plano o un documento en blanco)."""

# La API admite hasta 16 campos con tipos unión (p. ej. nulos) por esquema: los textos que faltan
# llegan como "" y solo los montos admiten null.
_TEXTO = {"type": "string"}
_ENTERO = {"type": ["integer", "null"]}

ESQUEMA = {
    "type": "object",
    "properties": {
        "es_cotizacion": {"type": "boolean"},
        "numero": _TEXTO,
        "fecha": _TEXTO,
        "fecha_vencimiento": _TEXTO,
        "cliente_nombre": _TEXTO,
        "cliente_rut": _TEXTO,
        "cliente_telefono": _TEXTO,
        "cliente_email": _TEXTO,
        "tipo_cliente": _TEXTO,
        "comuna": _TEXTO,
        "direccion": _TEXTO,
        "proyecto": _TEXTO,
        "vendedor": _TEXTO,
        "monto_neto": _ENTERO,
        "iva": _ENTERO,
        "total": _ENTERO,
        "descuento": _ENTERO,
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "cantidad": {"type": "number"},
                    "descripcion": {"type": "string"},
                    "unidad": _TEXTO,
                    "precio_unitario": {"type": "integer"},
                    "subtotal": {"type": "integer"},
                },
                "required": ["cantidad", "descripcion", "unidad", "precio_unitario", "subtotal"],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "es_cotizacion", "numero", "fecha", "fecha_vencimiento", "cliente_nombre", "cliente_rut",
        "cliente_telefono", "cliente_email", "tipo_cliente", "comuna", "direccion", "proyecto",
        "vendedor", "monto_neto", "iva", "total", "descuento", "items",
    ],
    "additionalProperties": False,
}


class ItemIA(BaseModel):
    cantidad: float
    descripcion: str
    unidad: str | None
    precio_unitario: int
    subtotal: int


class CotizacionIA(BaseModel):
    """Lo que responde el modelo, validado contra ESQUEMA."""

    es_cotizacion: bool
    numero: str | None
    fecha: str | None
    fecha_vencimiento: str | None
    cliente_nombre: str | None
    cliente_rut: str | None
    cliente_telefono: str | None
    cliente_email: str | None
    tipo_cliente: str | None
    comuna: str | None
    direccion: str | None
    proyecto: str | None
    vendedor: str | None
    monto_neto: int | None
    iva: int | None
    total: int | None
    descuento: int | None
    items: list[ItemIA]


# --------------------------------------------------------------------------- llamada al modelo

_cliente = None
_cliente_lock = threading.Lock()


def _cliente_anthropic():
    """Un solo cliente para todos los hilos de la ingesta (el SDK es seguro entre hilos)."""
    global _cliente
    with _cliente_lock:
        if _cliente is None:
            import anthropic

            _cliente = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=180.0)
        return _cliente


def consultar_modelo(contenido_pdf: bytes) -> CotizacionIA:
    """Envía el PDF a Claude y devuelve la respuesta validada. Lanza ExtraccionError si no se pudo."""
    import anthropic

    try:
        respuesta = _cliente_anthropic().beta.messages.create(
            model=settings.ia_modelo,
            max_tokens=16000,
            system=INSTRUCCIONES,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ESQUEMA}},
            # Si el modelo rechaza la solicitud, el servidor la reintenta en un modelo de respaldo.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "document",
                            "source": {
                                "type": "base64",
                                "media_type": "application/pdf",
                                "data": base64.standard_b64encode(contenido_pdf).decode("ascii"),
                            },
                        },
                        {"type": "text", "text": "Extrae los datos de esta cotización."},
                    ],
                }
            ],
        )
    except anthropic.AuthenticationError as e:
        raise ExtraccionError("La clave de la API de IA no es válida") from e
    except anthropic.RateLimitError as e:
        raise ExtraccionError("La API de IA está saturada; reintentar más tarde") from e
    except anthropic.APIStatusError as e:
        log.warning("Error de la API de IA (%s): %s", e.status_code, e.message)
        raise ExtraccionError(f"La API de IA respondió con error {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise ExtraccionError("No se pudo conectar con la API de IA") from e

    if respuesta.stop_reason == "refusal":
        raise ExtraccionError("La IA no procesó el documento")
    if respuesta.stop_reason == "max_tokens":
        raise ExtraccionError("La respuesta de la IA quedó incompleta")
    texto = next((b.text for b in respuesta.content if b.type == "text"), None)
    if not texto:
        raise ExtraccionError("La IA no devolvió datos")
    try:
        return CotizacionIA.model_validate_json(texto)
    except ValidationError as e:
        raise ExtraccionError("La respuesta de la IA no tiene el formato esperado") from e


# --------------------------------------------------------------------------- conversión y validación


def _fecha(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(valor.strip()[:10])
    except ValueError:
        return None


def _vendedor(nombre: str | None) -> str | None:
    """Mismo formato que las reglas: nombre, apellido e inicial."""
    if not nombre:
        return None
    partes = nombre.strip(" .").split()
    if len(partes) < 2:
        return nombre.strip() or None
    return " ".join(partes[:2]) + (f" {partes[2][0].upper()}." if len(partes) > 2 else "")


def numero_desde_archivo(nombre_archivo: str | None) -> str | None:
    """"COTIZACION 07511.pdf" -> "07511"; "COTIZACION 04399-2024MOD.pdf" -> "04399-2024"."""
    if not nombre_archivo:
        return None
    m = re.search(r"\b(\d{3,6}(?:-\d{4})?)", nombre_archivo)
    return m.group(1) if m else None


def a_datos(ia: CotizacionIA, rut_empresa: str | None = None, nombre_archivo: str | None = None) -> DatosCotizacion:
    """Convierte y valida la respuesta del modelo. Lanza ExtraccionError si los datos no son confiables."""
    if not ia.es_cotizacion:
        raise ExtraccionError("El documento no es una cotización")

    numero = re.sub(r"^(?:N[°ºO]\.?|NRO\.?|N[UÚ]MERO)\s*:?\s*", "", (ia.numero or "").strip().upper())
    # Si el PDF no trae el número, se usa el del nombre del archivo (la empresa nombra así sus PDF).
    numero = re.sub(r"\s+", "-", numero).strip("-/.") or numero_desde_archivo(nombre_archivo)
    fecha = _fecha(ia.fecha)
    cliente = (ia.cliente_nombre or "").strip(" .,:;-") or None
    if not cliente:
        # Algunas cotizaciones no traen el nombre, pero sí el correo o el teléfono del cliente:
        # se usa ese dato real (nunca uno inventado) para no perder la cotización.
        contacto = (ia.cliente_email or "").strip().lower() or (ia.cliente_telefono or "").strip()
        cliente = f"Sin nombre ({contacto})" if contacto else None
    faltantes = [n for n, v in (("número", numero), ("fecha", fecha), ("cliente", cliente)) if not v]
    if faltantes:
        raise ExtraccionError("Tampoco con IA se encontraron: " + ", ".join(faltantes))

    # Mismo control que las reglas: neto + IVA debe ser igual al total.
    neto, iva, total = cuadrar_montos(ia.monto_neto, ia.iva, ia.total)

    items: list[ItemExtraido] = []
    for it in ia.items:
        if it.cantidad <= 0 or it.subtotal <= 0:
            continue
        descripcion = it.descripcion.strip(" .-")
        denominacion = None
        codigo = re.match(r"([A-Z]{1,3}\d{1,3})\s+(.+)", descripcion)
        if codigo:
            denominacion, descripcion = codigo.group(1), codigo.group(2)
        cantidad = Decimal(str(it.cantidad))
        ancho, alto = medidas_en_metros(descripcion)
        categoria, es_servicio = categoria_item(descripcion)
        items.append(
            ItemExtraido(
                linea=len(items) + 1,
                descripcion=descripcion[:2000],
                cantidad=cantidad,
                unidad=(it.unidad or None),
                precio_unitario=it.precio_unitario,
                subtotal=it.subtotal,
                denominacion=denominacion,
                ancho_m=ancho,
                alto_m=alto,
                m2=(ancho * alto * cantidad).quantize(Decimal("0.01")) if ancho and alto and not es_servicio else None,
                categoria=categoria,
                es_servicio=es_servicio,
            )
        )

    rut = normalizar_rut(ia.cliente_rut) if ia.cliente_rut else None
    if rut and rut_empresa and rut == normalizar_rut(rut_empresa):
        rut = None  # la IA tomó el RUT de la empresa emisora

    datos = DatosCotizacion(
        numero=numero[:100],
        fecha=fecha,
        cliente_nombre=cliente[:255],
        cliente_rut=rut,
        monto_neto=neto,
        iva=iva,
        total=total,
        items=items,
        metodo=METODO_IA,
        fecha_vencimiento=_fecha(ia.fecha_vencimiento),
        tipo_cliente=(ia.tipo_cliente or "").strip().upper() or None,
        comuna=limpiar_comuna(ia.comuna),
        direccion=(ia.direccion or None),
        proyecto=(ia.proyecto or None),
        vendedor=_vendedor(ia.vendedor),
        descuento=max(0, a_clp(Decimal(ia.descuento or 0))),
        cliente_telefono=(ia.cliente_telefono or None),
        cliente_email=(ia.cliente_email.lower() if ia.cliente_email and "@" in ia.cliente_email else None),
    )
    # Material, color y vidrio con las mismas reglas que el resto de las cotizaciones.
    descripciones = " ".join(i.descripcion for i in items if not i.es_servicio)
    datos.material = _primero([datos.proyecto, descripciones], MATERIALES)
    datos.vidrio = _primero([datos.proyecto, descripciones], VIDRIOS)
    datos.color = _primero([datos.proyecto, descripciones], [(rf"\b{re.escape(c)}\b", _titulo(c)) for c in COLORES])
    return datos


# --------------------------------------------------------------------------- comparación de duplicados

INSTRUCCIONES_COMPARACION = """Comparas dos cotizaciones en PDF de una empresa chilena de ventanas, vidrios y aluminio que tienen el mismo número.
El documento A es el que ya está registrado; el B se marcó como posible duplicado.

Elige un veredicto:
- "misma_cotizacion": B es la misma cotización que A (mismo cliente, mismos ítems y montos), aunque cambien detalles menores de formato.
- "version_modificada": mismo cliente y mismo proyecto, pero B cambia ítems, cantidades, medidas o montos (por ejemplo una versión "MOD" u "Opción 2").
- "cotizacion_distinta": B es otra cotización: otro cliente u otro proyecto. El número repetido es un error (por ejemplo, se reutilizó una plantilla).

"explicacion": una o dos frases en español para la persona que revisa, con los datos concretos que justifican el veredicto (cliente, total, fecha).
"diferencias": lista breve de diferencias concretas entre A y B (vacía si son iguales)."""

ESQUEMA_COMPARACION = {
    "type": "object",
    "properties": {
        "veredicto": {"type": "string", "enum": ["misma_cotizacion", "version_modificada", "cotizacion_distinta"]},
        "explicacion": {"type": "string"},
        "diferencias": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["veredicto", "explicacion", "diferencias"],
    "additionalProperties": False,
}


class ComparacionIA(BaseModel):
    veredicto: str
    explicacion: str
    diferencias: list[str]


def _documento_pdf(contenido: bytes, titulo: str) -> dict:
    return {
        "type": "document",
        "title": titulo,
        "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(contenido).decode("ascii")},
    }


def comparar_con_ia(pdf_registrado: bytes, pdf_nuevo: bytes) -> ComparacionIA:
    """Decide si el PDF nuevo es realmente un duplicado del registrado. Lanza ExtraccionError si falla."""
    import anthropic

    if not settings.ia_disponible:
        raise ExtraccionError("El respaldo con IA no está configurado")
    try:
        respuesta = _cliente_anthropic().beta.messages.create(
            model=settings.ia_modelo,
            max_tokens=16000,
            system=INSTRUCCIONES_COMPARACION,
            # Comparar dos documentos es una tarea acotada: esfuerzo bajo para reducir costo y tiempo.
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_COMPARACION}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": [
                        _documento_pdf(pdf_registrado, "Documento A (registrado)"),
                        _documento_pdf(pdf_nuevo, "Documento B (posible duplicado)"),
                        {"type": "text", "text": "Compara A y B."},
                    ],
                }
            ],
        )
    except anthropic.APIStatusError as e:
        log.warning("Error de la API de IA al comparar (%s): %s", e.status_code, e.message)
        raise ExtraccionError(f"La API de IA respondió con error {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise ExtraccionError("No se pudo conectar con la API de IA") from e

    if respuesta.stop_reason in ("refusal", "max_tokens"):
        raise ExtraccionError("La IA no pudo comparar los documentos")
    texto = next((b.text for b in respuesta.content if b.type == "text"), None)
    try:
        return ComparacionIA.model_validate_json(texto or "")
    except ValidationError as e:
        raise ExtraccionError("La respuesta de la IA no tiene el formato esperado") from e


def extraer_con_ia(contenido_pdf: bytes, rut_empresa: str | None = None, nombre_archivo: str | None = None) -> DatosCotizacion:
    if not settings.ia_disponible:
        raise ExtraccionError("El respaldo con IA no está configurado")
    return a_datos(consultar_modelo(contenido_pdf), rut_empresa, nombre_archivo)
