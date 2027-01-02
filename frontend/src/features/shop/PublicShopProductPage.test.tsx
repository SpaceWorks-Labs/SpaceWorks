import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { PublicShopProductPage } from "./PublicShopProductPage";

const mocks = vi.hoisted(() => ({ tenant: vi.fn(), selling: true, modules: ["shop"], features: ["shop.online"] }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest: mocks.tenant }));
vi.mock("./useShopSpace", () => ({
  useShopSpace: () => ({ slug: "lab", name: "Lab", bootstrap: { modules: mocks.modules, features: mocks.features, charges_tracked: { shop: mocks.selling } },
    brandStyle: {}, path: (part = "") => `/m/lab${part ? `/${part}` : ""}`,
    chrome: { makerspace: { slug: "lab", name: "Lab" }, nav: [], footer: { links: [] } } }),
  useMemberSession: () => ["anonymous", vi.fn()],
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("min-width"), media: query,
    addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  mocks.selling = true;
  mocks.modules = ["shop"];
  mocks.features = ["shop.online"];
  window.localStorage.clear();
  mocks.tenant.mockImplementation((_slug: string, path: string) => Promise.resolve(path.endsWith("/shop/")
    ? { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false,
      policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: 2880, pickup_events: [] }
    : { id: 1, slug: "pen", name: "Pen", kind: "other", description: "Catalogue description", unit: "", category: "",
      image_url: "", price_from: mocks.selling ? 10 : null, price_to: mocks.selling ? 10 : null,
      sold_out: false, members_only: false, max_per_order: null,
      variants: [{ id: 11, name: "Standard", options: {}, price: mocks.selling ? 10 : null,
        sold_out: false, stock_label: "in_stock", stock_count: null }] }));
});

afterEach(() => vi.unstubAllGlobals());

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/shop/pen"]}>
    <Link to="/m/lab/shop/brush">Brush page</Link><Routes><Route path="/m/:slug/shop/:productSlug" element={<PublicShopProductPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
}

it.each([true, false])("keeps catalogue details and hides sale actions with charges off (desktop=%s)", async desktop => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: desktop && query.includes("min-width"), media: query,
    addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  mocks.selling = false;
  window.localStorage.setItem("spaceworks.shop.cart:lab", JSON.stringify([
    { variantId: 11, label: "Pen", quantity: 1, price: "10", productSlug: "pen" },
  ]));
  show();
  expect(await screen.findByText("Catalogue description")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Add to basket" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /View basket/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Basket" })).not.toBeInTheDocument();
  if (!desktop) fireEvent.click(screen.getByRole("button", { name: "View item" }));
  expect(await screen.findByText("This shop is not taking orders right now.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Add to basket" })).not.toBeInTheDocument();
  expect(window.localStorage.getItem("spaceworks.shop.cart:lab")).not.toBeNull();
});

it("starts a new product with a fresh quantity and the space's saved basket", async () => {
  const fallback = mocks.tenant.getMockImplementation()!;
  mocks.tenant.mockImplementation(async (slug: string, path: string) => {
    const data = await fallback(slug, path);
    return path.includes("/brush") ? { ...data, name: "Brush", slug: "brush" } : data;
  });
  const storage = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Storage unavailable"); });
  try {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Add to basket" }));
    expect(await screen.findByRole("list", { name: "Basket" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Close dialog" }));
  } finally {
    storage.mockRestore();
  }
  expect(window.localStorage.getItem("spaceworks.shop.cart:lab")).toBeNull();
  const before = await screen.findByRole("spinbutton", { name: "Quantity" });
  fireEvent.change(before, { target: { value: 7 } });
  expect(before).toHaveValue(7);
  fireEvent.click(screen.getByRole("link", { name: "Brush page" }));
  expect(await screen.findByRole("heading", { name: "Brush" })).toBeVisible();
  expect(screen.getByRole("spinbutton", { name: "Quantity" })).toHaveValue(1);
  expect(screen.getByRole("button", { name: "View basket (1)" })).toBeVisible();
});

it("allows a purchase when charges are on without requiring an online rail", async () => {
  show();
  expect(await screen.findByRole("button", { name: "Add to basket" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Add to basket" })).not.toHaveAttribute("aria-disabled");
  expect(screen.getByText(/and pay at the desk\./)).toBeVisible();
});

it.each(["shop", "shop.online"])("%s off hides the public product deep link", async gate => {
  if (gate === "shop") mocks.modules = [];
  else mocks.features = [];
  const view = show();
  expect(await screen.findByRole("heading", { name: "This shop is not available." })).toBeVisible();
  expect(screen.queryAllByRole("button", { name: "Add to basket" })).toHaveLength(0);
  expect(mocks.tenant).not.toHaveBeenCalled();
  view.unmount();

  mocks.modules = ["shop"];
  mocks.features = ["shop.online"];
  show();
  expect(await screen.findByRole("button", { name: "Add to basket" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Add to basket" })).not.toHaveAttribute("aria-disabled");
});

it("refuses an emptied or zero quantity instead of adding 1, and adds exactly what was typed (line-web-04b-r5)", async () => {
  show();
  const box = await screen.findByRole("spinbutton", { name: "Quantity" });
  fireEvent.change(box, { target: { value: "" } });
  expect(screen.getByText("Enter a number.")).toBeVisible();
  expect(box).toHaveAttribute("aria-invalid", "true");
  fireEvent.click(screen.getByRole("button", { name: "Add to basket" }));
  expect(screen.queryByRole("list", { name: "Basket" })).not.toBeInTheDocument();
  expect(window.localStorage.getItem("spaceworks.shop.cart:lab")).toBeNull();
  fireEvent.change(box, { target: { value: "0" } });
  expect(screen.getByText("Enter a number from 1 to 999.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Add to basket" }));
  expect(window.localStorage.getItem("spaceworks.shop.cart:lab")).toBeNull();
  fireEvent.change(box, { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "Add to basket" }));
  expect(await screen.findByRole("list", { name: "Basket" })).toBeVisible();
  expect(JSON.parse(window.localStorage.getItem("spaceworks.shop.cart:lab")!)[0].quantity).toBe(3);
});
