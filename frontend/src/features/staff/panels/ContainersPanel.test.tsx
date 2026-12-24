import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContainersPanel } from "./ContainersPanel";
import type { Makerspace } from "./shared";
import { StructuredApiError } from "../../../lib/api/errors";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: request }));
vi.mock("./ContainerDetail", () => ({ ContainerDetail: (p: { container: { label: string }; warrantyEnabled: boolean; kitEnabled: boolean; canEditInventory: boolean }) =>
  <div>detail {p.container.label} warranty:{String(p.warrantyEnabled)} kit:{String(p.kitEnabled)} edit:{String(p.canEditInventory)}</div> }));

const containers = [
  { id: 1, code: "BX-1", label: "Soldering box", location: "Shelf A", is_active: true },
  { id: 2, code: "BX-2", label: "Old bin", location: "Cellar", is_active: false },
];
function setup(path = "/admin/containers", features: string[] = []) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><ContainersPanel makerspace={{ id: 7, slug: "forge", name: "Forge", enabled_features: features } as unknown as Makerspace} canEditInventory /></MemoryRouter></QueryClientProvider>);
}
// UX-PRO-FIX-2 R3: the server filters and pages, so this fake answers `q`, `active` and the detail read.
function server(rows = containers) {
  request.mockImplementation((path: string) => {
    const url = new URL(path, "http://x");
    const detail = url.pathname.match(/\/admin\/containers\/(\d+)$/);
    if (detail) return Promise.resolve(rows.find(row => row.id === Number(detail[1])));
    const term = (url.searchParams.get("q") ?? "").toLowerCase();
    const active = url.searchParams.get("active");
    const results = rows.filter(row => row.label.toLowerCase().includes(term) && (active === null || String(row.is_active) === active));
    return Promise.resolve({ count: results.length, results });
  });
}
beforeEach(() => { request.mockReset(); });

describe("ContainersPanel (IN-14)", () => {
  it("lists containers from the scoped endpoint", async () => {
    server();
    setup();
    expect(await screen.findByText("Soldering box")).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith("/admin/makerspace/7/containers?page=1");
    expect(screen.getByText("Old bin")).toBeInTheDocument();
    expect(screen.getByText("BX-1 · Shelf A")).toBeInTheDocument();
  });

  it("filters by the inactive tab", async () => {
    server();
    setup("/admin/containers?view=inactive");
    expect(await screen.findByText("Old bin")).toBeInTheDocument();
    expect(screen.queryByText("Soldering box")).toBeNull();
    expect(request).toHaveBeenCalledWith("/admin/makerspace/7/containers?page=1&active=false");
  });

  it("filters by search text and shows the filtered-empty message", async () => {
    server();
    setup("/admin/containers?q=zzz");
    expect(await screen.findByText("Nothing matches these filters.")).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith("/admin/makerspace/7/containers?page=1&q=zzz");
  });

  it("creates a container from the empty state and opens its details", async () => {
    const rows: typeof containers = [];
    server(rows);
    const read = request.getMockImplementation()!;
    request.mockImplementation((path: string, init?: RequestInit) => {
      if (path !== "/admin/qr/boxes" || init?.method !== "POST") return read(path);
      const created = { id: 3, code: "BX-3", label: "Parts bin", location: "Shelf B", is_active: true };
      rows.push(created);
      return Promise.resolve(created);
    });
    setup();
    expect(await screen.findByText(/No containers yet/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /New container/ })[0]);
    const modal = await screen.findByRole("dialog", { name: "New container" });
    fireEvent.change(within(modal).getByRole("textbox", { name: "Label" }), { target: { value: "Parts bin" } });
    fireEvent.change(within(modal).getByRole("textbox", { name: "Location (optional)" }), { target: { value: "Shelf B" } });
    fireEvent.click(within(modal).getByRole("button", { name: "Create container" }));
    expect(await screen.findByText(/detail Parts bin/)).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith("/admin/qr/boxes", { method: "POST", body: JSON.stringify({
      makerspace_id: 7, label: "Parts bin", location: "Shelf B", description: "",
    }) });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New container" })).toBeNull());
  });

  it("shows loading before reporting an empty container list", async () => {
    let finish!: (value: unknown) => void;
    request.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    setup();
    expect(screen.getByRole("status", { name: /loading/i })).toBeInTheDocument();
    expect(screen.queryByText(/No containers yet/)).toBeNull();
    finish({ count: 0, results: [] });
    expect(await screen.findByText(/No containers yet/)).toBeInTheDocument();
  });

  it("opens the selected container with module flags derived from enabled features", async () => {
    server();
    setup("/admin/containers?container=1", ["inventory.warranty"]);
    expect(await screen.findByText(/detail Soldering box warranty:true kit:false edit:true/)).toBeInTheDocument();
  });

  it("shows an error state when containers cannot load", async () => {
    request.mockRejectedValue(new Error("boom"));
    setup();
    expect(await screen.findByText(/Couldn.t load containers/)).toBeInTheDocument();
  });
});

describe("ContainersPanel dead ends (screens-02a F15, X4)", () => {
  it("says a linked container was not found and leads back to the list", async () => {
    server();
    const answer = request.getMockImplementation()!;
    request.mockImplementation((path: string) => path.endsWith("/admin/containers/99") ? Promise.reject(Object.assign(new Error("Not found."), { status: 404 })) : answer(path));
    setup("/admin/containers?container=99");
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("This container was not found. It may have been deleted.")).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "All containers" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByText("Soldering box")).toBeInTheDocument();
  });

  it("goes back a page when the page it was on is gone", async () => {
    server();
    const answer = request.getMockImplementation()!;
    request.mockImplementation((path: string) => path.includes("page=2") ? Promise.reject(new StructuredApiError(404, { code: "not_found", detail: "Invalid page." })) : answer(path));
    setup("/admin/containers?page=2");
    expect(await screen.findByText("Soldering box")).toBeInTheDocument();
    expect(screen.queryByText("Invalid page.")).toBeNull();
  });
});
