import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { ProcurementMoveModal } from "./ProcurementMoveModal";
import { ProcurementReceipts } from "./ProcurementReceipts";
import { ScannerUnknownCode } from "./ScannerUnknownCode";
import { StockTransferPanel } from "./StockTransferPanel";
import type { ToBuyItem } from "./ProcurementPanelRows";
import type { Makerspace } from "./shared";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://s3.test"); });

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("./SearchPickers", () => ({ ContainerSearchPicker: ({ label }: { label: string }) => <p>{label} picker</p> }));
vi.mock("../handover/LoanPickers", () => ({ ProductSearchPicker: ({ label }: { label: string }) => <p>{label} picker</p> }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
function mount(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return { invalidate };
}
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ count: 0, results: [] }); });

const item = (over: Partial<ToBuyItem> = {}): ToBuyItem => ({ id: 4, kind: "hardware", machine_type: null, machine_type_name: null, name: "Soldering iron", quantity: 2,
  link: "", status: "received", estimated_unit_cost: null, vendor_name: "", actual_unit_cost: null, purchaser_username: null, ordered_at: null, received_at: null,
  moved_to_inventory_at: null, resulting_product: null, resulting_pool: null, resulting_machine: null, source_pool: null, created_by_username: "asha", receipts: [], ...over });

