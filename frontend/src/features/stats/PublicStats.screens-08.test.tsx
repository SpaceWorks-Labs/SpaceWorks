import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import type { PublicStatsResponse } from "./api";
import { PublicStatsTvPage } from "./PublicStatsTvPage";
import { StatsBody } from "./StatsBody";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), apiGet }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central" }) }));
afterEach(() => { vi.useRealTimers(); apiGet.mockReset(); });

const stats: PublicStatsResponse = {
  sections: ["community"], period: { key: "all", label: "All time", start: null, end: null }, headline: [], metrics: [{ key: "community.active", section: "community", label: "People here", kind: "count", value: 12, suppressed: false }],
  tv: { enabled: true, refresh_seconds: 45 }, machines: null, printing: null, hardware: null, current_loans: null, events: null,
  community: { active_members: { value: 12, suppressed: false }, new_members: { value: 4, suppressed: false },
    bookings: { value: 8, suppressed: false }, checkins: { value: 9, suppressed: false } },
};

function tv() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/stats/tv"]}><Routes><Route path="/m/:slug/stats/tv" element={<PublicStatsTvPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
}
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("keeps the TV board through one failed refresh (screens-08 F10)", async () => {
  vi.useFakeTimers();
  apiGet.mockResolvedValueOnce(stats).mockRejectedValue(new StructuredApiError(503, { code: "unavailable" }));
  tv();
  await wait(1);
  expect(screen.getByText("People here")).toBeVisible();
  await wait(60_001);
  expect(apiGet.mock.calls.length).toBeGreaterThan(1);
  expect(screen.getByText("People here")).toBeVisible();
});

it("clears the TV board once the page is switched off (screens-08 F10)", async () => {
  vi.useFakeTimers();
  apiGet.mockResolvedValueOnce(stats).mockRejectedValue(new StructuredApiError(404, { code: "not_found" }));
  tv();
  await wait(1);
  expect(screen.getByText("People here")).toBeVisible();
  await wait(60_001);
  expect(screen.queryByText("People here")).toBeNull();
});

it("translates the community labels (screens-08 F9)", () => {
  const restore = activatePseudoLocale(["Active members", "Bookings"]);
  try {
    render(<MemoryRouter><StatsBody stats={stats} eventHref={token => token} /></MemoryRouter>);
    expect(screen.getByText(pseudo("Active members"))).toBeVisible();
    expect(screen.queryByText("Active members")).toBeNull();
  } finally { restore(); }
});
