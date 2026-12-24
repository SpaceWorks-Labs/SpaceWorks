import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: request }));
import { AdmissionPanel } from "./AdmissionPanel";
import { AdmissionWorkspace } from "../eventProgramme/AdmissionWorkspace";
import type { StaffEvent } from "../eventsApi";
import { applicationQueueCount, applicationQueueHref } from "./applicationQueues";

const application = (over: object) => ({ id: 1, event_id: 4, version: 1, state: "submitted", alias: "Applicant A", answers: [], blind: false,
  blind_notice: null, cohort_id: null, cohort_version: null, review_id: null, draft_batch_id: null, rsvp_due_at: null, ...over });
const counts = { submitted: 2, offered: 1, waitlisted: 0, confirmed: 3, rejected: 1, declined: 1, expired: 0, withdrawn: 1 };

function show(initial = "/", canManage = false) {
  render(<MemoryRouter initialEntries={[initial]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AdmissionPanel makerspaceId={9} eventId={4} configVersion={1} reviewers={[]} onReview={vi.fn()} canManage={canManage} /></QueryClientProvider></MemoryRouter>);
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

  it("shows the answers an organiser decides on, as the server sent them (S4)", async () => {
    request.mockResolvedValue({ count: 1, next: null, previous: null, state_counts: counts, results: [application({ blind: true, blind_notice: "Free text can reveal identity.",
      answers: [{ id: "idea", label: "Your idea", type: "short_text", value: "A solar kettle" },
        { id: "track", label: "Track", type: "single_choice", value: { option_id: "opt_1" }, display_labels: ["Climate"] }] })] });
    show("/", true);
    fireEvent.click(await screen.findByText("Answers of Applicant A"));
    expect(screen.getByText("A solar kettle")).toBeVisible();
    expect(screen.getByText("Climate")).toBeVisible();
    expect(screen.getByText("Free text can reveal identity.")).toBeVisible();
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

  it("gives everyone ticked the decision the menu shows, and names them before anything is sent", async () => {
    request.mockImplementation(async (path: string) => path.includes("/applications/")
      ? { count: 2, next: null, previous: null, state_counts: counts, results: [application({}), application({ id: 2, alias: "Applicant B" })] }
      : { id: 8, event_id: 4, version: 1, state: "draft", allowed_actions: [], decisions: [] });
    show("/", true);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Select Applicant A" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Applicant B" }));
    fireEvent.change(screen.getByLabelText("Decision for everyone selected"), { target: { value: "reject" } });
    fireEvent.change(screen.getByLabelText("Decision for Applicant B"), { target: { value: "waitlist" } });
    const summary = screen.getByRole("list", { name: "Decisions by outcome" });
    expect(within(summary).getByText("1 rejection")).toBeInTheDocument();
    expect(within(summary).getByText("1 waitlist place")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stage private decisions" }));
    await waitFor(() => expect(request.mock.calls.some(([path]) => String(path).includes("application-decisions/stage"))).toBe(true));
    const body = JSON.parse(request.mock.calls.find(([path]) => String(path).includes("application-decisions/stage"))![1].body);
    expect(body.decisions).toEqual([{ application_id: 1, expected_version: 1, outcome: "reject", reason_code: "review_complete" },
      { application_id: 2, expected_version: 1, outcome: "waitlist", reason_code: "review_complete" }]);
  });
});

describe("reviewers and RSVP help beside the queue (screens-03-r2 F8)", () => {
  const event = { id: 4, makerspace_id: 9 } as StaffEvent;
  const mount = () => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AdmissionWorkspace event={event} canManage /></QueryClientProvider></MemoryRouter>);
  const serve = (grants: (path: string) => unknown) => request.mockImplementation(async (path: string) => path.includes("/staff-grants/") ? grants(path)
    : path.includes("/applications/") ? { count: 1, next: null, previous: null, results: [application({ state: "offered" })], state_counts: counts } : { version: 1 });
  it("lists a reviewer of the second page, and says nobody only once the list is there", async () => {
    let release: (value: unknown) => void = () => undefined;
    serve(path => path.endsWith("page=1") ? new Promise(resolve => { release = resolve; })
      : { count: 25, next: null, previous: null, results: [{ id: 25, user: 70, user_name: "Noor Haddad", permissions: ["review_applications"] }] });
    mount();
    expect(await screen.findByText("The list of reviewers is not loaded yet.")).toBeInTheDocument();
    expect(screen.queryByText(/Nobody holds the review permission/)).toBeNull();
    release({ count: 25, next: "page=2", previous: null, results: [] });
    expect(await screen.findByRole("checkbox", { name: "Noor Haddad" })).toBeInTheDocument();
  });
  it("moves the focus to RSVP help when it opens", async () => {
    serve(() => ({ count: 0, next: null, previous: null, results: [] }));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /RSVP/ }));
    expect(await screen.findByRole("heading", { name: "RSVP help for Applicant A" })).toHaveFocus();
  });
});
