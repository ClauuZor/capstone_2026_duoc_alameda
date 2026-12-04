"""PDF de una cotización con el formato de Cotiza+, para descargarla o enviarla al cliente.

Las etiquetas ("Cotización N°", "Fecha de emisión:", "Cliente:", "Neto", "IVA", "Total")
son las que reconocen las reglas de extracción: si este PDF se sube a la carpeta de
Google Drive, la sincronización lo vuelve a leer sin errores.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.cotizacion import Cotizacion
from app.models.empresa import Empresa
from app.services.extraccion import a_clp

VERDE = colors.HexColor("#2e6b5e")
VERDE_TENUE = colors.HexColor("#dfece8")
GRIS = colors.HexColor("#57625e")
BORDE = colors.HexColor("#d3d9d6")

_base = ParagraphStyle("base", fontName="Helvetica", fontSize=9, leading=12)
ESTILOS = {
    "base": _base,
    "empresa": ParagraphStyle("empresa", parent=_base, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=VERDE),
    "suave": ParagraphStyle("suave", parent=_base, textColor=GRIS),
    "titulo": ParagraphStyle("titulo", parent=_base, fontName="Helvetica-Bold", fontSize=14, leading=18, alignment=TA_RIGHT),
    "derecha": ParagraphStyle("derecha", parent=_base, alignment=TA_RIGHT),
    "etiqueta": ParagraphStyle("etiqueta", parent=_base, fontName="Helvetica-Bold", textColor=GRIS),
    "seccion": ParagraphStyle("seccion", parent=_base, fontName="Helvetica-Bold", fontSize=10.5, leading=14, spaceBefore=10, spaceAfter=4),
    "celda": ParagraphStyle("celda", parent=_base, fontSize=8.5, leading=11),
    "detalle": ParagraphStyle("detalle", parent=_base, fontSize=7.5, leading=10, textColor=GRIS),
}


def _clp(valor: Decimal | int | None) -> str:
    monto = a_clp(Decimal(valor or 0))
    signo = "-" if monto < 0 else ""
    return f"{signo}$ {abs(monto):,}".replace(",", ".")


def _numero(valor: Decimal | float) -> str:
    """1.50 -> "1,5"; 3 -> "3" (formato chileno, sin ceros sobrantes)."""
    texto = f"{Decimal(valor).normalize():f}"
    entero, _, decimales = texto.partition(".")
    entero = f"{int(entero):,}".replace(",", ".") if entero.lstrip("-").isdigit() else entero
    return f"{entero},{decimales}" if decimales else entero


def _fecha(valor) -> str:
    return valor.strftime("%d/%m/%Y")


def _p(texto: str | None, estilo: str = "base") -> Paragraph:
    # Paragraph interpreta etiquetas tipo HTML: todo texto del usuario se escapa.
    return Paragraph(escape(texto or "—"), ESTILOS[estilo])


def _encabezado(cotizacion: Cotizacion, empresa: Empresa) -> Table:
    izquierda = [Paragraph(escape(empresa.nombre), ESTILOS["empresa"])]
    if empresa.rut:
        izquierda.append(_p(f"RUT {empresa.rut}", "suave"))
    derecha = [
        Paragraph(f"Cotización N° {escape(cotizacion.numero)}", ESTILOS["titulo"]),
        Paragraph(f"Fecha de emisión: {_fecha(cotizacion.fecha)}", ESTILOS["derecha"]),
    ]
    if cotizacion.fecha_vencimiento:
        derecha.append(Paragraph(f"Válida hasta: {_fecha(cotizacion.fecha_vencimiento)}", ESTILOS["derecha"]))
    tabla = Table([[izquierda, derecha]], colWidths=["55%", "45%"])
    tabla.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, VERDE),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return tabla


def _datos(cotizacion: Cotizacion, etiquetas: dict[str, str]) -> Table:
    """Cliente, proyecto y atributos del rubro. "Cliente:" va solo en su fila para que la extracción lo lea limpio."""
    c = cotizacion.cliente
    filas: list[list] = []
    unir: list[tuple] = []

    def ancha(etiqueta: str, valor: str | None):
        """Fila con un solo valor que ocupa todo el ancho."""
        unir.append(("SPAN", (1, len(filas)), (3, len(filas))))
        filas.append([_p(etiqueta, "etiqueta"), _p(valor), "", ""])

    def pares(lista: list[tuple[str, str | None]]):
        """De a dos por fila; se omiten los vacíos."""
        con_valor = [(e, v) for e, v in lista if v]
        for i in range(0, len(con_valor), 2):
            (e1, v1), (e2, v2) = con_valor[i], (con_valor[i + 1] if i + 1 < len(con_valor) else ("", None))
            filas.append([_p(e1, "etiqueta"), _p(v1), _p(e2, "etiqueta") if e2 else "", _p(v2) if e2 else ""])

    ancha("Cliente:", c.nombre)
    pares([("RUT:", c.rut), ("Teléfono:", c.telefono), ("Correo:", c.email)])
    if cotizacion.proyecto:
        ancha("Proyecto:", cotizacion.proyecto)
    # Los atributos de la cotización con su nombre legible ("Material:", "Modelo:"…), según el rubro.
    atributos = cotizacion.atributos or {}
    pares(
        [("Dirección:", cotizacion.direccion)]
        + [(f"{etiquetas.get(clave) or clave.replace('_', ' ').capitalize()}:", valor) for clave, valor in atributos.items()]
    )

    tabla = Table(filas, colWidths=["19%", "31%", "19%", "31%"])
    tabla.setStyle(
        TableStyle(
            [
                *unir,
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDE),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f9f8")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return tabla


def _items(cotizacion: Cotizacion) -> Table:
    items = sorted(cotizacion.items, key=lambda i: (i.linea, i.id or 0))
    encabezado = ["#", "Código", "Descripción", "Cant.", "Precio unit.", "Subtotal"]
    filas: list[list] = [encabezado]
    for item in items:
        descripcion = [_p(item.descripcion, "celda")]
        if item.ancho_m and item.alto_m:
            medidas = f"{_numero(item.ancho_m * 100)} × {_numero(item.alto_m * 100)} cm"
            if item.m2:
                medidas += f" · {_numero(item.m2)} m²"
            descripcion.append(_p(medidas, "detalle"))
        cantidad = _numero(item.cantidad) + (f" {item.unidad}" if item.unidad else "")
        filas.append(
            [
                str(item.linea),
                item.denominacion or "",
                descripcion,
                cantidad,
                _clp(item.precio_unitario),
                _clp(item.total),
            ]
        )
    tabla = Table(filas, colWidths=[8 * mm, 16 * mm, None, 16 * mm, 27 * mm, 27 * mm], repeatRows=1)
    tabla.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
                ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 0), (-1, 0), VERDE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7f6")]),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDE),
                ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tabla


def _totales(cotizacion: Cotizacion) -> Table:
    filas = []
    if cotizacion.descuento and cotizacion.descuento > 0:
        filas.append(["Subtotal", _clp(Decimal(cotizacion.subtotal) + Decimal(cotizacion.descuento))])
        filas.append(["Descuento", _clp(-Decimal(cotizacion.descuento))])
    filas += [
        ["Neto", _clp(cotizacion.subtotal)],
        ["IVA (19%)", _clp(cotizacion.iva)],
        ["Total", _clp(cotizacion.total)],
    ]
    tabla = Table(filas, colWidths=[35 * mm, 32 * mm], hAlign="RIGHT")
    tabla.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9.5),
                ("TEXTCOLOR", (0, 0), (0, -1), GRIS),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 11),
                ("TEXTCOLOR", (0, -1), (-1, -1), VERDE),
                ("BACKGROUND", (0, -1), (-1, -1), VERDE_TENUE),
                ("LINEABOVE", (0, -1), (-1, -1), 1, VERDE),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return tabla


def generar_pdf(cotizacion: Cotizacion, empresa: Empresa, etiquetas: dict[str, str] | None = None) -> bytes:
    """`etiquetas`: nombre legible de cada atributo ({"tipo_de_cliente": "Tipo de cliente"})."""
    buffer = BytesIO()
    generado = datetime.now().strftime("%d/%m/%Y %H:%M")

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(doc.leftMargin, 10 * mm, f"Documento generado con Cotiza+ el {generado}")
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 10 * mm, f"Página {doc.page}")
        canvas.restoreState()

    documento = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=f"Cotización N° {cotizacion.numero}",
        author=empresa.nombre,
        creator="Cotiza+",
    )
    notas = ["Valores en pesos chilenos (CLP)."]
    if cotizacion.fecha_vencimiento:
        notas.append(f"Esta cotización es válida hasta el {_fecha(cotizacion.fecha_vencimiento)}.")

    contenido = [
        _encabezado(cotizacion, empresa),
        Spacer(1, 8),
        _datos(cotizacion, etiquetas or {}),
        Paragraph("Detalle", ESTILOS["seccion"]),
        _items(cotizacion),
        Spacer(1, 8),
        KeepTogether([_totales(cotizacion), Spacer(1, 10), _p(" ".join(notas), "suave")]),
    ]
    documento.build(contenido, onFirstPage=pie, onLaterPages=pie)
    return buffer.getvalue()
