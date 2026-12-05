import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import {
  PaymentRenewalFields, emptyPaymentRenewal, paymentRenewalFromPlan, paymentRenewalInput, validatePaymentRenewal,
  type PaymentRenewalRules,
} from "./MembershipPlanPaymentRenewalFields";
import type { MembershipPlan } from "./membershipPlansApi";

const plan = (over: Partial<MembershipPlan>): MembershipPlan => ({ id: 1, name: "Monthly", interval: "monthly", custom_days: null, amount: "10", currency: "usd", is_active: true, created_at: "", updated_at: "", ...over });

function Harness({ initial = emptyPaymentRenewal, onValue }: { initial?: PaymentRenewalRules; onValue?: (value: PaymentRenewalRules) => void }) {
  const [value, setValue] = useState(initial);
  return <PaymentRenewalFields value={value} plans={[plan({ id: 1 }), plan({ id: 2, name: "Senior" })]} selfId={1} onChange={(next) => { setValue(next); onValue?.(next); }} />;
}

describe("PaymentRenewalFields", () => {
  it("maps a stored plan to the form and back, keeping the renew-into rule", () => {
    const rules = paymentRenewalFromPlan(plan({ payment_mode: "hand_only", payment_instructions: " Desk ", renew_into: { target_plan_id: 2, after_years: 3 }, renewal_extra_grace_days: 4 }));
    expect(rules).toMatchObject({ payment_mode: "hand_only", into_plan: "2", into_by: "years", into_value: "3", renewal_extra_grace_days: "4" });
    expect(paymentRenewalInput(rules)).toMatchObject({ payment_mode: "hand_only", payment_instructions: "Desk", renew_into: { target_plan_id: 2, after_years: 3 }, renewal_extra_grace_days: 4 });
  });

  it("clears instructions unless the plan is paid in hand only, and sends no rule when staying on the plan", () => {
    const input = paymentRenewalInput({ ...emptyPaymentRenewal, payment_mode: "free", payment_instructions: "stale" });
    expect(input).toMatchObject({ payment_instructions: "", renew_into: null });
  });

  it("validates instructions, extra grace and the renew-into condition", () => {
    expect(validatePaymentRenewal({ ...emptyPaymentRenewal, payment_mode: "hand_only" })).toMatch(/how to pay/);
    expect(validatePaymentRenewal({ ...emptyPaymentRenewal, renewal_extra_grace_days: "400" })).toMatch(/Extra grace/);
    expect(validatePaymentRenewal({ ...emptyPaymentRenewal, into_plan: "2" })).toMatch(/age or the years/);
    expect(validatePaymentRenewal({ ...emptyPaymentRenewal, into_plan: "2", into_value: "2" })).toBeNull();
  });

  it("offers instructions only for hand-only and other plans (never itself) for renew-into", async () => {
    const { container } = render(<Harness />);
    expect(screen.queryByLabelText("Payment instructions")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("How this plan is paid"), { target: { value: "hand_only" } });
    expect(screen.getByLabelText("Payment instructions")).toBeVisible();
    const options = Array.from(screen.getByLabelText("Renew into another plan").querySelectorAll("option")).map((option) => option.textContent);
    expect(options).toEqual(["Stay on this plan", "Senior"]);
    await expectNoA11yViolations(container);
  });

  it("offers the eligible smart group only while groupings is on, hides archived groups and sends the choice", () => {
    const group = (id: number, name: string, archived = false) => ({ id, name, description: "", definition: {} as never, archived, created_at: "", updated_at: "" });
    const groups = [group(7, "Locals"), group(8, "Old", true)];
    const { rerender } = render(<PaymentRenewalFields value={emptyPaymentRenewal} plans={[]} onChange={() => undefined} />);
    expect(screen.queryByLabelText("Who can renew automatically")).not.toBeInTheDocument();
    rerender(<PaymentRenewalFields value={emptyPaymentRenewal} plans={[]} smartGroups={groups} onChange={() => undefined} />);
    const options = Array.from(screen.getByLabelText("Who can renew automatically").querySelectorAll("option")).map((option) => option.textContent);
    expect(options).toEqual(["Every member on this plan", "Locals"]);
    expect(paymentRenewalFromPlan(plan({ renewal_smart_group: 7 })).smart_group).toBe("7");
    expect(paymentRenewalInput({ ...emptyPaymentRenewal, smart_group: "7" })).toMatchObject({ renewal_smart_group: 7 });
    expect(paymentRenewalInput(emptyPaymentRenewal)).toMatchObject({ renewal_smart_group: null });
  });
});
