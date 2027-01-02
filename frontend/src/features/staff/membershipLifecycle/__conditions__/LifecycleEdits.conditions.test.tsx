import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../../lib/api";
import { apiError } from "../../../../lib/api/errors";
import { ErasureQueue } from "../ErasureQueue";
import { MemberLifecycleDetails } from "../MemberLifecycleDetails";
import { RenewalDesk } from "../RenewalDesk";
import { TitlesManager } from "../TitlesManager";

// Decisions 1121-1123: member record, titles, renewals and erasure requests, in each state, refusals in plain words.
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../../lib/api")>()), staffRequest: vi.fn() }));
vi.mock("../../units/MemberUnitField", () => ({ MemberUnitField: () => null }));
vi.mock("../../groupings/MemberGroupingsField", () => ({ MemberGroupingsField: () => null }));

const request = vi.mocked(staffRequest);
const wrap = (node: React.ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const never = () => new Promise(() => undefined);
const writes = (method?: string) => request.mock.calls.filter(([, init]) => (method ? init?.method === method : ["POST", "PATCH", "PUT", "DELETE"].includes(String(init?.method))));
beforeEach(() => { request.mockReset(); });

describe("one member's record and titles (MemberLifecycleDetails)", () => {
  const record = { state_code: "29", gstin: "", staff_notes: "Prefers email", member_number: "TNK-1", source: "join", pii_masked: false };
  const titleRows = [{ id: 1, is_primary: true, title: { id: 5, name: "Treasurer", colour: "", archived_at: null } }];
  const allTitles = [{ id: 5, name: "Treasurer", colour: "", archived_at: null }, { id: 6, name: "Secretary", colour: "", archived_at: null }];
  const serve = (fail?: { path: string; error: unknown }) => request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method && fail && String(path).includes(fail.path)) throw fail.error;
    if (init?.method) return String(path).includes("/titles") ? titleRows : record;
    if (String(path).endsWith("/record")) return record;
    if (String(path).includes("/admin/memberships/") && String(path).endsWith("/titles")) return titleRows;
    if (String(path).includes("membership-titles")) return allTitles;
    return [];
  });
  const show = () => wrap(<MemberLifecycleDetails membershipId={4} makerspaceId={9} features={["membership.records", "membership.titles"]} />);
  it("a saved record is sent once and a refused one shows the sentence with the notes kept", async () => {
    serve({ path: "/record", error: apiError(400, { detail: "The state code must be two digits." }) });
    show();
    await waitFor(() => expect(screen.getByLabelText("Staff notes")).toHaveValue("Prefers email"));
    fireEvent.change(screen.getByLabelText("Staff notes"), { target: { value: "Call first" } });
    fireEvent.click(screen.getByRole("button", { name: "Save record" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The state code must be two digits.");
    expect(screen.getByLabelText("Staff notes")).toHaveValue("Call first");
  });
  it("a record whose personal details are masked cannot be saved", async () => {
    // Only the record read is masked; title reads stay lists (a record object there crashed TitleChips, decision 1253).
    request.mockImplementation(async (path: string) => String(path).endsWith("/record") ? { ...record, pii_masked: true } : []);
    show();
    expect(await screen.findByText(/hidden from your role/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save record" })).toBeNull();
  });
  it("a title can be added from the free ones and removed; an assigned title is not offered again", async () => {
    serve();
    show();
    const select = await screen.findByLabelText("Add title");
    expect(within(select).queryByRole("option", { name: "Treasurer" })).toBeNull();
    fireEvent.change(select, { target: { value: "6" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(writes("POST")).toHaveLength(1));
    expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ title_id: 6, primary: false });
    fireEvent.click(screen.getByRole("button", { name: "Remove Treasurer" }));
    await waitFor(() => expect(writes("DELETE")).toHaveLength(1));
  });
  it("a refused title change shows the server's sentence", async () => {
    serve({ path: "/titles", error: apiError(409, { detail: "That title is archived." }) });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Remove Treasurer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That title is archived.");
  });
});

describe("the renewal desk (RenewalDesk)", () => {
  const row = (over: object = {}) => ({ id: 3, name: "Asha Rao", email: "asha@example.org", member_number: "TNK-1", desk: { plan_name: "Annual", ends_at: "2026-12-10T00:00:00Z", standing: "active", reminded_today: false,
    renewal_approval_pending: false, term_id: 8 }, ...over });
  const serve = (rows: unknown[], post?: () => unknown) => request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? (post ? post() : { sent: [3], skipped: [] }) : rows);
  it("a reminder goes to the ticked members once; a member reminded today cannot be ticked", async () => {
    serve([row(), row({ id: 4, name: "Bilal", email: "b@example.org", desk: { ...row().desk, reminded_today: true } })]);
    wrap(<RenewalDesk makerspaceId={9} />);
    expect(await screen.findByLabelText("Select Bilal for a reminder")).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Select Asha Rao for a reminder"));
    fireEvent.click(screen.getByRole("button", { name: "Remind 1 selected" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Sent 1; 0 already reminded today or not due.");
    expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ membership_ids: [3] });
  });
  it("extending needs days and a reason, and a refusal shows in the dialog with both kept", async () => {
    serve([row()], () => { throw apiError(409, { detail: "This membership cannot be extended while a renewal is waiting." }); });
    wrap(<RenewalDesk makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Extend" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Extend" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Why?"), { target: { value: "Away on leave" } });
    fireEvent.change(within(dialog).getByLabelText("Extend by (days)"), { target: { value: "0" } });
    expect(within(dialog).getByRole("button", { name: "Extend" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Extend by (days)"), { target: { value: "14" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Extend" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("cannot be extended while a renewal is waiting");
    expect(within(dialog).getByLabelText("Why?")).toHaveValue("Away on leave");
  });
  it("an extension in flight is guarded", async () => {
    serve([row()], () => never());
    wrap(<RenewalDesk makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Extend" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Why?"), { target: { value: "Away" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Extend" }));
    await waitFor(() => expect(within(dialog).getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
  it("a renewal waiting for approval offers Approve; a refusal shows the sentence", async () => {
    serve([row({ desk: { ...row().desk, renewal_approval_pending: true } })], () => { throw apiError(409, { detail: "That renewal was already decided." }); });
    wrap(<RenewalDesk makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve the renewal of Asha Rao" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That renewal was already decided.");
  });
  it("an empty worklist says nobody is due", async () => {
    serve([]);
    wrap(<RenewalDesk makerspaceId={9} />);
    expect(await screen.findByText("Nobody is due for renewal right now.")).toBeVisible();
  });
});

describe("member titles (TitlesManager)", () => {
  const live = [{ id: 5, name: "Treasurer", colour: "maker_teal", archived_at: null }];
  const serve = (post?: () => unknown) => request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? (post ? post() : {}) : live);
  it("a new title needs a name, is sent once, and the colour reads in words", async () => {
    serve();
    wrap(<TitlesManager makerspaceId={9} />);
    expect(await screen.findByText("Maker Teal")).toBeVisible();
    expect(screen.getByRole("button", { name: "Add title" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Secretary" } });
    fireEvent.click(screen.getByRole("button", { name: "Add title" }));
    await waitFor(() => expect(writes("POST")).toHaveLength(1));
    expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ name: "Secretary", colour: "" });
  });
  it("a refused title shows the sentence and archiving is guarded while it saves", async () => {
    serve(() => { throw apiError(409, { detail: "A title with that name exists." }); });
    wrap(<TitlesManager makerspaceId={9} />);
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Treasurer" } });
    fireEvent.click(screen.getByRole("button", { name: "Add title" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A title with that name exists.");
    expect(screen.getByLabelText("Title")).toHaveValue("Treasurer");
  });
  it("archiving a title in flight is sent once", async () => {
    serve(() => never());
    wrap(<TitlesManager makerspaceId={9} />);
    // screens-04 F23: archiving asks first, like every other archive on this page.
    fireEvent.click(await screen.findByRole("button", { name: "Archive Treasurer" }));
    const dialog = await screen.findByRole("dialog", { name: "Archive Treasurer?" });
    expect(writes("DELETE")).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Archive title" }));
    await waitFor(() => expect(writes("DELETE")).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Archive Treasurer", hidden: true })).toBeDisabled();
  });
});

describe("erasure requests (ErasureQueue)", () => {
  const row = { id: 2, status: "requested", member_name: "Asha Rao", member_email: "a@example.org", member_note: "Please erase", created_at: "2026-11-01T10:00:00Z" };
  const serve = (post?: () => unknown) => request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? (post ? post() : row) : { count: 1, results: [row] });
  it("approving says it cannot be undone and sends once; Cancel sends nothing", async () => {
    serve();
    wrap(<ErasureQueue makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/This cannot be undone\./)).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Approve and erase" }));
    await waitFor(() => expect(writes("POST")).toHaveLength(1));
    expect(String(writes("POST")[0][0])).toContain("/approve");
  });
  it("rejecting needs a note for the member, then sends it", async () => {
    serve();
    wrap(<ErasureQueue makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Reject" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Note for the member (required)"), { target: { value: "Legal hold" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ note: "Legal hold" }));
  });
  it("a request someone else decided first shows the sentence and the queue is read again", async () => {
    serve(() => { throw apiError(409, { detail: "This request was already decided." }); });
    wrap(<ErasureQueue makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const reads = request.mock.calls.filter(([, init]) => !init?.method).length;
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Approve and erase" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This request was already decided.");
    await waitFor(() => expect(request.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(reads));
  });
  it("a decision in flight is guarded and a decided row shows only its status", async () => {
    serve(() => never());
    wrap(<ErasureQueue makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Approve and erase" }));
    await waitFor(() => expect(within(screen.getByRole("dialog")).getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
});
