import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useProgresoIngesta } from "../hooks/consultas";
import { formatNumero } from "../lib/format";

/** Consultas que cambian cuando entran cotizaciones nuevas. */
const CLAVES = ["cotizaciones", "cotizacion", "metricas", "clientes", "anios", "opciones-filtro"];
const CADA_MS = 15_000;

const hora = (d: Date) => d.toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function Giro({ activo }: { activo: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className={`size-4 ${activo ? "animate-spin" : ""}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M21 12a9 9 0 1 1-2.64-6.36" />
      <path d="M21 3v6h-6" />
    </svg>
  );
}

/**
 * Botón "Actualizar" para ver las cotizaciones que van entrando. Mientras se sincroniza
 * Google Drive, además actualiza solo cada 15 segundos y muestra el avance.
 */
export function BarraActualizacion() {
  const queryClient = useQueryClient();
  const progreso = useProgresoIngesta();
  const sincronizando = progreso.data?.estado === "en_curso";
  const [ultima, setUltima] = useState(() => new Date());
  const [cargando, setCargando] = useState(false);

  const actualizar = useCallback(async () => {
    setCargando(true);
    try {
      await Promise.all(CLAVES.map((clave) => queryClient.invalidateQueries({ queryKey: [clave] })));
      setUltima(new Date());
    } finally {
      setCargando(false);
    }
  }, [queryClient]);

  useEffect(() => {
    if (!sincronizando) return;
    const t = setInterval(actualizar, CADA_MS);
    return () => clearInterval(t);
  }, [sincronizando, actualizar]);

  // Al terminar la sincronización se actualiza una última vez con todo lo extraído.
  const antes = useRef(sincronizando);
  useEffect(() => {
    if (antes.current && !sincronizando) actualizar();
    antes.current = sincronizando;
  }, [sincronizando, actualizar]);

  const p = progreso.data;
  return (
    <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-2 text-sm">
      {sincronizando && p && (
        <Link to="/drive" role="status" className="flex items-center gap-2 rounded-full bg-vidrio-tenue px-3 py-1 font-medium text-vidrio-fuerte hover:underline">
          <span className="size-2 animate-pulse rounded-full bg-vidrio" aria-hidden />
          {p.total ? `Extrayendo de Drive: ${formatNumero(p.revisados)} de ${formatNumero(p.total)} PDF` : "Revisando la carpeta de Drive…"}
          <span className="font-normal">· se actualiza solo</span>
        </Link>
      )}
      <span className="text-texto-suave">Actualizado a las {hora(ultima)}</span>
      <button
        type="button"
        onClick={actualizar}
        disabled={cargando}
        className="flex items-center gap-1.5 rounded-md border border-borde-fuerte bg-superficie px-3 py-1.5 font-medium hover:bg-hundido disabled:opacity-60"
      >
        <Giro activo={cargando} />
        {cargando ? "Actualizando…" : "Actualizar"}
      </button>
    </div>
  );
}
