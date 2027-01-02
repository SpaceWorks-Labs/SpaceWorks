import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AmountPicker } from "../donations/AmountPicker";
import type { DonationPage } from "../donations/donationsApi";
import { MakerspaceLoanSettings } from "./MakerspaceLoanSettings";
import { MembershipPlansSection } from "./MembershipPlansSection";
import { RefundPolicyCard } from "./refunds/RefundPolicyCard";
import type { RefundPolicy } from "./refunds/refundsApi";

// screens-01b-r3 F1: a form that shows a server amount takes that amount back. The server used to send "0.00" for
// every currency, and may still do so from an older version, so both forms of the text are tried.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));

const show = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const sent = () => staffRequest.mock.calls.filter(([, options]) => options?.method === "PATCH").map(([, options]) => JSON.parse(String(options.body)));

beforeEach(() => { staffRequest.mockReset(); });

describe.each([["jpy", "0.00", "1500.00", "0", "1500"], ["jpy", "0", "1500", "0", "1500"], ["inr", "0.00", "1500.00", "0.00", "1500.00"],
  ["kwd", "0.00", "1.505", "0.00", "1.505"], ["kwd", "0.000", "1500.500", "0.000", "1500.500"]])("in %s, sent as %s and %s", (currency, zero, amount, shownZero, shownAmount) => {
  it("saves the loan settings when only the grace days change", async () => {
    const settings = { default_currency: currency, loan_deposit_mode: "fixed", loan_deposit_amount: amount, loan_late_fee_per_day: zero,
      loan_late_fee_cap: zero, loan_grace_days: 2, loan_deposit_blocks_issue: false };
    staffRequest.mockImplementation(async () => settings);
    show(<MakerspaceLoanSettings makerspaceId={7} />);
    expect(await screen.findByDisplayValue(shownAmount)).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: /Grace days/i }), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toMatchObject({ loan_grace_days: 5, loan_deposit_amount: shownAmount, loan_late_fee_per_day: shownZero });
  });

  it("saves a plan when only its name changes", async () => {
    const plan = { id: 1, name: "Monthly", interval: "monthly", custom_days: null, amount, currency, is_active: true, renewal_amount: zero, joining_fee: zero };
    staffRequest.mockImplementation(async (path: string, options?: RequestInit) => options?.method ? plan : path.endsWith("/membership-plans") ? [plan] : []);
    show(<MembershipPlansSection makerspaceId={7} features={["membership.plan_rules"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByRole("textbox", { name: "Amount" })).toHaveValue(shownAmount);
    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), { target: { value: "Every month" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toMatchObject({ name: "Every month", amount: shownAmount, renewal_amount: shownZero, joining_fee: shownZero });
  });

  it("saves a refund rule with the fee it was sent", () => {
    const onSave = vi.fn();
    const policy = { area: "event", configured: true, full_before_minutes: 60, partial_before_minutes: 0, partial_percent: 50, full_within_days: 0,
      partial_mode: "percent", cancellation_fee: zero, currency } as unknown as RefundPolicy;
    show(<RefundPolicyCard title="Events" policy={policy} canEdit saving={false} removing={false} saveError={null} onSave={onSave} startEditing />);
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ cancellation_fee: shownZero }), expect.any(Function));
  });

  it("takes a suggested gift as it is", () => {
    const Host = () => {
      const [value, setValue] = useState("");
      return <AmountPicker page={{ currency, minimum_amount: zero, suggested_amounts: [amount] } as unknown as DonationPage} amount={value} onAmount={setValue} />;
    };
    render(<Host />);
    fireEvent.click(screen.getAllByRole("button")[0]);
    expect(screen.getByRole("textbox")).toHaveValue(shownAmount);
    expect(screen.getByRole("textbox")).not.toHaveAttribute("aria-invalid", "true");
    expect(screen.getAllByRole("button")[0]).toHaveAttribute("aria-pressed", "true");
  });
});

it("starts a new plan in yen from an amount it accepts", async () => {
  staffRequest.mockImplementation(async (path: string, options?: RequestInit) => options?.method === "POST" ? { id: 2 }
    : path.endsWith("/currency") ? { default_currency: "jpy" } : []);
  show(<MembershipPlansSection makerspaceId={7} />);
  fireEvent.change(await screen.findByRole("textbox", { name: "Plan name" }), { target: { value: "Free" } });
  await waitFor(() => expect(screen.getByRole("combobox", { name: "Currency" })).toHaveValue("jpy"));
  fireEvent.click(screen.getByRole("button", { name: "Create plan" }));
  await waitFor(() => expect(staffRequest.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1));
});
