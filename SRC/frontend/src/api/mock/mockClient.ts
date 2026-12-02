/**
 * Cliente simulado (VITE_API_MODE=mock), para desarrollar sin backend.
 * Aplica las reglas del contrato que afectan a la interfaz: sesión obligatoria, expiración del token y 404.
 */
import { config } from "../../config";
import { getToken } from "../../auth/token";
import { ApiError, mensajeDeError, notificarNoAutorizado } from "../errors";
import type {
  AccionRevision,
  ApiClient,
  DocumentoIngesta,
  DocumentoRevision,
  EstadoDrive,
  Pagina,
  ProgresoIngesta,
  ProgresoRevision,
  ResumenRevision,
  TipoListadoRevision,
  VeredictoRevision,
} from "../types";
import * as consultas from "./consultas";
import * as creacion from "./creacion";
import { credencialesValidas, crearTokenMock, usuarioDelToken } from "./tokenMock";

export { crearTokenMock, DURACION_SESION_MS } from "./tokenMock";

const esperar = () => new Promise((r) => setTimeout(r, config.mockLatencyMs + Math.random() * (config.mockLatencyMs / 2)));

function exigirSesion() {
  const usuario = usuarioDelToken(getToken());
  if (!usuario) {
    notificarNoAutorizado();
    throw new ApiError(401, mensajeDeError(401, null));
  }
  return usuario;
}

/** Simula la latencia de red y exige sesión antes de responder. */
async function protegido<T>(fn: () => T): Promise<T> {
  await esperar();
  exigirSesion();
  return fn();
}

export const mockClient: ApiClient = {
  async login(email, password) {
    await esperar();
    const usuario = credencialesValidas(email, password);
    if (!usuario) throw new ApiError(401, "Correo o contraseña incorrectos.");
    return { access_token: crearTokenMock(usuario.email), token_type: "bearer" };
  },

  async me() {
    await esperar();
    const { password: _password, ...usuario } = exigirSesion();
    return usuario;
  },

  listarCotizaciones: (f) => protegido(() => consultas.listarCotizaciones(f)),

  obtenerCotizacion: (id) =>
    protegido(() => {
      const c = consultas.obtenerCotizacion(id);
      if (!c) throw new ApiError(404, "La cotización no existe o fue eliminada.");
      return c;
    }),

  crearCotizacion: (datos) => protegido(() => creacion.crearCotizacion(datos)),
  siguienteNumero: () => protegido(() => ({ numero: creacion.siguienteNumero() })),
  descargarPdf: (id, version) =>
    protegido(() => {
      const c = consultas.obtenerCotizacion(id);
      if (!c) throw new ApiError(404, "La cotización no existe o fue eliminada.");
      if (version === "original" && !c.documento.url_drive) throw new ApiError(404, "Esta cotización no tiene un PDF original en Google Drive");
      return { blob: creacion.pdfSimulado(c), nombre: `Cotizacion ${c.numero}.pdf` };
    }),

  listarClientes: () => protegido(consultas.listarClientes),
  aniosDisponibles: () => protegido(consultas.aniosDisponibles),
  metricasResumen: (f) => protegido(() => consultas.metricasResumen(f)),
  metricasPorPeriodo: (f) => protegido(() => consultas.metricasPorPeriodo(f)),
  metricasDistribucion: (f) => protegido(() => consultas.metricasDistribucion(f)),
  campos: () => protegido(consultas.campos),

  estadoDrive: () => protegido(() => ({ ...drive.estado })),
  // Sin Google real: la "autorización" vuelve directo a la sección con éxito (ruta interna).
  autorizarDrive: () =>
    protegido(() => {
      drive.estado = { ...drive.estado, conectado: true, fecha_conexion: new Date().toISOString(), cuenta_google: "demo@gmail.com" };
      return { authorization_url: "/drive?drive=conectado" };
    }),
  definirCarpetaDrive: (carpeta) =>
    protegido(() => {
      const id = carpeta.match(/\/folders\/([\w-]+)/)?.[1] ?? carpeta.trim();
      if (!/^[\w-]{10,200}$/.test(id)) throw new ApiError(422, "No es un ID ni un enlace válido de carpeta de Google Drive");
      drive.estado = { ...drive.estado, carpeta_id: id, carpeta_configurada: true };
      return { ...drive.estado };
    }),
  desconectarDrive: () =>
    protegido(() => {
      drive.estado = { ...drive.estado, conectado: false, fecha_conexion: null, cuenta_google: null };
    }),
  // El mock termina al instante: no hay PDF nuevos que procesar.
  sincronizarDrive: () =>
    protegido(() => {
      if (!drive.estado.conectado) throw new ApiError(409, "La empresa no ha conectado Google Drive");
      const ahora = new Date().toISOString();
      const n = drive.documentos.length;
      drive.progreso = { ...progresoInactivo, estado: "terminado", encontrados: n, omitidos: n, inicio: ahora, fin: ahora };
      return { ...drive.progreso };
    }),
  progresoSincronizacion: () => protegido(() => ({ ...drive.progreso })),
  cancelarSincronizacion: () =>
    protegido(() => {
      throw new ApiError(409, "No hay una sincronización en curso");
    }),
  resumenRevision: () => protegido(revisionMock.resumenRevision),
  listarRevision: (tipo, page, page_size, veredicto) => protegido(() => revisionMock.listarRevision(tipo, page, page_size, veredicto)),
  iniciarRevision: () => protegido(revisionMock.iniciarRevision),
  progresoRevision: () => protegido(() => ({ ...revision.progreso })),
  cancelarRevision: () =>
    protegido(() => {
      throw new ApiError(409, "No hay una revisión en curso");
    }),
  revisarDocumento: (id) => protegido(() => revisionMock.revisar(id)),
  aplicarAccionRevision: (id, accion) => protegido(() => revisionMock.aplicar(id, accion)),
  listarDocumentos: (f) =>
    protegido(() => {
      const lista = drive.documentos.filter((d) => !f.estado || d.estado === f.estado);
      const inicio = (f.page - 1) * f.page_size;
      return { items: lista.slice(inicio, inicio + f.page_size), total: lista.length, page: f.page, page_size: f.page_size };
    }),
};

