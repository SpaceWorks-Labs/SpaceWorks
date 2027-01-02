import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AlreadySavedError, NetworkError, StructuredApiError } from "../../../../lib/api/errors";
import { StaffListContext } from "../../StaffListContext";
import { ConsumablesPanel } from "../ConsumablesPanel";
import type { Makerspace } from "../shared";
import { ConsumablesTab } from "./ConsumablesTab";

// UX-B 1.0.0 open P2s: unlinking is confirmed (consequence named, refusal inside the dialog), and a logged use
// refreshes the space's merged consumables list, not only the drawer tab.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../../lib/api")), staffRequest: request }));
vi.mock("../../../../lib/api/sessionTokens", () => ({ getSessionOwner: () => "1" }));
vi.mock("../../../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));

const spool = { id: 11, measurement: "count", product: 5, product_name: "PLA spool", available: 4, remaining: null, label: "", low_threshold: null, note: "", created_at: "2026-11-01T10:00:00Z" };
const resin = { id: 12, measurement: "grams", product: null, product_name: null, available: null, remaining: "120.50", label: "Resin", low_threshold: null, note: "", created_at: "2026-11-01T10:00:00Z" };
let resinLeft = "120.50";

function routes(unlink: () => Promise<unknown> = async () => undefined) {
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "DELETE") return unlink();
    if (path.endsWith("/log")) { resinLeft = "100.50"; return { ...resin, remaining: resinLeft }; }
    if (path.endsWith("/consumable-candidates")) return [];
    if (path.endsWith("/machines/3/consumables")) return [spool, { ...resin, remaining: resinLeft }];
    if (path.includes("/makerspace/7/consumables")) return { count: 1, next: null, previous: null, results: [
      { source: "machine", id: 12, name: "Resin", machine_id: 3, machine_name: "Form 3", unit: "grams", remaining: resinLeft, threshold: null, status: "ok", open_to_buy_id: null }] };
    return { count: 0, next: null, previous: null, results: [] };
  });
}

function setup(withPanel = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/forge/admin/consumables"]}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, actorId: 1 }}>
      <ConsumablesTab machineId={3} canEdit canOperate />
      {withPanel ? <ConsumablesPanel makerspace={{ id: 7, slug: "forge", name: "Forge" } as Makerspace} canEditInventory /> : null}
    </StaffListContext.Provider></MemoryRouter></QueryClientProvider>);
}

/** Rows render in list order: the PLA spool first, then the resin. */
async function openUnlink(name: string, index: number) {
  await screen.findAllByText(name);
  fireEvent.click(screen.getAllByRole("button", { name: "More actions" })[index]);
  fireEvent.click(screen.getByRole("menuitem", { name: /^Unlink…/ }));
  return screen.getByRole("dialog", { name: `Unlink ${name}?` });
}

beforeEach(() => { request.mockReset(); resinLeft = "120.50"; });

