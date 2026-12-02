/**
 * Creación de cotizaciones y PDF en modo simulado. Replica las reglas del backend
 * (app/services/cotizacion_manual.py): IVA 19 %, subtotal por ítem redondeado y
 * reutilización del cliente por RUT o por nombre.
 */
import { ApiError } from "../errors";
import type { CotizacionDetalle, CotizacionNueva } from "../types";
import { clientes, cotizaciones } from "./datos";

const CATEGORIAS: [RegExp, string, boolean][] = [
  [/desinstal|retiro/i, "Desinstalación", true],
  [/instalaci/i, "Instalación", true],
  [/traslado|flete|despacho/i, "Traslado", true],
  [/corredera/i, "Corredera", false],
  [/proyectante/i, "Proyectante", false],
  [/puerta/i, "Puerta", false],
  [/shower/i, "Shower door", false],
  [/baranda/i, "Baranda", false],
  [/mampara/i, "Mampara", false],
  [/vidrio|cristal|termopanel/i, "Vidrio", false],
  [/ventana/i, "Ventana", false],
];

const pad = (n: number) => String(n).padStart(4, "0");

/** {"Tipo de cliente": "Empresa"} -> {tipo_de_cliente: "Empresa"}: misma clave que el backend (sin tildes, con guiones bajos). */
export const claveDe = (etiqueta: string) =>
  etiqueta
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);

function atributosDe(atributos: Record<string, string>): Record<string, string> {
  const resultado: Record<string, string> = {};
  for (const [etiqueta, valor] of Object.entries(atributos)) {
    const clave = claveDe(etiqueta);
    if (clave && valor.trim() && !(clave in resultado)) resultado[clave] = valor.trim();
  }
  return resultado;
}

export function siguienteNumero(): string {
  const anio = new Date().getFullYear();
  const prefijo = `COT-${anio}-`;
  const maximo = Math.max(0, ...cotizaciones.filter((c) => c.numero.startsWith(prefijo)).map((c) => Number(c.numero.slice(prefijo.length)) || 0));
  return `${prefijo}${pad(maximo + 1)}`;
}

export function crearCotizacion(datos: CotizacionNueva): CotizacionDetalle {
  const numero = datos.numero?.trim() || siguienteNumero();
  if (cotizaciones.some((c) => c.numero === numero)) throw new ApiError(409, `Ya existe una cotización con el número ${numero}`);

  const items = datos.items.map((it, i) => {
    const [, categoria, es_servicio] = CATEGORIAS.find(([re]) => re.test(it.descripcion)) ?? [null, null, false];
    const ancho = it.ancho_m ?? null;
    const alto = it.alto_m ?? null;
    return {
      id: Date.now() + i,
      linea: i + 1,
      descripcion: it.descripcion.trim(),
      cantidad: it.cantidad,
      unidad: it.unidad ?? null,
      precio_unitario: it.precio_unitario,
      subtotal: Math.round(it.cantidad * it.precio_unitario),
      denominacion: it.denominacion?.toUpperCase() || null,
      ancho_m: ancho,
      alto_m: alto,
      m2: ancho && alto && !es_servicio ? Math.round(ancho * alto * it.cantidad * 100) / 100 : null,
      categoria,
      es_servicio,
    };
  });
  const bruto = items.reduce((s, it) => s + it.subtotal, 0);
  if (datos.descuento > bruto) throw new ApiError(422, "El descuento no puede ser mayor que el subtotal");
  const neto = bruto - datos.descuento;
  const iva = Math.round(neto * 0.19);

  const nombre = datos.cliente.nombre.trim();
  let cliente =
    (datos.cliente.rut && clientes.find((c) => c.rut === datos.cliente.rut)) ||
    clientes.find((c) => c.nombre.toLowerCase() === nombre.toLowerCase() && (!datos.cliente.rut || !c.rut));
  if (!cliente) {
    cliente = { id: Math.max(...clientes.map((c) => c.id)) + 1, nombre, rut: datos.cliente.rut || null };
    clientes.push(cliente);
  }

  const creada: CotizacionDetalle = {
    id: Math.max(...cotizaciones.map((c) => c.id)) + 1,
    numero,
    fecha: datos.fecha,
    cliente: { ...cliente },
    cantidad_items: items.length,
    monto_neto: neto,
    iva,
    total: neto + iva,
    descuento: datos.descuento,
    subtotal_bruto: bruto,
    items,
    documento: { nombre_archivo: "Creada en Cotiza+", url_drive: null },
    origen: "creada",
    atributos: atributosDe(datos.atributos),
    proyecto: datos.proyecto || null,
    direccion: datos.direccion || null,
    fecha_vencimiento: datos.fecha_vencimiento || null,
    cliente_telefono: datos.cliente.telefono || null,
    cliente_email: datos.cliente.email || null,
  };
  cotizaciones.push(creada);
  return structuredClone(creada);
}

/** PDF mínimo de una página (en modo simulado no hay servidor que lo genere). */
export function pdfSimulado(c: CotizacionDetalle): Blob {
  const latin = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[()\\]/g, "");
  const lineas = [
    `Cotizacion N ${c.numero}`,
    `Cliente: ${c.cliente.nombre}`,
    `Fecha de emision: ${c.fecha}`,
    ...c.items.map((it) => `${it.linea}. ${it.descripcion} - ${it.cantidad} x $${it.precio_unitario} = $${it.subtotal}`),
    `Neto $${c.monto_neto}   IVA $${c.iva}   Total $${c.total}`,
    "(PDF de ejemplo generado en modo simulado)",
  ].map(latin);
  const texto = ["BT /F1 11 Tf 50 740 Td 15 TL", ...lineas.map((l) => `(${l}) '`), "ET"].join("\n");
  const objetos = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${texto.length} >>\nstream\n${texto}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objetos.forEach((o, i) => {
    offsets.push(pdf.length);
    pdf += `${i + 1} 0 obj\n${o}\nendobj\n`;
  });
  const xref = pdf.length;
  pdf += `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  pdf += `trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return new Blob([pdf], { type: "application/pdf" });
}
