import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { ApiError } from "../api/errors";
import type { AccionRevision, DocumentoRevision, ProgresoRevision, TipoListadoRevision, VeredictoRevision } from "../api/types";
import { Encabezado } from "../components/Controles";
import { EstadoCarga, EstadoError, EstadoVacio } from "../components/Estados";
import { Paginacion } from "../components/Paginacion";
import { useListadoRevision, useProgresoRevision, useResumenRevision } from "../hooks/consultas";
import { useTitulo } from "../hooks/useTitulo";
import { formatFechaHora, formatNumero } from "../lib/format";

const VEREDICTOS: Record<VeredictoRevision, { texto: string; clase: string }> = {
  recuperada: { texto: "Recuperada con IA", clase: "bg-vidrio-tenue text-vidrio-fuerte" },
  sin_datos: { texto: "Sin datos suficientes", clase: "bg-error-tenue text-error" },
  fallo: { texto: "No se pudo revisar", clase: "bg-error-tenue text-error" },
  mismo_archivo: { texto: "Mismo archivo", clase: "bg-hundido text-texto-suave" },
  misma_cotizacion: { texto: "Duplicado confirmado", clase: "bg-hundido text-texto-suave" },
  version_modificada: { texto: "Versión modificada", clase: "bg-alerta-tenue text-alerta" },
  cotizacion_distinta: { texto: "Cotización distinta", clase: "bg-alerta-tenue text-alerta" },
};

const PESTANAS: { id: TipoListadoRevision; texto: string }[] = [
  { id: "por_decidir", texto: "Por decidir" },
  { id: "errores", texto: "Con error" },
  { id: "duplicados", texto: "Duplicados" },
  { id: "revisados", texto: "Revisados" },
];

const boton = "rounded-md px-3 py-1.5 text-sm font-semibold disabled:opacity-60";
const botonPrincipal = `${boton} bg-vidrio text-white hover:bg-vidrio-fuerte dark:text-fondo`;
const botonSecundario = `${boton} border border-borde-fuerte bg-superficie hover:bg-hundido`;

const mensaje = (e: unknown) => (e instanceof ApiError ? e.message : "Ocurrió un error inesperado.");

function Cifra({ etiqueta, valor, destacado = false }: { etiqueta: string; valor: number | undefined; destacado?: boolean }) {
  return (
    <div className="rounded-lg border border-borde bg-superficie px-4 py-3">
      <dt className="text-sm text-texto-suave">{etiqueta}</dt>
      <dd className={`cifra mt-0.5 text-2xl font-semibold tabular-nums ${destacado && valor ? "text-alerta" : ""}`}>{valor === undefined ? "—" : formatNumero(valor)}</dd>
    </div>
  );
}

function Avance({
  p,
  alCancelar,
  cancelando,
  activo,
  alSeleccionar,
}: {
  p: ProgresoRevision;
  alCancelar: () => void;
  cancelando: boolean;
  activo: VeredictoRevision | null;
  alSeleccionar: (v: VeredictoRevision) => void;
}) {
  const porcentaje = p.total ? Math.round((p.revisados / p.total) * 100) : 0;
  return (
    <div className="mt-4" aria-label="Avance de la revisión">
      <div className="flex justify-between text-sm">
        <span className="font-medium">
          {formatNumero(p.revisados)} de {formatNumero(p.total)} documentos revisados
        </span>
        <span className="text-texto-suave tabular-nums">{porcentaje}%</span>
      </div>
      <div className="mt-1 h-2 overflow-hidden rounded-full bg-hundido" role="progressbar" aria-valuemin={0} aria-valuemax={p.total} aria-valuenow={p.revisados}>
        <div className="h-full rounded-full bg-vidrio transition-[width] duration-500" style={{ width: `${porcentaje}%` }} />
      </div>
      <Conteo porVeredicto={p.por_veredicto} activo={activo} alSeleccionar={alSeleccionar} />
      <button type="button" className={`${botonSecundario} mt-3`} onClick={alCancelar} disabled={cancelando}>
        {cancelando ? "Cancelando…" : "Cancelar"}
      </button>
    </div>
  );
}

