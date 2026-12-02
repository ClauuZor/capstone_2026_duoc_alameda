"""Nombres de los atributos de una cotización y lectura de etiquetas genéricas del PDF.

Solo procesa texto (sin base de datos): lo usan las reglas de extracción, la IA de
respaldo y el formulario. El guardado y el perfil de campos están en app.services.atributos.
"""
from __future__ import annotations

import re
import unicodedata

MAX_VALOR = 100


def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def slug(etiqueta: str) -> str:
    """"Tipo de cliente" -> "tipo_de_cliente"; "N° Modelo" -> "n_modelo"."""
    base = re.sub(r"[^a-z0-9]+", "_", sin_tildes(etiqueta).lower()).strip("_")
    return base[:40]


# Etiquetas que significan lo mismo en distintos formatos: se guardan como un solo campo.
ALIAS = {
    "tipo": "Tipo de cliente",
    "tipo_cliente": "Tipo de cliente",
    "tipo_de_cliente": "Tipo de cliente",
    "cliente_tipo": "Tipo de cliente",
    "vendedor": "Vendedor",
    "vendedora": "Vendedor",
    "ejecutivo": "Vendedor",
    "ejecutiva": "Vendedor",
    "ejecutivo_comercial": "Vendedor",
    "ejecutiva_comercial": "Vendedor",
    "asesor": "Vendedor",
    "asesora": "Vendedor",
    "atendido_por": "Vendedor",
    "comuna": "Comuna",
    "ciudad": "Ciudad",
    "forma_pago": "Forma de pago",
    "forma_de_pago": "Forma de pago",
    "condicion_de_pago": "Forma de pago",
    "condiciones_de_pago": "Forma de pago",
}

# Datos que ya tienen su propio lugar (número, cliente, montos…) o que no describen la venta.
EXCLUIDAS = re.compile(
    r"^(?:fecha|n|no|nro|numero|num|cotizacion|presupuesto|folio|rut|r_u_t|senor|senores|sres|sr|sra|cliente|"
    r"razon_social|nombre|at|atencion|atte|contacto|telefono|fono|tel|celular|movil|whatsapp|email|e_mail|mail|"
    r"correo|direccion|domicilio|proyecto|obra|total|neto|iva|subtotal|sub_total|descuento|valor|monto|precio|"
    r"validez|vencimiento|valido_hasta|pagina|pag|hora|web|www|sitio|banco|cuenta|n_cuenta|cta|tipo_cta|"
    r"tipo_de_cuenta|giro|nota|notas|observacion|observaciones|obs|referencia|ref|plazo_de_entrega|despacho)(?:_|$)"
)


def etiqueta_legible(etiqueta: str) -> str:
    """"TIPO DE CLIENTE" -> "Tipo de cliente" (respeta tildes y siglas cortas como "PVC")."""
    limpia = re.sub(r"\s+", " ", etiqueta.strip(" .:-_")).strip()
    if limpia.isupper() and len(limpia) > 4:
        limpia = limpia.lower()
    return limpia[:1].upper() + limpia[1:] if limpia else limpia


def normalizar(etiqueta: str) -> tuple[str, str] | None:
    """(clave, etiqueta legible) para una etiqueta del PDF o del formulario; None si no es un atributo."""
    clave = slug(etiqueta)
    if not clave:
        return None
    if clave in ALIAS:
        legible = ALIAS[clave]
        return slug(legible), legible
    if EXCLUIDAS.match(clave):
        return None
    return clave, etiqueta_legible(etiqueta)


def valor_limpio(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpio = re.sub(r"\s+", " ", str(valor)).strip(" ,:;-")
    # Punto final fuera, salvo el de una inicial ("Ana Pérez S.").
    if limpio.endswith(".") and not re.search(r"\b[A-ZÁÉÍÓÚÑ]\.$", limpio):
        limpio = limpio.rstrip(". ")
    if not limpio or limpio.upper() in ("N/A", "NA", "-", "--", "S/I", "SIN INFORMACION", "SIN INFORMACIÓN"):
        return None
    return limpio[:MAX_VALOR]


# --------------------------------------------------------------------------- etiquetas genéricas del PDF

_PALABRA_ETIQUETA = r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ°º./]*"
# Hasta cuatro palabras justo antes de ":"; la primera con mayúscula inicial ("Forma de pago", "TIPO DE SERVICIO").
_ETIQUETA = re.compile(rf"({_PALABRA_ETIQUETA}(?:\s+[A-Za-zÁÉÍÓÚÑáéíóúñ°º./]+){{0,3}})\s*:(?!//)")


