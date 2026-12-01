import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, type TooltipProps } from "recharts";
import type { FiltrosMetricas, MetricaPeriodo, MetricasResumen } from "../api/types";
import { BarraActualizacion } from "../components/BarraActualizacion";
import { Campo, Encabezado, Selector } from "../components/Controles";
import { Distribucion } from "../components/Distribucion";
import { EstadoCarga, EstadoError, EstadoVacio } from "../components/Estados";
import { FiltrosAtributos, resumenProducto } from "../components/FiltrosAtributos";
import { useAnios, useClientes, useCotizaciones, useDistribucion, useMetricasPeriodo, useMetricasResumen } from "../hooks/consultas";
import { useTitulo } from "../hooks/useTitulo";
import { escribirFiltros, escribirFiltrosResumen, hayFiltrosAtributo, leerFiltrosResumen } from "../lib/filtros";
import { formatCLP, formatCLPCorto, formatFecha, formatNumero, formatPeriodo, plural } from "../lib/format";
import { completarMeses, montoPromedio } from "../lib/metricas";

const MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const porcentaje = (parte: number, total: number) => (total > 0 ? Math.round((parte / total) * 100) : 0);
const nombrePeriodo = (periodo: string) => {
  const [a, m] = periodo.split("-");
  return m ? `${MESES_LARGOS[Number(m) - 1]} de ${a}` : a;
};

/** Variación frente al año anterior, en palabras: "12 % más que en 2024". */
function Variacion({ actual, previo, anioPrevio, formato }: { actual: number; previo: number | undefined; anioPrevio: number; formato: (n: number) => string }) {
  if (previo === undefined) return null;
  if (previo === 0) return <span>En {anioPrevio} no hubo registros</span>;
  const cambio = Math.round(((actual - previo) / previo) * 100);
  const flecha = cambio > 0 ? "▲" : cambio < 0 ? "▼" : "=";
  return (
    <span title={`${anioPrevio}: ${formato(previo)}`}>
      {flecha} {cambio === 0 ? "igual que" : `${Math.abs(cambio)} % ${cambio > 0 ? "más" : "menos"} que`} en {anioPrevio}
    </span>
  );
}

function Cifra({ etiqueta, valor, explicacion, extra }: { etiqueta: string; valor: string; explicacion: string; extra?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-lg border border-borde bg-superficie px-4 py-3.5">
      <dt className="text-sm font-medium text-texto-suave">{etiqueta}</dt>
      <dd className="cifra mt-1 truncate text-[1.6rem] leading-tight font-semibold md:text-[1.85rem]">{valor}</dd>
      <dd className="mt-1 text-sm text-texto-suave">{explicacion}</dd>
      {extra && <dd className="mt-1 text-sm font-medium text-texto">{extra}</dd>}
    </div>
  );
}

function InfoPeriodo({ active, payload, conAnio }: TooltipProps<number, string> & { conAnio: boolean }) {
  const d = payload?.[0]?.payload as MetricaPeriodo | undefined;
  if (!active || !d) return null;
  return (
    <div className="rounded-md border border-borde bg-superficie px-3 py-2 text-sm shadow-sm">
      <p className="font-semibold capitalize">{formatPeriodo(d.periodo, conAnio)}</p>
      <p className="cifra">{formatCLP(d.monto_neto)} sin IVA</p>
      <p className="text-texto-suave">{plural(d.cantidad, "cotización", "cotizaciones")}</p>
    </div>
  );
}

