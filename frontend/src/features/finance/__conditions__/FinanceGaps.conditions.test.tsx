import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { AccountingExport } from "../AccountingExport";
import { CollectionSheet } from "../CollectionSheet";
import { EventMoneySection } from "../EventMoneySection";
import type { CaptureFlag, FinanceAccess, LedgerEntry } from "../financeApi";
import { FlagsSection } from "../FlagsDisputes";
import { FyReceiptsSetting } from "../FyReceiptsSetting";
import { GstinCheck } from "../GstinCheck";
import { LedgerEntriesSection } from "../LedgerEntriesSection";
import { ownStatus } from "../../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

// Decisions 1121-1123: finance edit flows in each state, with plain refusals, a guarded double submit and fresh data.
const { staffRequest, downloadStaffFile } = vi.hoisted(() => ({ staffRequest: vi.fn(), downloadStaffFile: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, downloadStaffFile }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const wrap = (node: ReactNode) => render(<QueryClientProvider client={client()}>{node}</QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));
const never = () => new Promise(() => undefined);
const manager: FinanceAccess = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };
const viewer: FinanceAccess = { ...manager, record_everything: false };

beforeEach(() => { staffRequest.mockReset(); downloadStaffFile.mockReset(); staffRequest.mockResolvedValue({}); });

