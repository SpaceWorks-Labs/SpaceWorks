import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { AdmissionJoin } from "./AdmissionJoin";

// As the server sends it: `joining_fee` is the fee of the default plan.
const settings = { join_mode: "open", vouches_required: 0, payment_timing: "after_activation", joining_fee: "5.00",
  joining_fee_currency: "usd", application_schema: [], default_plan: { id: 1, name: "Basic", amount: "10.00", currency: "usd",
    plan_type: "rolling", interval: "monthly", custom_days: null, fixed_end_date: null } };
const plan = (id: number, name: string, interval: string, fee: string | null, amount = "10.00") => ({ id, slug: name, name, description: "",
  plan_type: "rolling", interval, custom_days: null, fixed_end_date: null, amount, renewal_price: amount,
  currency: "usd", joining_fee: fee, join_mode: "open", sort_order: id });

function show(props: Record<string, unknown>) {
  const preview = vi.fn(() => null);
  render(<MemoryRouter><AdmissionJoin {...{ settings, signedIn: false, pending: false, onJoin: vi.fn(), onSignIn: vi.fn(),
    preview, ...props } as unknown as ComponentProps<typeof AdmissionJoin>} /></MemoryRouter>);
  return preview;
}

// persona-fx-membership F10: the fee, the billing period and the price preview follow the chosen plan.
it("shows the chosen plan's joining fee and period, and prices that plan", () => {
  const preview = show({ plans: [plan(1, "Basic", "monthly", "5.00"), plan(2, "Pro", "yearly", "25.00")] });
  expect(screen.getByText(/Plan: Basic/)).toHaveTextContent("per month");
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("5");
  fireEvent.click(screen.getByRole("radio", { name: /Pro/ }));
  expect(screen.getByText(/Plan: Pro/)).toHaveTextContent("per year");
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("25");
  expect(preview).toHaveBeenLastCalledWith(2);
});

// persona-fx-membership-r2 F1: null is the server's "this plan has no joining fee".
it("shows no joining fee for a plan without one, though the space has one", () => {
  show({ settings: { ...settings, joining_fee: "50.00" }, plans: [plan(1, "Basic", "monthly", "50.00"), plan(2, "B", "monthly", null)] });
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("50");
  fireEvent.click(screen.getByRole("radio", { name: /^B ·/ }));
  expect(screen.queryByText(/Joining fee:/)).toBeNull();
});

it("shows an unlisted default plan's own fee and period with nothing chosen", () => {
  show({ settings: { ...settings, joining_fee: "25.00" } });
  expect(screen.getByText(/Plan: Basic/)).toHaveTextContent("per month");
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("25");
});

it("names the invite's plan with its own price, period and fee, also when it is not listed", () => {
  const preview = show({ inviteCode: "abc", plans: [plan(1, "Basic", "monthly", "5.00")],
    invite: { valid: true, plan_id: 9, plan_name: "Founders", label: "", plan: plan(9, "Founders", "yearly", null, "90.00") } });
  expect(screen.getByText(/Plan: Founders/)).toHaveTextContent(/90.*per year/);
  expect(screen.queryByText(/Joining fee:/)).toBeNull();
  expect(preview).toHaveBeenLastCalledWith(9);
});
