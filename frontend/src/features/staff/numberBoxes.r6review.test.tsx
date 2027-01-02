import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { setExplicitLocale } from "../../lib/i18n";
import type { AdmissionSettings } from "../members/membershipAdmissionApi";
import { EventVenueFeeForm } from "./eventTicketing/EventVenueFeeForm";
import { TicketOrderOptions } from "./eventTicketing/TicketOrderOptions";
import { MembershipJoinOrderSettings } from "./MembershipJoinOrderSettings";
import type { MaintenanceSchedule } from "./panels/machine/maintenanceApi";
import { MaintenanceSchedules } from "./panels/machine/MaintenanceSchedules";
import { TiersEditor } from "./sponsors/TiersEditor";

/** Review of line-web-04b r6: a refused text stays refused when its box is hidden and shown again, and is never sent. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

const fee = { id: 1, payer: 2, payer_name: "Host", mode: "custom", basis: "flat", amount: "25.00", status: "configured", quote_total: "25.00",
  currency: "usd", last_charge_error: "", charge_retry_blocked: false, organization: null, room: null };
const ticket = { id: 3, name: "Standard", tier_group: "", tier_rank: 0, pricing_mode: "pwyw", min_amount: "5.00", seats_per_ticket: 1, is_hidden: false, min_quantity: 1, per_order_limit: 0 };
let tierCurrency = "kwd";
beforeEach(() => {
  staffRequest.mockReset().mockImplementation(async (path: string, init?: RequestInit) => init?.method && init.method !== "GET" ? {}
    : path.includes("venue-fee") ? fee
    : path.includes("ticket-types") ? { count: 1, results: [ticket] }
    : path.endsWith("/tiers") ? [{ id: 4, name: "Gold", rank: 1, amount: "1.500", currency: tierCurrency, description: "" }]
    : path.endsWith("/profile") ? { default_currency: tierCurrency }
    : path.includes("event-room-choices") ? { results: [] }
    : path.includes("/events/") ? { id: 4, makerspace_id: 3, title: "Meetup", staff_permissions: [] } : []);
});

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const bodies = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET").map(([, init]) => JSON.parse(String(init.body)));
const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });

describe("a box that is hidden and shown again (review B-1)", () => {
  function Hiding({ currency = "usd", onSave }: { currency?: string; onSave: (text: string) => void }) {
    const [text, setText] = useState("5.000"), [open, setOpen] = useState(true);
    return <form onSubmit={event => { event.preventDefault(); onSave(text); }}>
      <button type="button" onClick={() => setOpen(!open)}>Toggle</button>
      {open ? <NumberTextInput aria-label="Amount" money currency={currency} value={text} onChange={setText} /> : null}<button>Save</button></form>;
  }
  const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

  it("still refuses the text and shows it, and accepts a correction and the stored value", () => {
    const save = vi.fn();
    render(<Hiding onSave={save} />);
    press("Toggle"); press("Toggle"); press("Save");
    expect(save).toHaveBeenLastCalledWith("5.000");
    type(screen.getByLabelText("Amount"), "1.000");
    press("Toggle"); press("Toggle"); press("Save");
    expect(save).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText<HTMLInputElement>("Amount").value).toBe("1.000");
    expect(screen.getByLabelText("Amount")).toHaveAttribute("aria-invalid", "true");
    type(screen.getByLabelText("Amount"), "1000"); press("Save");
    expect(save).toHaveBeenLastCalledWith("1000");
  });

  it("follows the currency: 1.000 is clear in dinars, and unclear again in dollars", () => {
    const save = vi.fn(), view = render(<Hiding onSave={save} />);
    type(screen.getByLabelText("Amount"), "1.000");
    view.rerender(<Hiding currency="kwd" onSave={save} />); press("Save");
    expect(save).toHaveBeenLastCalledWith("1.000");
    view.rerender(<Hiding currency="usd" onSave={save} />); press("Toggle"); press("Toggle"); press("Save");
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("venue fee: 1.000 stays refused after Free and Custom again", async () => {
    wrap(<EventVenueFeeForm eventId={4} />);
    type(await screen.findByLabelText("Amount (usd)"), "1.000");
    const mode = screen.getByLabelText("Price");
    type(mode, "free"); type(mode, "custom");
    press("Save venue fee");
    await waitFor(() => expect(screen.getByLabelText("Amount (usd)")).toBeInvalid());
    expect(bodies()).toEqual([]);
    type(screen.getByLabelText("Amount (usd)"), "1000"); press("Save venue fee");
    await waitFor(() => expect(bodies()).toMatchObject([{ amount: "1000" }]));
  });

  it("ticket options: the lowest amount stays refused, and a hidden one is sent as saved", async () => {
    wrap(<TicketOrderOptions eventId={7} />);
    type(await screen.findByLabelText("Lowest amount"), "1.000");
    const pricing = screen.getByLabelText("Pricing");
    type(pricing, "fixed"); type(pricing, "pwyw"); press("Save options");
    expect(bodies()).toEqual([]);
    type(pricing, "fixed"); press("Save options");
    await waitFor(() => expect(bodies()).toMatchObject([{ pricing_mode: "fixed", min_amount: "5.00" }]));
  });

  it("maintenance: a limit hidden by the trigger is sent as saved, never as none", async () => {
    const schedule = { id: 1, machine_id: 4, description: "Optics", interval_days: 30, trigger: "both", usage_hours: "100.00", job_count: 20,
      anchor: "completion", next_due: "2026-12-01", is_active: true, blocks_use: false } as MaintenanceSchedule;
    wrap(<MaintenanceSchedules makerspaceId={1} machineId={4} schedules={[schedule]} canEdit metersEnabled retired={false} onComplete={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /^Edit/ }));
    const form = within(screen.getByRole("button", { name: "Save schedule" }).closest("form")!);
    type(form.getByLabelText("Usage hours"), "1e3"); type(form.getByLabelText("Job count"), "1e3");
    type(form.getByLabelText("Trigger"), "days");
    press("Save schedule");
    await waitFor(() => expect(bodies()).toMatchObject([{ trigger: "days", usage_hours: "100.00", job_count: 20 }]));
  });

  it("automatic approval: an unreadable age is not kept as 'no minimum' when the switch hides it", () => {
    const change = vi.fn(), age = { type: "age_range", min: Number.NaN, max: 60 };
    const value = { auto_approve: true, auto_approval_conditions: [{ type: "verified_email" }, age] } as unknown as AdmissionSettings;
    render(<MembershipJoinOrderSettings value={value} features={["membership.auto_approval"]} onChange={change} />);
    fireEvent.click(screen.getByLabelText(/Approve applications automatically/));
    expect(change).toHaveBeenCalledWith({ auto_approve: false, auto_approval_conditions: [{ type: "verified_email" }] });
  });
});

it.each(["kwd", "usd"])("sponsor tier in German: 1.500 %s stays as saved when only the name changes (review B-2)", async currency => {
  tierCurrency = currency;
  await setExplicitLocale("de");
  try {
    wrap(<TiersEditor makerspaceId={1} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: /Gold/ }));
    type(screen.getByDisplayValue("Gold"), "Platinum");
    expect(screen.getByDisplayValue(currency === "kwd" ? "1,500" : "1.50")).toBeValid();
    fireEvent.submit(screen.getByDisplayValue("Platinum").closest("form")!);
    await waitFor(() => expect(bodies()).toHaveLength(1));
    expect(Number(bodies()[0].amount)).toBe(1.5);
    expect(bodies()[0].name).toBe("Platinum");
  } finally { await setExplicitLocale("en"); }
});
