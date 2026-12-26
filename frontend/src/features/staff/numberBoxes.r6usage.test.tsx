import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { JobSettingsEditor } from "./panels/machine/JobSettingsEditor";
import { MachineServiceConsole } from "./panels/machine/MachineServiceConsole";
import { costBody, MaintenanceCostInput, type CostValue } from "./panels/machine/MaintenanceCostInput";
import { PrinterServiceConsole } from "./panels/machine/PrinterServiceConsole";
import { blankServiceDraft } from "./panels/machine/serviceDrafts";
import { blankDraft, draftBody, draftFromRow, draftProblem } from "./panels/machine/typeWizard/profileDraft";

/** line-web-04b r6 F2 and F3: an unreadable price or amount of material is refused at its box, never left out or shortened. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));
const settings = { accepts_job_requests: true, quote_mode: "auto", quote_above_amount: null, payment_timing: "completion",
  member_fault_charge: "none", max_open_jobs: 3, max_job_minutes: null, runs_unattended: null, file_groups: [] };
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockImplementation(async (path: string, init?: RequestInit) =>
  path.endsWith("/profile") ? { default_currency: "usd" } : path.endsWith("/job-settings") ? { ...settings, ...(init?.body ? JSON.parse(String(init.body)) : {}) }
    : { count: 0, next: null, previous: null, results: [] }); });

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });
function typeUnreadable(box: HTMLElement) {
  type(box, "7");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  type(box, "");
}
const machines = [{ id: 3, name: "Unit A", is_active: true, status: "idle" }] as never;

function Printer() {
  const [draft, setDraft] = useState(blankServiceDraft());
  return <PrinterServiceConsole makerspaceId={1} canManage printingEnabled={false} machineType={{ id: 7, slug: "3d_printer", name: "3D printer" } as never}
    machines={machines} pools={[]} draft={draft} setDraft={setDraft} logging onLogging={vi.fn()} />;
}
function Laser() {
  const [draft, setDraft] = useState(blankServiceDraft());
  return <MachineServiceConsole makerspaceId={1} canManage machineType={{ id: 8, slug: "laser", name: "Laser", metering_unit: "length" } as never}
    machines={machines} pools={[]} draft={draft} setDraft={setDraft} logging onLogging={vi.fn()} />;
}

describe("usage logs (r6 F3)", () => {
  it("a printer entry with an unreadable price, grams or an emptied percent is not sent", async () => {
    wrap(<Printer />);
    const form = within(await screen.findByRole("dialog"));
    type(form.getByLabelText("Manual usage printer"), "3");
    type(form.getByLabelText("Manual usage minutes"), "30");
    const log = form.getByRole("button", { name: "Log usage" }), price = form.getByLabelText("Price (optional)");
    expect(log).toBeEnabled();
    typeUnreadable(price);
    expect(log).toBeDisabled();
    expect(price).toHaveAccessibleDescription(/Enter/);
    fireEvent.click(log);
    expect(writes()).toHaveLength(0);
    Object.defineProperty(price, "validity", { configurable: true, value: { badInput: false } });
    type(price, "2.5");
    type(form.getByLabelText("Manual usage grams"), "1e3");
    expect(log).toBeDisabled();
    type(form.getByLabelText("Manual usage grams"), "12.5");
    type(form.getByLabelText("Manual usage outcome"), "failed");
    type(form.getByLabelText("Percent complete"), "");
    expect(log).toBeDisabled();
    type(form.getByLabelText("Percent complete"), "40");
    fireEvent.click(log);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ duration_minutes: 30, price: "2.5", grams: "12.5", percent_complete: 40 });
  });

  it("a machine entry with an unreadable price is not sent", async () => {
    wrap(<Laser />);
    const form = within(await screen.findByRole("dialog"));
    type(form.getByLabelText("Manual usage machine"), "3");
    type(form.getByLabelText("Manual usage minutes"), "30");
    typeUnreadable(form.getByLabelText("Price (optional)"));
    expect(form.getByRole("button", { name: "Log usage" })).toBeDisabled();
  });
});

describe("machine prices (r6 F2)", () => {
  it("quotes above an amount need the amount, and 1.000 is refused", async () => {
    wrap(<JobSettingsEditor makerspaceId={1} machineTypeId={7} />);
    type(await screen.findByLabelText("Quotes"), "above");
    const save = screen.getByRole("button", { name: "Save job settings" }), amount = screen.getByLabelText("Quote above this amount");
    expect(amount).toHaveAccessibleDescription(/Enter the amount above which/);
    fireEvent.click(save);
    type(amount, "1.000");
    expect(amount).toHaveAccessibleDescription(/thousands separator/);
    fireEvent.click(save);
    expect(writes()).toHaveLength(0);
    type(amount, "1000");
    fireEvent.click(save);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toEqual({ quote_mode: "above", quote_above_amount: "1000" });
  });

  it("an unreadable limit on open jobs is never saved as no limit", async () => {
    wrap(<JobSettingsEditor makerspaceId={1} machineTypeId={7} />);
    const box = await screen.findByLabelText(/Open jobs per member/);
    type(box, "1e3");
    expect((box as HTMLInputElement).checkValidity()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Save job settings" }));
    expect(writes()).toHaveLength(0);
  });

  it("a consumable price of 1.000 is refused in dollars and a yen price stays whole", () => {
    const draft = { ...blankDraft(), name: "PLA", key: "pla", unit_price: "1.000" };
    expect(draftProblem(draft, true, "USD")).toMatch(/thousands separator/);
    expect(draftProblem({ ...draft, unit_price: "0,5" }, true, "USD")).toBe("");
    expect(draftBody({ ...draft, unit_price: "0,5" }, 0, "USD").unit_price).toBe("0.5");
    const row = { ...draft, id: 1, unit_price: "1500.00", in_use: false } as never;
    expect(draftFromRow(row, "JPY").unit_price).toBe("1500");
  });

  it("a maintenance cost of 5.000 keeps the form from being sent", () => {
    function Form() {
      const [cost, setCost] = useState<CostValue>({ cost: "", method: "" });
      return <form aria-label="f"><MaintenanceCostInput currency="USD" value={cost} onChange={setCost} /></form>;
    }
    render(<Form />);
    const form = screen.getByRole("form", { name: "f" }) as HTMLFormElement, box = screen.getByLabelText(/Cost \(optional\)/);
    type(box, "5.000");
    expect(form.checkValidity()).toBe(false);
    type(box, "5000");
    expect(form.checkValidity()).toBe(true);
    expect(costBody({ cost: "5000", method: "cash" }, "USD")).toEqual({ cost: "5000", cost_method: "cash" });
  });
});
