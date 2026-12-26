process.env.TZ = "Europe/Lisbon";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { JobChangesPanel } from "./JobChangesPanel";
import { JobConsumablesReportCard } from "./JobConsumablesReportCard";
import { JobQuoteCard } from "./JobQuoteCard";
import type { MemberJob } from "./types";

const api = vi.hoisted(() => ({ approveQuote: vi.fn(), declineQuote: vi.fn(), resubmitJob: vi.fn(), fetchJobTypes: vi.fn(), reportJobConsumables: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), ...api }));

const job = (over: Partial<MemberJob> = {}): MemberJob => ({ id: 7, public_token: "t", makerspace_id: 1, queue_id: 3, can_cancel: true, title: "Bracket", status: "quoted", label: "quote_sent", machine_type_name: "3D",
  machine_name: "", position: null, eta: null, timeline: [], changes_message: "", quote: null, quote_expires_at: null, awaiting_payment: false, reason: "", fail_code: "", failure_outcome: "", pickup_code: "",
  pickup_location: "", copies: 1, needed_by: null, created_at: "2026-11-01T09:00:00Z", ...over }) as MemberJob;
const quote = { total: "120.00", currency: "inr", lines: [{ label: "Machine time", net: "120.00" }], digest: "d1" };
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const refusal = (detail: string, code?: string) => new StructuredApiError(409, { detail, ...(code ? { code } : {}) });

describe("JobQuoteCard states", () => {
  beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-11-02T09:00:00Z")); });
  afterEach(() => vi.useRealTimers());

  it("renders nothing for a job that is neither quoted nor awaiting payment", () => {
    const { container } = wrap(<JobQuoteCard job={job({ label: "in_queue" })} paymentsHref="/pay" onUpdated={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("sends the shown digest on approve", async () => {
    api.approveQuote.mockResolvedValue(job({ label: "in_queue" }));
    const onUpdated = vi.fn();
    wrap(<JobQuoteCard job={job({ quote })} paymentsHref="/pay" onUpdated={onUpdated} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve quote" }));
    await waitFor(() => expect(api.approveQuote).toHaveBeenCalledWith(7, "d1"));
    await waitFor(() => expect(onUpdated).toHaveBeenCalled());
  });

  it("says until when a quote is valid on the space's clock, and names it (screens-01a L3)", () => {
    wrap(<JobQuoteCard job={job({ quote, quote_expires_at: "2027-07-15T12:00:00Z" })} timeZone="Asia/Kolkata" paymentsHref="/pay" onUpdated={vi.fn()} />);
    expect(screen.getByText(/Jul 15, 2027, 5:30\sPM GMT\+5:30/)).toBeVisible();
  });

  it("disables approving an expired quote and tells the member to ask for a new one", () => {
    wrap(<JobQuoteCard job={job({ quote, quote_expires_at: "2026-11-01T00:00:00Z" })} paymentsHref="/pay" onUpdated={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Approve quote" })).toBeDisabled();
    expect(screen.getByText("This quote has expired. Ask staff for a new one.")).toBeVisible();
  });

  it("declines only after a confirmation that nothing is charged, and shows a refused decline", async () => {
    api.declineQuote.mockRejectedValue(refusal("Already cancelled."));
    wrap(<JobQuoteCard job={job({ quote })} paymentsHref="/pay" onUpdated={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(screen.getByText(/Nothing is charged/)).toBeVisible();
    expect(api.declineQuote).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Decline and cancel" }));
    expect(await screen.findByText("Already cancelled.")).toBeVisible();
  });

  it("shows a non-price refusal of an approval as a message, not as a changed price", async () => {
    api.approveQuote.mockRejectedValue(refusal("This quote has expired.", "quote_expired"));
    wrap(<JobQuoteCard job={job({ quote })} paymentsHref="/pay" onUpdated={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve quote" }));
    expect(await screen.findByText("This quote has expired.")).toBeVisible();
    expect(screen.queryByText("The price changed since you opened this page.")).toBeNull();
  });

  it("offers the payment link once the quote was approved and the job awaits payment", () => {
    wrap(<JobQuoteCard job={job({ awaiting_payment: true, label: "awaiting_payment", quote })} paymentsHref="/pay" onUpdated={vi.fn()} />);
    expect(screen.getByRole("link", { name: "Pay now" })).toHaveAttribute("href", "/pay");
  });
});

describe("JobChangesPanel states", () => {
  beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); api.fetchJobTypes.mockResolvedValue([]); });
  const changes = job({ label: "needs_changes", status: "changes_requested", changes_message: "Wall too thin." });

  it("renders nothing unless staff asked for changes", () => {
    const { container } = wrap(<JobChangesPanel job={job({ label: "in_queue" })} slug="lab" onUpdated={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps Send disabled until the member writes a reply, and says files cannot be added when the type is unknown", async () => {
    wrap(<JobChangesPanel job={changes} slug="lab" onUpdated={vi.fn()} />);
    expect(screen.getByText("Wall too thin.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Send changes" })).toBeDisabled();
    expect(await screen.findByText("New files can't be added here right now. Reply with a note, or ask staff.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Your reply"), { target: { value: "Fixed" } });
    expect(screen.getByRole("button", { name: "Send changes" })).toBeEnabled();
  });

  it("shows a refused reply and keeps what the member wrote", async () => {
    api.resubmitJob.mockRejectedValue(refusal("This job can no longer be changed."));
    wrap(<JobChangesPanel job={changes} slug="lab" onUpdated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Your reply"), { target: { value: "Fixed" } });
    fireEvent.click(screen.getByRole("button", { name: "Send changes" }));
    expect(await screen.findByText("This job can no longer be changed.")).toBeVisible();
    expect(screen.getByLabelText("Your reply")).toHaveValue("Fixed");
  });
});

describe("JobConsumablesReportCard states", () => {
  beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); });
  const row = { key: "vinyl", name: "Vinyl", kind: "material", unit: "m", attributes: {}, recorded_quantity: null, required: false };

  it("shows a refused report as a message and keeps Report use available for another try", async () => {
    api.reportJobConsumables.mockRejectedValue(refusal("This job is not finished yet."));
    wrap(<JobConsumablesReportCard job={{ id: 7, report_consumables: [row] } as never} onUpdated={vi.fn()} />);
    fireEvent.change(screen.getAllByRole("spinbutton")[0], { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Report use" }));
    expect(await screen.findByText("This job is not finished yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Report use" })).toBeEnabled();
  });
});
