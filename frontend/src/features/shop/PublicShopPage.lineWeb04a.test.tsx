/** line-web-04a P3-F7: category chips come from the shop summary, not only the pages already read; r2 F9: locale order. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { PublicShopPage } from "./PublicShopPage";

const mocks = vi.hoisted(() => ({ tenant: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest: mocks.tenant }));
vi.mock("./useShopSpace", () => ({
  useShopSpace: () => {
    const { slug = "lab" } = useParams();
    return { slug, name: slug, bootstrap: { modules: ["shop"], features: ["shop.online"], charges_tracked: {} }, brandStyle: {},
      path: (part = "") => `/m/${slug}${part ? `/${part}` : ""}`, chrome: { makerspace: { slug, name: slug }, nav: [], footer: { links: [] } } };
  },
  useMemberSession: () => ["anonymous", vi.fn()],
}));

it("offers a category whose products are all on a later page", async () => {
  const pen = { id: 1, slug: "pen", name: "Pen", kind: "merch", category: "Stationery", unit: "", image_url: "", price_from: 10, price_to: 10,
    members_only: false, max_per_order: null, sold_out: false, variants: [{ id: 11, name: "", options: {}, price: 10, sold_out: false, stock_label: "in_stock", stock_count: null }] };
  mocks.tenant.mockImplementation((_slug: string, path: string) => Promise.resolve(path.endsWith("/shop/")
    ? { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false, policy_text: "", pickup_note: "",
      returns_days: 0, hold_minutes: null, pickup_events: [], categories: ["Stationery", "Zines"] }
    : { count: 30, next: "p2", previous: null, results: [pen] }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/shop"]}><Routes><Route path="/m/:slug/shop" element={<PublicShopPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
  expect(await screen.findByRole("button", { name: "Zines" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Stationery" })).toBeInTheDocument();
});

it("sorts the chips in the reader's alphabet, not by character code (line-web-04a-r2 F9)", async () => {
  mocks.tenant.mockImplementation((_slug: string, path: string) => Promise.resolve(path.endsWith("/shop/")
    ? { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false, policy_text: "", pickup_note: "",
      returns_days: 0, hold_minutes: null, pickup_events: [], categories: ["Zines", "apple", "Écrans", "Badges"] }
    : { count: 1, next: null, previous: null, results: [{ id: 2, slug: "tee", name: "Tee", kind: "merch", category: "Zines", unit: "", image_url: "",
      price_from: 10, price_to: 10, members_only: false, max_per_order: null, sold_out: false,
      variants: [{ id: 21, name: "", options: {}, price: 10, sold_out: false, stock_label: "in_stock", stock_count: null }] }] }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/shop"]}><Routes><Route path="/m/:slug/shop" element={<PublicShopPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
  const group = await screen.findByRole("group", { name: "Filter by category" });
  expect(within(group).getAllByRole("button").map(button => button.textContent).slice(1)).toEqual(["apple", "Badges", "Écrans", "Zines"]);
});
