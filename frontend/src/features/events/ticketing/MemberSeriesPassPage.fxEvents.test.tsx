import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TenantProvider } from "../../../lib/tenant";
import { MemberSeriesPassPage } from "./MemberSeriesPassPage";

// persona-fx-events F1: the pass page says which dates one pass buys before the member pays.

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request, getAccessToken: () => "session" }));
vi.mock("../../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => ({ data: { makerspace: { id: 7 } }, isLoading: false, error: null, refetch: vi.fn() }) }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to buy a pass</p> }));

const covered = [
  { starts_at: "2027-03-01T17:00:00Z", timezone_name: "Europe/Berlin" }, { starts_at: "2027-03-08T17:00:00Z", timezone_name: "Europe/Berlin" },
  { starts_at: "2027-03-15T17:00:00Z", timezone_name: "Europe/Berlin" }, { starts_at: "2027-03-22T17:00:00Z", timezone_name: "Europe/Berlin" },
];

describe("series pass covered dates", () => {
  it("lists the four dates a four-session course pass covers", async () => {
    mocks.request.mockResolvedValue([{ id: 4, name: "Course pass", amount: "40.00", currency: "EUR", capacity: null,
      occurrence_refund_amount: "0", sales_end_at: null, is_active: true, covered_dates: covered }]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/series/12/passes"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/series/:seriesId/passes" element={<MemberSeriesPassPage />} />
    </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByRole("heading", { name: "Covers 4 dates" })).toBeVisible();
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0].querySelector("time")).toHaveAttribute("dateTime", "2027-03-01T17:00:00Z");
  });
});
