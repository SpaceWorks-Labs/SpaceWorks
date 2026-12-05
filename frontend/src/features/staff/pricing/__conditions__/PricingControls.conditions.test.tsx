import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { PricingCurrency } from "../PricingCurrency";
import { RentalTimingControl } from "../RentalTimingControl";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const puts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT");

// Braces matter: an arrow that returns the mock makes vitest call it as a teardown, which threw the 404 below as an unhandled error.
beforeEach(() => { staffRequest.mockReset(); });

describe("currency for new charges (PricingCurrency)", () => {
  const serve = () => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) =>
    init?.method === "PUT" ? { default_currency: JSON.parse(String(init.body)).default_currency } : { default_currency: "usd" });
  it("saves only a changed three-letter code, lower-cased, and says it saved", async () => {
    serve();
    wrap(<PricingCurrency makerspaceId={1} canEdit />);
    const input = await screen.findByLabelText("Currency for new charges");
    const save = screen.getByRole("button", { name: "Save currency" });
    expect(save).toBeDisabled();
    fireEvent.change(input, { target: { value: "inr" } });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    expect(await screen.findByRole("status")).toHaveTextContent("Currency saved.");
    expect(JSON.parse(String(puts()[0][1].body))).toEqual({ default_currency: "inr" });
  });
  it("a code of the wrong length is explained and cannot be sent", async () => {
    serve();
    wrap(<PricingCurrency makerspaceId={1} canEdit />);
    const input = await screen.findByLabelText("Currency for new charges");
    fireEvent.change(input, { target: { value: "in" } });
    fireEvent.blur(input);
    expect(await screen.findByText("Enter a three-letter currency code.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save currency" })).toBeDisabled();
  });
  it("a viewer who cannot edit sees the field locked with the reason, and no save button", async () => {
    serve();
    wrap(<PricingCurrency makerspaceId={1} canEdit={false} />);
    expect(await screen.findByLabelText("Currency for new charges")).toBeDisabled();
    expect(screen.getByText("Only the Space Manager changes the currency.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save currency" })).not.toBeInTheDocument();
  });
  it("a refused save shows the plain permission sentence and the field keeps the typed code", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method === "PUT") throw apiError(403, { code: "setting_locked" }); return { default_currency: "usd" }; });
    wrap(<PricingCurrency makerspaceId={1} canEdit />);
    const input = await screen.findByLabelText("Currency for new charges");
    fireEvent.change(input, { target: { value: "eur" } });
    fireEvent.click(screen.getByRole("button", { name: "Save currency" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("locked these prices");
    expect(input).toHaveValue("EUR");
  });
  it("renders nothing while the setting is switched off (404)", async () => {
    staffRequest.mockImplementation(async () => { throw apiError(404, { detail: "Not found." }); });
    const { container } = wrap(<PricingCurrency makerspaceId={1} canEdit />);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});

describe("rental timing (RentalTimingControl)", () => {
  const timing = (over = {}) => ({ rental_timing: "at_checkout", editable: true, locked: false, ...over });
  it("changing the choice saves it once and says so", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method === "PUT" ? timing({ rental_timing: "at_return" }) : timing());
    wrap(<RentalTimingControl makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("radio", { name: /At return/ }));
    expect(await screen.findByRole("status")).toHaveTextContent("Rental timing saved.");
    expect(puts()).toHaveLength(1);
    expect(JSON.parse(String(puts()[0][1].body))).toEqual({ rental_timing: "at_return" });
  });
  it("a locked setting is read-only for a manager who may not change it, and says who locked it", async () => {
    staffRequest.mockResolvedValue(timing({ editable: false, locked: true }));
    wrap(<RentalTimingControl makerspaceId={1} />);
    expect(await screen.findByRole("radio", { name: /At return/ })).toBeDisabled();
    expect(screen.getByText("The Space Manager has locked this setting.")).toBeInTheDocument();
  });
  it("a refused change shows the plain sentence", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method === "PUT") throw apiError(403, { code: "setting_not_delegated" }); return timing(); });
    wrap(<RentalTimingControl makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("radio", { name: /At return/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("handed these settings to");
  });
});
