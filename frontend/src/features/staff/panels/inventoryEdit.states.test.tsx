import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { AssetEditForm } from "./AssetEditForm";
import { Categories } from "./Categories";
import { ContainerCreateModal } from "./ContainerCreateModal";
import { ReorderSuggestions } from "./ReorderSuggestions";
import type { Makerspace } from "./shared";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("./SearchPickers", () => ({ ContainerSearchPicker: ({ label }: { label: string }) => <p>{label} picker</p> }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
function mount(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return { invalidate };
}
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("AssetEditForm", () => {
  const asset = { id: 9, asset_tag: "T-1", serial_number: "S1", status: "available", box: null, notes: "", public_self_checkout_enabled: false };

  it.each(["issued", "reserved"])("a %s unit cannot be edited and says to finish the loan", status => {
    mount(<AssetEditForm asset={{ ...asset, status }} makerspaceId={7} onSaved={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText(new RegExp(`currently ${status === "issued" ? "Issued" : "Reserved"}; finish its loan`))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("an available unit saves trimmed values and reports saved", async () => {
    const onSaved = vi.fn();
    mount(<AssetEditForm asset={asset} makerspaceId={7} onSaved={onSaved} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Asset tag"), { target: { value: " T-2 " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(staffRequest).toHaveBeenCalledWith("/admin/assets/9", { method: "PATCH", body: expect.stringContaining('"asset_tag":"T-2"') });
  });

  it("a blank asset tag cannot be saved", () => {
    mount(<AssetEditForm asset={asset} makerspaceId={7} onSaved={vi.fn()} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Asset tag"), { target: { value: "  " } });
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("a refused tag is named on the Asset tag field and the typed value is kept", async () => {
    staffRequest.mockRejectedValue(apiError(400, { asset_tag: ["This asset tag is already used."] }));
    const onSaved = vi.fn();
    mount(<AssetEditForm asset={asset} makerspaceId={7} onSaved={onSaved} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Asset tag"), { target: { value: "T-2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getAllByText("This asset tag is already used.").length).toBeGreaterThan(0));
    expect(screen.getByLabelText("Asset tag")).toHaveValue("T-2");
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("Cancel leaves without sending anything", () => {
    const onCancel = vi.fn();
    mount(<AssetEditForm asset={asset} makerspaceId={7} onSaved={vi.fn()} onCancel={onCancel} />);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
    expect(staffRequest).not.toHaveBeenCalled();
  });
});

describe("ContainerCreateModal", () => {
  it("blank label: Create container is disabled", () => {
    mount(<ContainerCreateModal makerspaceId={7} open onClose={vi.fn()} onCreated={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Create container" })).toBeDisabled();
  });

  it("creates with trimmed values, refreshes container and QR views and hands back the container", async () => {
    staffRequest.mockResolvedValue({ id: 12, label: "Bin 4" });
    const onCreated = vi.fn();
    const { invalidate } = mount(<ContainerCreateModal makerspaceId={7} open onClose={vi.fn()} onCreated={onCreated} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Label" }), { target: { value: " Bin 4 " } });
    fireEvent.click(screen.getByRole("button", { name: "Create container" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith({ id: 12, label: "Bin 4" }));
    expect(staffRequest).toHaveBeenCalledWith("/admin/qr/boxes", { method: "POST", body: JSON.stringify({ makerspace_id: 7, label: "Bin 4", location: "", description: "" }) });
    expect(invalidate).toHaveBeenCalled();
  });

  it("an unexpected failure shows in the alert and keeps the dialog open", async () => {
    staffRequest.mockRejectedValue(new Error("Storage is full."));
    const onClose = vi.fn();
    mount(<ContainerCreateModal makerspaceId={7} open onClose={onClose} onCreated={vi.fn()} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Label" }), { target: { value: "Bin 4" } });
    fireEvent.click(screen.getByRole("button", { name: "Create container" }));
    expect(await screen.findByText("Storage is full.")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("Categories", () => {
  const row = { id: 3, name: "Hand tools", slug: "hand-tools", display_order: 2, icon: "", product_count: 4 };
  const serve = () => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => init?.method ? {} : path.endsWith("/categories") ? { count: 1, results: [row] } : []);

  it("empty list offers Add category", async () => {
    staffRequest.mockResolvedValue({ count: 0, results: [] });
    mount(<Categories makerspace={space} />);
    expect(await screen.findByText(/No categories yet/)).toBeInTheDocument();
  });

  it("adds a category without a slug and refreshes the catalogue and public list", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? {} : { count: 0, results: [] });
    const { invalidate } = mount(<Categories makerspace={space} />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Add category" }))[0]);
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Name" }), { target: { value: " Lasers " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add category" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/categories", { method: "POST", body: JSON.stringify({ name: "Lasers", icon: "" }) }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["categories", 7] }));
  });

  it("edits a row in place: Save sends the new name and never the slug", async () => {
    serve();
    mount(<Categories makerspace={space} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Name for Hand tools"), { target: { value: "Tools" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/categories/3", { method: "PATCH", body: JSON.stringify({ name: "Tools", display_order: 2, icon: "" }) }));
  });

  it("a blank edited name cannot be saved", async () => {
    serve();
    mount(<Categories makerspace={space} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Name for Hand tools"), { target: { value: " " } });
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("delete names how many products it detaches and sends nothing until confirmed", async () => {
    serve();
    mount(<Categories makerspace={space} />);
    fireEvent.click(await screen.findByRole("button", { name: "Actions for Hand tools" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /Delete/ }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/detach 4 products/)).toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/categories/3", expect.anything());
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/categories/3", { method: "DELETE" }));
  });

  it("a refused edit shows the server's reason", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => { if (init?.method) throw new Error("Category is locked."); return path.endsWith("/categories") ? { count: 1, results: [row] } : []; });
    mount(<Categories makerspace={space} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Category is locked.")).toBeInTheDocument();
  });
});

describe("ReorderSuggestions", () => {
  const rows = { count: 1, results: [{ id: 7, name: "Driver", available_quantity: 2, reorder_point: 3, reorder_quantity: 6, supplier: "", sku: "D1" }] };

  it("a viewer who cannot procure sees the suggestions without a draft button", async () => {
    staffRequest.mockResolvedValue(rows);
    mount(<ReorderSuggestions makerspaceId={5} canProcure={false} />);
    fireEvent.click(await screen.findByRole("button", { name: /Review suggestions/ }));
    expect(await screen.findByText("Driver")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Draft order/ })).toBeNull();
  });

  it("a product with no reorder quantity cannot be drafted", async () => {
    staffRequest.mockResolvedValue({ ...rows, results: [{ ...rows.results[0], reorder_quantity: 0 }] });
    mount(<ReorderSuggestions makerspaceId={5} canProcure />);
    fireEvent.click(await screen.findByRole("button", { name: /Review suggestions/ }));
    expect(await screen.findByRole("button", { name: "Draft order for 0" })).toBeDisabled();
  });

  it("a refused draft shows the reason and no success message", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (path.endsWith("reorder-draft")) throw new Error("A draft already exists."); return rows; });
    mount(<ReorderSuggestions makerspaceId={5} canProcure />);
    fireEvent.click(await screen.findByRole("button", { name: /Review suggestions/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Draft order for 6" }));
    expect(await screen.findByText("A draft already exists.")).toBeInTheDocument();
    expect(screen.queryByText(/Procurement draft/)).toBeNull();
  });

  it("nothing at its reorder point shows no callout", async () => {
    staffRequest.mockResolvedValue({ count: 0, results: [] });
    mount(<ReorderSuggestions makerspaceId={5} canProcure />);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /Review suggestions/ })).toBeNull();
  });
});
