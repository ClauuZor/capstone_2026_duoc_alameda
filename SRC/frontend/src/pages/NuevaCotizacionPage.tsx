import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { CampoDetectado, CotizacionDetalle, CotizacionNueva } from "../api/types";
import { Campo, Encabezado, Entrada } from "../components/Controles";
import { useCampos, useClientes } from "../hooks/consultas";
import { useTitulo } from "../hooks/useTitulo";
import { formatCLP } from "../lib/format";
import { normalizarRut } from "../lib/rut";

interface Fila {
  clave: number;
  denominacion: string;
  descripcion: string;
  /** Medidas en centímetros, como se escriben en el taller. */
  ancho: string;
  alto: string;
  cantidad: string;
  precio: string;
}

const pad = (n: number) => String(n).padStart(2, "0");
/** Fecha local "YYYY-MM-DD" (toISOString usaría UTC y en Chile podría dar el día siguiente). */
const fechaLocal = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const enDias = (dias: number) => {
  const d = new Date();
  d.setDate(d.getDate() + dias);
  return fechaLocal(d);
};

/** "1,5" o "1.5" → 1.5 (cantidades y medidas). */
const decimal = (s: string) => (s.trim() === "" ? NaN : Number(s.trim().replace(",", ".")));
/** "$ 150.000" → 150000 (montos en pesos, sin decimales). */
const pesos = (s: string) => {
  const digitos = s.replace(/\D/g, "");
  return digitos === "" ? NaN : Number(digitos);
};

let siguienteClave = 1;
const filaVacia = (): Fila => ({ clave: siguienteClave++, denominacion: "", descripcion: "", ancho: "", alto: "", cantidad: "1", precio: "" });
const vacia = (f: Fila) => !f.descripcion.trim() && !f.precio.trim() && !f.denominacion.trim() && !f.ancho.trim() && !f.alto.trim();
const subtotalDe = (f: Fila) => {
  const cantidad = decimal(f.cantidad);
  const precio = pesos(f.precio);
  return Number.isFinite(cantidad) && Number.isFinite(precio) ? Math.round(cantidad * precio) : 0;
};
const cm = (metros: number | null) => (metros === null ? "" : String(Math.round(metros * 1000) / 10).replace(".", ","));

/** Estado inicial; con `base` se copia una cotización existente (nuevo número y fechas de hoy). */
function inicial(base?: CotizacionDetalle) {
  return {
    numero: "",
    fecha: fechaLocal(new Date()),
    vencimiento: enDias(15),
    nombre: base?.cliente.nombre ?? "",
    rut: base?.cliente.rut ?? "",
    telefono: base?.cliente_telefono ?? "",
    email: base?.cliente_email ?? "",
    proyecto: base?.proyecto ?? "",
    direccion: base?.direccion ?? "",
    /** Valores de los atributos de la empresa, por clave ({material: "PVC"}). */
    atributos: { ...(base?.atributos ?? {}) } as Record<string, string>,
    /** Atributos nuevos que agrega la persona ("Modelo: Nórdico"). */
    nuevos: [] as AtributoNuevo[],
    descuento: base?.descuento ? String(base.descuento) : "",
    filas: base?.items.length
      ? base.items.map((it) => ({
          clave: siguienteClave++,
          denominacion: it.denominacion ?? "",
          descripcion: it.descripcion,
          ancho: cm(it.ancho_m),
          alto: cm(it.alto_m),
          cantidad: String(it.cantidad).replace(".", ","),
          precio: String(it.precio_unitario),
        }))
      : [filaVacia()],
  };
}

type Formulario = ReturnType<typeof inicial>;

interface AtributoNuevo {
  clave: number;
  nombre: string;
  valor: string;
}