describe("machine consumables tab", () => {
  it("says when the product list could not be loaded instead of offering an empty picker (screens-02b F19)", async () => {
    request.mockImplementation(async (path: string) => {
      if (path.endsWith("/consumable-candidates")) throw new StructuredApiError(503, { detail: "Try later." });
      return [];
    });
    setup();
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByRole("button", { name: /Try again|Retry/ })).toBeVisible();
  });

  it("warns when a linked product can no longer debit inventory and hides logging for it", async () => {
    request.mockImplementation(async (path: string) => path.endsWith("/consumables")
      ? [{ ...spool, available: null, can_log: false }, { ...resin, can_log: true }]
      : []);
    setup();
    expect(await screen.findByText("The linked product is unavailable. Use an active quantity-tracked product.")).toBeVisible();
    expect(screen.getByText("PLA spool")).toBeVisible();
    expect(screen.queryByLabelText("Use (pieces)")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Use (grams)")).toBeVisible();
    expect(screen.getByLabelText(/^Warn at or below \((pieces|grams)\)/)).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Log consumption" })).toHaveLength(1);
  });

  it("asks before unlinking and says the inventory stock does not change", async () => {
    routes();
    setup();
    const dialog = await openUnlink("PLA spool", 0);
    expect(dialog).toHaveTextContent("PLA spool is no longer tracked on this machine. Its inventory stock does not change.");
    expect(request).not.toHaveBeenCalledWith("/admin/machines/3/consumables/11", { method: "DELETE" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Unlink" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machines/3/consumables/11", { method: "DELETE" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("warns that a grams balance is deleted, and cancelling sends nothing", async () => {
    routes();
    setup();
    const dialog = await openUnlink("Resin", 1);
    expect(dialog).toHaveTextContent("Resin is no longer tracked on this machine, and the 120.50 g balance kept here is deleted.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(request).not.toHaveBeenCalledWith(expect.anything(), { method: "DELETE" });
  });

  it("shows a refusal inside the dialog and keeps the consumable listed", async () => {
    const { StructuredApiError } = await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api");
    routes(async () => { throw new StructuredApiError(400, { detail: "A restock for this consumable is still open; resolve it first." }); });
    setup();
    const dialog = await openUnlink("PLA spool", 0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Unlink" }));
    expect(await within(dialog).findByText("A restock for this consumable is still open; resolve it first.")).toBeVisible();
    expect(screen.getByText("PLA spool")).toBeInTheDocument();
  });

  it("refreshes the space's consumables list after a logged use", async () => {
    routes();
    setup(true);
    expect(await screen.findByText(/120\.50 g remaining/)).toBeVisible();
    expect(await screen.findByText("Form 3", { exact: false })).toBeVisible();
    const inputs = screen.getAllByLabelText("Use (grams)");
    fireEvent.change(inputs[0], { target: { value: "20" } });
    fireEvent.click(within(inputs[0].closest("form") as HTMLElement).getByRole("button", { name: "Log consumption" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machines/3/consumables/12/log", { method: "POST", body: JSON.stringify({ quantity: "20" }), headers: { "Idempotency-Key": expect.any(String) }, repeatIsError: true }));
    // The merged list (another screen's query) now shows the new balance, not the stale 120.50.
    await waitFor(() => expect(request.mock.calls.filter(([path]) => String(path).includes("/makerspace/7/consumables")).length).toBeGreaterThan(1));
    await waitFor(() => expect(screen.queryAllByText(/120\.50/)).toHaveLength(0));
    expect(screen.getAllByText(/100\.50/)).toHaveLength(2);
  });

  it("stock-once L2: a use whose answer was lost keeps its key, and the next use gets a new one", async () => {
    routes();
    const answer = request.getMockImplementation()!;
    let failure: Error | null = new NetworkError();
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (failure && path.endsWith("/log")) throw failure;
      return answer(path, init);
    });
    setup();
    const input = (await screen.findByLabelText("Use (grams)")) as HTMLInputElement;
    const keys = () => request.mock.calls.filter(([path]) => String(path).endsWith("/log")).map(([, init]) => init.headers["Idempotency-Key"]);
    const log = async (count: number) => {
      fireEvent.change(input, { target: { value: "20" } });
      const button = within(input.closest("form") as HTMLElement).getByRole("button", { name: "Log consumption" });
      await waitFor(() => expect(button).toBeEnabled());
      fireEvent.click(button);
      await waitFor(() => expect(keys()).toHaveLength(count));
    };
    await log(1);
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Your change may already be saved/);
    expect(input).toHaveValue(20);
    failure = null;
    await log(2);
    await waitFor(() => expect(input).toHaveValue(null));
    await log(3);
    expect(keys()[1]).toBe(keys()[0]);
    expect(keys()[2]).not.toBe(keys()[0]);
    // r2 F1: the answer to a repeat books nothing, so the amount stays and the next press is a new use.
    await waitFor(() => expect(input).toHaveValue(null));
    failure = new AlreadySavedError("2026-12-21T09:30:00Z");
    await log(4);
    expect(await screen.findByText(/already saved on .* Nothing was booked now/)).toBeInTheDocument();
    expect(input).toHaveValue(20);
    failure = null;
    await log(5);
    expect(keys()[4]).not.toBe(keys()[3]);
  });

  it("r4 F4: an empty starting weight is refused, never sent as 0 g; a typed 0 is sent", async () => {
    routes();
    setup();
    await screen.findAllByText("Resin");
    fireEvent.change(screen.getByLabelText("Measurement"), { target: { value: "grams" } });
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "PETG" } });
    const start = screen.getByLabelText("Starting grams");
    expect(start).toHaveAccessibleDescription("Enter the starting grams. Use 0 for an empty spool.");
    const add = screen.getByRole("button", { name: "Add grams consumable" });
    expect(add).toBeDisabled();
    fireEvent.submit(add.closest("form")!);
    const posts = () => request.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts()).toEqual([]);
    fireEvent.change(start, { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Add grams consumable" }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(JSON.parse(String(posts()[0][1].body))).toMatchObject({ measurement: "grams", label: "PETG", remaining: "0", low_threshold: null });
  });
});
