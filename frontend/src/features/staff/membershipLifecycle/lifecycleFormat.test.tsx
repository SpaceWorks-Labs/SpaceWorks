import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FinancialYearSetting } from "./FinancialYearSetting";
import { MembershipInsights } from "./MembershipInsights";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const year = { financial_year_start_month: 4, current_label: "2026-27", current_start: "2026-04-01", current_end: "2027-03-31",
  presets: [{ key: "this", label: "FY 2026-27", start: "2026-04-01", end: "2027-03-31" }] };
const reports: Record<string, unknown[][]> = {
  "membership-renewals": [["period", "forecast_amount", "actual_amount", "currency"], ["2026-05", "1200", "800.5", "inr"]],
  "membership-expiry-calendar": [["week_start", "terms_ending", "currency"], ["2026-12-07", 3, "inr"]],
};

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => {
    if (path.endsWith("/financial-year")) return Promise.resolve(year);
    const key = /analytics\/([\w-]+)/.exec(path)?.[1] ?? "";
    return Promise.resolve({ rows: reports[key] ?? [] });
  });
});

describe("membership lifecycle money and dates (UX-B P2)", () => {
  it("shows renewal forecasts as money and expiry weeks as calendar days", async () => {
    wrap(<MembershipInsights makerspaceId={3} />);
    // formatMoney replaces the old "forecast 1200 · collected 800.5 INR".
    expect(await screen.findByText("2026-05: forecast ₹1,200.00 · collected ₹800.50")).toBeInTheDocument();
    expect(screen.getByText("Week of Dec 7, 2026: 3 ending")).toBeInTheDocument();
  });

  it("shows the financial year's bounds as the calendar days the server sent", async () => {
    wrap(<FinancialYearSetting makerspaceId={3} canEdit={false} />);
    // `new Date("2026-04-01")` is UTC midnight and read 31 March anywhere west of UTC.
    expect(await screen.findByText("This year: FY 2026-27 (Apr 1, 2026 – Mar 31, 2027)")).toBeInTheDocument();
  });
});