/* ---------- Revisión con IA simulada: la "IA" responde al instante con veredictos fijos. ---------- */

const revisionBase = (id: number, nombre: string, estado: "error" | "duplicado", error: string): DocumentoRevision => ({
  id,
  nombre_archivo: nombre,
  estado,
  error,
  url_drive: null,
  veredicto: null,
  detalle: null,
  fecha_revision: null,
  resuelta: false,
  cotizacion: estado === "duplicado" ? { id: 61, numero: "COT-2024-0192", cliente: "Hotel Bahía Serena" } : null,
  original_nombre: estado === "duplicado" ? "Cotizacion_COT-2024-0192.pdf" : null,
  original_url: null,
});

const revision: { documentos: DocumentoRevision[]; progreso: ProgresoRevision } = {
  documentos: [
    revisionBase(101, "Cotizacion_COT-2024-0192 MOD.pdf", "duplicado", "La cotización COT-2024-0192 ya estaba registrada"),
    revisionBase(102, "Cotizacion_COT-2024-0193.pdf", "duplicado", "La cotización COT-2024-0192 ya estaba registrada"),
    revisionBase(103, "escaneo_obra_norte.pdf", "error", "El PDF no contiene texto seleccionable (¿es un escaneo?)"),
  ],
  progreso: { estado: "inactivo", total: 0, revisados: 0, por_veredicto: {}, mensaje: null, inicio: null, fin: null },
};

const VEREDICTOS_MOCK: Record<number, [VeredictoRevision, string]> = {
  101: ["version_modificada", "Mismo cliente y proyecto; la versión MOD agrega una baranda y sube el total de $10.192.160 a $11.430.000."],
  102: ["cotizacion_distinta", "Otro cliente (Clínica Dental Los Aromos) y otros ítems: se reutilizó el número de la plantilla."],
  103: ["sin_datos", "El documento es una foto sin el número ni el cliente legibles."],
};

function revisarMock(doc: DocumentoRevision) {
  const [veredicto, detalle] = VEREDICTOS_MOCK[doc.id] ?? ["misma_cotizacion", "Es la misma cotización."];
  Object.assign(doc, { veredicto, detalle, fecha_revision: new Date().toISOString(), resuelta: !["version_modificada", "cotizacion_distinta"].includes(veredicto) });
}

const porDecidir = (d: DocumentoRevision) => d.estado === "duplicado" && !d.resuelta && (d.veredicto === "version_modificada" || d.veredicto === "cotizacion_distinta");

