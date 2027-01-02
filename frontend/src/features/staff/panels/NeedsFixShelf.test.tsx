import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import { NeedsFixShelf } from "./NeedsFixShelf";
import type { Makerspace } from "./shared";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
// A lost change stays held for the session, so every case starts a new one.
beforeEach(() => clearToasts());
it("confirms the named quantity before scrapping units", async () => {
 request.mockImplementation(async (_path, init) => init?.method === "POST" ? {} : { results: [{ id: 4, name: "Multimeter", needs_fix_quantity: 2, available_quantity: 3, total_quantity: 5 }] });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.click(await screen.findByRole("button", { name: "Actions for Multimeter" }));
 fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
 expect(request).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "POST" }));
 expect(screen.getByRole("dialog", { name: "Scrap 2 × Multimeter?" })).toBeInTheDocument();
 fireEvent.click(screen.getByRole("button", { name: "Scrap" }));
 await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/inventory/4/needs-fix", { method: "POST", body: JSON.stringify({ action: "scrap", quantity: 2, expected_available: 3, expected_needs_fix: 2 }) }));
});

// UI-EDIT-A (FLOW-LEND break 2, decision 1121): an individually tracked item is fixed unit by unit; the count actions
// the server now refuses (409 individual_stock_is_unit_owned) are not offered, and a refusal reads as plain copy.
it("offers no count repair or scrap for an individually tracked item and points to its units", async () => {
 request.mockResolvedValue({ results: [{ id: 5, name: "Oscilloscope", needs_fix_quantity: 1, available_quantity: 2, total_quantity: 3, tracking_mode: "individual" }] });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 expect(await screen.findByText("Tracked per unit: fix each unit from the item.")).toBeInTheDocument();
 expect(screen.queryByRole("button", { name: "Repaired" })).not.toBeInTheDocument();
 expect(screen.queryByRole("button", { name: "Actions for Oscilloscope" })).not.toBeInTheDocument();
});

it("explains a refused count repair in plain words", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 request.mockImplementation(async (_path, init) => {
   if (init?.method === "POST") throw new StructuredApiError(409, { code: "individual_stock_is_unit_owned", detail: "raw" });
   return { results: [{ id: 4, name: "Multimeter", needs_fix_quantity: 2, available_quantity: 3, total_quantity: 5, tracking_mode: "quantity" }] };
 });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.click(await screen.findByRole("button", { name: "Repaired" }));
 expect(await screen.findByText(/stock follows its units/)).toBeInTheDocument();
 expect(screen.queryByText("raw")).not.toBeInTheDocument();
});


it("marks archived products that still have stock on the repair shelf", async () => {
 request.mockResolvedValue({ results: [{ id: 4, name: "Multimeter", needs_fix_quantity: 2, available_quantity: 3, total_quantity: 5, is_archived: true }] });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 expect(await screen.findByText("Archived")).toBeInTheDocument();
});

it("shows a refused scrap inside the dialog and forgets it on the next one (screens-02a F12)", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 request.mockImplementation(async (_path, init) => { if (init?.method === "POST") throw new StructuredApiError(400, { detail: "Only 1 unit can be scrapped." }); return { results: [{ id: 4, name: "Multimeter", needs_fix_quantity: 2, available_quantity: 3, total_quantity: 5 }] }; });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 const open = async () => { fireEvent.click(await screen.findByRole("button", { name: "Actions for Multimeter" })); fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" })); return screen.getByRole("dialog"); };
 let dialog = await open();
 fireEvent.click(within(dialog).getByRole("button", { name: "Scrap" }));
 expect(await within(dialog).findByText("Only 1 unit can be scrapped.")).toBeInTheDocument();
 fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
 dialog = await open();
 expect(within(dialog).queryByText("Only 1 unit can be scrapped.")).toBeNull();
});

it("scraps with the new count after a colleague changed the shelf (screens-02a-r2 F1)", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 let onShelf = 3;
 request.mockReset().mockImplementation(async (_path, init) => {
   if (init?.method !== "POST") return { results: [{ id: 4, name: "Drill", needs_fix_quantity: onShelf, available_quantity: 5, total_quantity: 8 }] };
   if (JSON.parse(String(init.body)).expected_needs_fix !== onShelf) throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
   return {};
 });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.change(await screen.findByRole("spinbutton"), { target: { value: "2" } });
 fireEvent.click(screen.getByRole("button", { name: "Actions for Drill" }));
 fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
 onShelf = 2;
 const dialog = screen.getByRole("dialog", { name: "Scrap 2 × Drill?" });
 fireEvent.click(within(dialog).getByRole("button", { name: "Scrap" }));
 expect(await within(dialog).findByText("The stock changed. The new numbers are shown; check and try again.")).toBeInTheDocument();
 fireEvent.click(within(dialog).getByRole("button", { name: "Scrap" }));
 await waitFor(() => expect(JSON.parse(String(request.mock.calls.filter(([, init]) => init?.method === "POST").at(-1)![1].body)))
   .toEqual({ action: "scrap", quantity: 2, expected_available: 5, expected_needs_fix: 2 }));
});

