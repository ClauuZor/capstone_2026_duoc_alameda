import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { crearTokenMock } from "../api/mock/mockClient";
import { cotizaciones } from "../api/mock/datos";
import { setToken } from "../auth/token";
import { normalizarRut } from "../lib/rut";
import { renderApp } from "../test/renderApp";

beforeEach(() => setToken(crearTokenMock("demo@cotiza.test")));

describe("Crear cotizaciones y descargarlas en PDF", () => {
  it("valida el RUT con el dígito verificador", () => {
    expect(normalizarRut("123456785")).toBe("12.345.678-5");
    expect(normalizarRut("12.345.678-9")).toBeNull();
    expect(normalizarRut("7.654.321-6")).toBe("7.654.321-6");
  });

  it("no guarda un formulario incompleto y explica qué falta", async () => {
    const user = userEvent.setup();
    renderApp("/cotizaciones/nueva");
    await user.click(await screen.findByRole("button", { name: "Guardar cotización" }));
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent("Escribe el nombre del cliente.");
    expect(alerta).toHaveTextContent("Agrega al menos un ítem con descripción y precio.");
  });

  it("calcula el total en vivo, guarda la cotización y permite descargarla", async () => {
    const user = userEvent.setup();
    const { router } = renderApp("/cotizaciones");
    await user.click(await screen.findByRole("link", { name: "+ Nueva cotización" }));

    await user.type(await screen.findByLabelText("Nombre o razón social *"), "Cliente Nuevo de Prueba");
    await user.type(screen.getByLabelText("RUT"), "12.345.678-9");
    await user.type(screen.getByLabelText("Descripción del ítem 1"), "Corredera 2 hojas PVC termopanel");
    await user.type(screen.getByLabelText("Ancho en cm del ítem 1"), "150");
    await user.type(screen.getByLabelText("Alto en cm del ítem 1"), "120");
    await user.clear(screen.getByLabelText("Cantidad del ítem 1"));
    await user.type(screen.getByLabelText("Cantidad del ítem 1"), "2");
    await user.type(screen.getByLabelText("Precio unitario del ítem 1"), "150.000");

    const totales = screen.getByLabelText("Totales");
    expect(within(totales).getByText("$300.000")).toBeInTheDocument();
    expect(within(totales).getByText("$357.000")).toBeInTheDocument();

    // RUT con dígito verificador incorrecto: no se envía.
    await user.click(screen.getByRole("button", { name: "Guardar cotización" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("El RUT del cliente no es válido");

    await user.clear(screen.getByLabelText("RUT"));
    await user.type(screen.getByLabelText("RUT"), "12.345.678-5");
    const antes = cotizaciones.length;
    await user.click(screen.getByRole("button", { name: "Guardar cotización" }));

    expect(await screen.findByText(/^Cotización N° .+ guardada\. Ya puedes descargarla en PDF\.$/)).toBeInTheDocument();
    expect(router.state.location.pathname).toMatch(/^\/cotizaciones\/\d+$/);
    expect(cotizaciones).toHaveLength(antes + 1);
    const creada = cotizaciones[cotizaciones.length - 1];
    expect(creada).toMatchObject({ monto_neto: 300000, iva: 57000, total: 357000, origen: "creada", cliente: { rut: "12.345.678-5" } });
    expect(creada?.items[0]).toMatchObject({ ancho_m: 1.5, alto_m: 1.2, m2: 3.6, categoria: "Corredera" });
    expect(screen.getByText(/Creada en Cotiza\+ con el formulario/)).toBeInTheDocument();

    // Descarga: se genera un PDF y se guarda con el diálogo del navegador.
    const crearUrl = vi.fn(() => "blob:cotizacion");
    Object.assign(URL, { createObjectURL: crearUrl, revokeObjectURL: vi.fn() });
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await user.click(screen.getByRole("button", { name: "Descargar PDF" }));
    await waitFor(() => expect(clic).toHaveBeenCalled());
    const [blob] = crearUrl.mock.calls[0] as unknown as [Blob];
    expect(blob.type).toBe("application/pdf");
    clic.mockRestore();
  });

  it("una cotización importada ofrece el PDF original y sirve de base para una nueva", async () => {
    const user = userEvent.setup();
    const base = cotizaciones[0]!;
    renderApp(`/cotizaciones/${base.id}`);
    expect(await screen.findByRole("button", { name: "Descargar PDF original" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "PDF con formato Cotiza+" })).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "Crear una a partir de esta" }));
    expect(await screen.findByText(`Copia de la cotización N° ${base.numero}: revisa los datos y guárdala con un número nuevo.`)).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre o razón social *")).toHaveValue(base.cliente.nombre);
    expect(screen.getByLabelText(`Descripción del ítem ${base.items.length}`)).toHaveValue(base.items[base.items.length - 1]!.descripcion);
  });
});
