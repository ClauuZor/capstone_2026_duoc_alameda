import { config } from "../config";
import { getToken } from "../auth/token";
import { ApiError, mensajeDeError, notificarNoAutorizado } from "./errors";
import type { ApiClient } from "./types";

type Consulta = Record<string, string | number | undefined | null>;

interface Opciones {
  metodo?: "GET" | "POST" | "PUT" | "DELETE";
  consulta?: Consulta;
  formulario?: Record<string, string>;
  json?: unknown;
  autenticada?: boolean;
}

/** Los filtros por atributo van como parámetros sueltos: {atributos: {material: "PVC"}} -> ?material=PVC. */
function plano<T extends { atributos?: Record<string, string> }>({ atributos, ...resto }: T): Consulta {
  return { ...(resto as Consulta), ...atributos };
}

function construirUrl(ruta: string, consulta?: Consulta) {
  const params = new URLSearchParams();
  for (const [clave, valor] of Object.entries(consulta ?? {})) {
    if (valor !== undefined && valor !== null && valor !== "") params.set(clave, String(valor));
  }
  const qs = params.toString();
  return `${config.apiBaseUrl}${ruta}${qs ? `?${qs}` : ""}`;
}

/** Hace la petición y convierte cualquier falla en ApiError; devuelve la respuesta exitosa. */
async function enviar(ruta: string, { metodo = "GET", consulta, formulario, json, autenticada = true }: Opciones = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (autenticada && token) headers.Authorization = `Bearer ${token}`;

  let body: string | undefined;
  if (formulario) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    body = new URLSearchParams(formulario).toString();
  } else if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  }

  let respuesta: Response;
  try {
    respuesta = await fetch(construirUrl(ruta, consulta), { method: metodo, headers, body });
  } catch {
    throw new ApiError(0, mensajeDeError(0, null));
  }

  if (respuesta.status === 401 && autenticada) {
    notificarNoAutorizado();
    throw new ApiError(401, mensajeDeError(401, null));
  }

  if (!respuesta.ok) {
    const cuerpo = await respuesta.json().catch(() => null);
    throw new ApiError(respuesta.status, mensajeDeError(respuesta.status, cuerpo));
  }
  return respuesta;
}

async function solicitar<T>(ruta: string, opciones: Opciones = {}): Promise<T> {
  const respuesta = await enviar(ruta, opciones);
  if (respuesta.status === 204) return undefined as T;
  return (await respuesta.json()) as T;
}

/** Nombre del archivo según Content-Disposition (prefiere filename*, que admite tildes). */
function nombreDeArchivo(cabecera: string | null, porDefecto: string): string {
  const utf8 = cabecera?.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8?.[1]) {
    try {
      return decodeURIComponent(utf8[1]);
    } catch {
      /* se usa el nombre simple */
    }
  }
  return cabecera?.match(/filename="([^"]+)"/i)?.[1] ?? porDefecto;
}

export const httpClient: ApiClient = {
  async login(email, password) {
    try {
      // FastAPI OAuth2PasswordRequestForm: x-www-form-urlencoded con `username` y `password`.
      return await solicitar("/auth/login", { metodo: "POST", formulario: { username: email, password }, autenticada: false });
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 400)) {
        throw new ApiError(401, "Correo o contraseña incorrectos.");
      }
      throw e;
    }
  },
  me: () => solicitar("/auth/me"),
  listarCotizaciones: (f) => solicitar("/cotizaciones", { consulta: plano(f) }),
  obtenerCotizacion: (id) => solicitar(`/cotizaciones/${id}`),
  crearCotizacion: (datos) => solicitar("/cotizaciones", { metodo: "POST", json: datos }),
  siguienteNumero: () => solicitar("/cotizaciones/siguiente-numero"),
  async descargarPdf(id, version) {
    const respuesta = await enviar(`/cotizaciones/${id}/pdf`, { consulta: { version } });
    return { blob: await respuesta.blob(), nombre: nombreDeArchivo(respuesta.headers.get("Content-Disposition"), `Cotizacion ${id}.pdf`) };
  },
  listarClientes: () => solicitar("/clientes"),
  aniosDisponibles: () => solicitar("/metricas/anios"),
  metricasResumen: (f) => solicitar("/metricas/resumen", { consulta: plano(f) }),
  metricasPorPeriodo: (f) => solicitar("/metricas/por-periodo", { consulta: plano(f) }),
  metricasDistribucion: (f) => solicitar("/metricas/distribucion", { consulta: plano(f) }),
  campos: () => solicitar("/metricas/campos"),
  estadoDrive: () => solicitar("/google/estado"),
  autorizarDrive: () => solicitar("/google/autorizar", { metodo: "POST" }),
  definirCarpetaDrive: (carpeta) => solicitar("/google/carpeta", { metodo: "PUT", json: { carpeta } }),
  desconectarDrive: () => solicitar("/google/conexion", { metodo: "DELETE" }),
  sincronizarDrive: (reintentar, reprocesar = false) =>
    solicitar("/ingesta/sincronizar", { metodo: "POST", consulta: { reintentar_errores: String(reintentar), reprocesar: String(reprocesar) } }),
  progresoSincronizacion: () => solicitar("/ingesta/progreso"),
  cancelarSincronizacion: () => solicitar("/ingesta/cancelar", { metodo: "POST" }),
  listarDocumentos: (f) => solicitar("/documentos", { consulta: { ...f } }),
  resumenRevision: () => solicitar("/revision/resumen"),
  listarRevision: (tipo, page, page_size, veredicto) => solicitar("/revision/documentos", { consulta: { tipo, page, page_size, veredicto } }),
  iniciarRevision: () => solicitar("/revision/iniciar", { metodo: "POST" }),
  progresoRevision: () => solicitar("/revision/progreso"),
  cancelarRevision: () => solicitar("/revision/cancelar", { metodo: "POST" }),
  revisarDocumento: (id) => solicitar(`/revision/documentos/${id}/revisar`, { metodo: "POST" }),
  aplicarAccionRevision: (id, accion) => solicitar(`/revision/documentos/${id}/accion`, { metodo: "POST", json: { accion } }),
};