export const revisionMock = {
  resumenRevision: (): ResumenRevision => ({
    errores: revision.documentos.filter((d) => d.estado === "error").length,
    duplicados: revision.documentos.filter((d) => d.estado === "duplicado").length,
    pendientes: revision.documentos.filter((d) => d.estado !== "procesado" && !d.veredicto).length,
    por_decidir: revision.documentos.filter(porDecidir).length,
    ia_disponible: true,
    por_veredicto: revision.documentos.reduce<Partial<Record<VeredictoRevision, number>>>((acc, d) => {
      if (d.veredicto) acc[d.veredicto] = (acc[d.veredicto] ?? 0) + 1;
      return acc;
    }, {}),
  }),
  listarRevision: (tipo: TipoListadoRevision, page: number, page_size: number, veredicto?: VeredictoRevision): Pagina<DocumentoRevision> => {
    const filtro = veredicto
      ? (d: DocumentoRevision) => d.veredicto === veredicto
      : {
          por_decidir: porDecidir,
          errores: (d: DocumentoRevision) => d.estado === "error",
          duplicados: (d: DocumentoRevision) => d.estado === "duplicado",
          revisados: (d: DocumentoRevision) => d.veredicto !== null,
        }[tipo];
    const lista = revision.documentos.filter(filtro).sort((a, b) => Number(a.resuelta) - Number(b.resuelta));
    return { items: lista.slice((page - 1) * page_size, page * page_size), total: lista.length, page, page_size };
  },
  iniciarRevision: (): ProgresoRevision => {
    const pendientes = revision.documentos.filter((d) => d.estado !== "procesado" && !d.veredicto);
    const por_veredicto: Partial<Record<VeredictoRevision, number>> = {};
    for (const d of pendientes) {
      revisarMock(d);
      por_veredicto[d.veredicto as VeredictoRevision] = (por_veredicto[d.veredicto as VeredictoRevision] ?? 0) + 1;
    }
    const ahora = new Date().toISOString();
    revision.progreso = { estado: "terminado", total: pendientes.length, revisados: pendientes.length, por_veredicto, mensaje: null, inicio: ahora, fin: ahora };
    return { ...revision.progreso };
  },
  aplicar: (id: number, accion: AccionRevision): DocumentoRevision => {
    const doc = revision.documentos.find((d) => d.id === id);
    if (!doc) throw new ApiError(404, "Documento no encontrado");
    doc.resuelta = true;
    if (accion !== "mantener") doc.estado = "procesado";
    return { ...doc };
  },
  revisar: (id: number): DocumentoRevision => {
    const doc = revision.documentos.find((d) => d.id === id);
    if (!doc) throw new ApiError(404, "Documento no encontrado");
    revisarMock(doc);
    return { ...doc };
  },
};

/** Estado simulado de la conexión con Drive (se reinicia al recargar la página). */
const progresoInactivo: ProgresoIngesta = {
  estado: "inactivo", encontrados: 0, total: 0, revisados: 0, procesados: 0, duplicados: 0, errores: 0, omitidos: 0, mensaje: null, inicio: null, fin: null,
};

const drive: { estado: EstadoDrive; progreso: ProgresoIngesta; documentos: DocumentoIngesta[] } = {
  estado: { google_configurado: true, conectado: false, carpeta_configurada: false, carpeta_id: null, fecha_conexion: null },
  progreso: progresoInactivo,
  documentos: [
    { id: 3, nombre_archivo: "escaneo_obra_norte.pdf", estado: "error", metodo_extraccion: null, error: "El PDF no contiene texto seleccionable (¿es un escaneo?)", cotizacion_id: null, url_drive: null, fecha_creacion: "2025-11-03T13:10:00Z", fecha_procesamiento: "2025-11-03T13:10:02Z" },
    { id: 2, nombre_archivo: "Cotizacion_COT-2024-0192 (1).pdf", estado: "duplicado", metodo_extraccion: "reglas", error: "La cotización COT-2024-0192 ya estaba registrada", cotizacion_id: 61, url_drive: null, fecha_creacion: "2025-11-02T10:00:00Z", fecha_procesamiento: "2025-11-02T10:00:03Z" },
    { id: 1, nombre_archivo: "Cotizacion_COT-2024-0192.pdf", estado: "procesado", metodo_extraccion: "reglas", error: null, cotizacion_id: 61, url_drive: null, fecha_creacion: "2025-11-01T09:00:00Z", fecha_procesamiento: "2025-11-01T09:00:04Z" },
  ],
};
