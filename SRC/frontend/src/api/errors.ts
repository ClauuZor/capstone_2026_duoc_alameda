export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const MENSAJES: Record<number, string> = {
  0: "No se pudo conectar con el servidor. Revisa tu conexión o que la API esté en ejecución.",
  400: "La solicitud no es válida.",
  401: "Tu sesión expiró. Inicia sesión nuevamente.",
  403: "No tienes permisos para ver esta sección.",
  404: "No encontramos lo que buscas.",
  422: "Los filtros enviados no son válidos.",
};

/** Traduce el cuerpo de error de FastAPI ({detail: string | ValidationError[]}) a un mensaje para la interfaz. */
export function mensajeDeError(status: number, cuerpo: unknown): string {
  const detail = (cuerpo as { detail?: unknown } | null)?.detail;
  const errorServidor = "El servidor tuvo un problema. Intenta de nuevo en unos minutos.";
  // 502: un servicio externo (Google Drive) falló; su mensaje explica qué pasó.
  if (status >= 500 && status !== 502) return errorServidor;
  if (typeof detail === "string" && detail.trim()) return detail;
  // Errores de validación de FastAPI: [{msg: "Value error, El RUT no es válido…"}, …].
  if (Array.isArray(detail)) {
    const msg = detail.map((d) => (d as { msg?: unknown })?.msg).find((m): m is string => typeof m === "string");
    if (msg) return msg.replace(/^Value error, /, "");
  }
  if (status >= 500) return errorServidor;
  return MENSAJES[status] ?? `Error inesperado (${status}).`;
}

type Listener = () => void;
let alExpirarSesion: Listener | null = null;

/** El AuthProvider se registra aquí para cerrar sesión cuando la API responde 401. */
export function registrarManejadorNoAutorizado(fn: Listener | null) {
  alExpirarSesion = fn;
}

export function notificarNoAutorizado() {
  alExpirarSesion?.();
}
