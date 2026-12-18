import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { EventMoneySettings } from "../EventMoneySettings";

// UIEB-EP: the space's prize-tax and payee options (hack-money). Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const settings = { makerspace_id: 2, version: 3, prize_tds_enabled: true, prize_tds_rate: "30.00", prize_tds_threshold: "10000.00",
  payee_templates: [["IN", "upi"]], available_payee_templates: [["IN", "bank_transfer"], ["IN", "upi"]], currency: "inr" };
function show(read = settings) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
    init?.method === "PATCH" ? Promise.resolve({ ...read, version: read.version + 1 }) : Promise.resolve(read));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EventMoneySettings makerspaceId={2} /></QueryClientProvider>);
}
const open = async () => { fireEvent.click(screen.getByRole("button", { name: "Configure prize tax and payees" })); return screen.findByRole("checkbox", { name: /Record prize tax \(TDS\)/ }); };
beforeEach(() => { api.staffRequest.mockReset(); });

describe("prize tax and payee options", () => {
  it("loads nothing until the section is opened", () => {
    show();
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("tax on: rate and threshold are editable and the threshold names the space currency", async () => {
    show();
    await open();
    expect(screen.getByLabelText("Rate (%)")).toBeEnabled();
    expect(screen.getByLabelText("Threshold (INR)")).toBeEnabled();
  });
  it("tax off: rate and threshold are read-only until it is switched on", async () => {
    show({ ...settings, prize_tds_enabled: false });
    const toggle = await open();
    expect(screen.getByLabelText("Rate (%)")).toBeDisabled();
    fireEvent.click(toggle);
    expect(screen.getByLabelText("Rate (%)")).toBeEnabled();
  });
  it("no payee options offered by the deployment: says so instead of an empty list", async () => {
    show({ ...settings, available_payee_templates: [], payee_templates: [] });
    await open();
    expect(screen.getByText("This deployment offers no payee options to choose from.")).toBeVisible();
  });
  it("saving shows the confirmation and no save bar until the next edit", async () => {
    show();
    const toggle = await open();
    expect(screen.queryByRole("button", { name: /Save/ })).toBeNull();
    fireEvent.click(toggle);
    fireEvent.submit(toggle.closest("form")!);
    expect(await screen.findByText("Prize tax and payee settings saved.")).toBeVisible();
  });
  it("a refused save shows the server's sentence and keeps the edit", async () => {
    show();
    const toggle = await open();
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "The rate must be between 0 and 100.", code: "invalid" }));
    fireEvent.click(toggle);
    fireEvent.submit(toggle.closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent("The rate must be between 0 and 100.");
    expect(toggle).not.toBeChecked();
  });
  it("sends one save while the first is in flight", async () => {
    show();
    const toggle = await open();
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.click(toggle);
    fireEvent.submit(toggle.closest("form")!);
    await waitFor(() => expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "PATCH").length).toBe(1));
    await new Promise(resolve => setTimeout(resolve, 20));
    fireEvent.submit(toggle.closest("form")!);
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "PATCH")).toHaveLength(1);
    finish(settings);
  });
});
