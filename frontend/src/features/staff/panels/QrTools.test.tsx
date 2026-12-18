import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { QrTools } from "./QrTools";
import { StructuredApiError } from "../../../lib/api/errors";
import type { Makerspace } from "./shared";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request, downloadStaffFile: vi.fn() }));
function show(modules: string[], failures: Record<string, StructuredApiError> = {}) {
 request.mockImplementation(async path => {
   if (failures[path]) throw failures[path];
   return path === "/admin/qr-print-batches/3" ? { id: 3, title: "Workshop labels", items: [] } :
   { results: path.includes("/inventory?") ? [{ id: 1, name: "Screws", tracking_mode: "quantity", available_quantity: 20 }, { id: 2, name: "Drill", tracking_mode: "individual", available_quantity: 4 }] : [] };
 });
 const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
 return { client, ...render(<MemoryRouter initialEntries={["/admin/qr-tools?batch=3"]}><QueryClientProvider client={client}><QrTools makerspace={{ id: 7, enabled_modules: modules } as Makerspace} /></QueryClientProvider></MemoryRouter>) };
}

it("switches label modes and restricts unit choices to individually tracked items", async () => {
 show(["qr_print_batches", "asset_units"]);
 await screen.findByRole("radio", { name: "Item" });
 await screen.findByRole("option", { name: /Screws/ });
 fireEvent.click(screen.getByRole("radio", { name: "Units" }));
 expect(screen.getByRole("radio", { name: "Units" })).toHaveAttribute("aria-checked", "true");
 expect(screen.queryByRole("option", { name: /Screws/ })).not.toBeInTheDocument();
 expect(screen.getByRole("option", { name: /Drill/ })).toBeInTheDocument();
 fireEvent.click(screen.getByRole("radio", { name: "Reprint a unit" }));
 expect(screen.getByLabelText("Inventory item")).toHaveValue("");
});

it("shows a failed product request on the batch where the picker is used", async () => {
  const path = "/admin/makerspace/7/inventory?page_size=1000";
  const failures: Record<string, StructuredApiError> = { [path]: new StructuredApiError(503, { code: "storage_unavailable" }) };
  const { client } = show(["qr_print_batches", "asset_units"], failures);
  await screen.findByRole("alert");
  expect(client.getQueryState(["inventory", 7])?.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(screen.getByLabelText("Inventory item")).toBeDisabled();
  delete failures[path];
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("option", { name: /Screws/ })).toBeVisible();
  expect(screen.getByLabelText("Inventory item")).toBeEnabled();
});

it("shows a refused existing-unit request separately from a successful empty list", async () => {
  const path = "/admin/inventory/2/assets?page_size=1000";
  const { client } = show(["qr_print_batches", "asset_units"], {
    [path]: new StructuredApiError(403, { detail: "Units unavailable", code: "permission_denied" }),
  });
  await screen.findByRole("radio", { name: "Reprint a unit" });
  fireEvent.click(screen.getByRole("radio", { name: "Reprint a unit" }));
  await screen.findByRole("option", { name: /Drill/ });
  fireEvent.change(screen.getByLabelText("Inventory item"), { target: { value: "2" } });
  expect(await screen.findByRole("alert")).toHaveTextContent("Units unavailable");
  expect(client.getQueryState(["inventory-assets", 2])?.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByText("No individual units yet.")).toBeNull();
  expect(screen.getByLabelText("Existing unit to reprint")).toBeDisabled();
  expect(screen.getByRole("button", { name: "Reprint unit QR" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("hides unit generation and reprint with asset_units off", async () => {
 const off = show(["qr_print_batches"]);
 await screen.findByRole("radio", { name: "Item" });
 for (const name of ["Units", "Reprint a unit"]) {
   expect(screen.queryAllByRole("radio", { name })).toHaveLength(0);
 }
 off.unmount();
 show(["qr_print_batches", "asset_units"]);
 expect(await screen.findByRole("radio", { name: "Units" })).toBeVisible();
 expect(screen.getByRole("radio", { name: "Reprint a unit" })).toBeVisible();
});

it("hides Send to a label printer when devices is off", async () => {
 const off = show(["qr_print_batches", "asset_units"]);
 await screen.findByRole("heading", { name: "Workshop labels" });
 expect(screen.queryAllByRole("heading", { name: "Send to a label printer" })).toHaveLength(0);
 off.unmount();
 show(["qr_print_batches", "asset_units", "devices"]);
 expect(await screen.findByRole("heading", { name: "Send to a label printer" })).toBeVisible();
});
