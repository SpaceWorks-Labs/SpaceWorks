import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AdmissionJoin } from "./AdmissionJoin";
import type { PublicAdmission } from "./membershipAdmissionApi";
import type { PublicPlan } from "./joinPlansApi";

const settings: PublicAdmission = { join_mode: "approval", vouches_required: 1, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00",
  default_plan: { id: 3, name: "Standard", amount: "0.00", currency: "usd", join_mode: "approval" } };
const plan = (id: number, name: string, join_mode: string) => ({ id, name, amount: "0.00", currency: "usd", description: "", join_mode });
const show = (plans: unknown[]) => {
  render(<AdmissionJoin settings={settings} plans={plans as PublicPlan[]} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);
  fireEvent.click(screen.getByRole("radio", { name: /Old/ }));
};

describe("choosing a closed plan (backend-B05-r5 F3)", () => {
  it("says the plan is closed and to choose another, not that the makerspace is closed", () => {
    show([plan(4, "Old", "closed"), plan(5, "Student", "open")]);
    expect(screen.getByRole("heading", { name: "Choose another plan" })).toBeVisible();
    expect(screen.getByText("This plan is not taking new members. Choose another plan.")).toBeVisible();
    expect(screen.queryByText("This makerspace is not accepting new members.")).toBeNull();
  });
  it("does not offer another plan when there is none", () => {
    show([plan(4, "Old", "closed")]);
    expect(screen.getByText("This plan is not taking new members.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Membership applications are closed" })).toBeNull();
  });
});
