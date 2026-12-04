import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { crearTokenMock } from "../api/mock/mockClient";
import { setToken } from "../auth/token";
import { renderApp } from "../test/renderApp";

beforeEach(() => setToken(crearTokenMock("demo@cotiza.test")));

describe("Revisión con IA", () => {
  it("revisa los pendientes y permite decidir sobre una versión modificada", async () => {
    const user = userEvent.setup();
    renderApp("/revision");

    expect(await screen.findByRole("heading", { name: "Revisión con IA", level: 1 })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Revisar 3 pendientes con IA" }));

    const resultado = await screen.findByLabelText("Resultado por veredicto");
    expect(resultado).toHaveTextContent("Versión modificada: 1");
    expect(resultado).toHaveTextContent("Cotización distinta: 1");

    // La pestaña "Por decidir" muestra las dos que esperan una decisión.
    const panel = await screen.findByRole("tabpanel", { name: "Por decidir" });
    const tarjeta = (await within(panel).findByText("Cotizacion_COT-2024-0192 MOD.pdf")).closest("li") as HTMLElement;
    expect(tarjeta).toHaveTextContent("Versión modificada");
    expect(tarjeta).toHaveTextContent("Comparado con Cotizacion_COT-2024-0192.pdf");

    await user.click(within(tarjeta).getByRole("button", { name: "Usar esta versión" }));
    expect(await within(panel).findByText("Cotizacion_COT-2024-0193.pdf")).toBeInTheDocument();
    expect(within(panel).queryByText("Cotizacion_COT-2024-0192 MOD.pdf")).not.toBeInTheDocument();
  });

  it("al elegir un veredicto muestra solo esos documentos", async () => {
    const user = userEvent.setup();
    renderApp("/revision");
    const resultado = await screen.findByLabelText("Resultado por veredicto");

    await user.click(within(resultado).getByRole("button", { name: /Cotización distinta/ }));
    const panel = await screen.findByRole("tabpanel", { name: "Cotización distinta" });
    expect(await within(panel).findByText("Cotizacion_COT-2024-0193.pdf")).toBeInTheDocument();
    expect(within(panel).queryByText("escaneo_obra_norte.pdf")).not.toBeInTheDocument();
    expect(within(resultado).getByRole("button", { name: /Cotización distinta/ })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "Quitar filtro" }));
    expect(await screen.findByRole("tabpanel", { name: "Por decidir" })).toBeInTheDocument();
  });
});
