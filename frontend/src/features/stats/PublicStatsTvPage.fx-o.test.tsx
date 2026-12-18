import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PublicStatsTvPage } from "./PublicStatsTvPage";
import type { PublicStatsResponse } from "./api";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), apiGet }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central" }) }));
afterEach(() => vi.useRealTimers());

it("polls from the initial error and displays the board once the API recovers", async () => {
  vi.useFakeTimers();
  const stats: PublicStatsResponse = {
    sections: [], period: { key: "month", label: "December 2026", start: null, end: null }, headline: [], metrics: [],
    tv: { enabled: true, refresh_seconds: 45 }, machines: null, printing: null, hardware: null,
    current_loans: null, events: null, community: null,
  };
  apiGet.mockRejectedValueOnce(new StructuredApiError(503, { code: "unavailable" })).mockResolvedValue(stats);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/stats/tv"]}><Routes>
    <Route path="/m/:slug/stats/tv" element={<PublicStatsTvPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
  await act(async () => vi.advanceTimersByTimeAsync(1));
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load public stats.");
  expect(apiGet).toHaveBeenCalledTimes(1);
  await act(async () => vi.advanceTimersByTimeAsync(60_001));
  expect(apiGet).toHaveBeenCalledTimes(2);
  expect(screen.getByText("December 2026")).toBeVisible();
});
