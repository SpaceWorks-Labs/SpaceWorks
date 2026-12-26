import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProblemReportCard } from "./panels/ProblemReportCard";
import { BatchCompleteDialog, BatchStartDialog } from "./panels/machine/BatchDialogs";
import { intakeProblem, toRow } from "./panels/machine/typeWizard/IntakeFieldsEditor";
import { SpecSafety } from "./panels/machine/typeWizard/SpecSections";
import { EMPTY_DISCOUNT, toBody, toForm, validateDiscount } from "./pricing/discountForm";
import { PriceOverrideRow } from "./pricing/PriceOverrideRow";
import type { PricingDefault } from "./pricing/pricingApi";
import { toDraft, toWrite, validateDraft } from "./pricing/pricingDraft";
import { CampaignsEditor } from "./sponsors/CampaignsEditor";

/** line-web-04b r6 F2, F4 and the machine boxes: "1.000" is never taken as 1.00, and unreadable text is never left out. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockImplementation(async (path: string) => path.endsWith("/profile") ? { default_currency: "usd" } : {}); });

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });
function typeUnreadable(box: HTMLElement) {
  type(box, "7");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  type(box, "");
}

const card = (currency: string, amount = "5.00") => ({ domain: "loans", label: "Loans", mode: "paid", currency, editable: true, locked: false, version: "v1",
  lines: [{ component: "rental_per_day", label: "Per day", amount, cap: "20.00", unit: "day", has_cap: true, has_grace: true, grace_units: 1, has_increment: false, has_minimum: false, read_only: false }],
  lending: { deposit_mode: "fixed", deposit_amount: "10.00", deposit_blocks_issue: false, late_per_day: "1.00", late_cap: "0.00", grace_days: 0 } }) as unknown as PricingDefault;

describe("prices (r6 F2)", () => {
  it("a rate, a cap, a deposit and a late fee of 1.000 are refused in a dollar space", () => {
    const data = card("usd"), draft = toDraft(data);
    expect(validateDraft(data, draft)).toEqual({});
    const typed = { ...draft, lines: [{ ...draft.lines[0], amount: "1.000", cap: "5.000" }], lending: { ...draft.lending!, deposit_amount: "1.000", late_per_day: "2.000" } };
    expect(Object.keys(validateDraft(data, typed)).sort()).toEqual(["lending.deposit_amount", "lending.late_per_day", "line.rental_per_day.amount", "line.rental_per_day.cap"]);
  });

  it("a dinar space takes three decimals, a yen card shows and saves whole amounts, and 12,50 is 12.50", () => {
    const dinar = card("kwd"), one = toDraft(dinar);
    expect(validateDraft(dinar, { ...one, lines: [{ ...one.lines[0], amount: "1.000" }] })).toEqual({});
    const yen = card("jpy", "1500.00"), draft = toDraft(yen);
    expect(draft.lines[0].amount).toBe("1500");
    expect(validateDraft(yen, draft)).toEqual({});
    const usd = card("usd"), comma = toDraft(usd);
    expect(toWrite(usd, { ...comma, lines: [{ ...comma.lines[0], amount: "12,50" }] }).lines![0].amount).toBe("12.50");
  });

  it("an amount off of 1.000 is refused in a dollar space, and the stored amount of a rule stays valid", () => {
    const form = { ...EMPTY_DISCOUNT, name: "Open day", kind: "amount" as const, value: "1.000" };
    expect(validateDiscount(form, "usd").value).toMatch(/thousands separator/);
    expect(validateDiscount({ ...form, value: "2.50" }, "usd")).toEqual({});
    const rule = { id: 1, name: "Old", audience: "all_members", amount_off: "1500.00", percent_bps: null } as never;
    const loaded = toForm(rule, undefined, "jpy");
    expect(loaded.value).toBe("1500");
    expect(toBody(loaded, undefined, rule, loaded, "jpy").amount_off).toBe("1500");
  });

  it("a campaign goal of 5.000 is refused, never saved as 5.00", async () => {
    wrap(<CampaignsEditor makerspaceId={1} campaigns={[]} canRecord />);
    fireEvent.click(screen.getByRole("button", { name: "New campaign" }));
    type(screen.getByLabelText("Name"), "Laser");
    const goal = screen.getByLabelText(/Goal \(optional\)/);
    type(goal, "5.000"); // typed once: typing inside waitFor changes the page and would repeat for ever on a failure
    await waitFor(() => expect(goal).toHaveAccessibleDescription(/thousands separator/));
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    type(goal, "5000");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body).goal_amount).toBe("5000");
  });

  it("Discard on a yen price leaves the row unchanged (r6 F4)", () => {
    const row = { component: "rental_per_day", label: "Per day", mode: "custom", amount: "1500.00", cap: "9000.00", has_cap: true, unit: "day", effective_amount: "1500.00", effective_source: "item", default_amount: "0.00" } as never;
    render(<PriceOverrideRow row={row} currency="jpy" editable pending={false} onSave={vi.fn()} />);
    type(screen.getByLabelText(/Custom amount/), "1600");
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("button", { name: "Discard" })).toBeNull();
    expect(screen.getByLabelText(/Custom amount/)).toHaveValue(1500);
  });
});

describe("machine and lending counts (r6)", () => {
  const jobs = [{ id: 1, title: "Bracket", estimated_minutes: 60 }, { id: 2, title: "Lid", estimated_minutes: 30 }] as never;

  it("a batch cannot start with an emptied estimate or unreadable material", () => {
    wrap(<BatchStartDialog jobs={jobs} makerspaceId={1} typeId={2} machines={[{ id: 3, name: "Laser A" }] as never} pools={() => []} unitLabel="g" hasPool printer={false} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Machine"), { target: { value: "3" } });
    const start = screen.getByRole("button", { name: "Start batch" });
    expect(start).toBeEnabled();
    const [minutes] = screen.getAllByLabelText(/Estimated minutes/), [material] = screen.getAllByLabelText(/Planned/);
    type(minutes, "");
    expect(start).toBeDisabled();
    type(minutes, "45"); type(material, "about 5");
    expect(start).toBeDisabled();
    expect(screen.getByText("Enter a number.")).toBeVisible();
    type(material, "12,5");
    expect(start).toBeEnabled();
  });

  it("completing a batch sends the typed material exactly and never drops an unreadable amount", async () => {
    wrap(<BatchCompleteDialog batchId={9} jobs={jobs} makerspaceId={1} typeId={2} unitLabel="g" hasPool onClose={vi.fn()} />);
    const used = screen.getByLabelText(/Total g used/), done = screen.getByRole("button", { name: "Complete batch" });
    type(used, "x");
    expect(done).toBeDisabled();
    type(used, "12,5");
    fireEvent.click(done);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ actual_minutes: 90, actual_quantity: "12.5" });
  });

  it("an unreadable count on one item stops the triage, and an empty one still means none", async () => {
    const row = { id: 4, label: "Drill", requester_username: "asha", created_at: "2026-12-01T10:00:00Z", note: "", items: [{ id: 1, product_name: "Drill", issued_quantity: 3 }, { id: 2, product_name: "Bit", issued_quantity: 2 }] } as never;
    wrap(<ProblemReportCard row={row} makerspace={{ id: 7 } as never} onTriaged={vi.fn()} />);
    fireEvent.click(screen.getAllByRole("radio").find(radio => (radio as HTMLInputElement).value !== "no_issue")!);
    const [drill, bit] = screen.getAllByPlaceholderText("0"), save = screen.getByRole("button", { name: "Save triage" });
    type(drill, "1"); typeUnreadable(bit);
    expect(save).toBeDisabled();
    expect(screen.getByText("Enter a whole number.")).toBeVisible();
    Object.defineProperty(bit, "validity", { configurable: true, value: { badInput: false } });
    type(bit, "1"); type(bit, "");
    fireEvent.click(save);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body).resolutions).toEqual([{ item_id: 1, quantity: 1 }]);
  });

  it("an unreadable limit of a type is kept as a problem, never dropped as 'not set'", () => {
    expect(intakeProblem([toRow({ key: "size", label: "Size", type: "number", min: Number.NaN })])).toMatch(/smallest and largest/);
    const change = vi.fn();
    render(<SpecSafety value={{ idle_auto_off_minutes: 15 } as never} onChange={change} />);
    typeUnreadable(screen.getByLabelText(/Switch off when idle/));
    expect(change.mock.lastCall![0].idle_auto_off_minutes).toBeNaN();
  });
});
