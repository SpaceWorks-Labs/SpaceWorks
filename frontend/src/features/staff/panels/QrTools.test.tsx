import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { QrTools } from "./QrTools";
import type { Makerspace } from "./shared";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request, downloadStaffFile: vi.fn() }));
function show(modules: string[]) {
 request.mockImplementation(async path => path === "/admin/qr-print-batches/3" ? { id: 3, title: "Workshop labels", items: [] } :
   { results: path.includes("/inventory?") ? [{ id: 1, name: "Screws", tracking_mode: "quantity", available_quantity: 20 }, { id: 2, name: "Drill", tracking_mode: "individual", available_quantity: 4 }] : [] });
 return render(<MemoryRouter initialEntries={["/admin/qr-tools?batch=3"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><QrTools makerspace={{ id: 7, enabled_modules: modules } as Makerspace} /></QueryClientProvider></MemoryRouter>);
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
