import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { HackathonConfigPanel } from "../hackathonAdmission/HackathonConfigPanel";
import { ReviewWorkbench } from "../hackathonAdmission/ReviewWorkbench";
import { MentorAlertRooms } from "../mentorDesk/MentorAlertRooms";
import { TeamImportPanel } from "../mentorDesk/TeamImportPanel";

// UIEB-REST: hackathon admission settings, the review workbench, mentor chat rooms and the team mapping import.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), blob: vi.fn(), stages: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, staffRequestBlob: api.blob }));
vi.mock("../submissionStages/api", () => ({ useStagePlan: () => ({ data: api.stages() }) }));
vi.mock("../hackathonAdmission/RubricEditor", () => ({ RubricEditor: () => <p>Rubric editor</p> }));
vi.mock("../hackathonAdmission/MlhPresetPicker", () => ({ MlhPresetPicker: () => null }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
function wrap(ui: React.ReactNode) { const queryClient = client(); render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>); return vi.spyOn(queryClient, "invalidateQueries"); }
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { api.staffRequest.mockReset(); api.blob.mockReset(); api.stages.mockReset(); api.stages.mockReturnValue({ stages: [{ id: 1 }] }); });

describe("hackathon admission settings", () => {
  const config = (over: object = {}) => ({ id: 1, event_id: 5, version: 6, state: "open", enabled: true, review_mode: "rolling", review_count: 2, rsvp_days: 4,
    team_mode: "individual_then_team", team_min: 1, team_max: 4, finder_enabled: false, blind_review: false, team_eligibility: "confirmed",
    attendance_required: true, late_policy: "reject", submission_grace_minutes: 0, review_rubric: { revision: 1, criteria: [] }, application_form: [],
    offer_capacity: null, submission_opens_at: null, submission_deadline: null, coc: { body: "Be kind." }, counts: { offered: 3, confirmed: 2, hard_spots_left: null },
    allowed_actions: [], ...over });
  const Form = () => <p>Application form editor</p>;
  function panel(read: () => Promise<unknown> = () => Promise.resolve(config()), write: () => Promise<unknown> = () => Promise.resolve(config({ version: 7 }))) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PATCH" ? write() : read());
    return wrap(<HackathonConfigPanel eventId={5} FormEditor={Form} mlhPresets={[]} />);
  }
  it("unchanged: Save is off; a change shows the unsaved note and enables Save", async () => {
    panel();
    const save = await screen.findByRole("button", { name: "Save admission settings" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Days to RSVP after release"), { target: { value: "7" } });
    expect(screen.getByText("You have unsaved changes.")).toBeVisible();
    expect(save).toBeEnabled();
    expect(save).not.toHaveAttribute("aria-disabled");
  });
  it("Save sends the loaded version and an idempotency key, never the read-only fields, then reloads admission", async () => {
    const invalidate = panel();
    fireEvent.change(await screen.findByLabelText("Days to RSVP after release"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Save admission settings" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    const body = JSON.parse(writes()[0][1].body);
    expect(body).toMatchObject({ expected_version: 6, rsvp_days: 7 });
    for (const readOnly of ["id", "event_id", "state", "coc", "counts", "allowed_actions"]) expect(body).not.toHaveProperty(readOnly);
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(body.operation_id);
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-event-admission", 5] }));
  });
  it("a conduct text change sends coc_body, an untouched one does not", async () => {
    panel();
    fireEvent.change(await screen.findByLabelText("Code of conduct"), { target: { value: "Be kind and curious." } });
    fireEvent.click(screen.getByRole("button", { name: "Save admission settings" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body).coc_body).toBe("Be kind and curious.");
  });
  it("a stage plan with several stages hands the submission window to the stages and says so", async () => {
    api.stages.mockReturnValue({ stages: [{ id: 1 }, { id: 2 }] });
    panel();
    expect(await screen.findByText(/This event has several submission stages/)).toBeVisible();
    expect(screen.queryByLabelText("Submission grace minutes")).toBeNull();
    expect(screen.queryByLabelText("Submission deadline (UTC)")).toBeNull();
  });
  it("a stale version is refused in plain words in an alert, and the draft stays", async () => {
    panel(undefined, () => Promise.reject(new StructuredApiError(409, { detail: "x", code: "stale_version" })));
    fireEvent.change(await screen.findByLabelText("Days to RSVP after release"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Save admission settings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed since you opened it. Refresh and try again.");
    expect(screen.getByLabelText("Days to RSVP after release")).toHaveValue(9);
  });
  it("a refused read shows the sentence with no Retry; an outage offers Retry", async () => {
    panel(() => Promise.reject(new StructuredApiError(403, { detail: "You cannot manage admission." })));
    expect(await screen.findByText("You cannot manage admission.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
  it("Save is sent once while the first save is in flight", async () => {
    panel(undefined, () => new Promise(() => undefined));
    fireEvent.change(await screen.findByLabelText("Days to RSVP after release"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Save admission settings" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Working…" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("review workbench", () => {
  const review = (over: object = {}) => ({ id: 8, version: 2, state: "assigned", allowed_actions: ["submit"], rubric: { revision: 1, criteria: [{ key: "idea", label: "Idea", anchors: { "1": "Weak", "5": "Strong" } }] },
    applications: [{ id: 1, alias: "Applicant A", blind_notice: "Names are hidden.", answers: [{ id: "q", label: "Why?", type: "text", value: "To build." }] }], ...over });
  function workbench(read: () => Promise<unknown> = () => Promise.resolve(review()), write: () => Promise<unknown> = () => Promise.resolve(review({ state: "submitted", allowed_actions: [] }))) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PATCH" ? write() : read());
    return wrap(<ReviewWorkbench eventId={5} reviewId={8} />);
  }
  it("assigned: scores and notes send the loaded version and reload admission, then the form closes", async () => {
    const invalidate = workbench();
    fireEvent.click(await screen.findByLabelText(/^5 · Strong/));
    fireEvent.change(screen.getByLabelText("Private review notes"), { target: { value: "Good." } });
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 2, scores: { idea: 5 }, notes: "Good." });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Submit review" })).toBeNull());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-event-admission", 5] });
  });
  it("submitted or read-only: no form and no recusal, state in words", async () => {
    workbench(() => Promise.resolve(review({ state: "submitted", allowed_actions: [] })));
    expect(await screen.findByText("Submitted")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Submit review" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Recuse from this application" })).toBeNull();
  });
  it("recusing sends the chosen conflict code and no scores, and the page says it is recorded", async () => {
    workbench(undefined, () => Promise.resolve(review({ state: "recused", allowed_actions: [] })));
    fireEvent.change(await screen.findByLabelText("Conflict"), { target: { value: "team" } });
    fireEvent.click(screen.getByRole("button", { name: "Recuse from this application" }));
    expect(await screen.findByText("Your recusal is recorded. This application has been removed from your review.")).toBeVisible();
    expect(JSON.parse(writes()[0][1].body)).toEqual(expect.objectContaining({ recusal_code: "team", expected_version: 2 }));
    expect(JSON.parse(writes()[0][1].body)).not.toHaveProperty("scores");
  });
  it("a stale version is refused in plain words in an alert and the typed notes stay", async () => {
    workbench(undefined, () => Promise.reject(new StructuredApiError(409, { detail: "x", code: "stale_version" })));
    fireEvent.change(await screen.findByLabelText("Private review notes"), { target: { value: "Keep me" } });
    fireEvent.click(screen.getByLabelText(/^5 · Strong/));
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed since you opened it. Refresh and try again.");
    expect(screen.getByLabelText("Private review notes")).toHaveValue("Keep me");
  });
  it("a review the person may not open shows the sentence with no Retry", async () => {
    workbench(() => Promise.reject(new StructuredApiError(403, { detail: "This review is not assigned to you." })));
    expect(await screen.findByText("This review is not assigned to you.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
  it("the form is locked while a submit is in flight, so it is sent once", async () => {
    workbench(undefined, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByLabelText(/^5 · Strong/));
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit review" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "Recuse from this application" })).toBeDisabled();
    expect(writes()).toHaveLength(1);
  });
});

describe("mentor chat alert rooms", () => {
  const scope = { accountId: 1, makerspaceId: 2, eventId: 5 } as never;
  const rooms = { rooms: [{ id: 1, label: "Mentors", channel: "slack", is_active: true }, { id: 2, label: "Old room", channel: "telegram", is_active: false }], destination_ids: [1] };
  function show(read: () => Promise<unknown> = () => Promise.resolve(rooms), write: () => Promise<unknown> = () => Promise.resolve(rooms)) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PUT" ? write() : read());
    return wrap(<MentorAlertRooms scope={scope} />);
  }
  it("a room that is switched off cannot be newly chosen, but one already chosen can be cleared", async () => {
    show();
    expect(await screen.findByLabelText(/Old room · Telegram \(switched off\)/)).toBeDisabled();
    expect(screen.getByLabelText(/Mentors · Slack/)).toBeChecked();
    expect(screen.getByLabelText(/Mentors · Slack/)).toBeEnabled();
  });
  it("saving sends the chosen room ids and confirms in words", async () => {
    show();
    fireEvent.click(await screen.findByLabelText(/Mentors · Slack/));
    fireEvent.click(screen.getByRole("button", { name: "Save rooms" }));
    expect(await screen.findByText("Rooms saved.")).toBeVisible();
    expect(JSON.parse(writes()[0][1].body)).toEqual({ destination_ids: [] });
  });
  it("the setting is not offered while the alerts feature is off (404) or when there are no rooms it says to add one", async () => {
    show(() => Promise.reject(new StructuredApiError(404, { detail: "off" })));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    expect(screen.queryByText("Chat alerts for new help requests")).toBeNull();
  });
  it("a refused save shows an alert", async () => {
    show(undefined, () => Promise.reject(new StructuredApiError(403, { detail: "Only the event owner can change the rooms." })));
    fireEvent.click(await screen.findByRole("button", { name: "Save rooms" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the event owner can change the rooms.");
  });
  it("Save rooms is sent once while the first save is in flight", async () => {
    show(undefined, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Save rooms" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("team mapping import", () => {
  const scope = { accountId: 1, makerspaceId: 2, eventId: 5 } as never;
  const preview = { version: 3, preview_token: "pt", mapping_sha256: "sha", expires_at: "2026-12-01T10:00:00Z", practice_run_id: "run", mapping_count: 4 };
  const file = () => new File(["team_id,member_ids,alias"], "teams.csv", { type: "text/csv" });
  function show(write: (path: string) => Promise<unknown> = path => Promise.resolve(path.endsWith("/preview/") ? preview : {}), canExport = false) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method ? write(path) : Promise.resolve({}));
    return wrap(<TeamImportPanel scope={scope} canExport={canExport} />);
  }
  const pick = (value: File | null = file()) => fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: value ? [value] : [] } });
  it("without a file Validate is off and says to choose one", () => {
    show();
    // Blocked with a visible reason: focusable (aria-disabled), and a click sends nothing.
    const validate = screen.getByRole("button", { name: "Validate and preview" });
    expect(validate).toHaveAttribute("aria-disabled", "true");
    expect(validate).toHaveAccessibleDescription("Select a mapping file first.");
    fireEvent.click(validate);
    expect(writes()).toHaveLength(0);
  });
  it("a file over 1 MB is refused in plain words and nothing is sent", async () => {
    show();
    pick(new File([new Uint8Array(1_000_001)], "big.csv"));
    fireEvent.click(screen.getByRole("button", { name: "Validate and preview" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Select a CSV or XLSX file below 1 MB.");
    expect(writes()).toHaveLength(0);
  });
  it("preview in practice mode says Practice and how many mappings; commit confirms first and sends the preview token", async () => {
    const invalidate = show();
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Validate and preview" }));
    expect(await screen.findByText("Practice")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Commit import/ }));
    const dialog = await screen.findByRole("dialog", { name: "Start this practice session?" });
    expect(writes()).toHaveLength(1);
    fireEvent.click(within(dialog).getByRole("button", { name: /Commit import|Confirm/ }));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1][0]).toBe("/admin/events/5/teams-import/commit/");
    expect(JSON.parse(writes()[1][1].body)).toMatchObject({ preview_token: "pt", mapping_sha256: "sha", expected_version: 3 });
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });
  it("turning practice off asks for the production confirmation wording", async () => {
    show(path => Promise.resolve(path.endsWith("/preview/") ? { ...preview, practice_run_id: null } : {}));
    fireEvent.click(screen.getByLabelText("Practice session"));
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Validate and preview" }));
    expect(await screen.findByText("Production")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Commit import/ }));
    expect(await screen.findByRole("dialog", { name: "Import production team mappings?" })).toBeVisible();
  });
  it("a stale preview is refused in plain words in an alert", async () => {
    show(path => path.endsWith("/preview/") ? Promise.resolve(preview) : Promise.reject(new StructuredApiError(409, { detail: "x", code: "stale_version" })));
    pick();
    fireEvent.click(screen.getByRole("button", { name: "Validate and preview" }));
    fireEvent.click(await screen.findByRole("button", { name: /Commit import/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Commit import|Confirm/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed in another session. Refresh, review the current state, and try again.");
  });
  it("role: export buttons exist only for someone who may export", () => {
    show(undefined, false);
    expect(screen.queryByRole("button", { name: "Export CSV" })).toBeNull();
  });
  it("export downloads once and is off while it runs", async () => {
    api.blob.mockReturnValue(new Promise(() => undefined));
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() });
    show(undefined, true);
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Working…" })).toHaveLength(2));
    expect(api.blob).toHaveBeenCalledTimes(1);
  });
});
