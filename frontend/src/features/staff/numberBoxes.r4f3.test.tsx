/** line-web-04b r4 F3 (decision 2326): text a number box could not read is refused, never saved as "no limit". */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useBlankNumberCheck } from "../../components/ui/BlankNumberCheck";
import { hasBlankNumber, OptionalNumberInput } from "../../components/ui/NumberInput";
import { PlanForm } from "./platformSpaces/PlanForm";
import type { HostingPlan } from "./platformSpaces/plansApi";
import { PlanAssignDialog } from "./platformSpaces/PlanAssignDialog";
import type { HealthCard } from "./platformSpaces/spacesApi";
import { PriceOverrideRow } from "./pricing/PriceOverrideRow";
import type { PriceOverrideComponent } from "./pricing/priceOverrideApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET");
/** What a browser does with "1e" in a type="number" box: the value reads "" and validity.badInput is true. */
function typeUnreadable(box: HTMLElement) {
  fireEvent.change(box, { target: { value: "5" } });
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(box, { target: { value: "" } });
}
function emptyForReal(box: HTMLElement) {
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(box, { target: { value: "7" } });
  fireEvent.change(box, { target: { value: "" } });
}
const plan: HostingPlan = { id: 5, key: "basic", name: "Basic", description: "", is_active: true, trial_days: 14, price_minor: 900, currency: "USD",
  billing_period: "monthly", limits: {}, allowed_modules: [], space_count: 0, created_at: "", updated_at: "" };
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ ...plan, over_limit: [] }); });

describe("hosting plan limits", () => {
  it("an unreadable limit sends nothing and is marked; a truly empty box saves no limit", async () => {
    wrap(<PlanForm plan={plan} onDone={vi.fn()} />);
    const members = screen.getByLabelText("Members");
    typeUnreadable(members);
    expect(members).toHaveAccessibleDescription(/Enter a whole number of 0 or more, or leave it empty for no limit\./);
    expect(members).toHaveAttribute("aria-invalid", "true");
    fireEvent.submit(screen.getByRole("form", { name: "Edit Basic" }));
    expect(writes()).toEqual([]);
    emptyForReal(members);
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body)).limits.members).toBeNull();
  });
});

describe("custom price cap", () => {
  const row = { component: "base", label: "Base", unit: "", mode: "custom", amount: "10.00", cap: null, has_cap: true,
    effective_amount: "10.00", effective_source: "override" } as unknown as PriceOverrideComponent;
  it("an unreadable cap is refused; an emptied cap saves no cap", () => {
    const onSave = vi.fn();
    render(<PriceOverrideRow row={row} currency="usd" editable pending={false} onSave={onSave} />);
    const cap = screen.getByLabelText(/Cap \(USD, optional\)/);
    typeUnreadable(cap);
    expect(cap).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Save base" })).toBeDisabled();
    emptyForReal(cap);
    fireEvent.change(screen.getByLabelText(/Custom amount/), { target: { value: "12.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save base" }));
    expect(onSave).toHaveBeenCalledWith({ component: "base", mode: "custom", amount: "12.5", cap: null });
  });
});

describe("custom price in the currency's decimals (line-web-04b r5 F2)", () => {
  const row = { component: "base", label: "Base", unit: "", mode: "custom", amount: "10.00", cap: null, has_cap: true,
    effective_amount: "10.00", effective_source: "override" } as unknown as PriceOverrideComponent;
  it("\"1.000\" is refused in a dollar space, never saved as 1.00", () => {
    const onSave = vi.fn();
    render(<PriceOverrideRow row={row} currency="usd" editable pending={false} onSave={onSave} />);
    const amount = screen.getByLabelText(/Custom amount/);
    fireEvent.change(amount, { target: { value: "1.000" } });
    expect(amount).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Save base" })).toBeDisabled();
  });
  it("shows a row that sends no amount or cap as an empty box", () => {
    const { amount: _amount, cap: _cap, ...inherited } = row;
    render(<PriceOverrideRow row={{ ...inherited, mode: "inherit" } as unknown as PriceOverrideComponent} currency="usd" editable pending={false} onSave={vi.fn()} />);
    expect(screen.getByText("Base")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save base" })?.hasAttribute("disabled") ?? true).toBe(true);
  });
  it("\"1.250\" is one and a quarter dinars in a dinar space", () => {
    const onSave = vi.fn();
    render(<PriceOverrideRow row={{ ...row, amount: "2.000" }} currency="kwd" editable pending={false} onSave={onSave} />);
    const amount = screen.getByLabelText(/Custom amount/);
    expect(amount).toHaveValue(2);
    fireEvent.change(amount, { target: { value: "1.250" } });
    fireEvent.click(screen.getByRole("button", { name: "Save base" }));
    expect(onSave).toHaveBeenCalledWith({ component: "base", mode: "custom", amount: "1.250", cap: null });
  });
});

describe("plan assignment trial", () => {
  it("unreadable trial days are refused, never read as 'use the plan's trial'", async () => {
    staffRequest.mockImplementation(async (path: string) => path === "/admin/platform/hosting-plans" ? [{ id: 9, name: "Standard", is_active: true, trial_days: 14 }] : null);
    wrap(<PlanAssignDialog card={{ id: 7, name: "Workshop" } as HealthCard} onClose={vi.fn()} />);
    await screen.findByText("No plan assigned: the fair-use defaults apply.");
    fireEvent.change(screen.getByRole("combobox", { name: "Plan" }), { target: { value: "9" } });
    const trial = screen.getByLabelText(/Trial days/);
    typeUnreadable(trial);
    expect(trial).toHaveAccessibleDescription(/Enter the trial days as a whole number of 0 or more, or leave it empty\./);
    expect(screen.getByRole("button", { name: "Save plan" })).toBeDisabled();
    emptyForReal(trial);
    expect(screen.getByRole("button", { name: "Save plan" })).toBeEnabled();
  });
});

describe("an optional number box outside a form (stage limits)", () => {
  function Harness({ onSave }: { onSave: (value: number | null) => void }) {
    const [value, setValue] = useState<number | null>(null);
    const blank = useBlankNumberCheck();
    return <div><label htmlFor="most">Most files</label><OptionalNumberInput id="most" value={value} onChange={setValue} />
      <button type="button" aria-describedby={blank.describedBy} onClick={event => { if (blank.ready(hasBlankNumber({ value }), event)) onSave(value); }}>Save</button>{blank.note}</div>;
  }
  it("unreadable text holds NaN and is refused by name; an empty box saves null", () => {
    const onSave = vi.fn();
    render(<Harness onSave={onSave} />);
    const box = screen.getByLabelText("Most files");
    typeUnreadable(box);
    expect(box).toHaveAttribute("data-number-blank", "unreadable");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent('Enter a number in "Most files", or empty it, before saving.');
    emptyForReal(box);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalledWith(null);
  });
});
