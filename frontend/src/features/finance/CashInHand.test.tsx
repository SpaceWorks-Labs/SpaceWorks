import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { reportItem } from "../../test/analyticsFixtures";
import { CashInHand } from "./CashInHand";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const catalog = { results: [reportItem("cash-in-hand", { title: "Cash in hand per collector", chart_spec: null, grains: ["day"] })] };
const asha = { collector_id: 4, collector: "asha", currency: "inr", received_cash: "1500.00", refunded_cash: "0.00",
  handed_over: "500.00", cash_in_hand: "1000.00" };

function respond(rows: Record<string, unknown>[]) {
  staffRequest.mockImplementation((path: string, init?: { method?: string }) => {
    if (path.endsWith("/reports/catalog")) return Promise.resolve(catalog);
    if (path.includes("/analytics/cash-in-hand")) return Promise.resolve({ typed_rows: rows, rows: [] });
    if (init?.method === "POST") return Promise.resolve({ entry_id: 1, collector_id: 4, amount: "1000.00", currency: "inr" });
    return Promise.reject(new Error(`unexpected ${path}`));
  });
}

beforeEach(() => { staffRequest.mockReset(); });

describe("CashInHand", () => {
  it("shows an empty state when nobody has recorded cash", async () => {
    respond([]);
    wrap(<CashInHand makerspaceId={3} canHandover />);
    expect(await screen.findByText(/Nobody has recorded a cash payment/)).toBeInTheDocument();
  });

  it("lists each collector and records a hand-over from their row", async () => {
    respond([asha]);
    wrap(<CashInHand makerspaceId={3} canHandover />);
    const table = await screen.findByRole("table", { name: "Cash in hand per collector" });
    expect(within(table).getByText("asha")).toBeInTheDocument();
    expect(within(table).getByText("₹1,000.00")).toBeInTheDocument();
    fireEvent.click(within(table).getByRole("button", { name: "Record hand-over" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText(/Amount/)).toHaveValue("1000.00");
    fireEvent.change(within(dialog).getByLabelText(/Note/), { target: { value: "To treasurer" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Record hand-over" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/3/billing/cash-handovers",
      expect.objectContaining({ method: "POST" })));
    const post = staffRequest.mock.calls.find(([path]) => String(path).endsWith("/cash-handovers"))!;
    expect(JSON.parse(post[1].body as string)).toMatchObject({ collector_id: 4, amount: "1000.00", currency: "inr", note: "To treasurer" });
    expect(await screen.findByText("Hand-over from asha recorded.")).toBeInTheDocument();
  });

  // Line-web-02-r2 F13 (P6-F14): a disabled action states why in visible text.
  it("says in visible text why a past date blocks the hand-over", async () => {
    respond([asha]);
    wrap(<CashInHand makerspaceId={3} canHandover />);
    await screen.findByRole("table", { name: "Cash in hand per collector" });
    expect(screen.queryByText('Switch "As of" back to today to record a hand-over.')).toBeNull();
    fireEvent.change(screen.getByLabelText("As of"), { target: { value: "2020-01-01" } });
    const hint = await screen.findByText('Switch "As of" back to today to record a hand-over.');
    expect(hint).toBeVisible();
    // The new date is a new report read, so the table is re-rendered: look it up again.
    const table = await screen.findByRole("table", { name: "Cash in hand per collector" });
    const button = within(table).getByRole("button", { name: "Record hand-over" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription('Switch "As of" back to today to record a hand-over.');
  });

  it("names what the own hand-over form still needs", async () => {
    staffRequest.mockImplementation((path: string) => path.endsWith("/reports/catalog")
      ? Promise.resolve({ results: [reportItem("cash-in-hand", { available: false, unavailable_reason: "Needs finance access." })] })
      : Promise.reject(new Error(`unexpected ${path}`)));
    wrap(<CashInHand makerspaceId={3} canHandover self={{ id: 4, name: "asha" }} />);
    const field = await screen.findByLabelText("Currency");
    expect(screen.getByText("Enter a three-letter currency code to record a hand-over.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Record my hand-over" })).toBeDisabled();
    fireEvent.change(field, { target: { value: "inr" } });
    expect(screen.queryByText("Enter a three-letter currency code to record a hand-over.")).toBeNull();
    expect(screen.getByRole("button", { name: "Record my hand-over" })).toBeEnabled();
  });

  it("offers no hand-over without the switch or record-payment access", async () => {
    respond([asha]);
    wrap(<CashInHand makerspaceId={3} canHandover={false} />);
    await screen.findByRole("table", { name: "Cash in hand per collector" });
    expect(screen.queryByRole("button", { name: "Record hand-over" })).not.toBeInTheDocument();
  });
});