def pares_etiquetados(lineas: list[str]) -> dict[str, str]:
    """Pares "ETIQUETA: valor" de las líneas dadas (normalmente el encabezado del PDF).

    Las columnas del PDF vienen separadas por varios espacios; dentro de un tramo puede haber
    varias etiquetas seguidas ("COMUNA: Ñuñoa TELÉFONO: 9…"). Se descartan valores largos
    (frases) y puramente numéricos (teléfonos, montos, RUT).
    """
    pares: dict[str, str] = {}
    for linea in lineas:
        for tramo in re.split(r"\s{3,}|\t", linea):
            # (etiqueta, dónde empieza la etiqueta, dónde empieza su valor)
            marcas: list[tuple[str, int, int]] = []
            for m in _ETIQUETA.finditer(tramo):
                etiqueta, inicio = _recortar_etiqueta(m.group(1), m.start(1), despues_de_otra=bool(marcas))
                marcas.append((etiqueta, inicio, m.end()))
            for i, (etiqueta, _, desde) in enumerate(marcas):
                hasta = marcas[i + 1][1] if i + 1 < len(marcas) else len(tramo)
                valor = tramo[desde:hasta].strip()
                if not valor or len(valor) > 60 or re.fullmatch(r"[\d\s.,$%/()+\-]+", valor):
                    continue
                if re.search(r"\d{1,2}[:/]\d{2}|https?:|www\.|@", valor, re.IGNORECASE):  # horas, fechas, web, correo
                    continue
                pares.setdefault(etiqueta, valor)
    return pares


def _recortar_etiqueta(etiqueta: str, inicio: int, despues_de_otra: bool = False) -> tuple[str, int]:
    """Separa la etiqueta del final del valor anterior, en la misma línea:
    - "Ñuñoa TELÉFONO" -> "TELÉFONO": palabras en MAYÚSCULAS al final, precedidas de otras que no lo son;
    - "Ñuñoa Forma de pago" -> "Forma de pago": si va después de otra etiqueta, empieza en la última
      palabra con mayúscula inicial."""
    palabras = etiqueta.split()
    if despues_de_otra and not palabras[-1].isupper():
        ultima = max(i for i, p in enumerate(palabras) if p[0].isupper())
        if ultima > 0:
            recortada = " ".join(palabras[ultima:])
            return recortada, inicio + etiqueta.rindex(recortada)
        return etiqueta, inicio
    sufijo = 0
    for palabra in reversed(palabras):
        if re.fullmatch(r"[A-ZÁÉÍÓÚÑ]\.", palabra):
            break  # una inicial ("Vidal R.") es parte del valor anterior
        if palabra.isupper() or (sufijo and palabra.lower() in ("de", "del", "y", "la", "el")):
            sufijo += 1
        else:
            break
    # Una sigla corta al comienzo ("Soporte TI INDUSTRIA") también es del valor anterior.
    while 1 < sufijo < len(palabras) and len(palabras[-sufijo]) <= 3:
        sufijo -= 1
    if 0 < sufijo < len(palabras):
        recortada = " ".join(palabras[-sufijo:])
        return recortada, inicio + etiqueta.rindex(recortada)
    return etiqueta, inicio


def valor_antes_de_etiqueta(texto: str) -> str:
    """"Particular ESPECIALIDAD: Laboratorio" -> "Particular": corta donde empieza otra etiqueta."""
    if ":" not in texto:
        return texto
    antes = texto[: texto.index(":")]
    palabras = antes.split()
    candidata = " ".join(palabras[-4:])
    etiqueta, _ = _recortar_etiqueta(candidata, 0)
    if etiqueta == candidata and len(palabras) <= 4:
        return antes  # no se distingue la etiqueta del valor: se deja el texto antes de ":"
    return antes[: antes.rindex(etiqueta)].strip()


def unir_atributos(*fuentes: dict[str, str | None]) -> dict[str, str]:
    """Une varias fuentes de {etiqueta: valor} en orden de prioridad, sin repetir campos
    ("TIPO" y "Tipo de cliente" son el mismo) y sin datos que no son atributos ("PROYECTO")."""
    resultado: dict[str, str] = {}
    vistas: set[str] = set()
    for fuente in fuentes:
        for etiqueta, valor in fuente.items():
            normal = normalizar(etiqueta)
            limpio = valor_limpio(valor)
            if normal is None or limpio is None or normal[0] in vistas:
                continue
            vistas.add(normal[0])
            resultado[normal[1]] = limpio
    return resultado
