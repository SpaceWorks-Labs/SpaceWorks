import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import type { PrinterPool } from "../../generated/api";
import { VolunteerQueue } from "../community/staff/VolunteerQueue";
import { PrizeSplitEditor } from "../events/prizes/PrizeSplitEditor";
import { QuantityAdjust } from "./panels/InventoryPanelParts";
import type { AdjustmentForm, AdminProduct } from "./panels/InventoryPanelShared";
import { ConsumablePoolList } from "./panels/machine/SharedConsumablesSection";
import { DeskGiftForm } from "./sponsors/DeskGiftForm";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../events/prizes/api", () => ({ useLeaderTeam: () => ({ data: { members: [{ member_id: 17, profile: { display_name: "Ada" } }] } }) }));
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET");
beforeEach(() => { staffRequest.mockReset().mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

it("volunteer hours: account 12.5 is not account 125, and part of a minute is refused", async () => {
  wrap(<VolunteerQueue makerspaceId={3} currentUserId={9} />);
  const button = () => screen.getByRole("button", { name: "Log hours" });
  await screen.findByLabelText("Minutes");
  type("Member's account number", "12.5"); type("Minutes", "30"); type("Day", "2026-12-01");
  expect(button()).toHaveAttribute("aria-disabled", "true");
  type("Member's account number", "12"); type("Minutes", "1e2");
  expect(button()).toHaveAttribute("aria-disabled", "true");
  type("Minutes", "30");
  expect(button()).not.toHaveAttribute("aria-disabled", "true");
  fireEvent.click(button());
  await act(async () => undefined);
  expect(JSON.parse(String(writes()[0][1].body))).toMatchObject({ member_id: 12, minutes: 30 });
});

it("prize split: 1.000 dollars is refused, never proposed as 1", () => {
  const submit = vi.fn();
  render(<PrizeSplitEditor makerspaceId={1} eventId={2} actorId={17} pending={false} currency="usd" onSubmit={submit} onCancel={vi.fn()} />);
  type("Ada", "1.000");
  expect(screen.getByRole("button", { name: "Propose split" })).toBeDisabled();
  type("Ada", "1000");
  fireEvent.click(screen.getByRole("button", { name: "Propose split" }));
  expect(submit).toHaveBeenCalledWith([{ member_id: 17, amount: "1000" }]);
});

it("stock change: a part of a unit stops the adjustment and says so", () => {
  const submit = vi.fn();
  function Adjust() {
    const [form, setForm] = useState<AdjustmentForm>({ delta_available: "0", delta_damaged: "0", delta_lost: "0", reason: "Counted" });
    return <QuantityAdjust product={{ available_quantity: 5, damaged_quantity: 0, lost_quantity: 0 } as AdminProduct} form={form} setForm={setForm} pending={false} onSubmit={submit} />;
  }
  render(<Adjust />);
  type("± Available", "-1.5");
  expect(screen.getByText("Enter a whole number.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Apply adjustment" })).toBeDisabled();
  type("± Available", "-1");
  fireEvent.click(screen.getByRole("button", { name: "Apply adjustment" }));
  expect(submit).toHaveBeenCalledTimes(1);
});

it("consumable stock: 1e3 is not booked as 1000 and a clear correction is sent as typed", async () => {
  const pool = { id: 6, material: "PLA", color: "", brand: "", initial_grams: "1000", remaining_grams: "400", machine_id: null, machine_type_id: null } as unknown as PrinterPool;
  wrap(<ConsumablePoolList makerspaceId={3} pools={[pool]} />);
  fireEvent.click(screen.getByRole("button", { name: /Adjust/ }));
  type(/^Adjustment/, "1e3");
  expect(screen.getByRole("button", { name: "Save adjustment" })).toBeDisabled();
  type(/^Adjustment/, "-12.5");
  fireEvent.click(screen.getByRole("button", { name: "Save adjustment" }));
  await act(async () => undefined);
  expect(JSON.parse(String(writes()[0][1].body))).toMatchObject({ quantity_delta: "-12.5" });
});

it("a gift with a mistyped year asks for a valid date and records nothing", async () => {
  wrap(<DeskGiftForm makerspaceId={2} campaigns={[]} taxOn={false} onClose={vi.fn()} />);
  type("Amount", "10"); type("Giver's name", "Ravi"); type(/^Received/, "20266-12-20T10:00");
  expect(screen.getByText("Enter a valid date")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Record gift" }));
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(writes()).toEqual([]);
});