describe("accounting export (AccountingExport)", () => {
  const preview = { line_count: 3, totals: { INR: { debit: "10.00", credit: "10.00" } }, preview: [] };
  it("a failed download says so in plain words and the button works again", async () => {
    staffRequest.mockResolvedValue(preview);
    downloadStaffFile.mockRejectedValue(new Error("boom"));
    wrap(<AccountingExport makerspaceId={7} />);
    await screen.findByText("3 journal lines.");
    fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The download failed. Try again.");
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeEnabled();
  });
  it("a download in flight cannot be started twice", async () => {
    staffRequest.mockResolvedValue(preview);
    downloadStaffFile.mockReturnValue(never());
    wrap(<AccountingExport makerspaceId={7} />);
    await screen.findByText("3 journal lines.");
    fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Download CSV" })).toBeDisabled());
    expect(downloadStaffFile).toHaveBeenCalledTimes(1);
  });
  it("a bad currency code shows on its field and asks the server nothing", () => {
    wrap(<AccountingExport makerspaceId={7} />);
    fireEvent.change(screen.getByLabelText("Currency (optional)"), { target: { value: "IN" } });
    expect(screen.getByText("Use a three-letter code such as INR.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeDisabled();
  });
});

describe("collection sheet (CollectionSheet)", () => {
  it("while the sheet is being recorded the button is busy and the rows cannot be sent again", async () => {
    staffRequest.mockReturnValue(never());
    wrap(<CollectionSheet makerspaceId={1} makerChecker={false} />);
    fireEvent.change(screen.getByLabelText("Charge number, row 1"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Record 1 payment" }));
    expect(await screen.findByRole("button", { name: /Recording/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Add a row/ })).toBeDisabled();
    expect(writes()).toHaveLength(1);
  });
  it("a row the server took is locked, and Clear recorded rows removes it", async () => {
    staffRequest.mockResolvedValue({ summary: { rows: 1, recorded: 1, awaiting_confirmation: 0, failed: 0 }, results: [{ index: 0, payment_id: 5, outcome: "recorded", code: "", detail: "" }] });
    wrap(<CollectionSheet makerspaceId={1} makerChecker={false} />);
    fireEvent.change(screen.getByLabelText("Charge number, row 1"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Record 1 payment" }));
    expect(await screen.findByText("Recorded")).toBeInTheDocument();
    expect(screen.getByLabelText("Charge number, row 1")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Clear recorded rows" }));
    expect(screen.queryByText("Recorded")).toBeNull();
  });
});

describe("one event's budget (EventMoneySection)", () => {
  const row = { event_id: 5, event: "Hack Night", currency: "inr", income: "100.00", refunds: "0.00", other_income: "0.00", expenses: "10.00", payouts: "0.00", budget: null, budget_left: null, net: "90.00" };
  const route = (over: Partial<Record<string, unknown>> = {}) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PUT") { if (over.put) throw over.put; return {}; }
    return path.includes("/finance/events/5") ? [row] : {};
  });
  const open = async (access: FinanceAccess) => {
    wrap(<EventMoneySection makerspaceId={1} access={access} />);
    fireEvent.change(await screen.findByLabelText("Event number"), { target: { value: "5" } });
    await screen.findByText(/Hack Night/);
  };
  it("a recorder sets a budget once, the amount clears, and the event money is fetched again", async () => {
    route();
    await open(manager);
    fireEvent.change(screen.getByLabelText("Budget amount"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Set budget" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ currency: "inr", amount: "500" });
    await waitFor(() => expect(screen.getByLabelText("Budget amount")).toHaveValue(""));
    expect(staffRequest.mock.calls.filter(([path, init]) => String(path).includes("/finance/events/5") && !init?.method).length).toBeGreaterThan(1);
  });
  it("a refused budget shows the server's sentence and keeps the typed amount", async () => {
    route({ put: apiError(409, { detail: "The event is closed; its budget can't change." }) });
    await open(manager);
    fireEvent.change(screen.getByLabelText("Budget amount"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Set budget" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The event is closed; its budget can't change.");
    expect(screen.getByLabelText("Budget amount")).toHaveValue("500");
  });
  it("a viewer who may not record sees the figures and no budget form", async () => {
    route();
    await open(viewer);
    expect(screen.queryByLabelText("Budget amount")).toBeNull();
    expect(screen.getByText(/Net/)).toBeInTheDocument();
  });
  it("an event with no money says so, and a budget can still be set", async () => {
    staffRequest.mockResolvedValue([]);
    wrap(<EventMoneySection makerspaceId={1} access={manager} />);
    fireEvent.change(await screen.findByLabelText("Event number"), { target: { value: "5" } });
    expect(await screen.findByText("No money recorded for this event yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set budget" })).toBeInTheDocument();
  });
});

describe("unexpected online payments (FlagsSection)", () => {
  const flag = (over: Partial<CaptureFlag> = {}) => ({ id: 3, payment_id: 11, subject_label: "Booking 4", kind: "late", provider: "stripe", captured_amount: "100.00", captured_currency: "inr",
    charge_amount: "100.00", charge_currency: "inr", prior_status: "canceled", flagged_at: "2026-11-01", resolution: "", resolution_note: "", ...over }) as CaptureFlag;
  const serve = (flags: CaptureFlag[], fail?: unknown) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") { if (fail) throw fail; return {}; }
    return { count: flags.length, results: flags, next: null, previous: null };
  });
  it("a late payment can be received, refunded or noted; a duplicate cannot be issued a receipt", async () => {
    serve([flag(), flag({ id: 4, kind: "duplicate", subject_label: "Booking 9" })]);
    wrap(<FlagsSection makerspaceId={1} />);
    expect(await screen.findAllByRole("button", { name: "Open a refund case" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Issue receipt on what arrived" })).toHaveLength(1);
  });
  it("a decision is sent once, says it was saved and the list is fetched again", async () => {
    serve([flag()]);
    wrap(<FlagsSection makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Issue receipt on what arrived" }));
    const confirm = await screen.findByRole("dialog", { name: "Issue a receipt?" });
    expect(within(confirm).getByText(/100\.00.*resolves the flag permanently/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(confirm).getByRole("button", { name: "Issue receipt" }));
    await waitFor(() => expect(ownStatus()).toHaveTextContent("Decision saved."));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ resolution: "issue_received" });
    expect(staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(1);
  });
  it("buttons are off while a decision is in flight", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? never() : Promise.resolve({ count: 1, results: [flag()], next: null, previous: null }));
    wrap(<FlagsSection makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open a refund case" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click(await screen.findByRole("button", { name: "Open refund case" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Open refund case" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("a refused decision shows the server's sentence and the flag stays", async () => {
    serve([flag()], apiError(409, { detail: "This payment was already decided." }));
    wrap(<FlagsSection makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open a refund case" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click(await screen.findByRole("button", { name: "Open refund case" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This payment was already decided.");
    expect(screen.getByText("Booking 4")).toBeInTheDocument();
  });
  it("a note needs text, and a refusal shows inside its dialog with the note kept", async () => {
    serve([flag()], apiError(409, { detail: "This payment was already decided." }));
    wrap(<FlagsSection makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Note what happened" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("textbox")).toBeRequired();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Refunded in Stripe" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save note" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("already decided");
    expect(within(dialog).getByRole("textbox")).toHaveValue("Refunded in Stripe");
  });
});

describe("receipt numbers per year (FyReceiptsSetting)", () => {
  it("a refused switch shows the server's sentence and the switch stays as it was", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "PATCH") throw apiError(409, { detail: "Receipt documents must stay on while numbers run per year." });
      return path.endsWith("/financial-year") ? { current_label: "2026-27" } : { number_prefix: "SW", features_version: "v1" };
    });
    wrap(<FyReceiptsSetting makerspace={{ id: 3, enabled_features: ["billing.documents"] }} />);
    fireEvent.click(await screen.findByRole("switch"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Receipt documents must stay on");
    expect(screen.getByRole("switch")).not.toBeChecked();
  });
  it("turning it off sends the other features unchanged and is guarded while it saves", async () => {
    staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "PATCH" ? never() : Promise.resolve(path.endsWith("/financial-year") ? { current_label: "2026-27" } : { number_prefix: "SW", features_version: "v1" }));
    wrap(<FyReceiptsSetting makerspace={{ id: 3, enabled_features: ["billing.documents", "billing.fy_receipts"] }} />);
    fireEvent.click(await screen.findByRole("switch"));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(screen.getByRole("switch")).toBeDisabled();
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ expected_features_version: "v1", enabled_features_add: [], enabled_features_remove: ["billing.fy_receipts"] });
    expect(writes()).toHaveLength(1);
  });
});

describe("GSTIN check (GstinCheck)", () => {
  it("a refused check shows the server's sentence beside the button", async () => {
    staffRequest.mockRejectedValue(apiError(400, { detail: "The check character is wrong." }));
    wrap(<GstinCheck makerspaceId={1} gstin="27ABCDE1234F1Z5" />);
    fireEvent.click(screen.getByRole("button", { name: "Check GSTIN" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The check character is wrong.");
  });
  it("a check in flight is guarded and a short number cannot be sent", async () => {
    staffRequest.mockReturnValue(never());
    const view = wrap(<GstinCheck makerspaceId={1} gstin="27ABCDE1234F1Z5" />);
    fireEvent.click(screen.getByRole("button", { name: "Check GSTIN" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Checking/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    view.unmount();
    wrap(<GstinCheck makerspaceId={1} gstin="27ABC" />);
    expect(screen.getByRole("button", { name: "Check GSTIN" })).toBeDisabled();
  });
});

describe("expenses and receipts (LedgerEntriesSection)", () => {
  const entry = (over: Partial<LedgerEntry> = {}) => ({ id: 9, kind: "expense", domain: "general", machine_type_id: null, machine_type_label: "", event_id: null, category: "repair", method: "cash",
    account: "cash", amount: "50.00", currency: "inr", entry_date: "2026-11-02", description: "Fix the saw", counterparty: "", reference: "", source_kind: "", source_id: "", has_receipt: false,
    created_at: "2026-11-02", voided_at: null, void_reason: "", ...over }) as LedgerEntry;
  const serve = (rows: LedgerEntry[], fail?: unknown) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") { if (fail) throw fail; return {}; }
    return { count: rows.length, results: rows, next: null, previous: null };
  });
  it("voiding asks for a reason, says it cannot be edited, sends once and refreshes the list", async () => {
    serve([entry()]);
    wrap(<LedgerEntriesSection makerspaceId={1} access={manager} />);
    fireEvent.click(await screen.findByRole("button", { name: "Void" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/It can't be edited/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Why is it void?")).toBeRequired();
    fireEvent.change(within(dialog).getByLabelText("Why is it void?"), { target: { value: "Entered twice" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Void entry" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ reason: "Entered twice" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(1);
  });
  it("a refused void shows the sentence in the dialog and keeps the typed reason", async () => {
    serve([entry()], apiError(409, { detail: "This entry is already void." }));
    wrap(<LedgerEntriesSection makerspaceId={1} access={manager} />);
    fireEvent.click(await screen.findByRole("button", { name: "Void" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Why is it void?"), { target: { value: "Entered twice" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Void entry" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This entry is already void.");
    expect(within(dialog).getByLabelText("Why is it void?")).toHaveValue("Entered twice");
  });
  it("a void entry shows its reason and cannot be voided again; Keep it sends nothing", async () => {
    serve([entry({ voided_at: "2026-11-03", void_reason: "Entered twice" }), entry({ id: 10, description: "Buy glue" })]);
    wrap(<LedgerEntriesSection makerspaceId={1} access={manager} />);
    expect(await screen.findByText("Void: Entered twice")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Void" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Void" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Keep it" }));
    expect(writes()).toHaveLength(0);
  });
  it("a viewer who may not record sees the entries with no Record or Void button", async () => {
    serve([entry()]);
    wrap(<LedgerEntriesSection makerspaceId={1} access={viewer} />);
    await screen.findByText("Fix the saw");
    expect(screen.queryByRole("button", { name: "Void" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Record money" })).toBeNull();
  });
  it("offers Void only in the areas this person records in (screens-09 F17)", async () => {
    serve([entry({ id: 9, domain: "machines", description: "Fix the saw" }), entry({ id: 10, domain: "general", description: "Buy glue" })]);
    wrap(<LedgerEntriesSection makerspaceId={1} access={{ ...viewer, record_domains: ["machines"] }} />);
    await screen.findByText("Buy glue");
    expect(screen.getAllByRole("button", { name: "Void" })).toHaveLength(1);
    expect(within(screen.getByText("Fix the saw").closest("li")!).getByRole("button", { name: "Void" })).toBeInTheDocument();
  });
  it("starts the next void with an empty reason and no old refusal (screens-09 F17)", async () => {
    serve([entry({ id: 9 }), entry({ id: 10, description: "Buy glue" })], apiError(409, { detail: "This entry is already void." }));
    wrap(<LedgerEntriesSection makerspaceId={1} access={manager} />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Void" }))[0]);
    let dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Why is it void?"), { target: { value: "Entered twice" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Void entry" }));
    await within(dialog).findByRole("alert");
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep it" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Void" })[1]);
    dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("Why is it void?")).toHaveValue("");
    expect(within(dialog).queryByRole("alert")).toBeNull();
  });
});
