// persona-fx-public r2 F10: search, category and page live in the URL; this test fails without that fix.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

const inventory = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn().mockResolvedValue({ results: [] }), staffRequest: vi.fn() }));
vi.mock("../../lib/api/sessionTokens", () => ({ hasSessionIdentity: () => false, getSessionOwner: () => "" }));
vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "" }) }));
vi.mock("../../components/layouts/useLayoutMedia", () => ({ useLayoutMedia: () => false }));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "single", slug: "lab", modules: new Set<string>(), bootstrap: { makerspace: { id: 4, name: "Lab" }, branding: {}, features: [] } }), useTenantPath: () => (path: string) => `/m/lab/${path}`,
  useOptionalTenant: () => ({ mode: "single" }), tenantPath: (_mode: string, _slug: string, path = "") => `/${path}` }));
vi.mock("../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({}), usePublicCategories: () => ({ data: [] }),
  usePublicInventory: (...args: unknown[]) => { inventory(...args); return { data: { results: [], count: 60 }, isLoading: false, isError: false, isFetching: false }; } }));
vi.mock("./PublicInventoryParts", async (importOriginal) => ({ ...await importOriginal<typeof import("./PublicInventoryParts")>(), CatalogSidebar: ({ onSelect }: { onSelect: (view: { kind: "category"; slug: string }) => void }) =>
  <button type="button" onClick={() => onSelect({ kind: "category", slug: "parts" })}>Parts</button> }));

import { PublicInventoryPage } from "./PublicInventoryPage";

function Where() { const { search } = useLocation(); return <output aria-label="url">{search}</output>; }
function show(url: string, embedded = false) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[url]}><Routes>
    <Route path="/m/:slug/inventory" element={<><PublicInventoryPage embedded={embedded ? ({ body }) => body : undefined} /><Where /></>} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => inventory.mockClear());

it("reads search, category and page from the URL and asks for exactly that list", () => {
  show("/m/lab/inventory?q=drill&category=tools&page=2");
  expect(screen.getByRole("searchbox", { name: "Search inventory" })).toHaveValue("drill");
  expect(inventory).toHaveBeenLastCalledWith("lab", 2, "drill", "tools", "name");
});

it("choosing another category writes it to the URL and goes back to page one", () => {
  show("/m/lab/inventory?q=drill&category=tools&page=2");
  fireEvent.click(screen.getByRole("button", { name: "Parts" }));
  const params = new URLSearchParams(screen.getByRole("status", { name: "url" }).textContent ?? "");
  expect(params.get("category")).toBe("parts");
  expect(params.get("q")).toBe("drill");
  expect(params.has("page")).toBe(false);
  expect(inventory).toHaveBeenLastCalledWith("lab", 1, "drill", "parts", "name");
});

it("an embedded catalogue keeps its state under the inventory_ prefix", () => {
  show("/m/lab/inventory?q=other&inventory_q=drill&inventory_page=2", true);
  expect(screen.getByRole("searchbox", { name: "Search inventory" })).toHaveValue("drill");
  expect(inventory).toHaveBeenLastCalledWith("lab", 2, "drill", "", "name");
});
