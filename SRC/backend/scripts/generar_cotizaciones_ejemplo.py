"""Genera cotizaciones ficticias en PDF de dos rubros (salud y tecnología) para probar Cotiza+.

Datos inventados: empresas, personas y RUT ficticios (con dígito verificador válido).
Uso (desde SRC/backend, con el venv activo): python scripts/generar_cotizaciones_ejemplo.py <carpeta_salida>
Los zip ya generados están en SRC/docs/datos-ejemplo/.
"""
from __future__ import annotations

import random
import zlib
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

ANCHO, ALTO = LETTER


def dv(cuerpo: int) -> str:
    suma, factor = 0, 2
    for d in reversed(str(cuerpo)):
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1
    r = 11 - suma % 11
    return "0" if r == 11 else "K" if r == 10 else str(r)


def rut(cuerpo: int) -> str:
    return f"{cuerpo:,}".replace(",", ".") + "-" + dv(cuerpo)


def pesos(n: int) -> str:
    return "$ " + f"{n:,}".replace(",", ".")


def fecha_txt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


NOMBRES = ["Camila", "Matías", "Valentina", "Benjamín", "Javiera", "Tomás", "Catalina", "Vicente", "Fernanda", "Joaquín",
           "Constanza", "Diego", "Antonia", "Felipe", "Isidora", "Sebastián", "Francisca", "Nicolás", "Martina", "Cristóbal",
           "Daniela", "Ignacio", "Paula", "Rodrigo", "Carolina", "Andrés", "Macarena", "Gonzalo", "Bárbara", "Patricio"]
APELLIDOS = ["González", "Muñoz", "Rojas", "Díaz", "Pérez", "Soto", "Contreras", "Silva", "Martínez", "Sepúlveda",
             "Morales", "Rodríguez", "López", "Fuentes", "Hernández", "Torres", "Araya", "Flores", "Espinoza", "Valenzuela",
             "Castillo", "Tapia", "Reyes", "Gutiérrez", "Castro", "Pizarro", "Álvarez", "Vásquez", "Sánchez", "Carrasco"]


def persona(r: random.Random) -> str:
    return f"{r.choice(NOMBRES)} {r.choice(APELLIDOS)} {r.choice(APELLIDOS)}"


@dataclass
class Item:
    descripcion: str
    cantidad: int
    precio: int

    @property
    def total(self) -> int:
        return self.cantidad * self.precio


@dataclass
class Cotizacion:
    numero: str
    fecha: date
    cliente: str
    cliente_rut: str | None
    atributos: list[tuple[str, str]]
    items: list[Item]
    descuento: int = 0
    proyecto: str | None = None
    formato: str = "A"
    notas: list[str] = field(default_factory=list)

    @property
    def bruto(self) -> int:
        return sum(i.total for i in self.items)

    @property
    def neto(self) -> int:
        return self.bruto - self.descuento

    @property
    def iva(self) -> int:
        return round(self.neto * 0.19)


@dataclass
class Empresa:
    nombre: str
    rut: str
    direccion: str
    telefono: str
    color: str
    prefijo: str
    etiqueta_cliente_formato_c: str  # etiqueta que las reglas no reconocen (activa la IA)


# --------------------------------------------------------------------------- dibujo del PDF


