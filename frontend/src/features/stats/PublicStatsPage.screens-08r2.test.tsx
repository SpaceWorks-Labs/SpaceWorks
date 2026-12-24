import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { TenantProvider } from "../../lib/tenant";
import type { PublicStatsResponse } from "./api";
import { PublicStatsPage } from "./PublicStatsPage";

// screens-08-r2 F5: the numbers do not depend on the space's name and branding loading a second time.
const stats = vi.hoisted((): PublicStatsResponse => ({
  sections: ["community"], period: { key: "all", label: "All time", start: null, end: null }, headline: [],
  metrics: [{ key: "community.active_members", section: "community", label: "Active members", kind: "count", value: 12, suppressed: false }],
  tv: { enabled: true, refresh_seconds: 45 }, machines: null, printing: null, hardware: null, current_loans: null, events: null,
  community: { active_members: { value: 12, suppressed: false }, new_members: { value: 4, suppressed: false },
    bookings: { value: 8, suppressed: false }, checkins: { value: 9, suppressed: false } },
}));
const space = vi.hoisted(() => ({ query: {} as { data?: object; error: Error | null; refetch: () => void } }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), apiGet: vi.fn(async () => stats) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => space.query }));

const bootstrap = { makerspace: { name: "Lab" }, branding: { display_name: "Lab" }, modules: [], features: [] };
const show = (error: Error | null) => {
  space.query = { data: bootstrap, error, refetch: vi.fn() };
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/stats"]}><TenantProvider>
    <Routes><Route path="/m/:slug/stats" element={<PublicStatsPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
};

it("keeps the numbers when only the space's details fail to reload", async () => {
  show(new StructuredApiError(503, { code: "unavailable" }));
  expect((await screen.findAllByText("Active members"))[0]).toBeVisible();
  expect(screen.getByText("Couldn't refresh.")).toBeVisible();
});

it("still replaces the page once the space is gone", async () => {
  show(new StructuredApiError(404, { code: "not_found" }));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("Active members")).toBeNull();
});
