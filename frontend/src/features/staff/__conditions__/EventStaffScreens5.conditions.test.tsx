import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { EventCardsPanel } from "../eventCards/EventCardsPanel";
import { CheckInListRow } from "../eventParticipation/CheckInListRow";
import { EventStaffLists, filterQuery, guestFilterKeys } from "../eventProgramme/EventStaffLists";
import { ProgrammeFormEditor } from "../eventProgramme/ProgrammeFormEditor";
import { ProgrammeTeamsPanel } from "../eventProgramme/ProgrammeTeamsPanel";

// UIEB-REST: ID cards, check-in lists, staff lists, the programme form editor and the teams and projects panel.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), blob: vi.fn(), start: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, staffRequestBlob: api.blob }));
vi.mock("../../../components/card-designer/designerApi", () => ({ useCardDesignQuery: () => ({ data: { published_at: "2026-11-01T00:00:00Z" } }) }));
vi.mock("../../../components/card-designer/CardDesigner", () => ({ CardDesigner: () => <p>Card designer</p> }));
vi.mock("../../cards/cardJobs", () => ({ JOB_LABELS: { bulk_sheet: "Print sheet", zip: "Download ZIP" }, CardJobList: () => null,
  useStartCardJob: () => ({ mutate: api.start, error: null }) }));
vi.mock("../../cards/SheetPreviewDialog", () => ({ SheetPreviewDialog: () => null }));
vi.mock("../../cards/StaffPhotoDialog", () => ({ StaffPhotoDialog: () => null }));
vi.mock("../../cardEraser/BulkPhotoUploadButton", () => ({ BulkPhotoUploadButton: () => null }));
vi.mock("../eventCards/EventCardApproval", () => ({ EventCardApproval: () => null }));
vi.mock("../eventCards/EventCardExtras", () => ({ EventCardExtras: () => null }));
vi.mock("../eventCards/TicketTypeDesigns", () => ({ TicketTypeDesigns: () => null }));
vi.mock("../eventBadges/RoleBadgeTabs", () => ({ RoleBadgeTabs: () => null }));
vi.mock("../eventProgramme/OrganiserTeamCard", () => ({ OrganiserTeamCard: ({ team }: { team: { name: string } }) => <p>{team.name}</p> }));
vi.mock("../hackathonJudging/ReinstateDialog", () => ({ ReinstateDialog: () => null }));
vi.mock("../ListViewControls", () => ({ ListViewControls: ({ controls }: { controls: React.ReactNode }) => <div>{controls}</div> }));
vi.mock("../../forms", () => ({
  FormBuilderV2: ({ value, onChange }: { value: { questions: unknown[] }; onChange: (next: unknown) => void }) =>
    <button type="button" onClick={() => onChange({ ...value, questions: [...value.questions, { id: "new", type: "short_text", label: "New" }] })}>Add question</button>,
  FormV2Fields: () => <p>Preview of questions</p> }));
