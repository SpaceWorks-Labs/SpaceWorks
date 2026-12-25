import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { AdmissionJoin } from "./AdmissionJoin";

const settings = { join_mode: "open", vouches_required: 0, payment_timing: "after_activation", joining_fee: "5.00",
  joining_fee_currency: "usd", application_schema: [], default_plan: { id: 1, name: "Basic", amount: "10.00", currency: "usd" } };
const plan = (id: number, name: string, interval: string, fee: string | null) => ({ id, slug: name, name, description: "",
  plan_type: "recurring", interval, custom_days: null, fixed_end_date: null, amount: "10.00", renewal_price: "10.00",
  currency: "usd", joining_fee: fee, join_mode: "open", sort_order: id });

// persona-fx-membership F10: the fee, the billing period and the price preview follow the chosen plan.
it("shows the chosen plan's joining fee and period, and prices that plan", () => {
  const preview = vi.fn(() => null);
  render(<MemoryRouter><AdmissionJoin settings={settings as never} plans={[plan(1, "Basic", "monthly", null), plan(2, "Pro", "yearly", "25.00")] as never}
    signedIn={false} pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} preview={preview} /></MemoryRouter>);
  expect(screen.getByText(/Plan: Basic/)).toHaveTextContent("per month");
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("5");
  fireEvent.click(screen.getByRole("radio", { name: /Pro/ }));
  expect(screen.getByText(/Plan: Pro/)).toHaveTextContent("per year");
  expect(screen.getByText(/Joining fee:/)).toHaveTextContent("25");
  expect(preview).toHaveBeenLastCalledWith(2);
});
