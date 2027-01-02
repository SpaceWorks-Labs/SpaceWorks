/** screens-04 F2, F3, F5: a save never blanks stored values, "no unit" is never the default, a note stays with its person. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { ErasureQueue } from "./ErasureQueue";
import { MemberLifecycleDetails } from "./MemberLifecycleDetails";
import { RegisterBulkBar } from "./RegisterBulkBar";
import { RenewalDesk } from "./RenewalDesk";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method);
const body = (index = 0) => JSON.parse(String(writes()[index][1].body));
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); });

describe("member record", () => {
  const stored = { state_code: "29", gstin: "29ABCDE1234F1Z5", staff_notes: "Old note", source: "web", member_number: "M-1", pii_masked: false };
  const details = () => wrap(<MemberLifecycleDetails membershipId={5} makerspaceId={7} features={["membership.records"]} />);

  it("offers no form while the record is loading or could not load, then only a retry", async () => {
    let fail = true;
    staffRequest.mockImplementation(async () => { if (fail) throw apiError(500, { detail: "Server error" }); return stored; });
    details();
    expect(screen.queryByRole("button", { name: "Save record" })).toBeNull();
    const retry = await screen.findByRole("button", { name: "Retry" });
    expect(screen.queryByRole("button", { name: "Save record" })).toBeNull();
    expect(screen.queryByLabelText(/GSTIN/)).toBeNull();
    fail = false;
    fireEvent.click(retry);
    expect(await screen.findByLabelText("GSTIN")).toHaveValue("29ABCDE1234F1Z5");
  });

  it("sends only the field that changed", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? { ...stored, ...JSON.parse(String(init.body)) } : stored);
    details();
    const notes = await screen.findByLabelText(/Staff notes/);
    expect(screen.getByRole("button", { name: "Save record" })).toBeDisabled();
    fireEvent.change(notes, { target: { value: "Paid by cheque" } });
    fireEvent.click(screen.getByRole("button", { name: "Save record" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(body()).toEqual({ staff_notes: "Paid by cheque" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Save record" })).toBeDisabled());
    expect(notes).toHaveValue("Paid by cheque");
  });

  it("offers no Save when the values are masked", async () => {
    staffRequest.mockResolvedValue({ ...stored, state_code: "", gstin: "***", staff_notes: "", pii_masked: true });
    details();
    expect(await screen.findByText(/hidden from your role/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save record" })).toBeNull();
  });
});

describe("bulk move to a unit", () => {
  const can = { titles: false, units: true, reminders: false, cards: false };
  const unit = { id: 3, parent_id: null, name: "North", slug: "north", code: "N", level: 0, level_name: "", path: "/3/", sort_order: 0, archived: false, has_payment_instructions: false };
  beforeEach(() => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? [{ id: 1, ok: true, code: "" }]
      : { levels: [], templates: [], units: [unit], limit: null, used: 1, scoped: false });
    wrap(<RegisterBulkBar makerspaceId={7} selected={[1, 2]} can={can} onClear={() => {}} onResults={() => {}} matchCount={5} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Bulk action" }), { target: { value: "move_unit" } });
  });

  it("waits for a unit to be chosen", async () => {
    await screen.findByRole("option", { name: /North/ });
    expect(screen.getByRole("combobox", { name: "Move to" })).toHaveDisplayValue("Choose a unit");
    expect(screen.getByRole("button", { name: "Apply to 2" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Apply to all 5 matching" })).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Move to" }), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to 2" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(body()).toMatchObject({ action: "move_unit", unit_id: 3 });
  });

  it("asks before taking members out of their unit", async () => {
    await screen.findByRole("option", { name: /North/ });
    fireEvent.change(screen.getByRole("combobox", { name: "Move to" }), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to 2" }));
    const dialog = screen.getByRole("dialog", { name: "Take these members out of their unit?" });
    expect(within(dialog).getByText(/^2 members will have no unit/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Take them out" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(body()).toMatchObject({ unit_id: null });
  });
});

describe("notes never carry over to another person", () => {
  it("opens the next erasure request with an empty note", async () => {
    const row = { id: 3, membership: 9, member_name: "Asha", member_email: "a@x.test", status: "requested", member_note: "", decision_note: "", created_at: "2026-11-01T10:00:00Z", decided_at: null };
    staffRequest.mockResolvedValue({ count: 2, results: [row, { ...row, id: 4, member_name: "Bo" }] });
    wrap(<ErasureQueue makerspaceId={7} />);
    const reject = await screen.findAllByRole("button", { name: "Reject" });
    fireEvent.click(reject[0]);
    fireEvent.change(within(screen.getByRole("dialog")).getByRole("textbox"), { target: { value: "Asha still owes a deposit" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    fireEvent.click(reject[1]);
    expect(within(await screen.findByRole("dialog")).getByRole("textbox")).toHaveValue("");
  });

  it("opens the next extension with no reason and the usual days", async () => {
    const row = { id: 1, name: "Asha", email: "a@x.test", member_number: "", desk: { term_id: 4, plan_name: "Basic", ends_at: "2026-12-30", standing: "active", reminded_today: false, renewal_approval_pending: false } };
    staffRequest.mockResolvedValue([row, { ...row, id: 2, name: "Bo" }]);
    wrap(<RenewalDesk makerspaceId={7} />);
    const extend = await screen.findAllByRole("button", { name: "Extend" });
    fireEvent.click(extend[0]);
    const first = screen.getByRole("dialog");
    fireEvent.change(within(first).getByLabelText(/Why/), { target: { value: "Asha was in hospital" } });
    fireEvent.change(within(first).getByLabelText("Extend by (days)"), { target: { value: "90" } });
    fireEvent.click(within(first).getByRole("button", { name: "Cancel" }));
    fireEvent.click(extend[1]);
    const second = await screen.findByRole("dialog", { name: "Extend Bo" });
    expect(within(second).getByLabelText(/Why/)).toHaveValue("");
    expect(within(second).getByLabelText("Extend by (days)")).toHaveValue("30");
  });
});
