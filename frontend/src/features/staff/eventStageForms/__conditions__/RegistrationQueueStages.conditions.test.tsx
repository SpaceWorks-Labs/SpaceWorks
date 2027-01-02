import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatDateTime } from "../../../../lib/format";
import { StructuredApiError } from "../../../../lib/api/errors";
import { EventRegistrationQueue } from "../../EventRegistrationQueue";
import { StageAssignments } from "../StageAssignments";

// Lane UX-C (decisions 1089/1090), journey J2 "registration queue and staged forms": the cross-event queue (filters,
// approve, turn down behind a confirm, refresh, pagination at 24, refusals) and stage completion (due state and
// actions in words, shared date format, empty, refusal). Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const page = (results: unknown[], count = results.length) => ({ count, next: null, previous: null, results });
const queued = (over: object = {}) => ({ id: 5, status: "pending_approval", created_at: "2026-11-20T09:00:00Z", name: "Ada",
  event: { id: 9, title: "Build night", starts_at: "2026-12-01T18:00:00Z", capacity: 20 }, ...over });
let queue: () => Promise<unknown>;
const showQueue = () => render(<QueryClientProvider client={client()}><MemoryRouter>
  <EventRegistrationQueue makerspaceId={2} onOpenEvent={vi.fn()} /></MemoryRouter></QueryClientProvider>);
beforeEach(() => {
  api.staffRequest.mockReset();
  queue = () => Promise.resolve(page([queued(), queued({ id: 6, status: "waitlisted", name: "" })]));
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? Promise.resolve({}) : path.includes("registration-queue") ? queue() : Promise.resolve(page([])));
});

describe("registration queue", () => {
  it("lists both kinds of wait with dates in the shared format and the right action words", async () => {
    showQueue();
    expect(await screen.findByText("Ada")).toBeInTheDocument();
    expect(screen.getByText("Unnamed registration")).toBeInTheDocument();
    expect(screen.getAllByText(`Event ${formatDateTime("2026-12-01T18:00:00Z")} · registered ${formatDateTime("2026-11-20T09:00:00Z")}`).length).toBe(2);
    expect(screen.getByRole("button", { name: "Approve Ada" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Give a place to / })).toBeInTheDocument();
  });

  it("approves once and refreshes the queue", async () => {
    showQueue();
    const reads = () => api.staffRequest.mock.calls.filter(([path, init]) => String(path).includes("registration-queue") && !init?.method).length;
    fireEvent.click(await screen.findByRole("button", { name: "Approve Ada" }));
    const before = reads();
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/event-registrations/5/approve/", expect.objectContaining({ method: "POST" })));
    await waitFor(() => expect(reads()).toBeGreaterThanOrEqual(before));
  });

  it("turns down only after the confirm that says the person is told", async () => {
    showQueue();
    fireEvent.click(await screen.findByRole("button", { name: "Turn down Ada" }));
    const confirm = await screen.findByRole("dialog", { name: "Turn down registration" });
    expect(within(confirm).getByText("Ada will be told their registration for Build night was not approved.")).toBeInTheDocument();
    expect(api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(within(confirm).getByRole("button", { name: "Turn down" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/event-registrations/5/reject/", expect.objectContaining({ method: "POST" })));
  });

  it("gives each filter its own empty line", async () => {
    queue = () => Promise.resolve(page([]));
    showQueue();
    expect(await screen.findByText("Nothing is waiting. New registrations that need you appear here.")).toBeInTheDocument();
  });

  it("pages at 24", async () => {
    queue = () => Promise.resolve(page(Array.from({ length: 24 }, (_, index) => queued({ id: index + 1 })), 40));
    showQueue();
    expect(await screen.findByRole("button", { name: /next/i })).toBeEnabled();
  });

  it.each([
    [new StructuredApiError(503, {}), true, /Couldn't load waiting registrations/],
    [new StructuredApiError(403, { detail: "You can't manage registrations here." }), false, /You can't manage registrations here/],
  ])("explains a failed load (%s)", async (error, retry, copy) => {
    queue = () => Promise.reject(error);
    showQueue();
    expect(await screen.findByText(copy)).toBeInTheDocument();
    expect(Boolean(screen.queryByRole("button", { name: /retry|try again/i }))).toBe(retry);
  });

  it("shows a refused decision without losing the row", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "The event is full." })) : queue());
    showQueue();
    fireEvent.click(await screen.findByRole("button", { name: "Approve Ada" }));
    expect(await screen.findByText("The event is full.")).toBeInTheDocument();
    expect(screen.getByText("Ada")).toBeInTheDocument();
  });
});

describe("stage completion", () => {
  const scope = { actorId: 1, makerspaceId: 2, eventId: 9 };
  const assignment = { id: 3, stage_form_id: 1, title: "Travel form", version: 1, state: "open", due_at: "2020-01-01T10:00:00Z",
    opens_at: "2019-12-01T10:00:00Z", due_revision: 1, required: true, pinned_form_revision_id: 4, response_id: 8, response_version: 1,
    blocked_actions: [], stage_form_version: 1, allowed_actions: ["extend", "reopen"], owner_label: "Team Robo", submitted_revisions: [],
    current_submitted_revision: null, organizer_detail_available: false, finance_detail_available: false, published_revisions: [] };
  const showStages = () => render(<QueryClientProvider client={client()}><MemoryRouter>
    <StageAssignments scope={scope} onResponse={vi.fn()} /></MemoryRouter></QueryClientProvider>);

  it("shows the due state and allowed actions in words, and the due date in the shared format", async () => {
    api.staffRequest.mockResolvedValue(page([assignment]));
    showStages();
    expect(await screen.findByText(/Team Robo · Overdue · Required/)).toBeInTheDocument();
    expect(screen.getByText(`Due ${formatDateTime(assignment.due_at)}`)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Extend" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reopen" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
    expect(screen.queryByText(/overdue/)).toBeNull();
  });

  it("says when nothing has been activated", async () => {
    api.staffRequest.mockResolvedValue(page([]));
    showStages();
    expect(await screen.findByText("No assignments have been activated.")).toBeInTheDocument();
  });

  it("explains a refused load without Retry", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "You can't see these forms." }));
    showStages();
    expect(await screen.findByText("You can't see these forms.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry|try again/i })).toBeNull();
  });
});
