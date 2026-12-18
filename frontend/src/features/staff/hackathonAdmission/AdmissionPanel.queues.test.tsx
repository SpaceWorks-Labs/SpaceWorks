import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: request }));
import { AdmissionPanel } from "./AdmissionPanel";
import { applicationQueueCount, applicationQueueHref } from "./applicationQueues";

const application = (over: object) => ({ id: 1, event_id: 4, version: 1, state: "submitted", alias: "Applicant A", answers: [], blind: false,
  blind_notice: null, cohort_id: null, cohort_version: null, review_id: null, draft_batch_id: null, rsvp_due_at: null, ...over });
const counts = { submitted: 2, offered: 1, waitlisted: 0, confirmed: 3, rejected: 1, declined: 1, expired: 0, withdrawn: 1 };

function show(initial = "/") {
  render(<MemoryRouter initialEntries={[initial]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AdmissionPanel makerspaceId={9} eventId={4} configVersion={1} reviewers={[]} onReview={vi.fn()} /></QueryClientProvider></MemoryRouter>);
}

beforeEach(() => { request.mockReset(); });

describe("application queues (DEEP-UX-2)", () => {
  it("opens on New, asks the server for that state and counts every queue", async () => {
    request.mockResolvedValue({ count: 1, next: null, previous: null, results: [application({ review_id: 8 })], state_counts: counts });
    show();
    expect(await screen.findByText("Applicant A")).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith("/admin/events/4/applications/?page=1&state=submitted");
    expect(screen.getByText("Submitted")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open my review" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Declined or expired/ }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/events/4/applications/?page=1&state=declined%2Cexpired%2Cwithdrawn"));
  });

  it("opens the queue named in the link", async () => {
    request.mockResolvedValue({ count: 0, next: null, previous: null, results: [], state_counts: counts });
    show("/?applicationQueue=offered");
    expect(await screen.findByText("No offers are waiting for an RSVP.")).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith("/admin/events/4/applications/?page=1&state=offered");
  });

  it("sums queue counts and builds a stable deep link", () => {
    expect(applicationQueueCount(counts, "closed")).toBe(2);
    expect(applicationQueueCount(counts, "all")).toBe(9);
    expect(applicationQueueCount(undefined, "new")).toBeUndefined();
    expect(applicationQueueHref(4, "waitlisted", 12)).toContain("/admin/events?event=4&eventTab=applications&applicationQueue=waitlisted&applicationReview=12");
  });
});