it("closes the scrap dialog and says why when fewer units are left than typed (screens-02a-r2 F1)", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 let onShelf = 3;
 request.mockReset().mockImplementation(async (_path, init) => {
   if (init?.method === "POST") throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
   return { results: [{ id: 4, name: "Drill", needs_fix_quantity: onShelf, available_quantity: 5, total_quantity: 8 }] };
 });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.change(await screen.findByRole("spinbutton"), { target: { value: "2" } });
 fireEvent.click(screen.getByRole("button", { name: "Actions for Drill" }));
 fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
 onShelf = 1;
 fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Scrap" }));
 expect(await screen.findByText("Drill: The stock changed. The new numbers are shown; check and try again.")).toBeInTheDocument();
 await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
 expect(screen.getByRole("spinbutton")).toHaveValue(2);
});

it("never scraps twice after a lost answer, even when the shelf was read again (screens-02a-r3 F1)", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 let onShelf = 5; let online = true;
 const row = () => ({ id: 4, name: "Drill", needs_fix_quantity: onShelf, available_quantity: 5, total_quantity: 5 + onShelf });
 request.mockReset().mockImplementation(async (path, init) => {
   if (init?.method === "POST") {
     if (JSON.parse(String(init.body)).expected_needs_fix !== onShelf) throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
     onShelf -= 2; online = false; throw new TypeError("Failed to fetch");
   }
   if (!online && String(path).includes("id=4")) throw new TypeError("Failed to fetch");
   return { count: 1, results: [row()] };
 });
 const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
 render(<QueryClientProvider client={client}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.change(await screen.findByRole("spinbutton"), { target: { value: "2" } });
 const scrap = () => {
   fireEvent.click(screen.getByRole("button", { name: "Actions for Drill" }));
   fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
   fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Scrap" }));
 };
 scrap();
 expect(await within(screen.getByRole("dialog")).findByText(/it will not be booked twice/)).toBeInTheDocument();
 await screen.findByText("3 to fix");
 online = true;
 fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Scrap" }));
 await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
 expect(onShelf).toBe(3);
 expect(request.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(String(init!.body)).expected_needs_fix)).toEqual([5, 5]);
 expect(screen.getByRole("spinbutton")).toHaveValue(null);
 expect(screen.getByRole("button", { name: "Repaired" })).toBeDisabled();
});

it("says which change was saved when a different one follows a lost answer (screens-02a-r4 F2)", async () => {
 const { StructuredApiError } = await import("../../../lib/api/errors");
 let onShelf = 5; let ready = 5; let online = true;
 request.mockReset().mockImplementation(async (path, init) => {
   if (init?.method === "POST") {
     const body = JSON.parse(String(init.body));
     if (body.expected_needs_fix !== onShelf) throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
     onShelf -= body.quantity;
     if (body.action === "scrap") { online = false; throw new TypeError("Failed to fetch"); }
     ready += body.quantity; return {};
   }
   if (!online && String(path).includes("id=4")) throw new TypeError("Failed to fetch");
   return { count: 1, results: [{ id: 4, name: "Drill", needs_fix_quantity: onShelf, available_quantity: ready, total_quantity: 10 }] };
 });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
 fireEvent.change(await screen.findByRole("spinbutton"), { target: { value: "2" } });
 fireEvent.click(screen.getByRole("button", { name: "Actions for Drill" }));
 fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
 fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Scrap" }));
 await within(screen.getByRole("dialog")).findByText(/^The answer for Drill was lost, so your change may/);
 online = true;
 fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
 const repair = () => { fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "1" } }); fireEvent.click(screen.getByRole("button", { name: "Repaired" })); };
 repair();
 expect(await screen.findByText(/^Your earlier change to Drill was saved: Scrap 2\..*Now: 5 available, 3 to fix\. This change was not saved: Repair 1\./)).toBeInTheDocument();
 expect(screen.getByRole("spinbutton")).toHaveValue(null);
 repair();
 await waitFor(() => expect(ready).toBe(6));
 expect(onShelf).toBe(2);
});
