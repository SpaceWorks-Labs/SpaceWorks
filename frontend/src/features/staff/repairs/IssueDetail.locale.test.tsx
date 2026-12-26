import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { activatePseudoLocale, pseudo } from "../../../test/pseudoLocale";
import { IssueDetail } from "./IssueDetail";
import type { IssueDetail as Issue } from "./repairsApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const issue: Issue = {
  id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", source: "machine_job",
  title: "Lens cracked", state: "in_progress", priority: "high", quote_state: "pending", reporter_name: "Asha", assignees: [],
  work_order_id: null, created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z", fixed_at: null, closed_at: null,
  description: "Cracked after a job.", resolution: "", reporter_email: "", quote_amount: "2400.00", quote_currency: "inr",
  quote_note: "", quote_contact_id: null, payout_entry_id: null, reporter_notified_at: null, photos: [], dispatches: [], parts: [],
  events: [{ id: 1, kind: "visit", actor_name: "Ravi", contact_name: "", note: "", occurred_on: "2026-12-01", amount: null, currency: "",
    created_at: "2026-12-01T10:00:00Z" }, { id: 2, kind: "quote", actor_name: "Ravi", contact_name: "", note: "", occurred_on: null,
    amount: "2400.00", currency: "inr", created_at: "2026-12-01T11:00:00Z" }],
  space_currency: "inr", told_on_close: "", loan_id: null, booking_id: null, machine_job_id: 5, viewer_role: "technician", default_contact_ids: [],
};

let restore: (() => void) | null = null;
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue(issue); });
afterEach(() => { restore?.(); restore = null; });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><IssueDetail id={9} makerspaceId={4} onBack={vi.fn()} /></MemoryRouter></QueryClientProvider>);

describe("IssueDetail (UX-B P2)", () => {
  it("labels the next step and the history in the active locale", async () => {
    restore = activatePseudoLocale(["Mark fixed", "Visit"]);
    show();
    expect(await screen.findByRole("button", { name: pseudo("Mark fixed") })).toBeInTheDocument();
    expect(screen.getByText(pseudo("Visit"))).toBeInTheDocument();
  });

  it("shows a visit date as that calendar day and amounts as money", async () => {
    show();
    // formatCalendarDate reads "2026-12-01" at local midnight (never 30 November west of UTC);
    // formatMoney replaces the old "2400.00 INR".
    expect(await screen.findByText("Visit on Dec 1, 2026")).toBeInTheDocument();
    expect(screen.getAllByText("₹2,400.00").length).toBeGreaterThan(0);
  });
});
