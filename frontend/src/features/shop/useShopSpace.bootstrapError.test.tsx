import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { bootstrapTenant, StructuredApiError, tenantPublicRequest } from "../../lib/api";
import { PublicShopPage } from "./PublicShopPage";

// line-web-03-r3 F7: `useShopSpace` returns the central bootstrap's error and refetch, and the shop shows the
// failure with a Retry instead of generic "Makerspace" chrome.
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/tenant", async original => ({ ...await original<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "central" }), useOptionalTenant: () => ({ mode: "central" }),
  useTenantPath: () => (part = "") => `/m/lab${part ? `/${part}` : ""}` }));
vi.mock("../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));

beforeEach(() => {
  vi.mocked(bootstrapTenant).mockReset();
  vi.mocked(tenantPublicRequest).mockReset().mockImplementation(async (_slug: string, path: string) => path.includes("products")
    ? { count: 0, next: null, previous: null, results: [] } as never
    : { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false, policy_text: "",
      pickup_note: "", returns_days: 7, hold_minutes: 60, pickup_events: [] } as never);
});

it("shows the bootstrap failure with a Retry that refetches", async () => {
  vi.mocked(bootstrapTenant).mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Space did not load." }))
    .mockResolvedValueOnce({ makerspace: { id: 7, slug: "lab", name: "Lab" }, branding: {}, modules: ["shop"], features: ["shop.online"] } as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/shop"]}><Routes><Route path="/m/:slug/shop" element={<PublicShopPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
  // persona-fx-public r2 F10: the outage reads as translated copy; the server's own sentence is not shown.
  expect(await screen.findByText("Couldn't load this space. Try again.")).toBeInTheDocument();
  expect(screen.queryByText("Space did not load.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(bootstrapTenant).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByText("Couldn't load this space. Try again.")).toBeNull());
});
