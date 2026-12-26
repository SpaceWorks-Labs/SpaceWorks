import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { ShopCashUp } from "./ShopCashUp";

const mocks = vi.hoisted(() => ({ staff: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: mocks.staff }));

const drawer = (row: object) => ({ id: 5, status: "open", currency: "inr", opening_float: "500.00", opened_by: 1,
  opened_at: "2026-11-04T09:00:00Z", counted_cash: null, expected_cash: null, variance: null, note: "", closed_by: null,
  closing_at: null, confirmed_by: null, closed_at: null, expected_now: "500.00", ...row });
const listed = (rows: object[]) => ({ count: rows.length, next: null, previous: null, results: rows });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <ShopCashUp makerspaceId={4} canManage onLeave={vi.fn()} /></QueryClientProvider>);

beforeEach(() => { mocks.staff.mockReset(); });

it("starts the next drawer with an empty count and note", async () => {
  let rows: object[] = [drawer({})];
  mocks.staff.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method !== "POST") return path.includes("cash-sessions") ? listed(rows) : { currency: "inr" };
    if (path.endsWith("/close/")) {
      const closing = drawer({ status: "closing", counted_cash: "735.00", expected_cash: "740.00", closed_by: 1 });
      rows = [closing];
      return closing;
    }
    const opened = drawer({ id: 6 });
    rows = [opened, ...rows];
    return opened;
  });
  show();
  fireEvent.change(await screen.findByLabelText("Counted cash"), { target: { value: "735" } });
  fireEvent.change(screen.getByLabelText("Note (optional)"), { target: { value: "5 short" } });
  fireEvent.click(screen.getByRole("button", { name: "Close and record the count" }));
  fireEvent.click(await screen.findByRole("button", { name: "Open a new drawer meanwhile" }));
  fireEvent.change(await screen.findByLabelText("Opening float"), { target: { value: "100" } });
  fireEvent.click(screen.getByRole("button", { name: "Open the drawer" }));
  expect(await screen.findByLabelText("Counted cash")).toHaveValue(null);
  expect(screen.getByLabelText("Note (optional)")).toHaveValue("");
});

it("shows the waiting count this person may confirm, not only the newest", async () => {
  mocks.staff.mockResolvedValue(listed([
    drawer({ id: 9, status: "closing", note: "Sunday", closed_by: 2, may_confirm: false }),
    drawer({ id: 8, status: "closing", note: "Saturday", closed_by: 1, may_confirm: true }),
  ]));
  show();
  expect(await screen.findByText(/Note: Saturday\./)).toBeVisible();
});
