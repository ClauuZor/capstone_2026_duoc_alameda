import type { Atributos, FiltrosAtributos, FiltrosCotizaciones, FiltrosMetricas } from "../api/types";

/**
 * Parámetros con significado propio; cualquier otro es un filtro por atributo (?material=PVC).
 * Los atributos dependen del rubro de cada empresa, así que no hay una lista fija (igual que en la API).
 */
const PARAMETROS_FIJOS = new Set(["q", "cliente_id", "anio", "monto_min", "monto_max", "page", "page_size"]);
const CLAVE_ATRIBUTO = /^[a-z0-9_]{1,40}$/;

function leerAtributos(params: URLSearchParams): FiltrosAtributos {
  const atributos: Atributos = {};
  for (const [clave, valor] of params) {
    if (!PARAMETROS_FIJOS.has(clave) && CLAVE_ATRIBUTO.test(clave) && valor.trim()) atributos[clave] = valor.trim();
  }
  return Object.keys(atributos).length ? { atributos } : {};
}

function escribirAtributos(params: URLSearchParams, f: FiltrosAtributos) {
  for (const [clave, valor] of Object.entries(f.atributos ?? {})) if (valor) params.set(clave, valor);
}

/** Agrega, cambia o quita (valor vacío) un filtro por atributo. */
export function conAtributo<F extends FiltrosAtributos>(f: F, clave: string, valor: string | undefined): F {
  const atributos = { ...f.atributos };
  if (valor) atributos[clave] = valor;
  else delete atributos[clave];
  return { ...f, atributos: Object.keys(atributos).length ? atributos : undefined };
}

const montoParam = (params: URLSearchParams, clave: string) => {
  const n = Number(params.get(clave));
  return params.get(clave) && Number.isFinite(n) && n >= 0 ? Math.round(n) : undefined;
};

export const TAMANO_PAGINA = 20;

function entero(params: URLSearchParams, clave: string): number | undefined {
  const valor = params.get(clave);
  if (!valor) return undefined;
  const n = Number(valor);
  return Number.isInteger(n) && n > 0 ? n : undefined;
}

/** Los filtros viven en la URL: se pueden compartir, sobreviven a una recarga y "atrás" funciona. Valores inválidos se ignoran. */
export function leerFiltros(params: URLSearchParams): FiltrosCotizaciones {
  return {
    q: params.get("q")?.trim() || undefined,
    cliente_id: entero(params, "cliente_id"),
    anio: entero(params, "anio"),
    ...leerAtributos(params),
    monto_min: montoParam(params, "monto_min"),
    monto_max: montoParam(params, "monto_max"),
    page: entero(params, "page") ?? 1,
    page_size: TAMANO_PAGINA,
  };
}

export function escribirFiltros(f: Partial<FiltrosCotizaciones>): URLSearchParams {
  const params = new URLSearchParams();
  if (f.q) params.set("q", f.q);
  if (f.cliente_id) params.set("cliente_id", String(f.cliente_id));
  if (f.anio) params.set("anio", String(f.anio));
  escribirAtributos(params, f);
  if (f.monto_min !== undefined) params.set("monto_min", String(f.monto_min));
  if (f.monto_max !== undefined) params.set("monto_max", String(f.monto_max));
  if (f.page && f.page > 1) params.set("page", String(f.page));
  return params;
}

export const hayFiltrosAtributo = (f: FiltrosAtributos) => Object.values(f.atributos ?? {}).some(Boolean);

export const hayFiltrosActivos = (f: FiltrosCotizaciones) =>
  !!(f.q || f.cliente_id || f.anio || f.monto_min !== undefined || f.monto_max !== undefined || hayFiltrosAtributo(f));

/**
 * Filtros del resumen. Sin "anio" en la URL se muestra el año en curso;
 * "anio=todos" muestra todos los años.
 */
export function leerFiltrosResumen(params: URLSearchParams, anioActual = new Date().getFullYear()): FiltrosMetricas {
  const anio = params.get("anio") === "todos" ? undefined : (entero(params, "anio") ?? anioActual);
  return { anio, cliente_id: entero(params, "cliente_id"), ...leerAtributos(params) };
}

export function escribirFiltrosResumen(f: FiltrosMetricas, anioActual = new Date().getFullYear()): URLSearchParams {
  const params = new URLSearchParams();
  if (!f.anio) params.set("anio", "todos");
  else if (f.anio !== anioActual) params.set("anio", String(f.anio));
  if (f.cliente_id) params.set("cliente_id", String(f.cliente_id));
  escribirAtributos(params, f);
  return params;
}

export const totalPaginas = (total: number, tamano: number) => Math.max(1, Math.ceil(total / tamano));