/** Cantidad por veredicto. Cada uno es un botón que filtra la lista de abajo. */
function Conteo({
  porVeredicto,
  activo,
  alSeleccionar,
}: {
  porVeredicto: Partial<Record<VeredictoRevision, number>>;
  activo: VeredictoRevision | null;
  alSeleccionar: (v: VeredictoRevision) => void;
}) {
  // Tolera respuestas sin el dato (por ejemplo, un backend anterior todavía en ejecución) y veredictos desconocidos.
  const entradas = (Object.entries(porVeredicto ?? {}) as [VeredictoRevision, number][]).filter(([v, n]) => n > 0 && v in VEREDICTOS);
  if (!entradas.length) return null;
  return (
    <ul className="mt-3 flex flex-wrap gap-2" aria-label="Resultado por veredicto">
      {entradas.map(([v, n]) => (
        <li key={v}>
          <button
            type="button"
            onClick={() => alSeleccionar(v)}
            aria-pressed={activo === v}
            title={`Ver los documentos con veredicto «${VEREDICTOS[v].texto}»`}
            className={`rounded-full px-2.5 py-0.5 text-sm font-medium transition hover:brightness-95 hover:ring-2 hover:ring-borde-fuerte focus-visible:outline-2 focus-visible:outline-vidrio dark:hover:brightness-125 ${VEREDICTOS[v].clase} ${activo === v ? "ring-2 ring-texto" : ""}`}
          >
            {VEREDICTOS[v].texto}: {formatNumero(n)}
          </button>
        </li>
      ))}
    </ul>
  );
}

