import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { TenantProvider } from "../../../lib/tenant";
import { MemberOrdersPage } from "./MemberOrdersPage";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request }));
vi.mock("../../inventory/usePublicInventory", () => ({ useTenantBootstrap: (slug: string) => ({ data: { makerspace: { id: slug === "studio" ? 8 : 7 } }, isLoading: false }) }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in</p> }));

const row = (id: number, title: string) => ({ id, kind: "tickets", status: "paid", event: 5, series: null, event_title: title, currency: "inr",
  total: "21.00", lines: [], seats: [] });

beforeEach(() => vi.clearAllMocks());

it("requests the next page of ticket orders from the pager", async () => {
  mocks.request.mockImplementation(async (path: string) => path.includes("page=2")
    ? { count: 30, next: null, results: [row(2, "Second page event")] } : { count: 30, next: "x", results: [row(1, "First page event")] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/member/orders"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/orders" element={<MemberOrdersPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByRole("link", { name: /First page event/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByRole("link", { name: /Second page event/ })).toBeVisible();
  await waitFor(() => expect(mocks.request).toHaveBeenCalledWith("/member/makerspaces/7/orders/?page=2"));
});

it("never shows the former space's ticket orders under the new space", async () => {
  let finish!: (data: unknown) => void;
  mocks.request.mockImplementation(async (path: string) => path.includes("/makerspaces/8/")
    ? new Promise(resolve => { finish = resolve; })
    : { count: 1, next: null, results: [row(1, "Workshop ticket")] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/member/orders"]}><TenantProvider>
      <Link to="/m/studio/member/orders">Studio tickets</Link>
      <Routes><Route path="/m/:slug/member/orders" element={<MemberOrdersPage />} /></Routes>
    </TenantProvider></MemoryRouter>
  </QueryClientProvider>);
  expect(await screen.findByRole("link", { name: /Workshop ticket/ })).toHaveAttribute("href", "/m/lab/member/orders/1");
  fireEvent.click(screen.getByRole("link", { name: "Studio tickets" }));
  await waitFor(() => expect(mocks.request).toHaveBeenCalledWith("/member/makerspaces/8/orders/"));
  expect(screen.queryByRole("link", { name: /Workshop ticket/ })).toBeNull();
  finish({ count: 0, next: null, results: [] });
  expect(await screen.findByText("You have no ticket orders yet.")).toBeVisible();
});