describe("ProcurementMoveModal", () => {
  it("hardware: moves a received item into inventory, refreshes inventory and the to-buy list, then closes", async () => {
    const onMoved = vi.fn(); const onClose = vi.fn();
    const { invalidate } = mount(<ProcurementMoveModal item={item()} makerspace={space} onClose={onClose} onMoved={onMoved} />);
    fireEvent.click(await screen.findByRole("button", { name: "Move" }));
    await waitFor(() => expect(onMoved).toHaveBeenCalled());
    expect(staffRequest).toHaveBeenCalledWith("/procurement/to-buy/4/move-to-inventory", { method: "POST", body: expect.stringContaining('"name":"Soldering iron"') });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["procurement", 7] });
    expect(onClose).toHaveBeenCalled();
  });

  it("hardware: a blank name cannot be moved", async () => {
    mount(<ProcurementMoveModal item={item()} makerspace={space} onClose={vi.fn()} onMoved={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: " " } });
    // Blocked with its reason: focusable (aria-disabled), and a click moves nothing.
    const move = screen.getByRole("button", { name: "Move" });
    expect(move).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(move);
    expect(staffRequest).not.toHaveBeenCalledWith(expect.stringContaining("move-to-inventory"), expect.anything());
  });

  it("printing: moves to the printing destination and never calls the inventory route", async () => {
    const onMoved = vi.fn();
    mount(<ProcurementMoveModal item={item({ kind: "printing" as ToBuyItem["kind"], name: "PLA" })} makerspace={space} onClose={vi.fn()} onMoved={onMoved} />);
    fireEvent.click(await screen.findByRole("button", { name: "Move" }));
    await waitFor(() => expect(onMoved).toHaveBeenCalled());
    expect(staffRequest).toHaveBeenCalledWith("/procurement/to-buy/4/move-to-printing", { method: "POST", body: expect.stringContaining('"target":"spool"') });
    expect(staffRequest).not.toHaveBeenCalledWith(expect.stringContaining("move-to-inventory"), expect.anything());
  });

  it("a refused move keeps the dialog open and shows the server's reason", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "POST") throw new Error("Already moved."); return { count: 0, results: [] }; });
    const onClose = vi.fn();
    mount(<ProcurementMoveModal item={item()} makerspace={space} onClose={onClose} onMoved={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Move" }));
    expect(await screen.findByText("Already moved.")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("ProcurementReceipts", () => {
  const receipt = { id: 9, created_at: "2026-11-01T10:00:00Z", uploaded_by: 1, uploaded_by_username: "asha" };

  it("no receipts: says so", () => {
    mount(<ProcurementReceipts itemId={4} receipts={[]} onChanged={vi.fn()} />);
    expect(screen.getByText("No receipts.")).toBeInTheDocument();
  });

  it("uploads a file through the presign, the storage PUT and the receipt record, then refreshes", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal("fetch", fetchMock);
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/presign") ? { object_key: "k1", upload: { url: "https://s3.test/u", method: "PUT" } } : {});
    const onChanged = vi.fn();
    mount(<ProcurementReceipts itemId={4} receipts={[]} onChanged={onChanged} />);
    fireEvent.change(screen.getByLabelText("Add receipt"), { target: { files: [new File(["x"], "r.pdf", { type: "application/pdf" })] } });
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith("https://s3.test/u", expect.objectContaining({ method: "PUT" }));
    expect(staffRequest).toHaveBeenCalledWith("/procurement/to-buy/4/receipts", { method: "POST", body: JSON.stringify({ object_key: "k1" }) });
    vi.unstubAllGlobals();
  });

  it("a failed storage upload shows the status and records no receipt", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 403 }));
    staffRequest.mockImplementation(async () => ({ object_key: "k1", upload: { url: "https://s3.test/u", method: "PUT" } }));
    const onChanged = vi.fn();
    mount(<ProcurementReceipts itemId={4} receipts={[]} onChanged={onChanged} />);
    fireEvent.change(screen.getByLabelText("Add receipt"), { target: { files: [new File(["x"], "r.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Could not upload r\.pdf\. Storage upload failed \(403\)$/);
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(posts().map(([path]) => path)).toEqual(["/procurement/to-buy/4/receipts/presign"]);
    vi.unstubAllGlobals();
  });

  it("delete asks first, then removes the receipt by id", async () => {
    const onChanged = vi.fn();
    mount(<ProcurementReceipts itemId={4} receipts={[receipt]} onChanged={onChanged} />);
    fireEvent.click(screen.getByRole("button", { name: "Receipt actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /Delete receipt/ }));
    expect(staffRequest).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(staffRequest).toHaveBeenCalledWith("/procurement/to-buy/receipts/9", { method: "DELETE" });
  });

  it("a refused delete shows the reason", async () => {
    staffRequest.mockRejectedValue(new Error("Receipt is locked."));
    mount(<ProcurementReceipts itemId={4} receipts={[receipt]} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Receipt actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /Delete receipt/ }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
    expect((await screen.findAllByText("Receipt is locked.")).length).toBeGreaterThan(0);
  });
});

describe("ScannerUnknownCode", () => {
  const props = { makerspace: space, value: "EXT-77", onLinked: vi.fn(), onCancel: vi.fn() };
  const linked = { qr: { id: 1, makerspace: 7, payload: "EXT-77", status: "active" }, target: { type: "product", id: 1, name: "Driver" } };

  it("cannot create: only linking to an existing item is offered", () => {
    mount(<ScannerUnknownCode {...props} canCreate={false} />);
    expect(screen.queryByRole("button", { name: "Create new item" })).toBeNull();
    expect(screen.getByRole("button", { name: "Link to existing item" })).toBeInTheDocument();
  });

  it("create: registers a quantity item with the scanned code", async () => {
    staffRequest.mockResolvedValue(linked);
    const onLinked = vi.fn();
    mount(<ScannerUnknownCode {...props} onLinked={onLinked} canCreate />);
    fireEvent.click(screen.getByRole("button", { name: "Create new item" }));
    fireEvent.change(screen.getByLabelText("Item name"), { target: { value: " Driver " } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Save item and link code" }));
    await waitFor(() => expect(onLinked).toHaveBeenCalled());
    expect(JSON.parse(posts()[0][1].body)).toEqual({ makerspace_id: 7, value: "EXT-77", create_product: { name: "Driver", total_quantity: 3, available_quantity: 3, tracking_mode: "quantity" } });
  });

  it("link to a counted item: asks for confirmation before sending", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? linked : { results: [{ id: 1, name: "Driver", tracking_mode: "quantity" }] });
    const onLinked = vi.fn();
    mount(<ScannerUnknownCode {...props} onLinked={onLinked} canCreate />);
    fireEvent.click(screen.getByRole("button", { name: "Link to existing item" }));
    await screen.findByRole("option", { name: "Driver" });
    fireEvent.change(screen.getByLabelText("Item"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Link code" }));
    expect(posts()).toHaveLength(0);
    expect(screen.getByText(/Link this code to Driver\?/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm link" }));
    await waitFor(() => expect(onLinked).toHaveBeenCalled());
    expect(JSON.parse(posts()[0][1].body)).toMatchObject({ product_id: 1 });
  });

  it("conflict (409): shows which item already owns the code and never replaces it", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method) throw new StructuredApiError(409, { detail: "This code is already linked.", target: { type: "product", id: 2, name: "Saw" } });
      return { results: [] };
    });
    mount(<ScannerUnknownCode {...props} canCreate />);
    fireEvent.click(screen.getByRole("button", { name: "Create new item" }));
    fireEvent.change(screen.getByLabelText("Item name"), { target: { value: "Driver" } });
    fireEvent.click(screen.getByRole("button", { name: "Save item and link code" }));
    expect(await screen.findByText("This code is already linked.")).toBeInTheDocument();
    expect(screen.getByText("Linked to Product: Saw")).toBeInTheDocument();
  });

  it("other failure: shows the server's reason in an alert", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method) throw new Error("You cannot manage QR codes."); return { results: [] }; });
    mount(<ScannerUnknownCode {...props} canCreate />);
    fireEvent.click(screen.getByRole("button", { name: "Create new item" }));
    fireEvent.change(screen.getByLabelText("Item name"), { target: { value: "Driver" } });
    fireEvent.click(screen.getByRole("button", { name: "Save item and link code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot manage QR codes.");
  });
});

describe("useStockTransfer (via the Transfers panel)", () => {
  const panel = (canEditInventory: boolean) => <StockTransferPanel makerspace={space} makerspaces={[]} isSuperadmin={false} canEditInventory={canEditInventory} />;
  const serve = () => staffRequest.mockImplementation(async (path: string, init?: RequestInit) =>
    init?.method === "POST" ? {} : { count: 0, results: path.includes("/inventory?") ? [{ id: 2, name: "Drill", available_quantity: 4 }] : [] });

  it("role: read-only: no New transfer and a read-only note", () => {
    mount(panel(false));
    expect(screen.queryByRole("button", { name: "New transfer" })).toBeNull();
    expect(screen.getByText("Transfers are managed by inventory staff.")).toBeInTheDocument();
  });

  it("a line with no product is refused locally and nothing is sent", async () => {
    serve();
    mount(panel(true));
    fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Restock" } });
    fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
    expect(screen.getByText("Choose a product for every line.")).toBeInTheDocument();
    expect(posts()).toHaveLength(0);
  });

  it("a valid transfer sends the trimmed reason and lines, refreshes transfers and closes the dialog", async () => {
    serve();
    const { invalidate } = mount(panel(true));
    fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByRole("option", { name: "Drill (4 available)" });
    fireEvent.change(screen.getByLabelText("Product for transfer line 1"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: " Restock " } });
    fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(JSON.parse(posts()[0][1].body)).toEqual({ source_container_id: null, destination_container_id: null, destination_makerspace_id: null, reason: "Restock", lines: [{ product_id: 2, quantity: 1 }], idempotency_key: expect.any(String) });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["transfers", 7] }));
    await waitFor(() => expect(screen.queryByLabelText("Reason")).toBeNull());
  });

  it("a refused transfer keeps the dialog and the typed reason", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new Error("Not enough stock.");
      return { count: 0, results: path.includes("/inventory?") ? [{ id: 2, name: "Drill", available_quantity: 4 }] : [] };
    });
    mount(panel(true));
    fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByRole("option", { name: "Drill (4 available)" });
    fireEvent.change(screen.getByLabelText("Product for transfer line 1"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Restock" } });
    fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
    expect(await screen.findByText(/Not enough stock/)).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toHaveValue("Restock");
  });
});
