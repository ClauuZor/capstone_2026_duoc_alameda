import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { crearTokenMock } from "../api/mock/mockClient";
import { cotizaciones } from "../api/mock/datos";
import { setToken } from "../auth/token";
import { renderApp } from "../test/renderApp";

beforeEach(() => setToken(crearTokenMock("demo@cotiza.test")));

describe("Atributos comerciales: filtros, métricas y detalle", () => {
  it("filtra el listado por material y lo refleja en la URL", async () => {
    const user = userEvent.setup();
    const { router } = renderApp("/cotizaciones");
    await user.click(await screen.findByText("Más filtros"));
    const material = await screen.findByLabelText("Material");
    await waitFor(() => expect(within(material).getByRole("option", { name: "PVC" })).toBeInTheDocument());
    await user.selectOptions(material, "PVC");

    await waitFor(() => expect(router.state.location.search).toContain("material=PVC"));
    const esperadas = cotizaciones.filter((c) => c.atributos.material === "PVC").length;
    expect(await screen.findByText(new RegExp(`^${esperadas.toLocaleString("es-CL")} cotizaciones encontradas`))).toBeInTheDocument();
    const filas = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    for (const fila of filas) expect(fila).toHaveTextContent("PVC");
  });

  it("el resumen muestra distribuciones y una fila abre el listado filtrado", async () => {
    const user = userEvent.setup();
    const { router } = renderApp("/?anio=todos");
    const porMaterial = await screen.findByRole("region", { name: "Por material" });
    const fila = await within(porMaterial).findByRole("button", { name: "Aluminio" });
    expect(await screen.findByText("Superficie cotizada")).toBeInTheDocument();
    await user.click(fila);
    await waitFor(() => expect(router.state.location.pathname).toBe("/cotizaciones"));
    expect(router.state.location.search).toContain("material=Aluminio");
  });

  it("el detalle muestra las características con su nombre", async () => {
    const c = cotizaciones.find((x) => x.atributos.material && x.atributos.tipo_de_cliente) as (typeof cotizaciones)[number];
    renderApp(`/cotizaciones/${c.id}`);
    const caracteristicas = (await screen.findByRole("heading", { name: "Características" })).parentElement as HTMLElement;
    expect(caracteristicas).toHaveTextContent(`Material${c.atributos.material}`);
    await waitFor(() => expect(caracteristicas).toHaveTextContent(`Tipo de cliente${c.atributos.tipo_de_cliente}`));
  });

  describe("una empresa de otro rubro", () => {
    let respaldo: typeof cotizaciones;
    const MODELOS = ["Nórdico", "Industrial", "Clásico"];
    const TERMINACIONES = ["Roble", "Nogal", "Blanco", "Negro"];

    beforeEach(() => {
      respaldo = structuredClone(cotizaciones);
      // Mueblería: sus PDF traen "Modelo" y "Terminación", sin medidas ni instalación.
      cotizaciones.forEach((c, i) => {
        c.atributos = { modelo: MODELOS[i % MODELOS.length] as string, terminacion: TERMINACIONES[i % TERMINACIONES.length] as string };
        c.items = c.items.map((it) => ({ ...it, m2: null, ancho_m: null, alto_m: null, categoria: "Escritorio", es_servicio: false }));
      });
    });
    afterEach(() => {
      cotizaciones.splice(0, cotizaciones.length, ...respaldo);
    });

    it("el resumen y los filtros se arman con sus propios campos", async () => {
      const user = userEvent.setup();
      renderApp("/?anio=todos");
      expect(await screen.findByRole("region", { name: "Por modelo" })).toBeInTheDocument();
      expect(screen.getByRole("region", { name: "Por terminacion" })).toBeInTheDocument();
      // Nada del rubro vidrios: ni material ni superficie en m².
      expect(screen.queryByRole("region", { name: "Por material" })).not.toBeInTheDocument();
      expect(screen.queryByText("Superficie cotizada")).not.toBeInTheDocument();
      expect(await screen.findByText(/en modelo, lo más cotizado es/)).toBeInTheDocument();

      await user.click(screen.getByText(/^Filtrar por modelo y terminacion$/));
      const modelo = screen.getByLabelText("Modelo");
      const opciones = within(modelo).getAllByRole("option").map((o) => o.textContent);
      expect(opciones[0]).toBe("Todos");
      expect(opciones.slice(1).sort()).toEqual([...MODELOS].sort());
    });
  });
});