function Seccion({ titulo, descripcion, children }: { titulo: string; descripcion?: string; children: ReactNode }) {
  const id = `seccion-${titulo.toLowerCase().replace(/\W+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="rounded-lg border border-borde bg-superficie p-4 md:p-5">
      <h2 id={id} className="font-semibold">
        {titulo}
      </h2>
      {descripcion && <p className="text-sm text-texto-suave">{descripcion}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** {nombre del campo: valor}: los existentes con su nombre legible y los nuevos con el que escribió la persona. */
function atributosParaEnviar(f: Formulario, campos: CampoDetectado[]): Record<string, string> {
  const resultado: Record<string, string> = {};
  for (const [clave, valor] of Object.entries(f.atributos)) {
    if (valor.trim()) resultado[campos.find((c) => c.clave === clave)?.etiqueta ?? clave] = valor.trim();
  }
  for (const nuevo of f.nuevos) {
    if (nuevo.nombre.trim() && nuevo.valor.trim()) resultado[nuevo.nombre.trim()] = nuevo.valor.trim();
  }
  return resultado;
}

/** Revisa el formulario; devuelve los errores para mostrarlos o los datos listos para enviar. */
function validar(f: Formulario, campos: CampoDetectado[]): { errores: string[]; datos?: CotizacionNueva } {
  const errores: string[] = [];
  if (f.nombre.trim().length < 2) errores.push("Escribe el nombre del cliente.");
  const rut = f.rut.trim() ? normalizarRut(f.rut) : null;
  if (f.rut.trim() && !rut) errores.push("El RUT del cliente no es válido (revisa el dígito verificador).");

  const filas = f.filas.filter((fila) => !vacia(fila));
  if (filas.length === 0) errores.push("Agrega al menos un ítem con descripción y precio.");
  filas.forEach((fila, i) => {
    const n = i + 1;
    if (!fila.descripcion.trim()) errores.push(`Ítem ${n}: falta la descripción.`);
    if (!(decimal(fila.cantidad) > 0)) errores.push(`Ítem ${n}: la cantidad debe ser mayor que 0.`);
    if (!Number.isFinite(pesos(fila.precio))) errores.push(`Ítem ${n}: falta el precio unitario.`);
    for (const [valor, nombre] of [
      [fila.ancho, "ancho"],
      [fila.alto, "alto"],
    ] as const) {
      if (valor.trim() && !(decimal(valor) > 0 && decimal(valor) <= 5000)) errores.push(`Ítem ${n}: el ${nombre} debe ser un número en centímetros.`);
    }
  });

  const bruto = filas.reduce((s, fila) => s + subtotalDe(fila), 0);
  const descuento = f.descuento.trim() ? pesos(f.descuento) : 0;
  if (!Number.isFinite(descuento)) errores.push("El descuento debe ser un monto en pesos.");
  else if (descuento > bruto) errores.push("El descuento no puede ser mayor que el subtotal.");
  if (!f.fecha) errores.push("Indica la fecha de emisión.");
  if (f.vencimiento && f.fecha && f.vencimiento < f.fecha) errores.push("La fecha de vencimiento no puede ser anterior a la de emisión.");
  for (const nuevo of f.nuevos) {
    if (nuevo.valor.trim() && !nuevo.nombre.trim()) errores.push(`Falta el nombre de la característica «${nuevo.valor.trim()}».`);
  }
  if (errores.length) return { errores };

  const texto = (s: string) => s.trim() || null;
  const metros = (s: string) => (s.trim() ? Math.round(decimal(s) * 10) / 1000 : null);
  return {
    errores,
    datos: {
      numero: texto(f.numero),
      fecha: f.fecha,
      fecha_vencimiento: texto(f.vencimiento),
      cliente: { nombre: f.nombre.trim(), rut, telefono: texto(f.telefono), email: texto(f.email) },
      proyecto: texto(f.proyecto),
      direccion: texto(f.direccion),
      atributos: atributosParaEnviar(f, campos),
      descuento,
      items: filas.map((fila) => ({
        descripcion: fila.descripcion.trim(),
        cantidad: decimal(fila.cantidad),
        precio_unitario: pesos(fila.precio),
        denominacion: texto(fila.denominacion),
        ancho_m: metros(fila.ancho),
        alto_m: metros(fila.alto),
      })),
    },
  };
}

export function NuevaCotizacionPage() {
  const ubicacion = useLocation();
  const base = (ubicacion.state as { base?: CotizacionDetalle } | null)?.base;
  useTitulo("Nueva cotización");
  const navegar = useNavigate();
  const queryClient = useQueryClient();
  const clientes = useClientes();
  const campos = useCampos();
  const siguiente = useQuery({ queryKey: ["cotizaciones", "siguiente-numero"], queryFn: () => api.siguienteNumero(), staleTime: 0 });

  const [f, setF] = useState<Formulario>(() => inicial(base));
  const [errores, setErrores] = useState<string[]>([]);
  const cambiar = <K extends keyof Formulario>(campo: K, valor: Formulario[K]) => setF((actual) => ({ ...actual, [campo]: valor }));
  const cambiarNuevo = (clave: number, cambios: Partial<AtributoNuevo>) =>
    setF((actual) => ({ ...actual, nuevos: actual.nuevos.map((n) => (n.clave === clave ? { ...n, ...cambios } : n)) }));
  // Los atributos útiles de la empresa, más los que traiga la cotización copiada aunque sean poco frecuentes.
  const camposDelFormulario = useMemo(() => {
    const todos = campos.data ?? [];
    const relevantes = todos.filter((c) => c.relevante);
    const deLaBase = Object.keys(base?.atributos ?? {})
      .filter((clave) => !relevantes.some((c) => c.clave === clave))
      .map(
        (clave): CampoDetectado =>
          todos.find((c) => c.clave === clave) ?? { clave, etiqueta: clave.charAt(0).toUpperCase() + clave.slice(1).replace(/_/g, " "), cotizaciones: 0, valores_distintos: 0, relevante: false, opciones: [] },
      );
    return [...relevantes, ...deLaBase];
  }, [campos.data, base]);
  const cambiarFila = (clave: number, cambios: Partial<Fila>) =>
    setF((actual) => ({ ...actual, filas: actual.filas.map((fila) => (fila.clave === clave ? { ...fila, ...cambios } : fila)) }));

  const existente = useMemo(() => clientes.data?.find((c) => c.nombre.toLowerCase() === f.nombre.trim().toLowerCase()), [clientes.data, f.nombre]);

  const crear = useMutation({
    mutationFn: (datos: CotizacionNueva) => api.crearCotizacion(datos),
    onSuccess: async (creada) => {
      await Promise.all(["cotizaciones", "metricas", "clientes", "anios", "campos"].map((clave) => queryClient.invalidateQueries({ queryKey: [clave] })));
      navegar(`/cotizaciones/${creada.id}`, { state: { creada: true } });
    },
  });

  const bruto = f.filas.reduce((s, fila) => s + subtotalDe(fila), 0);
  const descuento = Number.isFinite(pesos(f.descuento)) ? pesos(f.descuento) : 0;
  const neto = Math.max(0, bruto - descuento);
  const iva = Math.round(neto * 0.19);

  function enviar(e: FormEvent) {
    e.preventDefault();
    const { errores: lista, datos } = validar(f, campos.data ?? []);
    setErrores(lista);
    if (datos) crear.mutate(datos);
    // Lleva la vista a la lista de errores (después de que se muestre).
    else requestAnimationFrame(() => document.getElementById("errores-formulario")?.scrollIntoView?.({ behavior: "smooth", block: "center" }));
  }

  const listaOpciones = (id: string, valores: string[] | undefined) => (
    <datalist id={id}>
      {valores?.map((v) => (
        <option key={v} value={v} />
      ))}
    </datalist>
  );

  const celda = "h-9 w-full rounded border border-borde-fuerte bg-superficie px-2 text-sm focus:border-vidrio focus:outline-none";

  return (
    <>
      <div className="mb-4">
        <Link to="/cotizaciones" className="text-sm font-medium text-vidrio hover:underline">
          Volver a cotizaciones
        </Link>
      </div>
      <Encabezado
        titulo="Nueva cotización"
        descripcion={
          base
            ? `Copia de la cotización N° ${base.numero}: revisa los datos y guárdala con un número nuevo.`
            : "Completa los datos del cliente y los ítems. Al guardar podrás descargarla en PDF."
        }
      />

      <form onSubmit={enviar} noValidate className="space-y-5">
        {(errores.length > 0 || crear.isError) && (
          <div id="errores-formulario" role="alert" className="rounded-lg border border-error/40 bg-error-tenue px-4 py-3 text-error">
            <p className="font-semibold">No se pudo guardar la cotización</p>
            <ul className="mt-1 list-disc pl-5 text-sm">
              {errores.map((e) => (
                <li key={e}>{e}</li>
              ))}
              {crear.isError && <li>{crear.error.message}</li>}
            </ul>
          </div>
        )}

        <Seccion titulo="Cliente" descripcion="Si el cliente ya existe se usa el mismo, y la cotización queda en su historial.">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Campo etiqueta="Nombre o razón social *" id="cliente-nombre" className="sm:col-span-2 lg:col-span-1">
              <Entrada
                id="cliente-nombre"
                list="clientes-existentes"
                autoComplete="off"
                value={f.nombre}
                onChange={(e) => {
                  const nombre = e.target.value;
                  const encontrado = clientes.data?.find((c) => c.nombre.toLowerCase() === nombre.trim().toLowerCase());
                  setF((actual) => ({ ...actual, nombre, rut: encontrado?.rut && !actual.rut ? encontrado.rut : actual.rut }));
                }}
              />
              {listaOpciones(
                "clientes-existentes",
                clientes.data?.map((c) => c.nombre),
              )}
              {existente && <p className="mt-1 text-xs text-vidrio-fuerte">Cliente registrado: se agregará a su historial.</p>}
            </Campo>
            <Campo etiqueta="RUT" id="cliente-rut">
              <Entrada id="cliente-rut" placeholder="12.345.678-5" value={f.rut} onChange={(e) => cambiar("rut", e.target.value)} />
            </Campo>
            <Campo etiqueta="Teléfono" id="cliente-telefono">
              <Entrada id="cliente-telefono" type="tel" placeholder="+56 9 1234 5678" value={f.telefono} onChange={(e) => cambiar("telefono", e.target.value)} />
            </Campo>
            <Campo etiqueta="Correo" id="cliente-email">
              <Entrada id="cliente-email" type="email" value={f.email} onChange={(e) => cambiar("email", e.target.value)} />
            </Campo>
          </div>
        </Seccion>

        <Seccion titulo="Proyecto">
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo etiqueta="Descripción del proyecto" id="proyecto">
              <Entrada id="proyecto" placeholder="Ej.: habilitación de oficinas" value={f.proyecto} onChange={(e) => cambiar("proyecto", e.target.value)} />
            </Campo>
            <Campo etiqueta="Dirección" id="direccion">
              <Entrada id="direccion" value={f.direccion} onChange={(e) => cambiar("direccion", e.target.value)} />
            </Campo>
          </div>
        </Seccion>

        <Seccion
          titulo="Características"
          descripcion="Los datos que tu empresa usa para clasificar sus cotizaciones (se detectan solos de los PDF). Alimentan los filtros y el resumen: elige un valor ya usado o escribe uno nuevo."
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {camposDelFormulario.map((campo) => {
              const id = `atributo-${campo.clave}`;
              return (
                <Campo key={campo.clave} etiqueta={campo.etiqueta} id={id}>
                  <Entrada
                    id={id}
                    list={`opciones-${campo.clave}`}
                    autoComplete="off"
                    value={f.atributos[campo.clave] ?? ""}
                    onChange={(e) => setF((actual) => ({ ...actual, atributos: { ...actual.atributos, [campo.clave]: e.target.value } }))}
                  />
                  {listaOpciones(`opciones-${campo.clave}`, campo.opciones)}
                </Campo>
              );
            })}
          </div>
          {f.nuevos.map((nuevo, i) => (
            <div key={nuevo.clave} className="mt-3 grid gap-3 sm:grid-cols-[1fr_2fr_auto] sm:items-end">
              <Campo etiqueta="Nombre de la característica" id={`nuevo-nombre-${nuevo.clave}`}>
                <Entrada
                  id={`nuevo-nombre-${nuevo.clave}`}
                  placeholder="Ej.: Modelo, Forma de pago"
                  value={nuevo.nombre}
                  onChange={(e) => cambiarNuevo(nuevo.clave, { nombre: e.target.value })}
                />
              </Campo>
              <Campo etiqueta="Valor" id={`nuevo-valor-${nuevo.clave}`}>
                <Entrada id={`nuevo-valor-${nuevo.clave}`} value={nuevo.valor} onChange={(e) => cambiarNuevo(nuevo.clave, { valor: e.target.value })} />
              </Campo>
              <button
                type="button"
                aria-label={`Quitar característica nueva ${i + 1}`}
                onClick={() => setF((actual) => ({ ...actual, nuevos: actual.nuevos.filter((x) => x.clave !== nuevo.clave) }))}
                className="h-10 rounded px-3 text-lg text-texto-suave hover:bg-hundido hover:text-error"
              >
                ×
              </button>
            </div>
          ))}
          <button
            type="button"
            onClick={() => setF((actual) => ({ ...actual, nuevos: [...actual.nuevos, { clave: siguienteClave++, nombre: "", valor: "" }] }))}
            className="mt-2 rounded-md px-3 py-1.5 text-sm font-medium text-vidrio hover:bg-vidrio-tenue"
          >
            + Agregar otra característica
          </button>
        </Seccion>

        <Seccion titulo="Ítems" descripcion="Medidas en centímetros (opcionales). El subtotal de cada ítem es cantidad × precio unitario, sin IVA.">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[62rem] text-left text-sm">
              <thead className="text-texto-suave">
                <tr>
                  <th scope="col" className="w-8 pb-2 font-medium">#</th>
                  <th scope="col" className="w-20 pb-2 font-medium">Código</th>
                  <th scope="col" className="pb-2 font-medium">Descripción *</th>
                  <th scope="col" className="w-20 pb-2 font-medium">Ancho</th>
                  <th scope="col" className="w-20 pb-2 font-medium">Alto</th>
                  <th scope="col" className="w-20 pb-2 font-medium">Cant. *</th>
                  <th scope="col" className="w-32 pb-2 font-medium">Precio unit. *</th>
                  <th scope="col" className="w-28 pb-2 text-right font-medium">Subtotal</th>
                  <th scope="col" className="w-10 pb-2">
                    <span className="sr-only">Quitar</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {f.filas.map((fila, i) => {
                  const n = i + 1;
                  return (
                    <tr key={fila.clave} className="align-top">
                      <td className="py-1 pr-2 pt-3 text-texto-suave tabular-nums">{n}</td>
                      <td className="py-1 pr-2">
                        <input aria-label={`Código del ítem ${n}`} placeholder={i === 0 ? "V01" : undefined} className={celda} value={fila.denominacion} onChange={(e) => cambiarFila(fila.clave, { denominacion: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <input
                          aria-label={`Descripción del ítem ${n}`}
                          placeholder={i === 0 ? "Ej.: Corredera 2 hojas PVC termopanel" : undefined}
                          className={celda}
                          value={fila.descripcion}
                          onChange={(e) => cambiarFila(fila.clave, { descripcion: e.target.value })}
                        />
                      </td>
                      <td className="py-1 pr-2">
                        <input aria-label={`Ancho en cm del ítem ${n}`} inputMode="decimal" placeholder="cm" className={celda} value={fila.ancho} onChange={(e) => cambiarFila(fila.clave, { ancho: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <input aria-label={`Alto en cm del ítem ${n}`} inputMode="decimal" placeholder="cm" className={celda} value={fila.alto} onChange={(e) => cambiarFila(fila.clave, { alto: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <input aria-label={`Cantidad del ítem ${n}`} inputMode="decimal" className={celda} value={fila.cantidad} onChange={(e) => cambiarFila(fila.clave, { cantidad: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <input aria-label={`Precio unitario del ítem ${n}`} inputMode="numeric" placeholder="$" className={celda} value={fila.precio} onChange={(e) => cambiarFila(fila.clave, { precio: e.target.value })} />
                      </td>
                      <td className="py-1 pt-3 text-right whitespace-nowrap tabular-nums">{formatCLP(subtotalDe(fila))}</td>
                      <td className="py-1 pl-2 text-right">
                        <button
                          type="button"
                          aria-label={`Quitar ítem ${n}`}
                          disabled={f.filas.length === 1}
                          onClick={() => setF((actual) => ({ ...actual, filas: actual.filas.filter((x) => x.clave !== fila.clave) }))}
                          className="size-9 rounded text-lg text-texto-suave hover:bg-hundido hover:text-error disabled:invisible"
                        >
                          ×
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <button
            type="button"
            onClick={() => setF((actual) => ({ ...actual, filas: [...actual.filas, filaVacia()] }))}
            className="mt-2 rounded-md px-3 py-1.5 text-sm font-medium text-vidrio hover:bg-vidrio-tenue"
          >
            + Agregar ítem
          </button>
        </Seccion>

        <Seccion titulo="Condiciones y total">
          <div className="grid gap-5 md:grid-cols-[1fr_minmax(16rem,22rem)]">
            <div className="grid content-start gap-3 sm:grid-cols-2">
              <Campo etiqueta="Número de cotización" id="numero">
                <Entrada
                  id="numero"
                  value={f.numero}
                  placeholder={siguiente.data ? `Automático: ${siguiente.data.numero}` : "Automático"}
                  onChange={(e) => cambiar("numero", e.target.value)}
                />
              </Campo>
              <Campo etiqueta="Descuento ($)" id="descuento">
                <Entrada id="descuento" inputMode="numeric" placeholder="0" value={f.descuento} onChange={(e) => cambiar("descuento", e.target.value)} />
              </Campo>
              <Campo etiqueta="Fecha de emisión *" id="fecha">
                <Entrada id="fecha" type="date" value={f.fecha} onChange={(e) => cambiar("fecha", e.target.value)} />
              </Campo>
              <Campo etiqueta="Válida hasta" id="vencimiento">
                <Entrada id="vencimiento" type="date" value={f.vencimiento} onChange={(e) => cambiar("vencimiento", e.target.value)} />
              </Campo>
            </div>
            <dl aria-label="Totales" className="space-y-1.5 rounded-lg bg-hundido p-4 text-sm">
              {(
                [
                  ...(descuento > 0
                    ? [
                        ["Subtotal", bruto],
                        ["Descuento", -descuento],
                      ]
                    : []),
                  ["Neto", neto],
                  ["IVA (19 %)", iva],
                ] as [string, number][]
              ).map(([etiqueta, monto]) => (
                <div key={etiqueta} className="flex justify-between gap-4">
                  <dt className="text-texto-suave">{etiqueta}</dt>
                  <dd className="tabular-nums">{formatCLP(monto)}</dd>
                </div>
              ))}
              <div className="flex justify-between gap-4 border-t border-borde-fuerte pt-2 text-base font-semibold">
                <dt>Total</dt>
                <dd className="cifra tabular-nums">{formatCLP(neto + iva)}</dd>
              </div>
            </dl>
          </div>
        </Seccion>

        <div className="flex flex-wrap items-center gap-3 pb-6">
          <button type="submit" disabled={crear.isPending} className="rounded-md bg-vidrio px-5 py-2.5 font-semibold text-white hover:bg-vidrio-fuerte disabled:opacity-60 dark:text-fondo">
            {crear.isPending ? "Guardando…" : "Guardar cotización"}
          </button>
          <Link to="/cotizaciones" className="rounded-md px-4 py-2.5 font-medium text-texto-suave hover:bg-hundido">
            Cancelar
          </Link>
        </div>
      </form>
    </>
  );
}
