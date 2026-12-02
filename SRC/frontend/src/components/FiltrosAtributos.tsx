import type { Atributos, CampoDetectado, FiltrosAtributos as Filtros } from "../api/types";
import { useCamposRelevantes } from "../hooks/consultas";
import { Campo, Selector } from "./Controles";

/**
 * Un selector por cada atributo útil de la empresa, con los valores que existen en sus datos
 * (del más al menos frecuente). Los atributos se detectan al extraer, así que cambian según el
 * rubro: material y vidrio en una vidriería, modelo o terminación en una mueblería…
 */
export function FiltrosAtributos({
  valores,
  alCambiar,
  prefijo,
}: {
  valores: Filtros;
  alCambiar: (clave: string, valor: string | undefined) => void;
  prefijo: string;
}) {
  const { relevantes, isLoading } = useCamposRelevantes();
  if (isLoading) return <p className="text-sm text-texto-suave">Cargando filtros…</p>;
  if (relevantes.length === 0) {
    return <p className="text-sm text-texto-suave sm:col-span-full">Aún no hay características para filtrar: aparecen solas al extraer cotizaciones.</p>;
  }
  return (
    <>
      {relevantes.map((campo) => {
        const id = `${prefijo}-${campo.clave}`;
        const actual = valores.atributos?.[campo.clave] ?? "";
        return (
          <Campo key={campo.clave} etiqueta={campo.etiqueta} id={id}>
            <Selector id={id} value={actual} onChange={(e) => alCambiar(campo.clave, e.target.value || undefined)}>
              <option value="">Todos</option>
              {actual && !campo.opciones.includes(actual) && <option value={actual}>{actual}</option>}
              {campo.opciones.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </Selector>
          </Campo>
        );
      })}
    </>
  );
}

/** Los primeros `cuantos` atributos de la cotización como texto corto: "PVC · Blanco · Termopanel". */
export const resumenAtributos = (atributos: Atributos, campos: CampoDetectado[], cuantos = 3) =>
  campos
    .slice(0, cuantos)
    .map((c) => atributos[c.clave])
    .filter(Boolean)
    .join(" · ");