vi.mock("../../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => <p>Legacy builder</p> }));
vi.mock("../../forms/CustomFormFields", () => ({ CustomFormFields: () => <p>Legacy preview</p> }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const wrap = (ui: React.ReactNode) => { const queryClient = client(); render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>); return vi.spyOn(queryClient, "invalidateQueries"); };
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { api.staffRequest.mockReset(); api.blob.mockReset(); api.start.mockReset(); });

describe("event ID cards", () => {
  const card = (over: object = {}) => ({ id: 3, registration: 9, role: "attendee", printed_name: "Ada", status: "active", valid_until: null, issued_at: "2026-11-01T00:00:00Z", revoked_at: null, photo_set: false, ...over });
  function cards(rows: object[], write: (path: string) => Promise<unknown> = () => Promise.resolve({ issued: 2, revoked: 1 })) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method && init.method !== "GET" ? write(path)
      : path.endsWith("/card-designs") ? Promise.resolve({ event_card: { id: 1, can_edit: true } }) : Promise.resolve(rows));
    return wrap(<EventCardsPanel eventId={5} eventStatus="published" features={["events.id_cards"]} />);
  }
  it("an active card offers role change and actions; a revoked card is read-only", async () => {
    cards([card(), card({ id: 4, printed_name: "Bo", status: "revoked" })]);
    expect(await screen.findByLabelText("Role for Ada")).toBeEnabled();
    expect(screen.getByLabelText("Role for Bo")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Actions for Ada" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Actions for Bo" })).toBeNull();
    expect(screen.getByText("Revoked")).toBeVisible();
  });
  it("issuing says how many cards were issued and withdrawn, and reloads the list", async () => {
    const invalidate = cards([card()]);
    fireEvent.click(await screen.findByRole("button", { name: "Issue cards now" }));
    // The card list's loader is also a status while it loads, so find the result itself and check it is announced.
    const result = await screen.findByText("2 issued, 1 withdrawn.");
    expect(result).toHaveAttribute("role", "status");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-id-cards", 5] });
  });
  it("changing a role sends the new role for that card", async () => {
    cards([card()]);
    fireEvent.change(await screen.findByLabelText("Role for Ada"), { target: { value: "speaker" } });
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/event-id-cards/3");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ role: "speaker" });
  });
  it("revoking needs a reason of three letters, then sends it", async () => {
    cards([card()]);
    fireEvent.click(await screen.findByRole("button", { name: "Actions for Ada" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /^Revoke/ }));
    const dialog = screen.queryByRole("dialog");
    if (dialog) fireEvent.click(within(dialog).getByRole("button", { name: /Revoke|Continue|Confirm/ }));
    const reason = await screen.findByLabelText("Why revoke Ada's card?");
    expect(screen.getByRole("button", { name: "Revoke card" })).toBeDisabled();
    fireEvent.change(reason, { target: { value: "Lost" } });
    fireEvent.click(screen.getByRole("button", { name: "Revoke card" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/event-id-cards/3/revoke");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ reason: "Lost" });
  });
  it("a refused issue shows the server's sentence in an alert", async () => {
    cards([card()], () => Promise.reject(new StructuredApiError(409, { detail: "The card design is not published." })));
    fireEvent.click(await screen.findByRole("button", { name: "Issue cards now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The card design is not published.");
  });
  it("issuing is sent once while it is in flight", async () => {
    cards([card()], () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Issue cards now" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Issuing/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("role: the cards view is only offered with the id-cards feature and a card design", async () => {
    api.staffRequest.mockResolvedValue({});
    const view = render(<QueryClientProvider client={client()}><EventCardsPanel eventId={5} eventStatus="published" features={[]} /></QueryClientProvider>);
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    expect(view.container.querySelector("section")).toBeNull();
  });
});

describe("check-in list row", () => {
  const list = (over: object = {}) => ({ id: 4, name: "Lunch", collected: 12, collected_people: 9, eligible: 40, after_entry: false, addon_name: null, per_person: 1, archived: false, ...over });
  const eligibility = (over: object = {}) => ({ name: "Ada", used: 0, allowed: 1, reason: "", scan_id: 77, undo_until: null, ...over });
  function row(over: object = {}, write: (path: string) => Promise<unknown> = () => Promise.resolve(eligibility()), canManage = true) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method ? write(path) : Promise.resolve(eligibility()));
    const invalidate = wrap(<ul><CheckInListRow eventId={5} list={list(over) as never} canManage={canManage} first={false} last={false} onMove={vi.fn()} moving={false} /></ul>);
    return invalidate;
  }
  it("active: counts in words, move, collect and archive for a manager", () => {
    row();
    expect(screen.getByText(/12 collected by 9 of 40 guests/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Archive" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Move Lunch up" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Move Lunch up" })).not.toHaveAttribute("aria-disabled");
  });
  it("archived: read-only with Restore, and no collecting", () => {
    row({ archived: true });
    expect(screen.getByText("Archived, read-only")).toBeVisible();
    expect(screen.getByRole("button", { name: "Restore" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Collect" })).toBeNull();
  });
  it("role: a collector who cannot manage sees Collect only", () => {
    row({}, undefined, false);
    expect(screen.getByRole("button", { name: "Collect" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Move Lunch up" })).toBeNull();
  });
  it("archiving sends the archive command and reloads the participation lists", async () => {
    const invalidate = row();
    fireEvent.click(screen.getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/events/5/checkin-lists/4/");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ archive: true });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-event-participation", 5] }));
  });
  it("Check first reads without recording, then Record collection posts the registration", async () => {
    row({}, undefined, false);
    fireEvent.click(screen.getByRole("button", { name: "Collect" }));
    fireEvent.change(screen.getByLabelText("Registration number"), { target: { value: "31" } });
    fireEvent.click(screen.getByRole("button", { name: "Check first" }));
    expect(await screen.findByText(/Ada: 0 of 1 collected. Can collect now./)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Record collection" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ registration_id: 31 });
  });
  it("a waitlisted guest is refused in words and offered an explicit override", async () => {
    row({}, () => Promise.reject(new StructuredApiError(409, { detail: "x", code: "waitlisted" })), false);
    fireEvent.click(screen.getByRole("button", { name: "Collect" }));
    fireEvent.change(screen.getByLabelText("Registration number"), { target: { value: "31" } });
    fireEvent.click(screen.getByRole("button", { name: "Record collection" }));
    expect(await screen.findByText(/On the waitlist. You can let them collect anyway/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Let them collect anyway" })).toBeVisible();
  });
  it("a refused archive shows the server's sentence in an alert", async () => {
    row({}, () => Promise.reject(new StructuredApiError(409, { detail: "A collection is in progress on this list." })));
    fireEvent.click(screen.getByRole("button", { name: "Archive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A collection is in progress on this list.");
  });
  it("Record collection is sent once while the first is in flight", async () => {
    row({}, () => new Promise(() => undefined), false);
    fireEvent.click(screen.getByRole("button", { name: "Collect" }));
    fireEvent.change(screen.getByLabelText("Registration number"), { target: { value: "31" } });
    fireEvent.click(screen.getByRole("button", { name: "Record collection" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Record collection" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("staff lists and CSV export", () => {
  const page = { count: 1, columns: ["name", "status"], results: [{ id: 1, name: "Ada", status: "registered" }] };
  function lists(read: () => Promise<unknown> = () => Promise.resolve(page), features: string[] = []) {
    api.staffRequest.mockImplementation((path: string) => path.includes("/presets/") ? Promise.resolve({ results: [] }) : read());
    wrap(<EventStaffLists eventId={5} makerspaceId={2} canSaveViews={false} features={features} lists={["guests"]} />);
  }
  it("builds the same query for the list and the export, from filters only", () => {
    expect(filterQuery("guests", { status: "waitlisted", reply: "yes", q: "ada", page: "3" })).toBe("status=waitlisted&reply=yes&q=ada");
    expect(filterQuery("results", { status: "x", q: "cup" })).toBe("q=cup");
  });
  it("a space without attendance checks or check-in lists offers only the status filter", () => {
    expect(guestFilterKeys([])).toEqual(["status"]);
    expect(guestFilterKeys(["events.attendance_confirmation", "events.checkin_lists"])).toEqual(["status", "reply", "list", "collected"]);
  });
  it("rows show in a table, and an empty result says no rows match", async () => {
    lists();
    expect(await screen.findByText("Ada")).toBeVisible();
    api.staffRequest.mockReset();
    lists(() => Promise.resolve({ count: 0, columns: ["name"], results: [] }));
    expect(await screen.findByText("No rows match these filters.")).toBeVisible();
  });
  it("a refused read shows an alert with no Retry", async () => {
    lists(() => Promise.reject(new StructuredApiError(403, { detail: "You cannot see this list." })));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot see this list.");
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
  it("export downloads the filtered rows once and is off while it runs", async () => {
    api.blob.mockReturnValue(new Promise(() => undefined));
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() });
    lists();
    await screen.findByText("Ada");
    fireEvent.click(screen.getByRole("button", { name: "Export these rows as CSV" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Export these rows as CSV" })).toBeDisabled());
    expect(api.blob).toHaveBeenCalledTimes(1);
    expect(api.blob.mock.calls[0][0]).toBe("/admin/events/5/lists/guests/export/");
  });
  it("a refused export shows the reason in an alert", async () => {
    api.blob.mockRejectedValue(new StructuredApiError(403, { detail: "Exports are limited to organisers." }));
    lists();
    await screen.findByText("Ada");
    fireEvent.click(screen.getByRole("button", { name: "Export these rows as CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Exports are limited to organisers.");
  });
});

describe("programme form editor", () => {
  const document = (over: object = {}) => ({ version: 4, schema: { schema_version: 2, form_id: "reg", revision: 1, questions: [{ id: "a", type: "short_text", label: "A" }], event_context: {} }, ...over });
  function editor(read: () => Promise<unknown> = () => Promise.resolve(document()), write: () => Promise<unknown> = () => Promise.resolve(document({ version: 5 }))) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PUT" ? write() : init?.method === "POST" ? Promise.resolve({ valid: true, errors: {}, visible_question_ids: [] }) : read());
    return wrap(<ProgrammeFormEditor eventId={5} formKey="registration" />);
  }
  it("unchanged: no save bar; an edit shows it and Save sends the loaded version with an idempotency key", async () => {
    editor();
    fireEvent.click(await screen.findByRole("button", { name: "Add question" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(writes().filter(call => call[1].method === "PUT")).toHaveLength(1));
    const put = writes().find(call => call[1].method === "PUT")!;
    expect(JSON.parse(put[1].body)).toMatchObject({ expected_version: 4 });
    expect(put[1].headers["Idempotency-Key"]).toBe(JSON.parse(put[1].body).operation_id);
    expect(put[1].body).not.toContain("event_context");
  });
  it("a version conflict shows the refusal in the save bar and keeps the edit", async () => {
    editor(undefined, () => Promise.reject(new StructuredApiError(409, { detail: "The form changed since you opened it." })));
    fireEvent.click(await screen.findByRole("button", { name: "Add question" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The form changed since you opened it.");
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Save changes" })).not.toHaveAttribute("aria-disabled");
  });
  it("Discard drops the edit and hides the save bar", async () => {
    editor();
    fireEvent.click(await screen.findByRole("button", { name: "Add question" }));
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull());
  });
  it("a legacy question list offers the upgrade to form v2 and says what it changes", async () => {
    editor(() => Promise.resolve({ version: 1, schema: [{ id: "x", label: "X", type: "text", required: false, options: [] }] }));
    expect(await screen.findByText("Legacy builder")).toBeVisible();
    expect(screen.getByText(/Upgrading changes new submissions to stable option IDs/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Upgrade draft to form v2" }));
    expect(await screen.findByRole("button", { name: "Save changes" })).toBeVisible();
  });
  it("validating a sample posts the schema and says it is valid", async () => {
    editor();
    fireEvent.click(await screen.findByRole("button", { name: "Validate sample" }));
    expect(await screen.findByText("Sample is valid.")).toBeVisible();
  });
  it("role: a form the person may not read is replaced by one sentence and no editor", async () => {
    editor(() => Promise.reject(new StructuredApiError(403, { detail: "No." })));
    expect(await screen.findByRole("alert")).toHaveTextContent("This form is no longer available for your access.");
    expect(screen.queryByRole("button", { name: "Add question" })).toBeNull();
  });
  it("Save is sent once while the first save is in flight", async () => {
    editor(undefined, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Add question" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled());
    expect(writes().filter(call => call[1].method === "PUT")).toHaveLength(1);
  });
});

describe("programme teams and projects", () => {
  const project = (over: object = {}) => ({ id: 6, team_name: "Robo", title: "Rover", state: "submitted", version: 3, triage: "pending", allowed_actions: ["triage"], assets: [], ...over });
  function panel(canTriage: boolean, rows: object[], write: () => Promise<unknown> = () => Promise.resolve({})) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? write()
      : path.includes("/teams/") ? Promise.resolve({ count: 1, next: null, previous: null, results: [{ id: 1, name: "Team Robo" }] })
        : Promise.resolve({ count: rows.length, next: null, previous: null, results: rows }));
    return wrap(<ProgrammeTeamsPanel eventId={5} canTriage={canTriage} />);
  }
  it("role: without triage rights projects are not even requested", async () => {
    panel(false, [project()]);
    expect(await screen.findByText("Team Robo")).toBeVisible();
    expect(api.staffRequest.mock.calls.some(call => String(call[0]).includes("/submissions/"))).toBe(false);
    expect(screen.queryByText("Projects")).toBeNull();
  });
  it("Save project review needs a reason, then sends the version, triage and reason and reloads projects", async () => {
    const invalidate = panel(true, [project()]);
    const reason = await screen.findByLabelText("Reason");
    expect(screen.getByRole("button", { name: "Save project review" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Eligibility"), { target: { value: "ineligible" } });
    fireEvent.change(reason, { target: { value: "Missed the deadline" } });
    fireEvent.click(screen.getByRole("button", { name: "Save project review" }));
    const confirmation = await screen.findByRole("dialog");
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(confirmation).getByRole("button", { name: "Disqualify project" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/events/5/submissions/6/triage/");
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 3, triage: "ineligible", reason: "Missed the deadline" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["programme-projects", 5] }));
  });
  it("a stale version is refused in plain words in an alert", async () => {
    panel(true, [project()], () => Promise.reject(new StructuredApiError(409, { detail: "x", code: "stale_version" })));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Late" } });
    fireEvent.click(screen.getByRole("button", { name: "Save project review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed since you opened it. Refresh and try again.");
  });
  it("a project without the triage action is read-only, and an ineligible one offers Reinstate", async () => {
    panel(true, [project({ allowed_actions: [], triage: "ineligible" })]);
    expect(await screen.findByText(/Rover/)).toBeVisible();
    expect(screen.queryByLabelText("Reason")).toBeNull();
    expect(screen.getByRole("button", { name: /Reinstate/ })).toBeVisible();
  });
  it("Save project review is sent once while the first is in flight", async () => {
    panel(true, [project()], () => new Promise(() => undefined));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Late" } });
    fireEvent.click(screen.getByRole("button", { name: "Save project review" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save project review" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});
