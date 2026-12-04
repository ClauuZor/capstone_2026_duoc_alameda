import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { ArchivoDescargado, VersionPdf } from "../api/types";

/** Guarda un archivo descargado con el diálogo normal del navegador. */
export function guardarArchivo({ blob, nombre }: ArchivoDescargado) {
  const url = URL.createObjectURL(blob);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = nombre;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function IconoDescarga() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M12 3v12" />
      <path d="m7 10 5 5 5-5" />
      <path d="M5 21h14" />
    </svg>
  );
}

const ESTILOS = {
  principal: "bg-vidrio text-white hover:bg-vidrio-fuerte dark:text-fondo",
  secundario: "border border-borde-fuerte bg-superficie text-texto hover:bg-hundido",
};

export function BotonPdf({ id, version, variante = "principal", children }: { id: number; version: VersionPdf; variante?: keyof typeof ESTILOS; children: ReactNode }) {
  const [estado, setEstado] = useState<"listo" | "descargando">("listo");
  const [error, setError] = useState<string | null>(null);

  async function descargar() {
    setEstado("descargando");
    setError(null);
    try {
      guardarArchivo(await api.descargarPdf(id, version));
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo descargar el PDF.");
    } finally {
      setEstado("listo");
    }
  }

  return (
    <div>
      <button
        type="button"
        onClick={descargar}
        disabled={estado === "descargando"}
        className={`flex items-center gap-2 rounded-md px-4 py-2 font-semibold disabled:opacity-60 ${ESTILOS[variante]}`}
      >
        <IconoDescarga />
        {estado === "descargando" ? "Preparando PDF…" : children}
      </button>
      {error && (
        <p role="alert" className="mt-1 max-w-xs text-sm text-error">
          {error}
        </p>
      )}
    </div>
  );
}
