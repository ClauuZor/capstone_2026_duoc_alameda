"""PDF generado por Cotiza+ y validación del formulario de creación (sin base de datos)."""
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models.cliente import Cliente
from app.models.cotizacion import Cotizacion
from app.models.empresa import Empresa
from app.models.item_cotizacion import ItemCotizacion
from app.schemas.cotizacion import CotizacionNueva
from app.services.extraccion import extraer_cotizacion, extraer_texto_pdf
from app.services.pdf_cotizacion import generar_pdf

RUT_EMPRESA = "76.543.210-3"


def _cotizacion(**cambios) -> Cotizacion:
    items = [
        ItemCotizacion(
            linea=1, descripcion="Corredera 2H PVC <blanco> & termopanel", cantidad=Decimal("2"), precio_unitario=Decimal("150000"),
            total=Decimal("300000"), denominacion="V01", ancho_m=Decimal("1.5"), alto_m=Decimal("1.2"), m2=Decimal("3.6"),
        ),
        ItemCotizacion(linea=2, descripcion="Instalación", cantidad=Decimal("1"), precio_unitario=Decimal("50000"), total=Decimal("50000")),
    ]
    datos = dict(
        numero="9521", fecha=date(2026, 11, 22), fecha_vencimiento=date(2026, 12, 7),
        subtotal=Decimal("340000"), descuento=Decimal("10000"), iva=Decimal("64600"), total=Decimal("404600"),
        proyecto="Cambio de ventanas living",
        atributos={"comuna": "Ñuñoa", "material": "PVC", "vidrio": "Termopanel", "vendedor": "Ana Pérez", "tipo_de_cliente": "Particular"},
        cliente=Cliente(nombre="María José Muñoz", rut="12.345.678-5", telefono="+56 9 1234 5678"),
        items=items,
    )
    datos.update(cambios)
    return Cotizacion(**datos)


def test_pdf_generado_se_vuelve_a_leer_con_las_reglas():
    """Si el PDF se sube a Drive, la sincronización lo lee con los mismos datos."""
    contenido = generar_pdf(_cotizacion(), Empresa(nombre="Vidrios Demo", rut=RUT_EMPRESA), {"tipo_de_cliente": "Tipo de cliente"})
    assert contenido.startswith(b"%PDF")
    texto = extraer_texto_pdf(contenido)
    assert "Tipo de cliente:" in texto and "Material:" in texto  # atributos con su nombre legible

    datos = extraer_cotizacion(extraer_texto_pdf(contenido), RUT_EMPRESA)
    assert datos.numero == "9521"
    assert datos.fecha == date(2026, 11, 22)
    assert datos.cliente_nombre == "María José Muñoz"
    assert datos.cliente_rut == "12.345.678-5"
    assert (datos.monto_neto, datos.iva, datos.total) == (340000, 64600, 404600)


def test_pdf_escapa_el_texto_del_usuario_y_soporta_datos_minimos():
    # Sin proyecto, vencimiento, descuento ni atributos; texto con "<" y "&" no rompe el PDF.
    cotizacion = _cotizacion(
        proyecto=None, fecha_vencimiento=None, descuento=Decimal("0"), atributos={},
        cliente=Cliente(nombre="Cliente <sin> RUT & cía"),
    )
    texto = extraer_texto_pdf(generar_pdf(cotizacion, Empresa(nombre="Empresa & Hijos")))
    assert "Cliente <sin> RUT & cía" in texto
    assert "Corredera 2H PVC <blanco> & termopanel" in texto


def _nueva(**cambios) -> dict:
    datos = {
        "fecha": "2026-11-22",
        "cliente": {"nombre": "  Juan Pérez  ", "rut": "123456785"},
        "items": [{"descripcion": "Ventana", "cantidad": 1, "precio_unitario": 1000}],
    }
    datos.update(cambios)
    return datos


def test_formulario_normaliza_rut_y_textos():
    nueva = CotizacionNueva.model_validate(_nueva())
    assert nueva.cliente.rut == "12.345.678-5"
    assert nueva.cliente.nombre == "Juan Pérez"


@pytest.mark.parametrize(
    "cambios",
    [
        {"cliente": {"nombre": "Juan", "rut": "12.345.678-9"}},  # dígito verificador incorrecto
        {"items": []},
        {"items": [{"descripcion": "Ventana", "cantidad": 0, "precio_unitario": 1000}]},
        {"items": [{"descripcion": "Ventana", "cantidad": 1, "precio_unitario": -1}]},
        {"fecha_vencimiento": "2026-11-01"},  # antes de la emisión
        {"descuento": -5},
    ],
)
def test_formulario_rechaza_datos_invalidos(cambios):
    with pytest.raises(ValidationError):
        CotizacionNueva.model_validate(_nueva(**cambios))
