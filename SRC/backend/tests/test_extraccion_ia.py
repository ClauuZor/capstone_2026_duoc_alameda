"""Respaldo con IA: conversión y validación de la respuesta, y cuándo se usa. No llama a la API real."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.config import settings
from app.services import extraccion_ia, ingesta
from app.services.extraccion import ExtraccionError
from app.services.extraccion_ia import CotizacionIA, a_datos
from tests.pdf_simple import generar_pdf
from tests.test_extraccion import LINEAS_COTIZACION


def respuesta(**cambios) -> CotizacionIA:
    base = dict(
        es_cotizacion=True,
        numero="N° 04963-2024",
        fecha="2024-06-10",
        fecha_vencimiento="2024-06-25",
        cliente_nombre="Ana Soto",
        cliente_rut="12.345.678-5",
        cliente_telefono="912345678",
        cliente_email="ANA@CORREO.CL",
        direccion=None,
        proyecto="PVC, NOGAL, TERMOPANEL",
        atributos=[
            {"campo": "TIPO", "valor": "particular"},
            {"campo": "Comuna", "valor": "ÑUÑOA, R.M."},
            {"campo": "Ejecutivo", "valor": "Luis Soto Rojas"},
            {"campo": "Forma de pago", "valor": "Contado"},
            {"campo": "Teléfono", "valor": "912345678"},  # no es un atributo: se descarta
        ],
        monto_neto=500000,
        iva=95000,
        total=595000,
        descuento=0,
        items=[
            {"cantidad": 2, "descripcion": "V01 Corredera 2H 150 x 120", "unidad": None, "precio_unitario": 200000, "subtotal": 400000},
            {"cantidad": 1, "descripcion": "Traslado + Instalación", "unidad": None, "precio_unitario": 100000, "subtotal": 100000},
            {"cantidad": 1, "descripcion": "Desinstalación", "unidad": None, "precio_unitario": 0, "subtotal": 0},
        ],
    )
    base.update(cambios)
    return CotizacionIA.model_validate(base)


def test_convierte_y_normaliza_como_las_reglas():
    d = a_datos(respuesta())
    assert (d.metodo, d.numero, d.fecha, d.cliente_rut) == ("ia", "04963-2024", date(2024, 6, 10), "12.345.678-5")
    assert d.fecha_vencimiento == date(2024, 6, 25)
    assert (d.monto_neto, d.iva, d.total) == (500000, 95000, 595000)
    assert d.cliente_email == "ana@correo.cl"
    # Mismos formatos que las reglas: alias unificados (TIPO, Ejecutivo), comuna limpia, vendedor con inicial,
    # y material, color y vidrio deducidos del proyecto.
    assert d.atributos == {
        "Tipo de cliente": "Particular",
        "Comuna": "Ñuñoa",
        "Vendedor": "Luis Soto R.",
        "Forma de pago": "Contado",
        "Material": "PVC",
        "Vidrio": "Termopanel",
        "Color": "Nogal",
    }
    v01, traslado = d.items  # la fila sin precio se descarta
    assert (v01.denominacion, v01.categoria, v01.m2) == ("V01", "Corredera", Decimal("3.60"))
    assert (traslado.categoria, traslado.es_servicio) == ("Instalación", True)


def test_rechaza_montos_que_no_cuadran():
    with pytest.raises(ExtraccionError, match="no cuadran"):
        a_datos(respuesta(total=700000))


def test_rechaza_si_faltan_datos_obligatorios():
    with pytest.raises(ExtraccionError, match="número, cliente"):
        a_datos(respuesta(numero=None, cliente_nombre=" ", cliente_email="", cliente_telefono=""))


def test_sin_nombre_usa_el_contacto_real_del_pdf():
    assert a_datos(respuesta(cliente_nombre="", cliente_email="Cliente@Correo.cl")).cliente_nombre == "Sin nombre (cliente@correo.cl)"
    assert a_datos(respuesta(cliente_nombre="", cliente_email="", cliente_telefono="+56 9 1234 5678")).cliente_nombre == "Sin nombre (+56 9 1234 5678)"


def test_sin_numero_en_el_pdf_usa_el_del_nombre_del_archivo():
    assert a_datos(respuesta(numero=""), nombre_archivo="COTIZACION 07511.pdf").numero == "07511"
    assert a_datos(respuesta(numero=""), nombre_archivo="COTIZACION 04399-2024MOD.pdf").numero == "04399-2024"
    with pytest.raises(ExtraccionError, match="número"):
        a_datos(respuesta(numero=""), nombre_archivo="documento.pdf")


def test_textos_vacios_cuentan_como_faltantes():
    d = a_datos(respuesta(fecha_vencimiento="", cliente_rut="", proyecto="", atributos=[{"campo": "Comuna", "valor": ""}]))
    assert (d.fecha_vencimiento, d.cliente_rut, d.proyecto) == (None, None, None)
    assert "Comuna" not in d.atributos


def test_otro_rubro_usa_los_campos_que_informa_la_ia():
    d = a_datos(
        respuesta(
            proyecto="Habilitación oficina",
            items=[{"cantidad": 3, "descripcion": "Silla ergonómica malla", "unidad": "un", "precio_unitario": 100000, "subtotal": 300000},
                   {"cantidad": 1, "descripcion": "Escritorio en L", "unidad": "un", "precio_unitario": 200000, "subtotal": 200000}],
            atributos=[{"campo": "Línea", "valor": "Ejecutiva"}, {"campo": "Terminación", "valor": "Negro"}],
        )
    )
    # Sin reglas del rubro vidrios que apliquen, solo quedan los campos del documento.
    assert d.atributos == {"Línea": "Ejecutiva", "Terminación": "Negro"}
    assert [i.categoria for i in d.items] == ["Silla", "Escritorio"]


def test_rechaza_documentos_que_no_son_cotizaciones():
    with pytest.raises(ExtraccionError, match="no es una cotización"):
        a_datos(respuesta(es_cotizacion=False))


def test_no_usa_el_rut_de_la_empresa_emisora():
    assert a_datos(respuesta(cliente_rut="76.111.111-6"), rut_empresa="76111111-6").cliente_rut is None


@pytest.fixture
def ia_simulada(monkeypatch):
    """Reemplaza la llamada a la API y cuenta cuántas veces se usa."""
    llamadas = []

    def falsa(contenido, campos_conocidos=None):
        llamadas.append(len(contenido))
        return respuesta()

    monkeypatch.setattr(settings, "anthropic_api_key", "clave-de-prueba")
    monkeypatch.setattr(settings, "ia_habilitada", True)
    monkeypatch.setattr(extraccion_ia, "consultar_modelo", falsa)
    return llamadas


def test_la_ia_no_se_usa_si_las_reglas_funcionan(ia_simulada):
    analisis = ingesta.analizar_pdf(generar_pdf(LINEAS_COTIZACION), None)
    assert analisis.datos.metodo == "reglas"
    assert ia_simulada == []


def test_la_ia_se_usa_cuando_las_reglas_fallan(ia_simulada):
    analisis = ingesta.analizar_pdf(generar_pdf(["Documento sin el formato habitual"]), None)
    assert analisis.error is None
    assert analisis.datos.metodo == "ia"
    assert len(ia_simulada) == 1


def test_sin_clave_queda_el_error_de_las_reglas(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    analisis = ingesta.analizar_pdf(generar_pdf(["Documento sin el formato habitual"]), None)
    assert analisis.datos is None
    assert "No se encontraron" in analisis.error
