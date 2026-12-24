import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { DepositsPanel } from "../DepositsPanel";

// Lane UX-C (decisions 1089/1090), journey J5 "judging, prizes, deposits": the deposit settlement batch under the
// server-answer states, money in two currencies, translated payment status, and the confirm on the one-way approve.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: "person" };
const row = (over: object) => ({ payment_id: 1, registration_id: 3, member_id: 4, amount: "500.00", currency: "inr",
  payment_status: "paid_online", outcome: "return", ...over });
const summary = (over: object = {}) => ({ event_id: 2, amount: "500.00", requires_submission: false, settled_at: null, event_ended: true,
  rows: [row({}), row({ payment_id: 2, amount: "1500", currency: "jpy", payment_status: "paid_offline", outcome: "keep" })], ...over });
let deposits: () => Promise<unknown>;
function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <DepositsPanel scope={scope} /></QueryClientProvider>);
}
beforeEach(() => {
  api.staffRequest.mockReset();
  deposits = () => Promise.resolve(summary());
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "POST") return Promise.resolve(summary({ settled_at: "2026-11-20T10:00:00Z" }));
    if (path.endsWith("deposits/")) return deposits();
    return Promise.resolve({ version: 3, currency: "inr" });
  });
});

describe("deposit settlement", () => {
  it("shows each deposit with formatted money and a translated payment status", async () => {
    show();
    expect(await screen.findByText(/Member 4 \(name not shown\) · ₹500\.00 · Paid online/)).toBeInTheDocument();
    expect(screen.getByText(/¥1,500 · Paid in person|¥1,500 · Paid offline/)).toBeInTheDocument();
    expect(screen.getByText("1 to return · 0 not owed · 1 kept · 0 already decided")).toBeInTheDocument();
    expect(screen.queryByText(/paid online|paid offline/)).toBeNull();
  });

  it("asks before the one-way approval, sends nothing on cancel, then approves once", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Approve settlement" }));
    const confirm = await screen.findByRole("dialog", { name: "Approve the deposit settlement?" });
    expect(within(confirm).getByText(/cannot be undone/)).toBeInTheDocument();
    fireEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Approve settlement" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Approve the deposit settlement?" })).getByRole("button", { name: "Approve settlement" }));
    await waitFor(() => expect(api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1));
  });

  it("keeps approval closed before the event ends, and says why", async () => {
    deposits = () => Promise.resolve(summary({ event_ended: false }));
    show();
    expect(await screen.findByText("Settle deposits after the event ends.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve settlement" })).toBeDisabled();
  });

  it("says when nothing was charged", async () => {
    deposits = () => Promise.resolve(summary({ rows: [] }));
    show();
    expect(await screen.findByText("No deposits were charged.")).toBeInTheDocument();
  });

  it.each([
    [new StructuredApiError(503, { detail: "Judging is down." }), true],
    [new StructuredApiError(403, { detail: "You can't settle deposits here." }), false],
  ])("explains a failed load (%s); Retry only when it can help", async (error, retry) => {
    let failed = false;
    deposits = () => { if (!failed) { failed = true; return Promise.reject(error); } return Promise.resolve(summary()); };
    show();
    expect(await screen.findByText(error.message)).toBeInTheDocument();
    const button = screen.queryByRole("button", { name: /retry|try again/i });
    expect(Boolean(button)).toBe(retry);
    if (button) { fireEvent.click(button); expect(await screen.findAllByText(/Member 4 /)).toHaveLength(2); }
  });
});