export function DashboardPage() {
  const [params, setParams] = useSearchParams();
  const filtros = leerFiltrosResumen(params);
  useTitulo("Resumen");
  const anioActual = new Date().getFullYear();
  const [medida, setMedida] = useState<"monto_neto" | "cantidad">("monto_neto");

  const anios = useAnios();
  const clientes = useClientes();
  const resumen = useMetricasResumen(filtros);
  // El año anterior, para comparar (solo cuando se mira un año).
  const anioPrevio = filtros.anio ? filtros.anio - 1 : 0;
  const previo = useMetricasResumen({ ...filtros, anio: anioPrevio }, { enabled: !!filtros.anio });
  const periodo = useMetricasPeriodo({ ...filtros, granularidad: filtros.anio ? "mes" : "anio" });
  // Mismo límite que las tablas de abajo, para reutilizar las consultas.
  const materiales = useDistribucion({ ...filtros, dimension: "material", limite: 8 });
  const productos = useDistribucion({ ...filtros, dimension: "producto", limite: 8 });
  const comunas = useDistribucion({ ...filtros, dimension: "comuna", limite: 10 });
  const ultimas = useCotizaciones({ ...filtros, page: 1, page_size: 5 });

  const actualizar = (cambios: Partial<FiltrosMetricas>) => setParams(escribirFiltrosResumen({ ...filtros, ...cambios }));
  const opcionesAnio = [...new Set([...(anios.data ?? []), anioActual])].sort((a, b) => b - a);
  const serie = filtros.anio && periodo.data ? completarMeses(filtros.anio, periodo.data) : (periodo.data ?? []);
  const nombreCliente = clientes.data?.find((c) => c.id === filtros.cliente_id)?.nombre;
  const alcance = [filtros.anio ? `en ${filtros.anio}` : "en todos los años", nombreCliente && `de ${nombreCliente}`].filter(Boolean).join(" ");
  const enlaceListado = `/cotizaciones?${escribirFiltros({ ...filtros }).toString()}`;
  const comparar = filtros.anio && previo.data && !previo.isPlaceholderData ? previo.data : undefined;
  // El año en curso aún no termina: compararlo con un año completo engañaría en las tarjetas.
  const compararTarjetas = filtros.anio !== anioActual ? comparar : undefined;

  return (
    <>
      <Encabezado
        titulo="Resumen"
        descripcion="Cuánto, qué y a quién se está cotizando. Los montos son sin IVA, salvo que se indique; una cotización no es una venta cerrada."
        extra={<BarraActualizacion />}
      />

      <section aria-label="Filtros del resumen" className="mb-3 grid gap-3 sm:grid-cols-[11rem_minmax(0,22rem)]">
        <Campo etiqueta="Período" id="anio-resumen">
          <Selector id="anio-resumen" value={filtros.anio ?? "todos"} onChange={(e) => actualizar({ anio: e.target.value === "todos" ? undefined : Number(e.target.value) })}>
            {opcionesAnio.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
            <option value="todos">Todos los años</option>
          </Selector>
        </Campo>
        <Campo etiqueta="Cliente" id="cliente-resumen">
          <Selector id="cliente-resumen" value={filtros.cliente_id ?? ""} onChange={(e) => actualizar({ cliente_id: e.target.value ? Number(e.target.value) : undefined })}>
            <option value="">Todos los clientes</option>
            {clientes.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </Selector>
        </Campo>
      </section>

      <details className="mb-6 rounded-lg border border-borde bg-superficie" open={hayFiltrosAtributo(filtros)}>
        <summary className="cursor-pointer px-4 py-2.5 font-medium select-none">Filtrar por material, vidrio, comuna o vendedor</summary>
        <section aria-label="Filtros por atributo" className="grid gap-3 border-t border-borde p-4 sm:grid-cols-3 lg:grid-cols-6">
          <FiltrosAtributos prefijo="res" valores={filtros} alCambiar={actualizar} />
        </section>
      </details>

      {resumen.isError ? (
        <EstadoError mensaje={resumen.error.message} alReintentar={() => resumen.refetch()} />
      ) : !resumen.data ? (
        <EstadoCarga mensaje="Calculando métricas…" />
      ) : resumen.data.total_cotizaciones === 0 ? (
        <EstadoVacio
          titulo={`No hay cotizaciones registradas ${alcance}`}
          descripcion="Cuando se suba un PDF a la carpeta de Google Drive aparecerá aquí después de procesarse."
          accion={
            <button type="button" className="font-medium text-vidrio hover:underline" onClick={() => setParams({ anio: "todos" })}>
              Ver todos los años y clientes
            </button>
          }
        />
      ) : (
        <div className={resumen.isPlaceholderData ? "opacity-60 transition-opacity" : ""}>
          <EnPocasPalabras
            r={resumen.data}
            alcance={alcance}
            anio={filtros.anio}
            anioActual={anioActual}
            previo={comparar}
            mejorMes={filtros.anio ? [...serie].sort((a, b) => b.monto_neto - a.monto_neto)[0] : undefined}
            material={materiales.data?.[0]}
            producto={productos.data?.[0]}
            comuna={comunas.data?.[0]}
          />

          <section aria-label="Indicadores" className="mt-6">
            <h2 className="sr-only">Indicadores</h2>
            <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Cifra
                etiqueta="Cotizaciones"
                valor={formatNumero(resumen.data.total_cotizaciones)}
                explicacion="Presupuestos enviados a clientes"
                extra={compararTarjetas && <Variacion actual={resumen.data.total_cotizaciones} previo={compararTarjetas.total_cotizaciones} anioPrevio={anioPrevio} formato={formatNumero} />}
              />
              <Cifra
                etiqueta="Clientes"
                valor={formatNumero(resumen.data.clientes_unicos)}
                explicacion="Personas o empresas distintas que pidieron cotización"
                extra={compararTarjetas && <Variacion actual={resumen.data.clientes_unicos} previo={compararTarjetas.clientes_unicos} anioPrevio={anioPrevio} formato={formatNumero} />}
              />
              <Cifra
                etiqueta="Monto cotizado"
                valor={formatCLPCorto(resumen.data.monto_neto_total)}
                explicacion={`${formatCLP(resumen.data.monto_neto_total)} sin IVA`}
                extra={compararTarjetas && <Variacion actual={resumen.data.monto_neto_total} previo={compararTarjetas.monto_neto_total} anioPrevio={anioPrevio} formato={formatCLP} />}
              />
              <Cifra
                etiqueta="Valor promedio"
                valor={formatCLPCorto(montoPromedio(resumen.data.monto_neto_total, resumen.data.total_cotizaciones))}
                explicacion="Lo que vale una cotización típica, sin IVA"
              />
              <Cifra etiqueta="Total con IVA" valor={formatCLPCorto(resumen.data.monto_total)} explicacion={`${formatCLP(resumen.data.monto_total)}: lo que pagaría el cliente`} />
              <Cifra
                etiqueta="Superficie cotizada"
                valor={`${formatNumero(Math.round(resumen.data.m2_cotizados))} m²`}
                explicacion={
                  resumen.data.m2_cotizados > 0
                    ? `De ventanas y vidrios con medidas; ${formatCLP(Math.round(resumen.data.monto_neto_total / resumen.data.m2_cotizados))} por m² aprox.`
                    : "Solo cuenta los ítems que indican medidas"
                }
              />
              <Cifra
                etiqueta="Incluyen instalación"
                valor={`${porcentaje(resumen.data.cotizaciones_con_instalacion, resumen.data.total_cotizaciones)} %`}
                explicacion={`${plural(resumen.data.cotizaciones_con_instalacion, "cotización incluye", "cotizaciones incluyen")} instalación o traslado`}
              />
              <Cifra
                etiqueta="Con descuento"
                valor={`${porcentaje(resumen.data.cotizaciones_con_descuento, resumen.data.total_cotizaciones)} %`}
                explicacion={
                  resumen.data.descuento_total > 0
                    ? `${formatCLP(resumen.data.descuento_total)} descontados en ${plural(resumen.data.cotizaciones_con_descuento, "cotización", "cotizaciones")}`
                    : "No se registraron descuentos"
                }
              />
            </dl>
            <Link to={enlaceListado} className="mt-3 inline-block text-sm font-medium text-vidrio hover:underline">
              Ver las {plural(resumen.data.total_cotizaciones, "cotización", "cotizaciones")} {alcance}
            </Link>
          </section>

          <section aria-labelledby="titulo-periodo" className="mt-10">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 id="titulo-periodo" className="text-lg font-semibold">
                  {filtros.anio ? `Mes a mes en ${filtros.anio}` : "Año a año"}
                </h2>
                <p className="text-sm text-texto-suave">
                  {medida === "monto_neto" ? "Monto cotizado sin IVA" : "Cantidad de cotizaciones"} en cada {filtros.anio ? "mes" : "año"}. Pasa el cursor sobre una barra para ver el detalle.
                </p>
              </div>
              <div role="group" aria-label="Qué mostrar en el gráfico" className="flex rounded-md border border-borde-fuerte p-0.5 text-sm">
                {(
                  [
                    ["monto_neto", "Monto"],
                    ["cantidad", "Cantidad"],
                  ] as const
                ).map(([valor, texto]) => (
                  <button
                    key={valor}
                    type="button"
                    aria-pressed={medida === valor}
                    onClick={() => setMedida(valor)}
                    className={`rounded px-3 py-1 font-medium ${medida === valor ? "bg-vidrio text-white dark:text-fondo" : "text-texto-suave hover:text-texto"}`}
                  >
                    {texto}
                  </button>
                ))}
              </div>
            </div>
            {periodo.isError ? (
              <EstadoError mensaje={periodo.error.message} alReintentar={() => periodo.refetch()} />
            ) : (
              <>
                <div className="mt-4 h-72" aria-hidden>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={serie} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
                      <CartesianGrid vertical={false} stroke="var(--c-borde)" />
                      <XAxis dataKey="periodo" interval={0} tickFormatter={(p: string) => formatPeriodo(p)} tick={{ fill: "var(--c-texto-suave)", fontSize: 12 }} axisLine={{ stroke: "var(--c-borde-fuerte)" }} tickLine={false} />
                      <YAxis
                        tickFormatter={medida === "monto_neto" ? formatCLPCorto : formatNumero}
                        tick={{ fill: "var(--c-texto-suave)", fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                        width={72}
                        allowDecimals={false}
                      />
                      <Tooltip cursor={{ fill: "var(--c-hundido)" }} content={<InfoPeriodo conAnio={!filtros.anio} />} />
                      <Bar dataKey={medida} fill="var(--c-vidrio)" radius={[4, 4, 0, 0]} maxBarSize={44} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                {/* Alternativa accesible al gráfico: los mismos datos como tabla para lectores de pantalla. */}
                <div className="sr-only">
                  <table>
                    <caption>{filtros.anio ? `Cotizaciones por mes, ${filtros.anio}` : "Cotizaciones por año"}</caption>
                    <thead>
                      <tr>
                        <th scope="col">Período</th>
                        <th scope="col">Cotizaciones</th>
                        <th scope="col">Monto neto</th>
                      </tr>
                    </thead>
                    <tbody>
                      {serie.map((p) => (
                        <tr key={p.periodo}>
                          <th scope="row">{formatPeriodo(p.periodo, true)}</th>
                          <td>{p.cantidad}</td>
                          <td>{formatCLP(p.monto_neto)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>

          <section className="mt-10" aria-labelledby="titulo-que">
            <h2 id="titulo-que" className="text-lg font-semibold">
              ¿Qué se cotiza?
            </h2>
            <p className="text-sm text-texto-suave">
              Monto sin IVA y cantidad de cotizaciones {alcance}. La barra más larga es la que más dinero suma. Elige una fila para ver esas cotizaciones.
            </p>
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Distribucion titulo="Por material" dimension="material" filtros={filtros} />
              <Distribucion titulo="Por tipo de vidrio" dimension="vidrio" filtros={filtros} />
              <Distribucion titulo="Por color" dimension="color" filtros={filtros} />
              <Distribucion titulo="Productos más cotizados" dimension="producto" filtros={filtros} unidad="unidad" unidadPlural="unidades" />
            </div>
          </section>

          <section className="mt-10" aria-labelledby="titulo-quien">
            <h2 id="titulo-quien" className="text-lg font-semibold">
              ¿A quién, dónde y quién vende?
            </h2>
            <p className="text-sm text-texto-suave">Los clientes, comunas y vendedores con más monto cotizado {alcance}.</p>
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Distribucion titulo="Clientes con más monto cotizado" dimension="cliente" filtros={filtros} limite={10} />
              <Distribucion titulo="Comunas" dimension="comuna" filtros={filtros} limite={10} />
              <Distribucion titulo="Por vendedor" dimension="vendedor" filtros={filtros} />
              <Distribucion titulo="Tipo de cliente" dimension="tipo_cliente" filtros={filtros} />
            </div>
          </section>

          <section className="mt-10" aria-labelledby="titulo-ultimas">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 id="titulo-ultimas" className="text-lg font-semibold">
                  Últimas cotizaciones
                </h2>
                <p className="text-sm text-texto-suave">Las 5 más recientes {alcance}.</p>
              </div>
              <Link to={enlaceListado} className="text-sm font-medium text-vidrio hover:underline">
                Ver todas
              </Link>
            </div>
            {ultimas.data && ultimas.data.items.length > 0 && (
              <div className="mt-3 overflow-x-auto rounded-lg border border-borde bg-superficie">
                <table className="w-full min-w-[40rem] text-left text-sm">
                  <thead className="border-b border-borde text-texto-suave">
                    <tr>
                      <th scope="col" className="px-4 py-2.5 font-medium">Número</th>
                      <th scope="col" className="px-4 py-2.5 font-medium">Fecha</th>
                      <th scope="col" className="px-4 py-2.5 font-medium">Cliente</th>
                      <th scope="col" className="px-4 py-2.5 font-medium">Producto</th>
                      <th scope="col" className="px-4 py-2.5 text-right font-medium">Total con IVA</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {ultimas.data.items.map((c) => (
                      <tr key={c.id}>
                        <td className="px-4 py-2.5">
                          <Link to={`/cotizaciones/${c.id}`} className="font-semibold text-vidrio hover:underline">
                            {c.numero}
                          </Link>
                        </td>
                        <td className="px-4 py-2.5 whitespace-nowrap tabular-nums">{formatFecha(c.fecha)}</td>
                        <td className="max-w-[16rem] truncate px-4 py-2.5">{c.cliente.nombre}</td>
                        <td className="px-4 py-2.5 whitespace-nowrap text-texto-suave">{resumenProducto(c) || "—"}</td>
                        <td className="px-4 py-2.5 text-right whitespace-nowrap tabular-nums">{formatCLP(c.total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}

/** Resumen en lenguaje simple: lo más importante en tres o cuatro frases. */
function EnPocasPalabras({
  r,
  alcance,
  anio,
  anioActual,
  previo,
  mejorMes,
  material,
  producto,
  comuna,
}: {
  r: MetricasResumen;
  alcance: string;
  anio?: number;
  anioActual: number;
  previo?: MetricasResumen;
  mejorMes?: MetricaPeriodo;
  material?: { clave: string; monto_neto: number };
  producto?: { clave: string; cantidad: number };
  comuna?: { clave: string; cantidad: number };
}) {
  const B = ({ children }: { children: ReactNode }) => <strong className="font-semibold text-texto">{children}</strong>;
  const frases: ReactNode[] = [
    <>
      {alcance.charAt(0).toUpperCase() + alcance.slice(1)} se hicieron <B>{plural(r.total_cotizaciones, "cotización", "cotizaciones")}</B> a{" "}
      <B>{plural(r.clientes_unicos, "cliente", "clientes")}</B>, por <B>{formatCLP(r.monto_neto_total)}</B> sin IVA ({formatCLP(r.monto_total)} con IVA). En promedio, cada cotización vale{" "}
      <B>{formatCLP(montoPromedio(r.monto_neto_total, r.total_cotizaciones))}</B>.
    </>,
  ];
  if (anio && previo && previo.total_cotizaciones > 0) {
    const cambio = Math.round(((r.monto_neto_total - previo.monto_neto_total) / previo.monto_neto_total) * 100);
    frases.push(
      anio === anioActual ? (
        <>
          En todo {anio - 1} se cotizaron {formatCLP(previo.monto_neto_total)} en {plural(previo.total_cotizaciones, "cotización", "cotizaciones")}; {anio} aún está en curso.
        </>
      ) : (
        <>
          Frente a {anio - 1}, el monto cotizado {cambio === 0 ? "se mantuvo" : <>{cambio > 0 ? "subió" : "bajó"} un <B>{Math.abs(cambio)} %</B></>}.
        </>
      ),
    );
  }
  if (mejorMes && mejorMes.monto_neto > 0) {
    frases.push(
      <>
        El mes con más monto fue <B>{nombrePeriodo(mejorMes.periodo)}</B>, con {formatCLP(mejorMes.monto_neto)} en {plural(mejorMes.cantidad, "cotización", "cotizaciones")}.
      </>,
    );
  }
  const partes: ReactNode[] = [];
  if (material) partes.push(<>el material más cotizado es <B>{material.clave}</B> ({porcentaje(material.monto_neto, r.monto_neto_total)} % del monto)</>);
  if (producto) partes.push(<>el producto más pedido es <B>{producto.clave.toLowerCase()}</B> ({plural(producto.cantidad, "unidad", "unidades")})</>);
  if (comuna) partes.push(<>la comuna con más cotizaciones es <B>{comuna.clave}</B></>);
  if (partes.length) {
    frases.push(
      <>
        {partes.map((p, i) => (
          <span key={i}>
            {i === 0 ? "" : i === partes.length - 1 ? " y " : ", "}
            {p}
          </span>
        ))}
        .
      </>,
    );
  }

  return (
    <section aria-labelledby="titulo-pocas-palabras" className="rounded-lg border border-vidrio/30 bg-vidrio-tenue/50 px-5 py-4">
      <h2 id="titulo-pocas-palabras" className="font-semibold text-vidrio-fuerte">
        En pocas palabras
      </h2>
      <div className="mt-1.5 space-y-1 leading-relaxed text-texto-suave">
        {frases.map((f, i) => (
          <p key={i} className="first-letter:uppercase">
            {f}
          </p>
        ))}
      </div>
    </section>
  );
}