def dibujar(c: canvas.Canvas, e: Empresa, q: Cotizacion) -> None:
    color = HexColor(e.color)
    y = ALTO - 50
    c.setFillColor(color)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, e.nombre)
    c.setFillColor(HexColor("#333333"))
    c.setFont("Helvetica", 9)
    c.drawString(50, y - 14, f"RUT {e.rut}   ·   {e.direccion}   ·   {e.telefono}")
    c.setFont("Helvetica-Bold", 13)
    titulo = f"PRESUPUESTO {q.numero}" if q.formato == "C" else f"COTIZACIÓN N° {q.numero}"
    c.drawRightString(ANCHO - 50, y, titulo)
    c.setFont("Helvetica", 9)
    c.drawRightString(ANCHO - 50, y - 14, f"Fecha de emisión: {fecha_txt(q.fecha)}")
    c.setStrokeColor(color)
    c.setLineWidth(1.2)
    c.line(50, y - 24, ANCHO - 50, y - 24)

    y -= 46
    c.setFont("Helvetica", 9.5)
    if q.formato == "A":
        # Una etiqueta por línea.
        c.drawString(50, y, f"Cliente: {q.cliente}")
        y -= 14
        if q.cliente_rut:
            c.drawString(50, y, f"RUT: {q.cliente_rut}")
            y -= 14
        if q.proyecto:
            c.drawString(50, y, f"Proyecto: {q.proyecto}")
            y -= 14
        for etiqueta, valor in q.atributos:
            c.drawString(50, y, f"{etiqueta}: {valor}")
            y -= 14
    elif q.formato == "B":
        # Etiquetas en mayúsculas, de a dos por línea.
        c.drawString(50, y, f"CLIENTE: {q.cliente}")
        y -= 14
        if q.cliente_rut:
            c.drawString(50, y, f"RUT: {q.cliente_rut}")
            y -= 14
        pares = list(q.atributos)
        for i in range(0, len(pares), 2):
            c.drawString(50, y, f"{pares[i][0].upper()}: {pares[i][1]}")
            if i + 1 < len(pares):
                c.drawString(320, y, f"{pares[i + 1][0].upper()}: {pares[i + 1][1]}")
            y -= 14
    else:
        # Formato C: sin la etiqueta "Cliente" y con los datos en una frase (las reglas no lo leen; actúa la IA).
        c.drawString(50, y, f"{e.etiqueta_cliente_formato_c}: {q.cliente}")
        y -= 14
        resumen = ", ".join(f"{e_.lower()} {v}" for e_, v in q.atributos)
        c.drawString(50, y, f"Detalle de la solicitud: {resumen}"[:120])
        y -= 14

    y -= 10
    c.setFillColor(color)
    c.rect(50, y - 4, ANCHO - 100, 16, stroke=0, fill=1)
    c.setFillColor(HexColor("#FFFFFF"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(56, y, "Cant.")
    c.drawString(100, y, "Descripción")
    c.drawRightString(ANCHO - 140, y, "Precio unitario")
    c.drawRightString(ANCHO - 56, y, "Total")
    c.setFillColor(HexColor("#222222"))
    c.setFont("Helvetica", 9)
    y -= 18
    for it in q.items:
        c.drawString(56, y, str(it.cantidad))
        c.drawString(100, y, it.descripcion[:62])
        c.drawRightString(ANCHO - 140, y, pesos(it.precio))
        c.drawRightString(ANCHO - 56, y, pesos(it.total))
        y -= 15

    y -= 10
    c.setFont("Helvetica", 9.5)
    filas = []
    if q.descuento:
        filas += [("Subtotal", q.bruto), ("Descuento", q.descuento)]
    filas += [("Neto", q.neto), ("IVA (19%)", q.iva), ("Total", q.neto + q.iva)]
    for etiqueta, monto in filas:
        if etiqueta == "Total":
            c.setFont("Helvetica-Bold", 11)
        c.drawRightString(ANCHO - 140, y, etiqueta)
        c.drawRightString(ANCHO - 56, y, pesos(monto) if etiqueta != "Descuento" else "- " + pesos(monto))
        y -= 15

    y -= 16
    c.setFont("Helvetica", 8.5)
    c.setFillColor(HexColor("#555555"))
    for nota in ["Validez de la cotización: 15 días.", *q.notas]:
        c.drawString(50, y, nota)
        y -= 12


def guardar(ruta: Path, e: Empresa, q: Cotizacion) -> None:
    c = canvas.Canvas(str(ruta), pagesize=LETTER)
    c.setTitle(f"Cotización {q.numero}")
    c.setAuthor(e.nombre)
    dibujar(c, e, q)
    c.showPage()
    c.save()


# --------------------------------------------------------------------------- volumen por mes


def fechas(r: random.Random, total: int, estacionalidad: list[float]) -> list[date]:
    """`total` fechas entre ene-2024 y nov-2026, con crecimiento anual y estacionalidad mensual."""
    meses = [(a, m) for a in (2024, 2025, 2026) for m in range(1, 13) if not (a == 2026 and m > 11)]
    pesos_mes = [estacionalidad[m - 1] * (1 + 0.25 * (a - 2024)) for a, m in meses]
    elegidos = r.choices(meses, weights=pesos_mes, k=total)
    resultado = []
    for a, m in elegidos:
        ultimo = (date(a + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
        resultado.append(date(a, m, r.randint(1, ultimo)))
    return sorted(resultado)


# --------------------------------------------------------------------------- salud

SALUD = Empresa(
    nombre="Centro Médico Los Aromos SpA",
    rut=rut(77_412_905),
    direccion="Av. Los Aromos 1450, Providencia",
    telefono="+56 2 2345 6700",
    color="#1f6f8b",
    prefijo="CM",
    etiqueta_cliente_formato_c="Paciente",
)

PRESTACIONES = {
    "Traumatología": [("Consulta traumatología", 45_000), ("Radiografía de rodilla (2 proyecciones)", 38_000),
                      ("Resonancia magnética de rodilla", 290_000), ("Artroscopía de rodilla (pabellón)", 1_850_000),
                      ("Honorarios médicos cirujano", 950_000), ("Sesión de kinesiología", 28_000), ("Infiltración articular", 120_000)],
    "Cardiología": [("Consulta cardiología", 52_000), ("Electrocardiograma de reposo", 25_000), ("Ecocardiograma doppler color", 135_000),
                    ("Holter de ritmo 24 horas", 85_000), ("Test de esfuerzo", 110_000), ("Monitoreo de presión arterial 24 horas", 70_000)],
    "Ginecología": [("Consulta ginecología", 48_000), ("Ecografía transvaginal", 55_000), ("Papanicolau", 18_000),
                    ("Mamografía bilateral", 65_000), ("Control de embarazo con ecografía", 60_000)],
    "Pediatría": [("Consulta pediatría", 42_000), ("Control niño sano", 38_000), ("Vacuna influenza", 15_000),
                  ("Nebulización", 12_000), ("Hemograma completo", 14_000)],
    "Oftalmología": [("Consulta oftalmología", 50_000), ("Fondo de ojo", 30_000), ("Cirugía de cataratas (por ojo)", 1_450_000),
                     ("Lente intraocular", 380_000), ("Tomografía de coherencia óptica", 95_000)],
    "Dermatología": [("Consulta dermatología", 47_000), ("Biopsia de piel", 85_000), ("Crioterapia (por sesión)", 40_000),
                     ("Extirpación de lesión cutánea", 210_000)],
    "Laboratorio": [("Perfil bioquímico", 22_000), ("Perfil lipídico", 16_000), ("Hemograma completo", 14_000),
                    ("Hemoglobina glicosilada", 18_000), ("Perfil tiroideo", 32_000), ("Orina completa", 8_000)],
    "Medicina ocupacional": [("Examen preocupacional básico", 45_000), ("Examen de altura física", 68_000),
                             ("Audiometría", 25_000), ("Espirometría", 35_000), ("Evaluación psicosensométrica", 40_000)],
}
SEDES = ["Providencia", "Ñuñoa", "Maipú", "La Florida"]
EJECUTIVAS_SALUD = ["Marcela Vidal R.", "Paulina Ortiz M.", "Jorge Salinas T.", "Claudia Bravo S."]
EMPRESAS_CLIENTES = ["Constructora Cordillera Sur Ltda.", "Transportes Del Valle SpA", "Comercial Los Andes SpA",
                     "Minera Pampa Norte S.A.", "Agrícola San Clemente Ltda.", "Logística Austral SpA",
                     "Servicios Integrales Maule Ltda.", "Inmobiliaria Altos del Mar SpA"]


def cotizacion_salud(r: random.Random, numero: int, f: date) -> Cotizacion:
    tipo = r.choices(["Particular", "Empresa", "Convenio"], weights=[68, 20, 12])[0]
    if tipo == "Empresa":
        especialidad = "Medicina ocupacional"
        cliente, cliente_rut = r.choice(EMPRESAS_CLIENTES), rut(r.randint(76_000_000, 78_999_999))
    else:
        especialidad = r.choices(list(PRESTACIONES)[:-1], weights=[22, 14, 14, 12, 10, 8, 20])[0]
        cliente, cliente_rut = persona(r), rut(r.randint(6_000_000, 24_999_999))
    catalogo = PRESTACIONES[especialidad]
    items = []
    for descripcion, precio in r.sample(catalogo, k=r.randint(1, min(4, len(catalogo)))):
        cantidad = r.randint(5, 60) if tipo == "Empresa" else (r.randint(4, 10) if "kinesiología" in descripcion.lower() else 1)
        items.append(Item(descripcion, cantidad, int(precio * r.uniform(0.95, 1.1) // 100 * 100)))
    atributos = [("Tipo de cliente", tipo), ("Especialidad", especialidad), ("Sede", r.choice(SEDES))]
    if tipo != "Empresa":
        atributos.append(("Previsión", r.choices(["Fonasa", "Isapre", "Particular"], weights=[55, 35, 10])[0]))
    hospitalizada = any(p in i.descripcion.lower() for i in items for p in ("pabellón", "cirugía", "artroscopía"))
    atributos.append(("Tipo de atención", "Hospitalizada" if hospitalizada else r.choices(["Ambulatoria", "Urgencia"], weights=[90, 10])[0]))
    atributos.append(("Ejecutiva", r.choice(EJECUTIVAS_SALUD)))
    atributos.append(("Forma de pago", r.choice(["Transferencia", "Tarjeta de crédito", "Contado", "Bono Fonasa" if tipo == "Particular" else "30 días"])))
    q = Cotizacion(f"{SALUD.prefijo}-{numero}", f, cliente, cliente_rut, atributos, items)
    if r.random() < 0.15:
        q.descuento = round(q.bruto * r.choice([0.05, 0.1]) / 100) * 100
    q.notas.append("Valores sujetos a evaluación médica. Prestaciones con reembolso según plan de salud.")
    return q


# --------------------------------------------------------------------------- tecnología

TECNO = Empresa(
    nombre="Nexo Digital Soluciones SpA",
    rut=rut(76_985_214),
    direccion="Av. Apoquindo 4820 of. 1203, Las Condes",
    telefono="+56 2 2987 4400",
    color="#5b3fa8",
    prefijo="NX",
    etiqueta_cliente_formato_c="Solicitado por",
)

SERVICIOS = {
    "Desarrollo de software": [("Desarrollo módulo de reportes (horas)", 38_000, (40, 160)), ("Integración API con ERP (horas)", 42_000, (30, 120)),
                               ("Diseño UX/UI (horas)", 35_000, (20, 80)), ("Aplicación móvil Android e iOS (horas)", 40_000, (120, 400)),
                               ("Pruebas y aseguramiento de calidad (horas)", 30_000, (20, 80))],
    "Soporte TI": [("Soporte técnico mensual hasta 20 usuarios", 650_000, (1, 12)), ("Mesa de ayuda remota (mensual)", 420_000, (1, 12)),
                   ("Visita técnica en terreno", 65_000, (1, 10)), ("Mantención preventiva de equipos", 28_000, (5, 60))],
    "Infraestructura": [("Switch administrable 24 puertos", 420_000, (1, 6)), ("Access point WiFi 6", 185_000, (2, 20)),
                        ("Firewall perimetral", 1_650_000, (1, 2)), ("Cableado estructurado (punto de red)", 48_000, (10, 120)),
                        ("Instalación y configuración de red", 380_000, (1, 3)), ("Servidor rack 2U", 4_900_000, (1, 2))],
    "Licenciamiento": [("Licencia Microsoft 365 Business Standard (anual)", 142_000, (5, 150)), ("Licencia antivirus corporativo (anual)", 32_000, (10, 200)),
                       ("Licencia Windows Server Standard", 980_000, (1, 4)), ("Licencia Adobe Creative Cloud (anual)", 690_000, (1, 15))],
    "Ciberseguridad": [("Auditoría de ciberseguridad", 3_200_000, (1, 1)), ("Test de penetración externo", 2_400_000, (1, 2)),
                       ("Capacitación en ciberseguridad (por persona)", 45_000, (10, 120)), ("Monitoreo SOC mensual", 1_100_000, (1, 12))],
    "Venta de equipos": [("Notebook 14 pulgadas Core i5 16GB", 690_000, (2, 40)), ("Monitor 27 pulgadas QHD", 245_000, (2, 40)),
                         ("Impresora multifuncional láser", 390_000, (1, 6)), ("Docking station USB-C", 120_000, (2, 30)),
                         ("Notebook 14 pulgadas Core i7 32GB", 1_090_000, (1, 15))],
}
INDUSTRIAS = ["Retail", "Minería", "Educación", "Salud", "Gobierno", "Financiero", "Logística", "Construcción"]
EJECUTIVOS_TECNO = ["Rodrigo Lagos P.", "Valeria Cifuentes A.", "Martín Olave G.", "Daniela Rivas C."]
CLIENTES_TECNO = ["Retail Central SpA", "Colegio San Esteban", "Minera Altiplano S.A.", "Clínica Bellavista SpA",
                  "Municipalidad de Puerto Claro", "Financiera Horizonte S.A.", "Distribuidora Pacífico Ltda.",
                  "Constructora Roca Firme SpA", "Universidad del Litoral", "Transportes Andinos Ltda.",
                  "Laboratorio Biomédica SpA", "Corredora Capital Sur S.A.", "Viña Valle Escondido Ltda.",
                  "Logística Express Chile SpA", "Fundación Aprender Más", "Agroindustrial El Roble S.A."]
COMUNAS_TECNO = ["Las Condes", "Santiago", "Providencia", "Vitacura", "Huechuraba", "Quilicura", "Viña del Mar", "Concepción"]


def cotizacion_tecno(r: random.Random, numero: int, f: date, industria_de: dict[str, str]) -> Cotizacion:
    servicio = r.choices(list(SERVICIOS), weights=[20, 18, 18, 16, 10, 18])[0]
    cliente = r.choice(CLIENTES_TECNO)
    items = []
    for descripcion, precio, (lo, hi) in r.sample(SERVICIOS[servicio], k=r.randint(1, min(4, len(SERVICIOS[servicio])))):
        items.append(Item(descripcion, r.randint(lo, hi), int(precio * r.uniform(0.92, 1.08) // 1000 * 1000)))
    modalidad = {"Soporte TI": "Mensual", "Desarrollo de software": r.choice(["Proyecto cerrado", "Bolsa de horas"])}.get(servicio, "Proyecto cerrado")
    atributos = [
        ("Tipo de servicio", servicio),
        ("Industria", industria_de[cliente]),
        ("Modalidad", modalidad),
        ("Comuna", r.choice(COMUNAS_TECNO)),
        ("Ejecutivo comercial", r.choice(EJECUTIVOS_TECNO)),
        ("Forma de pago", r.choice(["30 días", "50% anticipo", "Contado", "60 días"])),
    ]
    q = Cotizacion(f"{TECNO.prefijo}-{numero}", f, cliente, rut(zlib.crc32(cliente.encode()) % 3_000_000 + 76_000_000), atributos, items)
    if r.random() < 0.2:
        q.descuento = round(q.bruto * r.choice([0.05, 0.08, 0.1]) / 1000) * 1000
    q.notas.append("Plazo de entrega: a convenir según disponibilidad. Garantía de 12 meses en equipos.")
    return q


# --------------------------------------------------------------------------- conjunto


def generar(salida: Path, nombre: str, e: Empresa, crear, estacionalidad: list[float], semilla: int, total: int = 200) -> list[Cotizacion]:
    r = random.Random(semilla)
    carpeta = salida / nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    cotizaciones = []
    for i, f in enumerate(fechas(r, total, estacionalidad)):
        q = crear(r, 1001 + i, f)
        q.formato = r.choices(["A", "B", "C"], weights=[62, 33, 5])[0]
        cotizaciones.append(q)
        guardar(carpeta / f"Cotizacion {q.numero}.pdf", e, q)

    # Casos para la Revisión con IA: copias exactas y versiones modificadas (mismo número).
    for q in r.sample(cotizaciones, 3):
        (carpeta / f"Cotizacion {q.numero} (copia).pdf").write_bytes((carpeta / f"Cotizacion {q.numero}.pdf").read_bytes())
    for q in r.sample([x for x in cotizaciones if x.formato != "C"], 3):
        mod = Cotizacion(q.numero, q.fecha + timedelta(days=r.randint(2, 10)), q.cliente, q.cliente_rut, q.atributos,
                         [Item(i.descripcion, max(1, i.cantidad + r.choice([-1, 1, 2])), i.precio) for i in q.items], 0, q.proyecto, q.formato)
        guardar(carpeta / f"Cotizacion {q.numero} MOD.pdf", e, mod)
    return cotizaciones


if __name__ == "__main__":
    salida = Path(sys.argv[1])
    # Salud: más consultas en invierno (enfermedades respiratorias). Tecnología: cierre de presupuestos a fin de año.
    generar(salida, "salud", SALUD, cotizacion_salud, [0.8, 0.7, 1.0, 1.1, 1.3, 1.5, 1.5, 1.3, 1.0, 0.9, 0.9, 0.8], semilla=2026)
    r_ind = random.Random(7)
    industria_de = {c: r_ind.choice(INDUSTRIAS) for c in CLIENTES_TECNO}
    generar(salida, "tecnologia", TECNO, lambda r, n, f: cotizacion_tecno(r, n, f, industria_de),
            [0.6, 0.6, 1.0, 1.0, 1.0, 0.9, 0.8, 0.9, 1.0, 1.2, 1.5, 1.6], semilla=2027)
    print("ok", SALUD.rut, TECNO.rut)
