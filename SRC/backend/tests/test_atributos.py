"""Reglas del perfil de atributos: qué campos sirven para filtrar y en qué orden se muestran."""
from app.services.atributos import PerfilCampo, es_relevante, orden_informativo
from app.services.etiquetas import normalizar, pares_etiquetados, unir_atributos


def test_campos_relevantes_agrupan_y_aparecen_seguido():
    total = 1000
    assert es_relevante(900, 3, total)  # material: PVC, Aluminio, Solo vidrio
    assert es_relevante(800, 199, total)  # comunas: muchas, pero se repiten
    assert not es_relevante(900, 850, total)  # nombres de obra: casi uno por cotización
    assert not es_relevante(20, 3, total)  # aparece en muy pocas cotizaciones
    assert not es_relevante(900, 1, total)  # un solo valor no sirve para comparar


def _perfil(clave, n, distintos, principal, relevante=True):
    return PerfilCampo(clave, clave.capitalize(), n, distintos, relevante, [], principal)


def test_primero_los_campos_que_mas_dicen_de_lo_que_se_cotiza():
    perfiles = [
        _perfil("vendedor", 5125, 7, 0.97),  # un vendedor hace casi todas
        _perfil("comuna", 4526, 199, 0.08),  # cientos de valores
        _perfil("material", 4913, 3, 0.61),
        _perfil("vidrio", 4964, 5, 0.83),
        _perfil("notas", 300, 290, 0.01, relevante=False),
    ]
    assert [p.clave for p in sorted(perfiles, key=orden_informativo)] == ["vidrio", "material", "comuna", "vendedor", "notas"]


def test_alias_y_exclusiones():
    assert normalizar("EJECUTIVO") == ("vendedor", "Vendedor")
    assert normalizar("TIPO") == ("tipo_de_cliente", "Tipo de cliente")
    assert normalizar("FORMA DE PAGO") == ("forma_de_pago", "Forma de pago")
    for dato_propio in ("RUT", "Teléfono", "Fecha de emisión", "Total", "Proyecto", "N° Cuenta"):
        assert normalizar(dato_propio) is None


def test_etiquetas_genericas_del_encabezado():
    pares = pares_etiquetados(
        [
            "MODELO: Escritorio Nórdico      FORMA DE PAGO: 50% anticipo",
            "COMUNA: Ñuñoa TELÉFONO: 9 1234 5678",
            "Fecha: 12/03/2026   Hora: 10:30",
            "Observaciones: el cliente pide coordinar la entrega con bodega central antes del viernes en la tarde",
        ]
    )
    assert unir_atributos(pares) == {"Modelo": "Escritorio Nórdico", "Forma de pago": "50% anticipo", "Comuna": "Ñuñoa"}


def test_dos_columnas_en_la_misma_linea():
    """Casos reales de PDF con dos columnas: el texto sale con un solo espacio entre ellas."""
    pares = pares_etiquetados(
        [
            "TIPO DE CLIENTE: Particular ESPECIALIDAD: Laboratorio",
            "EJECUTIVA: Marcela Vidal R. FORMA DE PAGO: Tarjeta de crédito",  # la inicial es del vendedor
            "TIPO DE SERVICIO: Soporte TI INDUSTRIA: Minería",  # la sigla es del valor
            "Sede: Ñuñoa Tipo de atención: Ambulatoria",  # etiquetas en minúscula
        ]
    )
    assert unir_atributos(pares) == {
        "Tipo de cliente": "Particular",
        "Especialidad": "Laboratorio",
        "Vendedor": "Marcela Vidal R.",
        "Forma de pago": "Tarjeta de crédito",
        "Tipo de servicio": "Soporte TI",
        "Industria": "Minería",
        "Sede": "Ñuñoa",
        "Tipo de atención": "Ambulatoria",
    }


def test_tipo_de_servicio_no_es_tipo_de_cliente():
    from app.services.extraccion import extraer_cotizacion

    texto = """COTIZACIÓN N° NX-1001
Fecha de emisión: 19/01/2024
CLIENTE: Retail Central SpA
TIPO DE SERVICIO: Venta de equipos INDUSTRIA: Retail
Cant. Descripción Precio unitario Total
2 Monitor 27 pulgadas $ 245.000 $ 490.000
Neto $ 490.000
IVA (19%) $ 93.100
Total $ 583.100"""
    d = extraer_cotizacion(texto)
    assert "Tipo de cliente" not in d.atributos
    assert d.atributos["Tipo de servicio"] == "Venta de equipos"