function TarjetaDocumento({ d, alTerminar }: { d: DocumentoRevision; alTerminar: () => void }) {
  const accion = useMutation({ mutationFn: (a: AccionRevision) => api.aplicarAccionRevision(d.id, a), onSuccess: alTerminar });
  const revisar = useMutation({ mutationFn: () => api.revisarDocumento(d.id), onSuccess: alTerminar });
  const ocupado = accion.isPending || revisar.isPending;
  const porDecidir = d.estado === "duplicado" && !d.resuelta && (d.veredicto === "version_modificada" || d.veredicto === "cotizacion_distinta");
  const sinRevisar = d.veredicto === null || d.veredicto === "fallo";
  const veredicto = d.veredicto ? VEREDICTOS[d.veredicto] : null;

  return (
    <li className="rounded-lg border border-borde bg-superficie p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="font-semibold break-all">
          {d.url_drive ? (
            <a href={d.url_drive} target="_blank" rel="noreferrer" className="text-vidrio hover:underline">
              {d.nombre_archivo}
            </a>
          ) : (
            d.nombre_archivo
          )}
        </p>
        <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-sm font-medium ${veredicto ? veredicto.clase : "bg-hundido text-texto-suave"}`}>
          {veredicto ? veredicto.texto : d.estado === "error" ? "Con error" : "Sin revisar"}
        </span>
      </div>

      {d.estado === "duplicado" && (d.original_nombre || d.cotizacion) && (
        <p className="mt-1 text-sm text-texto-suave">
          Comparado con{" "}
          {d.original_url ? (
            <a href={d.original_url} target="_blank" rel="noreferrer" className="font-medium text-vidrio hover:underline">
              {d.original_nombre}
            </a>
          ) : (
            <span className="font-medium text-texto">{d.original_nombre}</span>
          )}
          {d.cotizacion && (
            <>
              {" · "}
              <Link to={`/cotizaciones/${d.cotizacion.id}`} className="font-medium text-vidrio hover:underline">
                cotización N° {d.cotizacion.numero}
              </Link>{" "}
              ({d.cotizacion.cliente})
            </>
          )}
        </p>
      )}

      <p className="mt-2 text-sm">{d.detalle ?? d.error}</p>
      {d.fecha_revision && <p className="mt-1 text-xs text-texto-suave">Revisado el {formatFechaHora(d.fecha_revision)}</p>}

      {(porDecidir || sinRevisar) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {porDecidir && (
            <>
              {/* En una cotización distinta (otro cliente), reemplazar sobrescribiría la cotización de otra persona:
                  solo se ofrece registrarla aparte o descartarla. */}
              {d.veredicto === "version_modificada" && (
                <button type="button" className={botonPrincipal} disabled={ocupado} onClick={() => accion.mutate("reemplazar")} title="La cotización registrada pasa a tener los datos de este PDF">
                  Usar esta versión
                </button>
              )}
              <button
                type="button"
                className={d.veredicto === "cotizacion_distinta" ? botonPrincipal : botonSecundario}
                disabled={ocupado}
                onClick={() => accion.mutate("separar")}
                title="Se registra como una cotización aparte, con su propio número"
              >
                Registrar aparte
              </button>
              <button type="button" className={botonSecundario} disabled={ocupado} onClick={() => accion.mutate("mantener")}>
                Mantener como duplicado
              </button>
            </>
          )}
          {sinRevisar && (
            <button type="button" className={botonSecundario} disabled={ocupado} onClick={() => revisar.mutate()}>
              {revisar.isPending ? "Revisando…" : "Revisar con IA"}
            </button>
          )}
          {accion.isPending && <span className="self-center text-sm text-texto-suave">Aplicando…</span>}
        </div>
      )}
      {(accion.isError || revisar.isError) && <p className="mt-2 text-sm text-error">{mensaje(accion.error ?? revisar.error)}</p>}
    </li>
  );
}

export function RevisionPage() {
  useTitulo("Revisión con IA");
  const queryClient = useQueryClient();
  const resumen = useResumenRevision();
  const progreso = useProgresoRevision();
  const [pestana, setPestana] = useState<TipoListadoRevision>("por_decidir");
  const [veredicto, setVeredicto] = useState<VeredictoRevision | null>(null);
  const [pagina, setPagina] = useState(1);
  const listado = useListadoRevision(pestana, pagina, veredicto ?? undefined);
  const lista = useRef<HTMLDivElement>(null);

  // Elegir un veredicto filtra la lista (o lo quita si ya estaba elegido) y la lleva a la vista.
  const seleccionarVeredicto = (v: VeredictoRevision) => {
    setVeredicto((actual) => (actual === v ? null : v));
    setPagina(1);
    requestAnimationFrame(() => lista.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }));
  };
  const enCurso = progreso.data?.estado === "en_curso";

  const refrescar = () => {
    for (const clave of ["revision", "drive", "cotizaciones", "clientes", "anios", "metricas", "opciones-filtro"]) queryClient.invalidateQueries({ queryKey: [clave] });
  };

  // Al terminar una revisión en segundo plano, se actualizan las listas y los contadores.
  const estadoAnterior = useRef(progreso.data?.estado);
  useEffect(() => {
    if (estadoAnterior.current === "en_curso" && progreso.data?.estado !== "en_curso") refrescar();
    estadoAnterior.current = progreso.data?.estado;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [progreso.data?.estado]);

  // Mientras corre, la lista se refresca para ir mostrando los veredictos.
  useEffect(() => {
    if (!enCurso) return;
    const t = setInterval(() => queryClient.invalidateQueries({ queryKey: ["revision", "lista"] }), 5000);
    return () => clearInterval(t);
  }, [enCurso, queryClient]);

  const iniciar = useMutation({
    mutationFn: () => api.iniciarRevision(),
    onSuccess: (p) => {
      queryClient.setQueryData(["revision", "progreso"], p);
      if (p.estado !== "en_curso") refrescar();
    },
  });
  const cancelar = useMutation({ mutationFn: () => api.cancelarRevision(), onSuccess: (p) => queryClient.setQueryData(["revision", "progreso"], p) });

  const r = resumen.data;
  const conteos: Partial<Record<TipoListadoRevision, number>> = r ? { por_decidir: r.por_decidir, errores: r.errores, duplicados: r.duplicados } : {};

  return (
    <>
      <Encabezado
        titulo="Revisión con IA"
        descripcion="La IA vuelve a leer los PDF con error y compara cada duplicado con la cotización ya registrada. Tú decides qué hacer con las versiones distintas."
      />

      {r && !r.ia_disponible && (
        <p role="alert" className="mb-6 rounded-md border border-alerta/40 bg-alerta-tenue px-4 py-3">
          La IA no está configurada en el servidor. Agrega ANTHROPIC_API_KEY al archivo .env del backend y reinícialo.
        </p>
      )}

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Cifra etiqueta="Con error" valor={r?.errores} />
        <Cifra etiqueta="Duplicados" valor={r?.duplicados} />
        <Cifra etiqueta="Sin revisar" valor={r?.pendientes} />
        <Cifra etiqueta="Por decidir" valor={r?.por_decidir} destacado />
      </dl>

      <section aria-label="Revisar con IA" className="mt-4 rounded-lg border border-borde bg-superficie p-5">
        {enCurso && progreso.data ? (
          <>
            <h2 className="font-semibold">Revisando con IA…</h2>
            <Avance
              p={progreso.data}
              alCancelar={() => cancelar.mutate()}
              cancelando={cancelar.isPending || cancelar.isSuccess}
              activo={veredicto}
              alSeleccionar={seleccionarVeredicto}
            />
          </>
        ) : (
          <>
            <h2 className="font-semibold">Revisar los documentos pendientes</h2>
            <p className="mt-1 text-sm text-texto-suave">
              Cada documento toma unos segundos; se revisan varios a la vez. Los archivos idénticos se confirman sin usar IA.
            </p>
            {resumen.isError ? (
              <p role="alert" className="mt-3 text-sm text-error">
                No se pudo consultar el estado de la revisión ({mensaje(resumen.error)}). Revisa que el backend esté actualizado y en ejecución.
              </p>
            ) : (
              <button
                type="button"
                className={`${botonPrincipal} mt-3 px-4 py-2`}
                disabled={!r?.ia_disponible || !r?.pendientes || iniciar.isPending}
                onClick={() => iniciar.mutate()}
              >
                {iniciar.isPending ? "Iniciando…" : !r ? "Cargando…" : r.pendientes ? `Revisar ${formatNumero(r.pendientes)} pendientes con IA` : "No hay documentos pendientes"}
              </button>
            )}
            {iniciar.isError && <p className="mt-2 text-sm text-error">{mensaje(iniciar.error)}</p>}
            {progreso.data && ["fallido", "cancelado"].includes(progreso.data.estado) && (
              <p className={`mt-3 text-sm ${progreso.data.estado === "fallido" ? "text-error" : "text-texto-suave"}`}>
                {progreso.data.estado === "fallido" ? progreso.data.mensaje ?? "La revisión falló." : "La última revisión se canceló."}
              </p>
            )}
            {r && Object.keys(r.por_veredicto ?? {}).length > 0 && (
              <div className="mt-4 border-t border-borde pt-3" aria-label="Resultados de la revisión">
                <p className="text-sm font-semibold">
                  Resultados de la revisión
                  {progreso.data?.fin && <span className="font-normal text-texto-suave"> · última el {formatFechaHora(progreso.data.fin)}</span>}
                </p>
                <Conteo porVeredicto={r.por_veredicto} activo={veredicto} alSeleccionar={seleccionarVeredicto} />
                <p className="mt-2 text-xs text-texto-suave">Elige un resultado para ver esos documentos.</p>
              </div>
            )}
          </>
        )}
      </section>

      <div ref={lista} role="tablist" aria-label="Documentos" className="mt-8 flex scroll-mt-4 flex-wrap gap-1 border-b border-borde">
        {PESTANAS.map((p) => (
          <button
            key={p.id}
            role="tab"
            type="button"
            aria-selected={!veredicto && pestana === p.id}
            onClick={() => {
              setPestana(p.id);
              setVeredicto(null);
              setPagina(1);
            }}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${!veredicto && pestana === p.id ? "border-vidrio text-texto" : "border-transparent text-texto-suave hover:text-texto"}`}
          >
            {p.texto}
            {conteos[p.id] !== undefined && <span className="ml-1.5 text-texto-suave tabular-nums">{formatNumero(conteos[p.id] as number)}</span>}
          </button>
        ))}
      </div>

      {veredicto && (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-md bg-hundido px-4 py-2.5 text-sm">
          <span>
            Mostrando <span className={`rounded-full px-2 py-0.5 font-medium ${VEREDICTOS[veredicto].clase}`}>{VEREDICTOS[veredicto].texto}</span>
            {listado.data && <span className="text-texto-suave"> · {formatNumero(listado.data.total)} documentos, los que esperan una decisión primero</span>}
          </span>
          <button type="button" className="font-medium text-vidrio hover:underline" onClick={() => setVeredicto(null)}>
            Quitar filtro
          </button>
        </div>
      )}

      <section role="tabpanel" aria-label={veredicto ? VEREDICTOS[veredicto].texto : PESTANAS.find((p) => p.id === pestana)?.texto} className="mt-4">
        {listado.isPending ? (
          <EstadoCarga />
        ) : listado.isError ? (
          <EstadoError mensaje={mensaje(listado.error)} alReintentar={() => listado.refetch()} />
        ) : listado.data.items.length === 0 ? (
          <EstadoVacio
            titulo={pestana === "por_decidir" ? "No hay decisiones pendientes" : "No hay documentos en esta lista"}
            descripcion={pestana === "por_decidir" ? "Cuando la IA encuentre versiones modificadas o cotizaciones distintas, aparecerán aquí." : undefined}
          />
        ) : (
          <>
            <ul className={`space-y-3 ${listado.isPlaceholderData ? "opacity-60" : ""}`}>
              {listado.data.items.map((d) => (
                <TarjetaDocumento key={d.id} d={d} alTerminar={refrescar} />
              ))}
            </ul>
            <Paginacion pagina={pagina} tamano={20} total={listado.data.total} alCambiar={setPagina} />
          </>
        )}
      </section>
    </>
  );
}
