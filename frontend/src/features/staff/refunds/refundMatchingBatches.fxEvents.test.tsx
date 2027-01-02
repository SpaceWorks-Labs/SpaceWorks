import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<object>(), staffRequest }));

import { AllowedTabsContext } from "../areaOverview/allowedTabsContext";
import { EventRefundsLink } from "./EventRefundsLink";
import { RefundQueue } from "./RefundQueue";
import { collectMatching, decideMatching } from "./refundMatchingBatches";
import type { RefundCase } from "./refundsApi";

function refundCase(id: number, extra: Partial<RefundCase> = {}): RefundCase {
  return {
    id, kind: "due", area: "events", reason_code: "event_cancelled", member_reason: "", due_amount: "20.00",
    policy_snapshot: { shares: [{ rule: "explicit_share", share: "20.00" }] }, status: "open", approved_amount: null,
    decision_note: "", refund: null, refundable_balance: "20.00", lost_to_dispute: "0.00", lost_in_other_currency: [], needs_finance_approval: false,
    created_at: "2026-12-01T10:00:00Z", decided_at: null,
    payment: { id: id + 100, subject_type: "event_order", subject_label: "Robot night", status: "paid_online",
      amount: "20.00", currency: "usd", member_name: `Buyer ${id}` },
    ...extra,
  };
}

const thirty = Array.from({ length: 30 }, (_, index) => refundCase(index + 1));
const listCalls = () => staffRequest.mock.calls.map(([path]) => String(path)).filter(path => path.includes("/refund-cases?"));
const bulkCalls = () => staffRequest.mock.calls.filter(([path]) => String(path).includes("/refund-cases/bulk/"));

/** The list route pages 24 at a time; the bulk route refuses case 7 (another domain) with 409 failed_id. */
function server(refused = new Set<number>([7])) {
  staffRequest.mockImplementation((path: string, init?: { body?: string }) => {
    if (path.includes("/refund-cases?")) {
      const page = Number(new URLSearchParams(path.split("?")[1]).get("page"));
      const results = thirty.slice((page - 1) * 24, page * 24);
      return Promise.resolve({ count: 30, next: page * 24 < 30 ? `?page=${page + 1}` : null, previous: null, results });
    }
    const ids: number[] = JSON.parse(init!.body!).ids;
    const failed = ids.find(id => refused.has(id));
    if (failed) return Promise.reject(new StructuredApiError(409, { code: "bulk_failed", failed_id: failed, cause: "not_found" }));
    return Promise.resolve({ decided: ids.length, ids });
  });
}

beforeEach(() => { staffRequest.mockReset(); server(); });

describe("F10: deciding every refund of one event", () => {
  it("collects every page of the event's open cases", async () => {
    const { rows, count } = await collectMatching(7, 9);
    expect(count).toBe(30);
    expect(rows.map(row => row.id)).toEqual(thirty.map(row => row.id));
    expect(listCalls()).toEqual(["/admin/makerspace/7/refund-cases?page=1&status=open&event_id=9",
      "/admin/makerspace/7/refund-cases?page=2&status=open&event_id=9"]);
  });

  it("settles all 30 through the server's per-case check and reports the one it refused", async () => {
    const result = await decideMatching(7, "approve", "", thirty);
    expect(result.decided).toHaveLength(29);
    expect(result.decided).not.toContain(7);
    expect(result.skipped).toEqual([{ id: 7, label: "Buyer 7 · Robot night", why: expect.stringMatching(/can't decide this one/) }]);
    // First try with 30, then the same batch without the refused case: nothing decided twice.
    expect(bulkCalls().map(([, init]) => JSON.parse(init.body).ids.length)).toEqual([30, 29]);
    expect(String(bulkCalls()[0][0])).toBe("/admin/makerspaces/7/refund-cases/bulk/approve");
  });

  it("leaves cash and membership cases for their own decision instead of failing the batch", async () => {
    const rows = [refundCase(1), refundCase(2, { payment: { ...refundCase(2).payment, status: "paid_offline" } }),
      refundCase(3, { area: "membership", reason_code: "membership_cancelled" })];
    const result = await decideMatching(7, "approve", "", rows);
    expect(result.decided).toEqual([1]);
    expect(result.skipped.map(row => row.id)).toEqual([2, 3]);
  });

  it("offers 'Decide all 30 matching' on an event-filtered queue and links back to every refund", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/admin/refunds?refund_event=9"]}>
      <RefundQueue makerspaceId={7} canDecide canEditPolicy={false} />
    </MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Decide all 30 matching" }));
    expect(listCalls()[0]).toContain("event_id=9");
    expect(screen.getByRole("button", { name: "Show all refunds" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Approve all 30…" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve all" }));
    await waitFor(() => expect(screen.getByText("29 refunds decided. 1 refund skipped.")).toBeVisible());
  });

  it("links a cancelled event to its refunds only for people who can open the Refunds tab", () => {
    const { unmount } = render(<MemoryRouter><AllowedTabsContext.Provider value={["refunds"]}>
      <EventRefundsLink eventId={9} /></AllowedTabsContext.Provider></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Review refunds for this event" }).getAttribute("href"))
      .toMatch(/refund_status=open&refund_event=9/);
    unmount();
    render(<MemoryRouter><EventRefundsLink eventId={9} /></MemoryRouter>);
    expect(screen.queryByRole("link", { name: /Review refunds/ })).toBeNull();
  });
});
