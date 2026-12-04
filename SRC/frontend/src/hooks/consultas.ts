import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type {
  Dimension,
  FiltrosCotizaciones,
  FiltrosDocumentos,
  FiltrosMetricas,
  Granularidad,
  TipoListadoRevision,
  VeredictoRevision,
} from "../api/types";

export const useDistribucion = (f: FiltrosMetricas & { dimension: Dimension; limite?: number }, { enabled = true }: { enabled?: boolean } = {}) =>
  useQuery({ queryKey: ["metricas", "distribucion", f], queryFn: () => api.metricasDistribucion(f), placeholderData: keepPreviousData, enabled });

/** Atributos de la empresa (se adaptan a su rubro): arman filtros, gráficos y el formulario. */
export const useCampos = () => useQuery({ queryKey: ["campos"], queryFn: () => api.campos(), staleTime: 5 * 60_000 });

/** Solo los que sirven para filtrar y graficar. */
export const useCamposRelevantes = () => {
  const consulta = useCampos();
  return { ...consulta, relevantes: consulta.data?.filter((c) => c.relevante) ?? [] };
};

export const useEstadoDrive = () => useQuery({ queryKey: ["drive", "estado"], queryFn: () => api.estadoDrive() });

export const useResumenRevision = () => useQuery({ queryKey: ["revision", "resumen"], queryFn: () => api.resumenRevision() });

export const useListadoRevision = (tipo: TipoListadoRevision, page: number, veredicto?: VeredictoRevision) =>
  useQuery({
    queryKey: ["revision", "lista", tipo, page, veredicto ?? null],
    queryFn: () => api.listarRevision(tipo, page, 20, veredicto),
    placeholderData: keepPreviousData,
  });

/** Mientras la revisión está en curso, consulta el avance cada dos segundos. */
export const useProgresoRevision = () =>
  useQuery({
    queryKey: ["revision", "progreso"],
    queryFn: () => api.progresoRevision(),
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.estado === "en_curso" ? 2000 : false),
  });

/** Mientras la sincronización está en curso, consulta el avance cada segundo y medio. */
export const useProgresoIngesta = () =>
  useQuery({
    queryKey: ["drive", "progreso"],
    queryFn: () => api.progresoSincronizacion(),
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.estado === "en_curso" ? 1500 : false),
  });

export const useDocumentos = (f: FiltrosDocumentos, { refrescarCada }: { refrescarCada?: number } = {}) =>
  useQuery({
    queryKey: ["drive", "documentos", f],
    queryFn: () => api.listarDocumentos(f),
    placeholderData: keepPreviousData,
    refetchInterval: refrescarCada ?? false,
  });

export const useCotizaciones = (f: FiltrosCotizaciones) =>
  useQuery({ queryKey: ["cotizaciones", f], queryFn: () => api.listarCotizaciones(f), placeholderData: keepPreviousData });

export const useCotizacion = (id: number | null) =>
  useQuery({ queryKey: ["cotizacion", id], queryFn: () => api.obtenerCotizacion(id as number), enabled: id !== null });

export const useClientes = () => useQuery({ queryKey: ["clientes"], queryFn: () => api.listarClientes(), staleTime: 5 * 60_000 });

export const useAnios = () => useQuery({ queryKey: ["anios"], queryFn: () => api.aniosDisponibles(), staleTime: 5 * 60_000 });

export const useMetricasResumen = (f: FiltrosMetricas, { enabled = true }: { enabled?: boolean } = {}) =>
  useQuery({ queryKey: ["metricas", "resumen", f], queryFn: () => api.metricasResumen(f), placeholderData: keepPreviousData, enabled });

export const useMetricasPeriodo = (f: FiltrosMetricas & { granularidad: Granularidad }) =>
  useQuery({ queryKey: ["metricas", "periodo", f], queryFn: () => api.metricasPorPeriodo(f), placeholderData: keepPreviousData });
